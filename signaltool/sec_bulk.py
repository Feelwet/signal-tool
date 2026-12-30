"""SEC bulk-nedlasting for AnalBots tester (kjøres i GitHub Actions; sec.gov gir 403 fra boksen).

Del 1 (companyfacts):
  * companyfacts.zip -> alle rader for utvalgte tagger, ALLE innleveringer (også 10-K/A, 10-Q/A), ingen reduksjon.
  * company_tickers.json -> kobling ticker-CIK, datert.
  * splittdatoer per ticker fra yfinance.

Del 2 (Form 4, 2006 til nå):
  * Insider Transactions Data Sets (kvartals-zip fra sec.gov).
  * Join SUBMISSION (DOCUMENT_TYPE 4 og 4/A), REPORTINGOWNER og NONDERIV_TRANS på ACCESSION_NUMBER.
  * Alle transaksjonskoder og 4/A beholdes. Ingen fjerning av duplikater. Én csv.gz-fil per kvartal.

Del 3 (kurser fra 2005 + historisk CIK-ticker-kobling + dekningsrapport):
  * Historisk kobling CIK <-> ticker (gyldig_fra, gyldig_til) fra Form 4 per dato + company_tickers-snapshots.
  * Daglige justerte og ujusterte sluttkurser og volum fra 2005 for alle tickere med TRANS_CODE=P i del 2, pluss SPY.
  * Egen fil med tickere uten data hos Yahoo og antall P-hendelser per ticker.
  * Egen dekningsfil per P-ticker (full / delvis / ingen_data, første/siste kursdato, første/siste Form 4-dato)
    og periodestatistikk for 2006-14, 2015-20 og 2021-26 inkl. 80 %-krav for strøkne/oppkjøpte tickere.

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
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

COMPANYFACTS_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
INSIDER_INDEX_URL = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"

# (taxonomy, tag) – AnalBots formatkrav 30.12 + kontantstrøm-taggfiks uten å fjerne noe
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
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    ("us-gaap", "InterestExpense"),
]
FACT_COLS = ["cik", "ticker", "taxonomy", "tag", "unit", "val", "start", "end", "filed", "form", "fy", "fp",
             "accn", "frame", "kilde", "hentet_tid"]
TICKER_COLS = ["cik", "ticker", "title", "dato", "kilde", "hentet_tid"]
SPLIT_COLS = ["ticker", "dato", "faktor", "kilde", "hentet_tid"]

FORM4_COLS = [
    "ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "DOCUMENT_TYPE",
    "ISSUERCIK", "ISSUERTRADINGSYMBOL",
    "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE",
    "TRANS_CODE", "TRANS_DATE", "TRANS_SHARES", "TRANS_PRICEPERSHARE",
    "TRANS_ACQUIRED_DISP_CD", "SHRS_OWND_FOLLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP",
    "kilde", "hentet_tid",
]
P_TICKER_COLS = ["ticker", "p_hendelser", "forste_dato", "siste_dato", "kilde", "hentet_tid"]
CIK_HISTORY_COLS = ["cik", "ticker", "gyldig_fra", "gyldig_til", "kilde", "hentet_tid"]
PRICE_COLS = ["ticker", "dato", "close", "adj_close", "volume", "kilde", "hentet_tid"]
PRICE_MISSING_COLS = ["ticker", "p_hendelser", "kilde", "hentet_tid"]
COVERAGE_COLS = [
    "ticker", "p_hendelser", "status", "forste_kursdato", "siste_kursdato",
    "forste_form4_dato", "siste_form4_dato", "aktiv_i_company_tickers",
    "antatt_stroket", "kurs_til_siste_handelsdag", "kilde", "hentet_tid",
]

MANIFEST_COLS = ["fil", "rader", "forste_dato", "siste_dato", "datofelt", "nedlastingstid", "kilde", "bytes", "sha256", "lagring"]

PERIODS = [
    ("2006-2014", 2006, 2014),
    ("2015-2020", 2015, 2020),
    ("2021-2026", 2021, 2026),
]

MAX_RPS = 8.0
MAX_FILE_BYTES = 45 * 1024 * 1024   # margin under 50 MB

_CIK_RE = re.compile(r"CIK(\d+)\.json$", re.IGNORECASE)
_FORM345_HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']*?(\d{4}q[1-4])_form345\.zip)["\']', re.IGNORECASE)
_INVALID_TICKERS = {"", "NONE", "N/A", "NA", "NOT APPLICABLE", "NONE.", "UNKNOWN", "NULL"}
_VALID_YF_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
_MONTHS = {"JAN": "01", "FEB": "02", "MAR": "03", "APR": "04", "MAY": "05", "JUN": "06",
           "JUL": "07", "AUG": "08", "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12"}
_SEC_DATE_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def user_agent() -> str:
    email = (os.environ.get("SEC_USER_AGENT_EMAIL") or "").strip()
    if not email:
        raise SystemExit("SEC_USER_AGENT_EMAIL mangler (secret). Avbryter uten å kontakte SEC.")
    return f"signal-tool {email}"


def parse_sec_date(val: str | None) -> str | None:
    """Konverterer SEC DD-MON-YYYY (eller YYYY-MM-DD) til YYYY-MM-DD for dato-sammenligning."""
    if not val:
        return None
    s = val.strip()
    m = _ISO_DATE_RE.match(s)
    if m:
        return s
    m = _SEC_DATE_RE.match(s)
    if m:
        mon = _MONTHS.get(m.group(2).upper())
        if mon:
            return f"{m.group(3)}-{mon}-{int(m.group(1)):02d}"
    return None


def _shift_iso_date(d_iso: str, days: int) -> str:
    try:
        dt = date.fromisoformat(d_iso)
        return (dt + timedelta(days=days)).isoformat()
    except Exception:
        return d_iso


def _period_for_date(d_iso: str | None) -> str | None:
    if not d_iso or len(d_iso) < 4:
        return None
    try:
        yr = int(d_iso[:4])
    except ValueError:
        return None
    for label, y0, y1 in PERIODS:
        if y0 <= yr <= y1:
            return label
    return None


def _cik_from_filename(name: str) -> int | None:
    m = _CIK_RE.search(name)
    return int(m.group(1)) if m else None


class Fetcher:
    """HTTP GET med maks 8 kall/s og retry med backoff på 429/503/5xx. Feilmeldinger inneholder aldri headere."""

    def __init__(self, ua: str, max_rps: float = MAX_RPS, retries: int = 6, session=None):
        import requests
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
        self.min_gap = 1.0 / max_rps
        self.retries = retries
        self._last = 0.0

    def _wait(self):
        gap = time.monotonic() - self._last
        if gap < self.min_gap:
            time.sleep(self.min_gap - gap)
        self._last = time.monotonic()

    def get(self, url: str, dest: Path) -> Path:
        last_err = None
        for attempt in range(self.retries):
            self._wait()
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

    def get_text(self, url: str) -> str:
        last_err = None
        for attempt in range(self.retries):
            self._wait()
            try:
                r = self.s.get(url, timeout=120)
                if r.status_code == 200:
                    return r.text
                last_err = f"HTTP {r.status_code}"
                if r.status_code not in (429, 500, 502, 503, 504):
                    break
            except Exception as e:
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


def fact_rows(doc: dict, tickers: str, kilde: str, hentet: str, tags=TAGS, cik: int | None = None):
    """Én companyfacts-JSON -> rader. Alle innleveringer beholdes, også endringsmeldinger."""
    resolved_cik = cik if cik is not None else int(doc.get("cik"))
    facts = doc.get("facts") or {}
    for taxonomy, tag in tags:
        node = (facts.get(taxonomy) or {}).get(tag)
        if not node:
            continue
        for unit, vals in (node.get("units") or {}).items():
            for v in vals:
                yield [resolved_cik, tickers, taxonomy, tag, unit, v.get("val", ""), v.get("start", ""), v.get("end", ""),
                       v.get("filed", ""), v.get("form", ""), v.get("fy", ""), v.get("fp", ""), v.get("accn", ""),
                       v.get("frame", ""), kilde, hentet]


class GzCsvWriter:
    """Skriver csv.gz og deler i flere filer før en fil når MAX_FILE_BYTES."""

    def __init__(self, outdir: Path, stem: str, cols: list[str], max_bytes: int = MAX_FILE_BYTES, single_name: bool = False):
        self.outdir, self.stem, self.cols, self.max_bytes = outdir, stem, cols, max_bytes
        self.single_name = single_name
        self.parts: list[dict] = []
        self._open_new()

    def _open_new(self):
        n = len(self.parts) + 1
        if self.single_name and n == 1:
            self.path = self.outdir / f"{self.stem}.csv.gz"
        else:
            if self.single_name and n == 2 and len(self.parts) == 1:
                old = self.parts[0]["path"]
                new = self.outdir / f"{self.stem}_part01.csv.gz"
                old.replace(new)
                self.parts[0]["path"] = new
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
    stats = {
        "filer_i_zip": 0, "selskaper_lest": 0, "selskaper_med_rader": set(),
        "tomme_filer": [], "parsefeil": [], "parsefeil_aarsaker": Counter(), "parsefeil_eksempler": [],
        "rader": 0, "per_tag": {}, "forste_filed": None, "siste_filed": None, "uten_ticker": set(),
    }
    with zipfile.ZipFile(zip_path) as z:
        for name in sorted(z.namelist()):
            if not name.lower().endswith(".json"):
                continue
            stats["filer_i_zip"] += 1
            raw = z.read(name)
            if not raw or not raw.strip():
                stats["tomme_filer"].append(name)
                continue
            try:
                doc = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(doc, dict):
                    raise ValueError(f"rot er {type(doc).__name__}, ikke dict")
            except Exception as e:
                reason = f"{type(e).__name__}"
                stats["parsefeil"].append(name)
                stats["parsefeil_aarsaker"][reason] += 1
                if len(stats["parsefeil_eksempler"]) < 10:
                    stats["parsefeil_eksempler"].append({"fil": name, "feil": f"{reason}: {str(e)[:120]}", "bytes": len(raw)})
                continue
            raw_cik = doc.get("cik")
            try:
                cik = int(raw_cik) if raw_cik not in (None, "") else _cik_from_filename(name)
            except Exception:
                cik = _cik_from_filename(name)
            if cik is None:
                reason = "mangler_cik"
                stats["parsefeil"].append(name)
                stats["parsefeil_aarsaker"][reason] += 1
                if len(stats["parsefeil_eksempler"]) < 10:
                    stats["parsefeil_eksempler"].append({"fil": name, "feil": reason, "bytes": len(raw)})
                continue
            if not (doc.get("facts") or {}):
                stats["tomme_filer"].append(name)
                stats["selskaper_lest"] += 1
                continue
            stats["selskaper_lest"] += 1
            t = tick.get(cik, "")
            for row in fact_rows(doc, t, kilde, hentet, cik=cik):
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


def discover_form345_zips(html: str, base_url: str = "https://www.sec.gov") -> list[tuple[str, str]]:
    """Finner alle kvartals-zip-lenker (*_form345.zip) fra SEC-siden, sortert kronologisk (år, kvartal)."""
    found: dict[str, str] = {}
    for m in _FORM345_HREF_RE.finditer(html):
        href = m.group(1)
        q = m.group(2).lower()
        found[q] = urljoin(base_url, href)
    return sorted(found.items(), key=lambda kv: (int(kv[0][:4]), int(kv[0][5])))


def _find_zip_member(names: list[str], target: str) -> str | None:
    tl = target.lower()
    for n in names:
        if n.rsplit("/", 1)[-1].lower() == tl:
            return n
    return None


def extract_form4_quarter(zip_path: Path, quarter: str, outdir: Path, stamp: str, hentet: str, kilde: str):
    """Parser én kvartals-zip fra SEC Insider Transactions Data Sets -> form4_<quarter>_<stamp>.csv.gz.

    Joiner SUBMISSION (DOCUMENT_TYPE 4 og 4/A), REPORTINGOWNER og NONDERIV_TRANS på ACCESSION_NUMBER.
    Beholder alle transaksjonskoder og 4/A uten deduplisering.
    """
    csv.field_size_limit(min(sys.maxsize, 10_000_000))
    w = GzCsvWriter(outdir, f"form4_{quarter}_{stamp}", FORM4_COLS, single_name=True)
    issuers: set[str] = set()
    owners_seen: set[str] = set()
    p_counts: Counter[str] = Counter()
    p_first: dict[str, str] = {}
    p_last: dict[str, str] = {}
    rader = 0
    p_hendelser = 0
    forste_filing = siste_filing = None
    forste_trans = siste_trans = None
    doc_types: Counter[str] = Counter()
    trans_codes: Counter[str] = Counter()

    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        sub_name = _find_zip_member(names, "SUBMISSION.tsv")
        own_name = _find_zip_member(names, "REPORTINGOWNER.tsv")
        trn_name = _find_zip_member(names, "NONDERIV_TRANS.tsv")
        if not (sub_name and own_name and trn_name):
            raise ValueError(f"Mangler TSV i {zip_path.name}: sub={sub_name}, own={own_name}, trn={trn_name}")

        submissions: dict[str, tuple[str, str, str, str, str]] = {}
        with z.open(sub_name) as raw:
            reader = csv.DictReader(
                io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for r in reader:
                dt = (r.get("DOCUMENT_TYPE") or "").strip()
                if dt.upper() not in ("4", "4/A"):
                    continue
                accn = (r.get("ACCESSION_NUMBER") or "").strip()
                if not accn:
                    continue
                submissions[accn] = (
                    (r.get("FILING_DATE") or "").strip(),
                    (r.get("PERIOD_OF_REPORT") or "").strip(),
                    dt,
                    (r.get("ISSUERCIK") or "").strip(),
                    (r.get("ISSUERTRADINGSYMBOL") or "").strip(),
                )

        owners: dict[str, list[tuple[str, str, str, str]]] = {}
        with z.open(own_name) as raw:
            reader = csv.DictReader(
                io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for r in reader:
                accn = (r.get("ACCESSION_NUMBER") or "").strip()
                if accn not in submissions:
                    continue
                owners.setdefault(accn, []).append((
                    (r.get("RPTOWNERCIK") or "").strip(),
                    (r.get("RPTOWNERNAME") or "").strip(),
                    (r.get("RPTOWNER_RELATIONSHIP") or "").strip(),
                    (r.get("RPTOWNER_TITLE") or "").strip(),
                ))

        with z.open(trn_name) as raw:
            reader = csv.DictReader(
                io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for r in reader:
                accn = (r.get("ACCESSION_NUMBER") or "").strip()
                sub = submissions.get(accn)
                if sub is None:
                    continue
                filing_date, period_of_report, doc_type, issuer_cik, issuer_sym = sub
                t_code = (r.get("TRANS_CODE") or "").strip()
                t_date = (r.get("TRANS_DATE") or "").strip()
                t_shares = (r.get("TRANS_SHARES") or "").strip()
                t_price = (r.get("TRANS_PRICEPERSHARE") or "").strip()
                t_ad = (r.get("TRANS_ACQUIRED_DISP_CD") or "").strip()
                shrs_after = (r.get("SHRS_OWND_FOLWNG_TRANS") or r.get("SHRS_OWND_FOLLWNG_TRANS") or "").strip()
                di_own = (r.get("DIRECT_INDIRECT_OWNERSHIP") or "").strip()

                f_iso = parse_sec_date(filing_date)
                t_iso = parse_sec_date(t_date)
                if f_iso:
                    if forste_filing is None or f_iso < forste_filing:
                        forste_filing = f_iso
                    if siste_filing is None or f_iso > siste_filing:
                        siste_filing = f_iso
                if t_iso:
                    if forste_trans is None or t_iso < forste_trans:
                        forste_trans = t_iso
                    if siste_trans is None or t_iso > siste_trans:
                        siste_trans = t_iso

                owner_list = owners.get(accn) or [("", "", "", "")]
                for rcik, rname, rrel, rtitle in owner_list:
                    w.writerow([
                        accn, filing_date, period_of_report, doc_type,
                        issuer_cik, issuer_sym,
                        rcik, rname, rrel, rtitle,
                        t_code, t_date, t_shares, t_price,
                        t_ad, shrs_after, di_own,
                        kilde, hentet,
                    ])
                    rader += 1
                    doc_types[doc_type.upper()] += 1
                    trans_codes[t_code.upper()] += 1
                    if issuer_cik:
                        issuers.add(issuer_cik)
                    if rcik:
                        owners_seen.add(rcik)
                    if t_code.upper() == "P":
                        p_hendelser += 1
                        sym_norm = issuer_sym.upper()
                        p_counts[sym_norm] += 1
                        if f_iso:
                            if sym_norm not in p_first or f_iso < p_first[sym_norm]:
                                p_first[sym_norm] = f_iso
                            if sym_norm not in p_last or f_iso > p_last[sym_norm]:
                                p_last[sym_norm] = f_iso

    parts = w.close()
    stats = {
        "kvartal": quarter,
        "rader": rader,
        "forste_filing_date": forste_filing,
        "siste_filing_date": siste_filing,
        "forste_trans_date": forste_trans,
        "siste_trans_date": siste_trans,
        "unike_utstedere": len(issuers),
        "unike_eiere": len(owners_seen),
        "p_hendelser": p_hendelser,
        "unike_p_tickere": len(p_counts),
        "doc_types": dict(doc_types),
        "trans_codes": dict(trans_codes),
        "p_counts": p_counts,
        "p_first": p_first,
        "p_last": p_last,
    }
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


def is_queryable_ticker(sym: str) -> bool:
    s = sym.strip().upper()
    if s in _INVALID_TICKERS:
        return False
    return bool(_VALID_YF_TICKER_RE.match(s))


def scan_form4_and_company_tickers(form4_paths: list[Path], company_tickers_paths: list[Path]):
    """Én gjennomgang over alle Form 4- og company_tickers-filer for historisk CIK-ticker-kobling og P-statistikk."""
    # (cik, ticker) -> [gyldig_fra, gyldig_til, set(kilder)]
    spans: dict[tuple[int, str], list] = {}
    p_counts: Counter[str] = Counter()
    p_first: dict[str, str] = {}
    p_last: dict[str, str] = {}
    p_events_by_period: dict[str, Counter[str]] = {lbl: Counter() for lbl, _, _ in PERIODS}
    active_tickers: set[str] = set()
    latest_ct_date = ""

    def _upd_span(cik: int, ticker: str, d_iso: str, src: str):
        key = (cik, ticker)
        cur = spans.get(key)
        if cur is None:
            spans[key] = [d_iso, d_iso, {src}]
        else:
            if d_iso < cur[0]:
                cur[0] = d_iso
            if d_iso > cur[1]:
                cur[1] = d_iso
            cur[2].add(src)

    for fp in sorted(form4_paths):
        with gzip.open(fp, "rt", encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("ISSUERTRADINGSYMBOL") or "").strip().upper()
                f_iso = parse_sec_date(r.get("FILING_DATE")) or parse_sec_date(r.get("PERIOD_OF_REPORT"))
                cik_raw = (r.get("ISSUERCIK") or "").strip()
                if cik_raw and sym and sym not in _INVALID_TICKERS and f_iso:
                    try:
                        _upd_span(int(cik_raw), sym, f_iso, "form4")
                    except ValueError:
                        pass
                if (r.get("TRANS_CODE") or "").strip().upper() == "P":
                    p_counts[sym] += 1
                    if f_iso:
                        if sym not in p_first or f_iso < p_first[sym]:
                            p_first[sym] = f_iso
                        if sym not in p_last or f_iso > p_last[sym]:
                            p_last[sym] = f_iso
                        per = _period_for_date(f_iso)
                        if per:
                            p_events_by_period[per][sym] += 1

    # company_tickers snapshots
    ct_by_date: dict[str, set[str]] = {}
    for cp in sorted(company_tickers_paths):
        with gzip.open(cp, "rt", encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                sym = (r.get("ticker") or "").strip().upper()
                d_iso = parse_sec_date(r.get("dato"))
                cik_raw = (r.get("cik") or "").strip()
                if not sym or sym in _INVALID_TICKERS:
                    continue
                if d_iso:
                    ct_by_date.setdefault(d_iso, set()).add(sym)
                    if d_iso > latest_ct_date:
                        latest_ct_date = d_iso
                    if cik_raw:
                        try:
                            _upd_span(int(cik_raw), sym, d_iso, "company_tickers")
                        except ValueError:
                            pass
    if latest_ct_date:
        active_tickers = ct_by_date.get(latest_ct_date, set())

    return {
        "spans": spans,
        "p_counts": p_counts,
        "p_first": p_first,
        "p_last": p_last,
        "p_events_by_period": p_events_by_period,
        "active_tickers": active_tickers,
        "latest_ct_date": latest_ct_date,
    }


def write_cik_ticker_history(spans: dict[tuple[int, str], list], outdir: Path, stamp: str, hentet: str):
    path = outdir / f"cik_ticker_history_{stamp}.csv.gz"
    ordered = sorted(spans.items(), key=lambda kv: (kv[0][0], kv[1][0], kv[0][1]))
    rows = ([cik, t, v[0], v[1], "+".join(sorted(v[2])), hentet] for (cik, t), v in ordered)
    n = write_csv_gz(path, CIK_HISTORY_COLS, rows)
    first_d = min((v[0] for v in spans.values()), default="")
    last_d = max((v[1] for v in spans.values()), default="")
    return path, n, first_d, last_d


def _is_rate_limit_err(msg) -> bool:
    s = str(msg).lower()
    return "ratelimit" in s or "too many requests" in s or "429" in s


def fetch_prices_from_2005(
    p_counts: dict[str, int],
    outdir: Path,
    stamp: str,
    hentet: str,
    start: str = "2005-01-01",
    batch: int = 25,
    pause: float = 4.0,
    threads: int = 2,
    backoff_secs: tuple[int, ...] = (60, 120, 240, 360),
    download_fn=None,
    errors_getter=None,
):
    """Henter daglige Close, Adj Close og Volume fra 2005 for alle P-tickere + SPY via yfinance.

    Detekterer YFRateLimitError i yfinance sin feilbuffer og kjører rate-limitede tickere på nytt med backoff.
    """
    import math
    yf_mod = None
    if download_fn is None:
        import yfinance as yf
        yf_mod = yf
        download_fn = yf.download
    log_errors: dict[str, str] = {}
    handler = None
    yf_logger = None
    if errors_getter is None:
        import ast
        import logging
        import yfinance.shared as yf_shared

        class _ErrHandler(logging.Handler):
            def emit(self, record):
                msg = record.getMessage()
                if not _is_rate_limit_err(msg):
                    return
                # yfinance logger: "['AAA', 'BBB']: YFRateLimitError('Too Many Requests...')"
                left = msg.split(": YFRateLimitError", 1)[0].strip()
                try:
                    syms = ast.literal_eval(left)
                except Exception:
                    syms = []
                if isinstance(syms, str):
                    syms = [syms]
                if isinstance(syms, (list, tuple)):
                    for s in syms:
                        log_errors[str(s)] = msg

        yf_logger = logging.getLogger("yfinance")
        handler = _ErrHandler()
        handler.setLevel(logging.ERROR)
        yf_logger.addHandler(handler)

        def errors_getter():
            out = dict(log_errors)
            store = getattr(yf_shared, "_ERRORS", None)
            if isinstance(store, dict):
                out.update({str(k): str(v) for k, v in store.items()})
            return out

    # Hent SPY først, så resten sortert alfabetisk
    others = sorted({t for t in p_counts if is_queryable_ticker(t)} - {"SPY"})
    query_batches = [["SPY"]] + [others[i:i + batch] for i in range(0, len(others), batch)]
    missing: dict[str, int] = {t: c for t, c in p_counts.items() if not is_queryable_ticker(t)}

    w = GzCsvWriter(outdir, f"prices_yfinance_{stamp}", PRICE_COLS)
    total_rows = 0
    forste_dato = siste_dato = None
    price_first: dict[str, str] = {}
    price_last: dict[str, str] = {}
    spy_rows = 0
    spy_first = spy_last = None
    rate_limit_retries = 0
    rate_limited_unresolved: list[str] = []

    def _emit_ticker(t: str, df, n_chunk: int) -> bool:
        nonlocal total_rows, forste_dato, siste_dato, spy_rows, spy_first, spy_last
        close_s = _series(df, t, "Close", n_chunk) if df is not None else None
        adj_s = _series(df, t, "Adj Close", n_chunk) if df is not None else None
        vol_s = _series(df, t, "Volume", n_chunk) if df is not None else None
        if close_s is None or close_s.dropna().empty:
            return False
        t_first = t_last = None
        for idx, c_val in close_s.items():
            if c_val is None or (isinstance(c_val, float) and math.isnan(c_val)):
                continue
            d_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            a_val = adj_s.get(idx) if adj_s is not None else None
            v_val = vol_s.get(idx) if vol_s is not None else None
            a_out = "" if (a_val is None or (isinstance(a_val, float) and math.isnan(a_val))) else f"{float(a_val):.6f}".rstrip("0").rstrip(".")
            c_out = f"{float(c_val):.6f}".rstrip("0").rstrip(".")
            v_out = "" if (v_val is None or (isinstance(v_val, float) and math.isnan(v_val))) else str(int(round(float(v_val))))
            w.writerow([t, d_str, c_out, a_out, v_out, "yfinance", hentet])
            total_rows += 1
            if t_first is None or d_str < t_first:
                t_first = d_str
            if t_last is None or d_str > t_last:
                t_last = d_str
            if forste_dato is None or d_str < forste_dato:
                forste_dato = d_str
            if siste_dato is None or d_str > siste_dato:
                siste_dato = d_str
            if t == "SPY":
                spy_rows += 1
                if spy_first is None or d_str < spy_first:
                    spy_first = d_str
                if spy_last is None or d_str > spy_last:
                    spy_last = d_str
        if t_first:
            price_first[t] = t_first
            price_last[t] = t_last
            return True
        return False

    for b_idx, chunk in enumerate(query_batches):
        pending = list(chunk)
        for attempt in range(len(backoff_secs) + 1):
            df = None
            exc_rl = False
            try:
                log_errors.clear()
                if yf_mod is not None:
                    import yfinance.shared as yf_shared
                    store = getattr(yf_shared, "_ERRORS", None)
                    if isinstance(store, dict):
                        store.clear()
                df = download_fn(
                    pending, start=start, auto_adjust=False, actions=False,
                    progress=False, threads=threads, group_by="ticker",
                )
            except Exception as e:
                exc_rl = _is_rate_limit_err(e)
            errs = errors_getter() or {}
            next_pending = []
            for t in pending:
                if _emit_ticker(t, df, len(pending)):
                    continue
                if exc_rl or _is_rate_limit_err(errs.get(t, "")):
                    next_pending.append(t)
                else:
                    if t in p_counts:
                        missing[t] = p_counts[t]
            if not next_pending:
                break
            if attempt < len(backoff_secs):
                rate_limit_retries += 1
                wait_s = backoff_secs[attempt]
                if wait_s > 0:
                    time.sleep(wait_s)
                pending = next_pending
            else:
                for t in next_pending:
                    rate_limited_unresolved.append(t)
                    if t in p_counts:
                        missing[t] = p_counts[t]
        if pause > 0 and b_idx + 1 < len(query_batches):
            time.sleep(pause)

    parts = w.close()
    missing_rows = sorted(missing.items(), key=lambda kv: (-kv[1], kv[0]))
    mpath = outdir / f"prices_yfinance_uten_data_{stamp}.csv.gz"
    n_missing = write_csv_gz(mpath, PRICE_MISSING_COLS, ([t, c, "yfinance", hentet] for t, c in missing_rows))

    p_tot_tickers = len(p_counts)
    p_tot_events = sum(p_counts.values())
    p_miss_tickers = len(missing)
    p_miss_events = sum(missing.values())
    stats = {
        "p_tickere_totalt": p_tot_tickers,
        "p_hendelser_totalt": p_tot_events,
        "p_tickere_med_data": len([t for t in p_counts if t in price_first]),
        "p_tickere_uten_data": p_miss_tickers,
        "andel_p_tickere_uten_data_pct": round(100.0 * p_miss_tickers / p_tot_tickers, 2) if p_tot_tickers else 0.0,
        "p_hendelser_uten_data": p_miss_events,
        "andel_p_hendelser_uten_data_pct": round(100.0 * p_miss_events / p_tot_events, 2) if p_tot_events else 0.0,
        "rate_limit_retries": rate_limit_retries,
        "rate_limited_igjen": len(rate_limited_unresolved),
        "spy_rader": spy_rows,
        "spy_forste_dato": spy_first,
        "spy_siste_dato": spy_last,
        "kurser_rader_totalt": total_rows,
        "forste_dato": forste_dato,
        "siste_dato": siste_dato,
        "price_first": price_first,
        "price_last": price_last,
        "missing_path": mpath,
        "missing_rows": n_missing,
    }
    return parts, stats


def build_coverage_report(
    p_counts: dict[str, int],
    p_first: dict[str, str],
    p_last: dict[str, str],
    p_events_by_period: dict[str, Counter[str]],
    price_first: dict[str, str],
    price_last: dict[str, str],
    active_tickers: set[str],
    outdir: Path,
    stamp: str,
    hentet: str,
    active_cutoff: str = "2026-12-01",
):
    """Skriver prices_yfinance_dekning_<stamp>.csv.gz og beregner periodestatistikk + 80 %-krav for strøkne tickere."""
    status_by_ticker: dict[str, str] = {}
    stroket_by_ticker: dict[str, bool] = {}
    til_slutt_by_ticker: dict[str, bool] = {}
    rows = []

    for t in sorted(p_counts, key=lambda x: (-p_counts[x], x)):
        pf = price_first.get(t, "")
        pl = price_last.get(t, "")
        f4f = p_first.get(t, "")
        f4l = p_last.get(t, "")
        aktiv = t in active_tickers
        stroket = (not aktiv) and (pl < active_cutoff)
        if not pf:
            status = "ingen_data"
            til_slutt = False
        else:
            start_need = max(f4f, "2005-01-03") if f4f else "2005-01-03"
            start_ok = pf <= _shift_iso_date(start_need, 7)
            if stroket:
                end_ok = bool(f4l) and pl >= _shift_iso_date(f4l, -7)
            else:
                end_ok = pl >= active_cutoff
            til_slutt = end_ok
            status = "full" if (start_ok and end_ok) else "delvis"

        status_by_ticker[t] = status
        stroket_by_ticker[t] = stroket
        til_slutt_by_ticker[t] = til_slutt
        rows.append([
            t, p_counts[t], status, pf, pl, f4f, f4l,
            "1" if aktiv else "0",
            "1" if stroket else "0",
            "1" if til_slutt else "0",
            "yfinance+form4", hentet,
        ])

    cov_path = outdir / f"prices_yfinance_dekning_{stamp}.csv.gz"
    n_cov = write_csv_gz(cov_path, COVERAGE_COLS, rows)

    period_stats = {}
    for lbl, _, _ in PERIODS:
        ev = p_events_by_period.get(lbl, Counter())
        tot_ev = sum(ev.values())
        full_ev = sum(c for t, c in ev.items() if status_by_ticker.get(t) == "full")
        delvis_ev = sum(c for t, c in ev.items() if status_by_ticker.get(t) == "delvis")
        mangler_ev = sum(c for t, c in ev.items() if status_by_ticker.get(t) == "ingen_data")

        # Strøkne og oppkjøpte P-tickere som hadde sin siste Form 4-hendelse i denne perioden
        strokne_i_periode = [
            t for t in p_counts
            if stroket_by_ticker.get(t) and _period_for_date(p_last.get(t)) == lbl
        ]
        strokne_med_noen_kurs = [t for t in strokne_i_periode if t in price_first]
        strokne_til_slutt = [t for t in strokne_i_periode if til_slutt_by_ticker.get(t)]
        n_str = len(strokne_i_periode)
        andel_til_slutt = round(100.0 * len(strokne_til_slutt) / n_str, 2) if n_str else 0.0

        period_stats[lbl] = {
            "p_hendelser_totalt": tot_ev,
            "p_hendelser_full": full_ev,
            "andel_p_hendelser_full_pct": round(100.0 * full_ev / tot_ev, 2) if tot_ev else 0.0,
            "p_hendelser_delvis": delvis_ev,
            "andel_p_hendelser_delvis_pct": round(100.0 * delvis_ev / tot_ev, 2) if tot_ev else 0.0,
            "p_hendelser_ingen_data": mangler_ev,
            "andel_p_hendelser_ingen_data_pct": round(100.0 * mangler_ev / tot_ev, 2) if tot_ev else 0.0,
            "strokne_p_tickere_totalt": n_str,
            "strokne_med_noen_kurs": len(strokne_med_noen_kurs),
            "strokne_med_kurs_til_siste_handelsdag": len(strokne_til_slutt),
            "andel_strokne_til_siste_handelsdag_pct": andel_til_slutt,
            "krav_80_pct_naadd": andel_til_slutt >= 80.0,
        }

    status_counts = Counter(status_by_ticker.values())
    return cov_path, n_cov, dict(status_counts), period_stats


def load_p_tickers_file(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["ticker"]] = int(r["p_hendelser"])
    return out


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
        "companyfacts": {
            "filer_i_zip": st["filer_i_zip"], "selskaper_lest": st["selskaper_lest"],
            "selskaper_med_rader": len(st["selskaper_med_rader"]), "rader": st["rader"],
            "antall_tomme_filer": len(st["tomme_filer"]), "tomme_filer": st["tomme_filer"][:20],
            "parsefeil": st["parsefeil"][:20], "antall_parsefeil": len(st["parsefeil"]),
            "parsefeil_aarsaker": dict(st["parsefeil_aarsaker"]),
            "parsefeil_eksempler": st["parsefeil_eksempler"],
            "selskaper_uten_ticker": len(st["uten_ticker"]),
            "forste_filed": st["forste_filed"], "siste_filed": st["siste_filed"], "per_tag": st["per_tag"],
            "zip_bytes": zpath.stat().st_size,
        },
        "company_tickers": {"rader": n_t, "cik": len(mapping)},
        "splits": split_info,
        "filer": [{"fil": e["fil"], "rader": e["rader"], "bytes": e["bytes"]} for e in entries],
    }
    (outdir / f"summary_del1_{stamp}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return summary


def run_part2(outdir: Path, workdir: Path, existing_manifest: Path | None = None) -> tuple[dict, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    hentet = now_utc()
    stamp = hentet.replace("-", "").replace(":", "")
    fx = Fetcher(user_agent())

    html = fx.get_text(INSIDER_INDEX_URL)
    zips = discover_form345_zips(html)
    if not zips:
        raise RuntimeError(f"Fant ingen *_form345.zip-lenker på {INSIDER_INDEX_URL}")

    already: set[str] = set()
    if existing_manifest and existing_manifest.exists():
        with open(existing_manifest, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                m = re.match(r"^form4_(\d{4}q[1-4])_", r.get("fil", ""))
                if m:
                    already.add(m.group(1))

    entries: list[dict] = []
    quarters_out: list[dict] = []
    tot_p_counts: Counter[str] = Counter()
    tot_p_first: dict[str, str] = {}
    tot_p_last: dict[str, str] = {}
    tot_rader = 0
    tot_p_hendelser = 0

    for q, url in zips:
        if q in already:
            continue
        zpath = workdir / f"{q}_form345.zip"
        fx.get(url, zpath)
        qh = now_utc()
        parts, st = extract_form4_quarter(zpath, q, outdir, stamp, qh, url)
        zpath.unlink(missing_ok=True)

        for p in parts:
            sz = p["path"].stat().st_size
            entries.append({
                "fil": p["path"].name, "rader": p["rader"],
                "forste_dato": st["forste_filing_date"] or "", "siste_dato": st["siste_filing_date"] or "",
                "datofelt": "FILING_DATE", "nedlastingstid": qh, "kilde": url,
                "bytes": sz, "sha256": sha256(p["path"]), "lagring": "release sec-data",
            })
        quarters_out.append({
            "kvartal": q,
            "filer": [p["path"].name for p in parts],
            "rader": st["rader"],
            "bytes": sum(p["path"].stat().st_size for p in parts),
            "forste_filing_date": st["forste_filing_date"],
            "siste_filing_date": st["siste_filing_date"],
            "forste_trans_date": st["forste_trans_date"],
            "siste_trans_date": st["siste_trans_date"],
            "unike_utstedere": st["unike_utstedere"],
            "unike_eiere": st["unike_eiere"],
            "p_hendelser": st["p_hendelser"],
            "unike_p_tickere": st["unike_p_tickere"],
            "doc_types": st["doc_types"],
        })
        tot_rader += st["rader"]
        tot_p_hendelser += st["p_hendelser"]
        tot_p_counts.update(st["p_counts"])
        for sym, d in st["p_first"].items():
            if sym not in tot_p_first or d < tot_p_first[sym]:
                tot_p_first[sym] = d
        for sym, d in st["p_last"].items():
            if sym not in tot_p_last or d > tot_p_last[sym]:
                tot_p_last[sym] = d

    p_path = outdir / f"form4_p_tickers_{stamp}.csv.gz"
    p_rows = sorted(tot_p_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    n_p = write_csv_gz(
        p_path, P_TICKER_COLS,
        ([sym, cnt, tot_p_first.get(sym, ""), tot_p_last.get(sym, ""), INSIDER_INDEX_URL, hentet] for sym, cnt in p_rows),
    )
    all_fd = [q["forste_filing_date"] for q in quarters_out if q["forste_filing_date"]]
    all_sd = [q["siste_filing_date"] for q in quarters_out if q["siste_filing_date"]]
    entries.append({
        "fil": p_path.name, "rader": n_p,
        "forste_dato": min(all_fd) if all_fd else "", "siste_dato": max(all_sd) if all_sd else "",
        "datofelt": "FILING_DATE", "nedlastingstid": hentet, "kilde": INSIDER_INDEX_URL,
        "bytes": p_path.stat().st_size, "sha256": sha256(p_path), "lagring": "release sec-data",
    })

    append_manifest(outdir / "MANIFEST.csv", entries)
    summary = {
        "hentet_tid": hentet,
        "kvartaler_funnet": len(zips),
        "kvartaler_hentet": len(quarters_out),
        "kvartaler_hoppet_over": len(already),
        "rader_totalt": tot_rader,
        "p_hendelser_totalt": tot_p_hendelser,
        "unike_p_tickere": len(tot_p_counts),
        "forste_filing_date": min(all_fd) if all_fd else None,
        "siste_filing_date": max(all_sd) if all_sd else None,
        "p_tickers_fil": p_path.name,
        "kvartaler": quarters_out,
    }
    (outdir / f"summary_del2_{stamp}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in summary.items() if k != "kvartaler"}, indent=1, ensure_ascii=False))
    return summary, p_path


def run_part3(outdir: Path, workdir: Path, p_tickers_path: Path | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    hentet = now_utc()
    stamp = hentet.replace("-", "").replace(":", "")

    form4_paths = sorted(set(list(outdir.glob("form4_[0-9][0-9][0-9][0-9]q[1-4]_*.csv.gz"))
                             + list(workdir.glob("form4_[0-9][0-9][0-9][0-9]q[1-4]_*.csv.gz"))))
    ct_paths = sorted(set(list(outdir.glob("company_tickers_*.csv.gz"))
                          + list(workdir.glob("company_tickers_*.csv.gz"))))

    entries = []
    cik_hist_info = {}
    if form4_paths:
        scanned = scan_form4_and_company_tickers(form4_paths, ct_paths)
        p_counts = dict(scanned["p_counts"])
        p_first = scanned["p_first"]
        p_last = scanned["p_last"]
        p_events_by_period = scanned["p_events_by_period"]
        active_tickers = scanned["active_tickers"]

        hpath, n_h, h_fd, h_sd = write_cik_ticker_history(scanned["spans"], outdir, stamp, hentet)
        entries.append({
            "fil": hpath.name, "rader": n_h,
            "forste_dato": h_fd, "siste_dato": h_sd,
            "datofelt": "gyldig_fra..gyldig_til", "nedlastingstid": hentet,
            "kilde": "form4+company_tickers", "bytes": hpath.stat().st_size,
            "sha256": sha256(hpath), "lagring": "release sec-data",
        })
        cik_hist_info = {
            "fil": hpath.name, "rader": n_h,
            "unike_cik": len({c for c, _ in scanned["spans"]}),
            "unike_tickere": len({t for _, t in scanned["spans"]}),
            "forste_dato": h_fd, "siste_dato": h_sd,
            "form4_filer_lest": len(form4_paths),
            "company_tickers_snapshots_lest": len(ct_paths),
        }
    elif p_tickers_path and p_tickers_path.exists():
        p_counts = load_p_tickers_file(p_tickers_path)
        p_first, p_last = {}, {}
        p_events_by_period = {lbl: Counter() for lbl, _, _ in PERIODS}
        active_tickers = set()
    else:
        raise SystemExit("Finner verken form4_*.csv.gz eller form4_p_tickers_*.csv.gz for del 3.")

    parts, st = fetch_prices_from_2005(p_counts, outdir, stamp, hentet)
    for p in parts:
        entries.append({
            "fil": p["path"].name, "rader": p["rader"],
            "forste_dato": st["forste_dato"] or "", "siste_dato": st["siste_dato"] or "",
            "datofelt": "dato", "nedlastingstid": hentet, "kilde": "yfinance (Yahoo Finance)",
            "bytes": p["path"].stat().st_size, "sha256": sha256(p["path"]), "lagring": "release sec-data",
        })
    mpath = st["missing_path"]
    entries.append({
        "fil": mpath.name, "rader": st["missing_rows"],
        "forste_dato": "", "siste_dato": "",
        "datofelt": "dato", "nedlastingstid": hentet, "kilde": "yfinance (Yahoo Finance)",
        "bytes": mpath.stat().st_size, "sha256": sha256(mpath), "lagring": "release sec-data",
    })

    cov_path, n_cov, status_counts, period_stats = build_coverage_report(
        p_counts, p_first, p_last, p_events_by_period,
        st["price_first"], st["price_last"], active_tickers,
        outdir, stamp, hentet,
    )
    entries.append({
        "fil": cov_path.name, "rader": n_cov,
        "forste_dato": st["forste_dato"] or "", "siste_dato": st["siste_dato"] or "",
        "datofelt": "forste_kursdato..siste_kursdato", "nedlastingstid": hentet,
        "kilde": "yfinance+form4", "bytes": cov_path.stat().st_size,
        "sha256": sha256(cov_path), "lagring": "release sec-data",
    })

    append_manifest(outdir / "MANIFEST.csv", entries)
    summary = {
        "hentet_tid": hentet,
        "cik_ticker_history": cik_hist_info,
        "p_tickere_totalt": st["p_tickere_totalt"],
        "p_hendelser_totalt": st["p_hendelser_totalt"],
        "p_tickere_med_data": st["p_tickere_med_data"],
        "p_tickere_uten_data": st["p_tickere_uten_data"],
        "andel_p_tickere_uten_data_pct": st["andel_p_tickere_uten_data_pct"],
        "p_hendelser_uten_data": st["p_hendelser_uten_data"],
        "andel_p_hendelser_uten_data_pct": st["andel_p_hendelser_uten_data_pct"],
        "rate_limit_retries": st["rate_limit_retries"],
        "rate_limited_igjen": st["rate_limited_igjen"],
        "spy_rader": st["spy_rader"],
        "spy_forste_dato": st["spy_forste_dato"],
        "spy_siste_dato": st["spy_siste_dato"],
        "kurser_rader_totalt": st["kurser_rader_totalt"],
        "forste_dato": st["forste_dato"],
        "siste_dato": st["siste_dato"],
        "dekning_status_per_ticker": status_counts,
        "perioder": period_stats,
        "filer": [{"fil": e["fil"], "rader": e["rader"], "bytes": e["bytes"]} for e in entries],
    }
    (outdir / f"summary_del3_{stamp}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--del", dest="del_", default="1", choices=["1", "2", "3", "23", "all", "form25"])
    ap.add_argument("--out", default="sec_out")
    ap.add_argument("--work", default="sec_work")
    ap.add_argument("--skip-splits", action="store_true")
    ap.add_argument("--existing-manifest", default="data/sec/MANIFEST.csv")
    ap.add_argument("--p-tickers-file", default="")
    a = ap.parse_args(argv)
    out = Path(a.out)
    work = Path(a.work)
    if a.del_ == "form25":
        from signaltool import sec_form25
        sec_form25.run(out, work)
        return
    existing = Path(a.existing_manifest) if a.existing_manifest else None

    if a.del_ in ("1", "all"):
        run_part1(out, work, a.skip_splits)
    p_path = Path(a.p_tickers_file) if a.p_tickers_file else None
    if a.del_ in ("2", "23", "all"):
        _, p_path = run_part2(out, work, existing_manifest=existing)
    if a.del_ in ("3", "23", "all"):
        run_part3(out, work, p_tickers_path=p_path)


if __name__ == "__main__":
    main()
