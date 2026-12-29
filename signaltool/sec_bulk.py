"""SEC bulk-nedlasting for AnalBots tester (kjøres i GitHub Actions; sec.gov gir 403 fra boksen).

Del 1 (companyfacts):
  * companyfacts.zip -> alle rader for utvalgte tagger, ALLE innleveringer (også 10-K/A, 10-Q/A), ingen reduksjon.
  * company_tickers.json -> kobling ticker-CIK, datert.
  * splittdatoer per ticker fra yfinance.
Rådata lagres urørt; nye hentinger legges som nye filer (påfylling), gamle filer overskrives aldri.
User-Agent «signal-tool <e-post>» bygges kun fra miljøvariabelen SEC_USER_AGENT_EMAIL og skrives aldri ut.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

COMPANYFACTS_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

# (taxonomy, tag) – AnalBots formatkrav 30.12
TAGS = [
    ("dei", "EntityCommonStockSharesOutstanding"),
    ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
    ("us-gaap", "CommonStockSharesOutstanding"),
    ("us-gaap", "NetIncomeLoss"),
    ("us-gaap", "StockholdersEquity"),
    ("us-gaap", "Liabilities"),
    ("us-gaap", "OperatingIncomeLoss"),
    ("us-gaap", "Revenues"),
    ("us-gaap", "NetCashProvidedByOperatingActivities"),
    ("us-gaap", "InterestExpense"),
]
FACT_COLS = ["cik", "ticker", "taxonomy", "tag", "unit", "val", "start", "end", "filed", "form", "fy", "fp",
             "accn", "frame", "kilde", "hentet_tid"]
TICKER_COLS = ["cik", "ticker", "title", "dato", "kilde", "hentet_tid"]
SPLIT_COLS = ["ticker", "dato", "faktor", "kilde", "hentet_tid"]
MANIFEST_COLS = ["fil", "rader", "forste_dato", "siste_dato", "datofelt", "nedlastingstid", "kilde", "bytes", "sha256", "lagring"]

MAX_RPS = 8.0
MAX_FILE_BYTES = 45 * 1024 * 1024   # margin under 50 MB


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def user_agent() -> str:
    email = (os.environ.get("SEC_USER_AGENT_EMAIL") or "").strip()
    if not email:
        raise SystemExit("SEC_USER_AGENT_EMAIL mangler (secret). Avbryter uten å kontakte SEC.")
    return f"signal-tool {email}"


class Fetcher:
    """HTTP GET med maks 8 kall/s og retry med backoff på 429/503/5xx. Feilmeldinger inneholder aldri headere."""

    def __init__(self, ua: str, max_rps: float = MAX_RPS, retries: int = 6, session=None):
        import requests
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
        self.min_gap = 1.0 / max_rps
        self.retries = retries
        self._last = 0.0

    def get(self, url: str, dest: Path) -> Path:
        last_err = None
        for attempt in range(self.retries):
            gap = time.monotonic() - self._last
            if gap < self.min_gap:
                time.sleep(self.min_gap - gap)
            self._last = time.monotonic()
            try:
                with self.s.get(url, stream=True, timeout=300) as r:
                    if r.status_code == 200:
                        tmp = dest.with_suffix(dest.suffix + ".part")
                        with open(tmp, "wb") as f:
                            for chunk in r.iter_content(1 << 20):
                                f.write(chunk)
                        tmp.replace(dest)
                        return dest
                    last_err = f"HTTP {r.status_code}"
                    if r.status_code not in (429, 500, 502, 503, 504):
                        break
            except Exception as e:  # nettverksfeil
                last_err = type(e).__name__
            time.sleep(min(60, 2 ** attempt * 2))
        raise RuntimeError(f"nedlasting feilet: {url}: {last_err}")


# ---------------------------------------------------------------- parsing (rene funksjoner, testet med faste data)

def parse_company_tickers(raw: bytes) -> dict[int, list[tuple[str, str]]]:
    """company_tickers.json -> {cik: [(ticker, title), ...]} i filrekkefølge."""
    j = json.loads(raw)
    out: dict[int, list[tuple[str, str]]] = {}
    items = j.values() if isinstance(j, dict) else j
    for v in items:
        cik = int(v["cik_str"])
        out.setdefault(cik, []).append((str(v["ticker"]).strip(), str(v.get("title", "")).strip()))
    return out


def ticker_rows(mapping: dict[int, list[tuple[str, str]]], dato: str, hentet: str) -> list[list]:
    rows = []
    for cik in sorted(mapping):
        for t, title in mapping[cik]:
            rows.append([cik, t, title, dato, COMPANY_TICKERS_URL, hentet])
    return rows


def fact_rows(doc: dict, tickers: str, kilde: str, hentet: str, tags=TAGS):
    """Én companyfacts-JSON -> rader. Alle innleveringer beholdes, også endringsmeldinger."""
    cik = int(doc.get("cik"))
    facts = doc.get("facts") or {}
    for taxonomy, tag in tags:
        node = (facts.get(taxonomy) or {}).get(tag)
        if not node:
            continue
        for unit, vals in (node.get("units") or {}).items():
            for v in vals:
                yield [cik, tickers, taxonomy, tag, unit, v.get("val", ""), v.get("start", ""), v.get("end", ""),
                       v.get("filed", ""), v.get("form", ""), v.get("fy", ""), v.get("fp", ""), v.get("accn", ""),
                       v.get("frame", ""), kilde, hentet]


class GzCsvWriter:
    """Skriver csv.gz og deler i flere filer før en fil når MAX_FILE_BYTES."""

    def __init__(self, outdir: Path, stem: str, cols: list[str], max_bytes: int = MAX_FILE_BYTES):
        self.outdir, self.stem, self.cols, self.max_bytes = outdir, stem, cols, max_bytes
        self.parts: list[dict] = []
        self._open_new()

    def _open_new(self):
        n = len(self.parts) + 1
        self.path = self.outdir / f"{self.stem}_part{n:02d}.csv.gz"
        self.raw = open(self.path, "wb")
        self.gz = gzip.GzipFile(filename="", mode="wb", fileobj=self.raw, mtime=0)  # deterministisk
        self.txt = io.TextIOWrapper(self.gz, encoding="utf-8", newline="")
        self.w = csv.writer(self.txt, lineterminator="\n")
        self.w.writerow(self.cols)
        self.n = 0
        self.since_check = 0

    def _close_part(self):
        self.txt.flush()
        self.txt.close()
        self.parts.append({"path": self.path, "rader": self.n})

    def writerow(self, row):
        self.w.writerow(row)
        self.n += 1
        self.since_check += 1
        if self.since_check >= 20000:
            self.since_check = 0
            self.txt.flush()
            if self.raw.tell() >= self.max_bytes:
                self._close_part()
                self._open_new()

    def close(self):
        self._close_part()
        return self.parts


def extract_companyfacts(zip_path: Path, mapping, outdir: Path, stamp: str, hentet: str, kilde: str = COMPANYFACTS_URL):
    tick = {c: "|".join(t for t, _ in v) for c, v in mapping.items()}
    w = GzCsvWriter(outdir, f"companyfacts_{stamp}", FACT_COLS)
    stats = {"filer_i_zip": 0, "selskaper_lest": 0, "selskaper_med_rader": set(), "parsefeil": [], "rader": 0,
             "per_tag": {}, "forste_filed": None, "siste_filed": None, "uten_ticker": set()}
    with zipfile.ZipFile(zip_path) as z:
        for name in sorted(z.namelist()):
            if not name.lower().endswith(".json"):
                continue
            stats["filer_i_zip"] += 1
            try:
                doc = json.loads(z.read(name))
                cik = int(doc.get("cik"))
            except Exception:
                stats["parsefeil"].append(name)
                continue
            stats["selskaper_lest"] += 1
            t = tick.get(cik, "")
            for row in fact_rows(doc, t, kilde, hentet):
                w.writerow(row)
                stats["rader"] += 1
                stats["selskaper_med_rader"].add(cik)
                if not t:
                    stats["uten_ticker"].add(cik)
                key = f"{row[2]}:{row[3]}"
                stats["per_tag"][key] = stats["per_tag"].get(key, 0) + 1
                f = row[8]
                if f:
                    if stats["forste_filed"] is None or f < stats["forste_filed"]:
                        stats["forste_filed"] = f
                    if stats["siste_filed"] is None or f > stats["siste_filed"]:
                        stats["siste_filed"] = f
    parts = w.close()
    return parts, stats


def write_csv_gz(path: Path, cols: list[str], rows) -> int:
    n = 0
    with open(path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as txt:
                w = csv.writer(txt, lineterminator="\n")
                w.writerow(cols)
                for r in rows:
                    w.writerow(r)
                    n += 1
    return n


def sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _series(df, t, col, n_chunk):
    import pandas as pd
    try:
        if isinstance(df.columns, pd.MultiIndex):
            if t not in df.columns.get_level_values(0):
                return None
            sub = df[t]
            return sub[col] if col in sub.columns else None
        if n_chunk == 1:
            return df[col] if col in df.columns else None
    except Exception:
        return None
    return None


def fetch_splits(tickers: list[str], hentet: str, batch: int = 100, pause: float = 1.0):
    """Splittdatoer fra yfinance (period=max, actions=True). Returnerer (rader, tickere_uten_kursdata)."""
    rows, missing = [], []
    import yfinance as yf
    for i in range(0, len(tickers), batch):
        chunk = tickers[i:i + batch]
        df = None
        for attempt in range(4):
            try:
                df = yf.download(chunk, period="max", actions=True, auto_adjust=False, progress=False,
                                 threads=True, group_by="ticker")
                break
            except Exception:
                time.sleep(5 * (attempt + 1))
        for t in chunk:
            close = _series(df, t, "Close", len(chunk)) if df is not None else None
            if close is None or close.dropna().empty:
                missing.append(t)
                continue
            s = _series(df, t, "Stock Splits", len(chunk))
            if s is None:
                continue
            for d, f in s.dropna().items():
                if float(f) != 0.0:
                    rows.append([t, d.strftime("%Y-%m-%d"), float(f), "yfinance", hentet])
        time.sleep(pause)
    return rows, missing


def append_manifest(path: Path, entries: list[dict]):
    exists = path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS, lineterminator="\n")
        if not exists:
            w.writeheader()
        for e in entries:
            w.writerow({k: e.get(k, "") for k in MANIFEST_COLS})


def run_part1(outdir: Path, workdir: Path, skip_splits: bool = False) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    hentet = now_utc()
    stamp = hentet.replace("-", "").replace(":", "")
    dato = hentet[:10]
    fx = Fetcher(user_agent())

    ct_path = fx.get(COMPANY_TICKERS_URL, workdir / "company_tickers.json")
    mapping = parse_company_tickers(ct_path.read_bytes())
    tpath = outdir / f"company_tickers_{stamp}.csv.gz"
    if tpath.exists():
        raise SystemExit(f"{tpath} finnes allerede; rådata overskrives ikke")
    n_t = write_csv_gz(tpath, TICKER_COLS, ticker_rows(mapping, dato, hentet))

    zpath = fx.get(COMPANYFACTS_URL, workdir / "companyfacts.zip")
    parts, st = extract_companyfacts(zpath, mapping, outdir, stamp, hentet)

    entries = []
    for p in parts:
        entries.append({"fil": p["path"].name, "rader": p["rader"], "forste_dato": st["forste_filed"] or "",
                        "siste_dato": st["siste_filed"] or "", "datofelt": "filed (hele uttrekket)",
                        "nedlastingstid": hentet, "kilde": COMPANYFACTS_URL, "bytes": p["path"].stat().st_size,
                        "sha256": sha256(p["path"]), "lagring": "release sec-data"})
    entries.append({"fil": tpath.name, "rader": n_t, "forste_dato": dato, "siste_dato": dato, "datofelt": "dato",
                    "nedlastingstid": hentet, "kilde": COMPANY_TICKERS_URL, "bytes": tpath.stat().st_size,
                    "sha256": sha256(tpath), "lagring": "release sec-data"})

    split_info = {}
    if not skip_splits:
        tickers = sorted({t for v in mapping.values() for t, _ in v})
        sh = now_utc()
        rows, missing = fetch_splits(tickers, sh)
        spath = outdir / f"splits_yfinance_{stamp}.csv.gz"
        n_s = write_csv_gz(spath, SPLIT_COLS, rows)
        mpath = outdir / f"splits_yfinance_uten_data_{stamp}.csv.gz"
        n_m = write_csv_gz(mpath, ["ticker", "kilde", "hentet_tid"], ([t, "yfinance", sh] for t in missing))
        ds = sorted(r[1] for r in rows)
        for p, n, fd, sd in ((spath, n_s, ds[0] if ds else "", ds[-1] if ds else ""), (mpath, n_m, "", "")):
            entries.append({"fil": p.name, "rader": n, "forste_dato": fd, "siste_dato": sd, "datofelt": "dato",
                            "nedlastingstid": sh, "kilde": "yfinance (Yahoo Finance)", "bytes": p.stat().st_size,
                            "sha256": sha256(p), "lagring": "release sec-data"})
        split_info = {"tickere_spurt": len(tickers), "splittrader": n_s, "tickere_med_splitt": len({r[0] for r in rows}),
                      "tickere_uten_data": n_m, "forste": ds[0] if ds else None, "siste": ds[-1] if ds else None}

    append_manifest(outdir / "MANIFEST.csv", entries)
    summary = {
        "hentet_tid": hentet,
        "companyfacts": {"filer_i_zip": st["filer_i_zip"], "selskaper_lest": st["selskaper_lest"],
                         "selskaper_med_rader": len(st["selskaper_med_rader"]), "rader": st["rader"],
                         "parsefeil": st["parsefeil"][:20], "antall_parsefeil": len(st["parsefeil"]),
                         "selskaper_uten_ticker": len(st["uten_ticker"]),
                         "forste_filed": st["forste_filed"], "siste_filed": st["siste_filed"], "per_tag": st["per_tag"],
                         "zip_bytes": zpath.stat().st_size},
        "company_tickers": {"rader": n_t, "cik": len(mapping)},
        "splits": split_info,
        "filer": [{"fil": e["fil"], "rader": e["rader"], "bytes": e["bytes"]} for e in entries],
    }
    (outdir / f"summary_del1_{stamp}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--del", dest="del_", default="1", choices=["1"])
    ap.add_argument("--out", default="sec_out")
    ap.add_argument("--work", default="sec_work")
    ap.add_argument("--skip-splits", action="store_true")
    a = ap.parse_args(argv)
    run_part1(Path(a.out), Path(a.work), a.skip_splits)


if __name__ == "__main__":
    main()
