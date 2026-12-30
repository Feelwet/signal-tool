"""Del 4: SEC Form 25 og 25-NSE fra EDGAR full-index, 2006 og fremover."""
from __future__ import annotations

import csv
import gzip
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from signaltool import sec_bulk as sb

BASE = "https://www.sec.gov/Archives/edgar/full-index"
FORMS = {"25", "25-NSE", "25/A", "25-NSE/A"}
COVERAGE_FILE = "prices_yfinance_dekning_20261230T013634Z.csv.gz"
HISTORY_FILE = "cik_ticker_history_20261230T013634Z.csv.gz"
COLS = ["cik", "selskapsnavn", "form_type", "filed_date", "accession", "ticker", "ticker_markor",
        "bors", "effektiv_dato", "dokument_markor", "kilde", "hentet_tid"]
DETAIL_COLS = ["ticker", "periode", "p_hendelser", "siste_kursdato", "siste_form4_dato", "cik",
               "har_form25", "antall_form25", "treff_ticker_pa_filed_date", "accession", "form_type",
               "filed_date", "dager_siste_kurs_til_filed", "markor", "kilde", "hentet_tid"]
SUM_COLS = ["periode", "antatt_strokne_p_tickere", "med_form25", "andel_med_form25_pct",
            "med_ticker_pa_filed_date", "andel_med_ticker_pa_filed_date_pct",
            "n_dager", "median_dager_siste_kurs_til_filed", "kilde", "hentet_tid"]


def ncik(v) -> str:
    return str(int(str(v).strip()))


def parse_master(raw: bytes, kilde: str, hentet: str) -> list[dict]:
    """Alle indeksrader for de fire skjematypene. Ingen deduplisering."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines)
                  if ln.strip().lower().startswith("cik|company name|form type|date filed|")), None)
    if start is None:
        raise ValueError(f"Fant ikke master.idx-header i {kilde}")
    out = []
    for ln in lines[start + 1:]:
        if not ln.strip() or set(ln.strip()) == {"-"}:
            continue
        head = ln.split("|", 1)
        tail = ln.rsplit("|", 3)
        if len(head) != 2 or len(tail) != 4 or not head[0].strip().isdigit():
            raise ValueError(f"Uventet indeksrad i {kilde}: {ln[:160]!r}")
        form, filed, filename = (x.strip() for x in tail[1:])
        if form not in FORMS:
            continue
        cik = ncik(head[0])
        name = tail[0].split("|", 1)[1].strip()
        date.fromisoformat(filed)
        m = re.search(r"(\d{10}-\d{2}-\d{6})(?:\.txt)?$", filename)
        if not m:
            raise ValueError(f"Fant ikke accession i {kilde}: {filename!r}")
        out.append({"cik": cik, "selskapsnavn": name, "form_type": form, "filed_date": filed,
                    "accession": m.group(1), "kilde": kilde, "hentet_tid": hentet})
    return out


def read_gz(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def add_tickers(filings: list[dict], history: list[dict]) -> list[dict]:
    by_cik = defaultdict(list)
    for h in history:
        by_cik[ncik(h["cik"])].append(h)
    out = []
    for f in filings:
        tickers = sorted({h["ticker"] for h in by_cik.get(f["cik"], [])
                          if h["ticker"] and h["gyldig_fra"] <= f["filed_date"] <= h["gyldig_til"]})
        if not tickers:
            marker = "ingen_gyldig_ticker"
        elif len(tickers) > 1:
            marker = "flere_gyldige_tickere"
        else:
            marker = ""
        out.append({**f, "ticker": "|".join(tickers), "ticker_markor": marker,
                    "bors": "", "effektiv_dato": "", "dokument_markor": "FLAG"})
    return out


def build_coverage(filings: list[dict], history: list[dict], coverage: list[dict], kilde: str, hentet: str):
    """Kobler antatt strøkne P-tickere til Form 25 via historisk CIK.

    Form 25 leveres ofte etter siste Form 4. Derfor brukes CIK også når feltet ticker i form25-filen er tomt.
    """
    by_cik = defaultdict(list)
    for f in filings:
        by_cik[f["cik"]].append(f)
    hist_cik = defaultdict(list)
    hist_ticker = defaultdict(list)
    for h in history:
        hh = {**h, "cik": ncik(h["cik"])}
        hist_cik[hh["cik"]].append(hh)
        hist_ticker[hh["ticker"]].append(hh)

    details = []
    for c in coverage:
        if c.get("antatt_stroket") != "1":
            continue
        t = c["ticker"]
        hs = hist_ticker.get(t, [])
        matches = {}
        strict = False
        for h in hs:
            for idx, f in enumerate(by_cik.get(h["cik"], [])):
                d = f["filed_date"]
                if d < h["gyldig_fra"]:
                    continue
                if d > h["gyldig_til"]:
                    # CIK har byttet til en annen ticker før denne innleveringen
                    switched = any(o["ticker"] != t and h["gyldig_til"] < o["gyldig_fra"] <= d
                                   for o in hist_cik[h["cik"]])
                    if switched:
                        continue
                else:
                    strict = True
                matches[(h["cik"], idx)] = f
        chosen = None
        ciks = sorted({h["cik"] for h in hs}, key=int)
        last = c.get("siste_kursdato") or ""
        days = ""
        if matches:
            candidates = list(matches.items())
            originals = [kv for kv in candidates if kv[1]["form_type"] in ("25", "25-NSE")]
            candidates = originals or candidates
            if last:
                ld = date.fromisoformat(last)
                ref = ld
            else:
                ref_s = c.get("siste_form4_dato") or ""
                ref = date.fromisoformat(ref_s) if ref_s else None
            def key(kv):
                fd = date.fromisoformat(kv[1]["filed_date"])
                dist = abs((fd - ref).days) if ref else fd.toordinal()
                return (dist, fd, kv[1]["accession"], kv[0][0])
            chosen = min(candidates, key=key)
            if last:
                days = (date.fromisoformat(chosen[1]["filed_date"]) - date.fromisoformat(last)).days
        f = chosen[1] if chosen else {}
        if not chosen:
            marker = "ingen_form25"
        elif not last:
            marker = "ingen_kursdato"
        else:
            marker = ""
        details.append({
            "ticker": t, "periode": sb._period_for_date(c.get("siste_form4_dato")) or "",
            "p_hendelser": c["p_hendelser"], "siste_kursdato": last,
            "siste_form4_dato": c.get("siste_form4_dato") or "",
            "cik": chosen[0][0] if chosen else "|".join(ciks),
            "har_form25": "1" if chosen else "0",
            "antall_form25": len({x["accession"] for x in matches.values()}),
            "treff_ticker_pa_filed_date": "1" if strict else "0",
            "accession": f.get("accession", ""), "form_type": f.get("form_type", ""),
            "filed_date": f.get("filed_date", ""), "dager_siste_kurs_til_filed": days,
            "markor": marker, "kilde": kilde, "hentet_tid": hentet,
        })

    summary = []
    for label, _, _ in sb.PERIODS:
        rows = [r for r in details if r["periode"] == label]
        n = len(rows)
        found = sum(r["har_form25"] == "1" for r in rows)
        direct = sum(r["treff_ticker_pa_filed_date"] == "1" for r in rows)
        ds = [r["dager_siste_kurs_til_filed"] for r in rows if r["dager_siste_kurs_til_filed"] != ""]
        summary.append({
            "periode": label, "antatt_strokne_p_tickere": n, "med_form25": found,
            "andel_med_form25_pct": round(100 * found / n, 2) if n else "",
            "med_ticker_pa_filed_date": direct,
            "andel_med_ticker_pa_filed_date_pct": round(100 * direct / n, 2) if n else "",
            "n_dager": len(ds),
            "median_dager_siste_kurs_til_filed": statistics.median(ds) if ds else "",
            "kilde": kilde, "hentet_tid": hentet,
        })
    return details, summary


def quarters(today: date) -> list[tuple[int, int]]:
    last = (today.year, (today.month - 1) // 3 + 1)
    return [(y, q) for y in range(2006, today.year + 1) for q in range(1, 5) if (y, q) <= last]


def published_quarters(fx, today: date) -> list[tuple[int, int]]:
    """Leser SECs kataloglister. Bare avsluttende, ennå ikke publiserte kvartaler kan mangle."""
    available = []
    for y in range(2006, today.year + 1):
        if y == today.year:
            root = json.loads(fx.get_text(f"{BASE}/index.json"))
            years = {str(i.get("name", "")).strip("/") for i in root["directory"]["item"]}
            if str(y) not in years:
                continue
        root = json.loads(fx.get_text(f"{BASE}/{y}/index.json"))
        names = {str(i.get("name", "")).strip("/") for i in root["directory"]["item"]}
        for q in range(1, 5):
            if f"QTR{q}" in names and (y, q) <= (today.year, (today.month - 1) // 3 + 1):
                available.append((y, q))
    if not available:
        raise RuntimeError("Fant ingen publiserte kvartaler i EDGAR full-index")
    expected = quarters(date(available[-1][0], available[-1][1] * 3, 1))
    if available != expected:
        raise RuntimeError(f"Hull i EDGAR full-index: {sorted(set(expected) - set(available))}")
    return available


def run(outdir: Path, workdir: Path, fx=None, today: date | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    hpath, cpath = workdir / HISTORY_FILE, workdir / COVERAGE_FILE
    for p in (hpath, cpath):
        if not p.exists():
            raise SystemExit(f"Mangler inndata: {p}")
    history, coverage = read_gz(hpath), read_gz(cpath)
    fx = fx or sb.Fetcher(sb.user_agent())
    hentet = sb.now_utc()
    stamp = hentet.replace("-", "").replace(":", "")
    # SEC publiserer etter amerikansk tid; bruk UTC-datoen fra hentet_tid.
    today = today or datetime.strptime(hentet[:10], "%Y-%m-%d").date()
    qs = published_quarters(fx, today)
    raw_rows = []
    per_quarter = {}
    for i, (y, q) in enumerate(qs):
        url = f"{BASE}/{y}/QTR{q}/master.idx"
        p = workdir / f"master_{y}_QTR{q}.idx"
        fx.get(url, p)
        rows = parse_master(p.read_bytes(), url, sb.now_utc())
        p.unlink()
        raw_rows.extend(rows)
        per_quarter[f"{y}q{q}"] = len(rows)
        print(f"{y}q{q}: {len(rows)} Form 25-rader")

    filings = add_tickers(raw_rows, history)
    fpath = outdir / f"form25_{stamp}.csv.gz"
    dpath = outdir / f"form25_dekning_tickere_{stamp}.csv.gz"
    spath = outdir / f"form25_dekning_{stamp}.csv.gz"
    for p in (fpath, dpath, spath):
        if p.exists():
            raise SystemExit(f"{p} finnes allerede; rådata overskrives ikke")
    details, summary = build_coverage(filings, history, coverage, f"{fpath.name}+{HISTORY_FILE}+{COVERAGE_FILE}", hentet)

    entries = []
    dates = sorted(f["filed_date"] for f in filings)
    fd, sd = (dates[0], dates[-1]) if dates else ("", "")
    for p, cols, rows, source, first, last, field in (
        (fpath, COLS, filings, BASE + "/", fd, sd, "filed_date"),
        (spath, SUM_COLS, summary, f"{fpath.name}+{HISTORY_FILE}+{COVERAGE_FILE}", "2006-01-01", "2026-12-31", "periode"),
        (dpath, DETAIL_COLS, details, f"{fpath.name}+{HISTORY_FILE}+{COVERAGE_FILE}", "", "", ""),
    ):
        n = sb.write_csv_gz(p, cols, ([r[c] for c in cols] for r in rows))
        if p.stat().st_size >= 50_000_000:
            raise RuntimeError(f"{p.name} er 50 MB eller større")
        entries.append({"fil": p.name, "rader": n, "forste_dato": first, "siste_dato": last,
                        "datofelt": field, "nedlastingstid": hentet, "kilde": source,
                        "bytes": p.stat().st_size, "sha256": sb.sha256(p), "lagring": "release sec-data"})
    sb.append_manifest(outdir / "MANIFEST.csv", entries)
    result = {
        "hentet_tid": hentet, "kvartaler": per_quarter,        "rader": len(filings), "unike_accession": len({f["accession"] for f in filings}),
        "unike_cik": len({f["cik"] for f in filings}), "forste_dato": fd, "siste_dato": sd,
        "form_type": dict(Counter(f["form_type"] for f in filings)),
        "ticker_markor": dict(Counter(f["ticker_markor"] or "en_ticker" for f in filings)),
        "dokument_flagg": len(filings),
        "historikkfil": HISTORY_FILE, "dekningsfil": COVERAGE_FILE,
        "dekning": summary,
        "filer": [{"fil": e["fil"], "rader": e["rader"], "bytes": e["bytes"]} for e in entries],
    }
    (outdir / f"summary_del4_{stamp}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return result
