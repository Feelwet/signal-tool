"""H010 fremoverlogg: logs/utvanning_fwd.csv (append-only, ingenting på siden).

Kjøres i GitHub Actions. Signalrader skrives bare første amerikanske handelsdag etter et månedsskifte,
fra 2027-01-04. D = siste handelsdag i forrige måned. Utfallsrader skrives når vinduet er ferdig
(inngang = første handelsdag etter D, utgang = inngang + 20 handelsdager, som H010), og fylles aldri inn senere.

Utvanning som H010/H007-koden og H010 PREREG:
- dei:EntityCommonStockSharesOutstanding, val > 0; reserve us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding,
  10-Q/10-K inkl. /A, varighet 75-105 dager, bare hvis dei ikke gir gyldig par.
- filed <= D; per end siste filed <= D (siste rad ved lik filed).
- siste kjente: størst end, end >= D - 183 dager.
- 12 mnd før: end i [siste end - 14 mnd, siste end - 10 mnd], nærmest siste end - 12 mnd (likhet: nyeste).
- splittjustering: produkt av splitfaktorer med dato i (end, D].
- |justert endring| > 200 % fjernes (ingen reserve etter dropp).
- kvintiler per D på rang (method first); Q1 lavest, Q5 høyest.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

LOG = Path("logs/utvanning_fwd.csv")
COLS = [
    "radtype", "D", "ticker", "cik", "iss12", "kvintil", "kilde", "close_D", "spy_D", "hentet",
    "close_20", "spy_20", "net20", "status",
]
START = date(2027, 1, 4)
COST = 0.004
HORIZON = 20
COMPANYFACTS_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
RELEASE = "sec-data"
HISTORY_NAME = "cik_ticker_history_20261230T013634Z.csv.gz"
CURRENT_NAME = "company_tickers_20261230T002552Z.csv.gz"
SPLITS_NAME = "splits_yfinance_20261229T235804Z.csv.gz"
FORM25_NAME = "form25_20261230T031550Z.csv.gz"
SNAPSHOT_END = "2026-12-30"


def us_open(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    from signaltool.pricechart import _exchange_holidays
    return d not in _exchange_holidays("US", d.year)


def prev_us_open(d: date) -> date:
    x = d - timedelta(days=1)
    while not us_open(x):
        x -= timedelta(days=1)
    return x


def next_us_open(d: date) -> date:
    x = d + timedelta(days=1)
    while not us_open(x):
        x += timedelta(days=1)
    return x


def nth_us_open_after(d: date, n: int) -> date:
    x = d
    for _ in range(n):
        x = next_us_open(x)
    return x


def is_first_trading_day_after_month_change(today: date) -> bool:
    if not us_open(today):
        return False
    prev = prev_us_open(today)
    return (prev.year, prev.month) != (today.year, today.month)


def last_completed_month_end(today: date) -> date:
    """Siste handelsdag i siste måned som er avsluttet før today, eller today hvis today er månedens siste handelsdag."""
    if us_open(today) and next_us_open(today).month != today.month:
        return today
    return prev_us_open(date(today.year, today.month, 1))


def _open_text(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", newline="")
    return open(path, encoding="utf-8", newline="")


def _read_csv(path: Path) -> list[dict]:
    with _open_text(path) as f:
        return list(csv.DictReader(f))


def load_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def append_rows(path: Path, rows: list[dict]) -> int:
    """Legger bare til nye rader. Eksisterende bytes endres aldri."""
    existing = path.read_bytes() if path.exists() else b""
    have = set()
    if existing:
        for r in csv.DictReader(io.StringIO(existing.decode("utf-8"))):
            have.add((r.get("radtype", ""), r.get("D", ""), r.get("ticker", "")))
    new = []
    for r in rows:
        key = (r["radtype"], r["D"], r["ticker"])
        if key in have:
            continue
        have.add(key)
        new.append(r)
    if not new:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
    if not existing:
        w.writeheader()
    for r in new:
        w.writerow({c: r.get(c, "") for c in COLS})
    add = buf.getvalue().encode("utf-8")
    if existing and not existing.endswith(b"\n"):
        add = b"\n" + add
    with open(path, "ab") as f:
        f.write(add)
    return len(new)


def _months_before(d: date, months: int) -> date:
    import pandas as pd
    return (pd.Timestamp(d) - pd.DateOffset(months=months)).date()


def pit_obs(rows: list[tuple[str, str, float, int]], D: date):
    known = [r for r in rows if r[0] and r[0] <= D.isoformat() and r[1]]
    if not known:
        return None
    known.sort(key=lambda r: (r[0], r[3]))
    by_end: dict[str, float] = {}
    for _filed, end, val, _row in known:
        by_end[end] = val
    return by_end


def pair_12m(by_end: dict[str, float] | None, D: date):
    if not by_end:
        return None
    last_end = max(by_end)
    if last_end < (D - timedelta(days=183)).isoformat():
        return None
    le = date.fromisoformat(last_end)
    lo = _months_before(le, 14).isoformat()
    hi = _months_before(le, 10).isoformat()
    cands = [e for e in by_end if lo <= e <= hi]
    if not cands:
        return None
    target = _months_before(le, 12)

    def key(e: str):
        return (abs((date.fromisoformat(e) - target).days), -date.fromisoformat(e).toordinal())

    best = min(cands, key=key)
    return (last_end, by_end[last_end]), (best, by_end[best])


def cumfactor(splits: list[tuple[str, float]], after: str, upto: str) -> float:
    f = 1.0
    for d, k in splits:
        if after < d <= upto:
            f *= float(k)
    return f


def issuance(dei_rows, wa_rows, splits, D: date):
    for src, rows in (("dei", dei_rows), ("wa", wa_rows)):
        if not rows:
            continue
        r = pair_12m(pit_obs(rows, D), D)
        if r is None:
            continue
        (le, lv), (pe, pv) = r
        if pv == 0:
            continue
        a = lv * cumfactor(splits, le, D.isoformat())
        b = pv * cumfactor(splits, pe, D.isoformat())
        ch = a / b - 1.0
        if abs(ch) > 2.0:
            return None, src + "_droppet"
        return ch, src
    return None, ""


def quintiles(items: list[dict]) -> None:
    import math
    ordered = sorted(items, key=lambda r: (float(r["iss12"]), str(r["cik"]), r["ticker"]))
    n = len(ordered)
    if n == 0:
        return
    for i, r in enumerate(ordered, start=1):
        r["kvintil"] = str(min(5, max(1, math.ceil(i / n * 5 - 1e-12))))


def _median(vals: list[float]) -> float:
    s = sorted(vals)
    m = len(s)
    if m == 0:
        return float("nan")
    if m % 2:
        return s[m // 2]
    return (s[m // 2 - 1] + s[m // 2]) / 2


def build_universe(D: date, history, prices, splits_by_ticker, dei_by_cik, wa_by_cik, current_pairs):
    Dn = D.isoformat()
    cand = set()
    for h in history:
        t = h["ticker"]
        if t not in prices or t in ("SPY", "AXP.AX"):
            continue
        fra, til = h["gyldig_fra"], h["gyldig_til"]
        cik = str(int(float(h["cik"])))
        open_snapshot = til >= SNAPSHOT_END and (cik, t) in current_pairs
        if fra <= Dn and (Dn <= til or (open_snapshot and Dn > til)):
            idx = prices[t]["dato"]
            if not idx or Dn < idx[0]:
                continue
            if Dn > idx[-1]:
                continue
            cand.add((t, cik))
    by_t = defaultdict(set)
    for t, cik in cand:
        by_t[t].add(cik)
    feats = []
    spy_dates = prices.get("SPY", {}).get("dato", [])
    for t, ciks in by_t.items():
        if len(ciks) > 1:
            continue
        cik = next(iter(ciks))
        px = prices[t]
        idx, close, vol = px["dato"], px["close"], px["volume"]
        j = 0
        while j < len(idx) and idx[j] < Dn:
            j += 1
        if j < 40:
            continue
        lo = max(0, j - 60)
        med = _median([close[i] * vol[i] for i in range(lo, j)])
        if j < len(idx) and idx[j] == Dn:
            k = j
        elif j > 0:
            k = j - 1
        else:
            continue
        if idx[k] != Dn:
            back = sum(1 for d in spy_dates if idx[k] < d <= Dn)
            if back > 5:
                continue
        feats.append({"cik": cik, "ticker": t, "dv": med, "pris": close[k]})
    best = {}
    for f in feats:
        cur = best.get(f["cik"])
        if cur is None or f["dv"] > cur["dv"]:
            best[f["cik"]] = f
    out = []
    for f in best.values():
        if f["dv"] < 1_000_000 or f["pris"] < 1:
            continue
        iss, src = issuance(
            dei_by_cik.get(f["cik"]), wa_by_cik.get(f["cik"]),
            splits_by_ticker.get(f["ticker"], []), D,
        )
        if iss is None:
            continue
        f["iss12"] = iss
        f["kilde"] = src
        out.append(f)
    quintiles(out)
    return out


def close_on(prices, ticker, d: str):
    px = prices.get(ticker)
    if not px:
        return None
    for dt, c in zip(px["dato"], px["close"]):
        if dt == d:
            return c
    return None


def outcome_for(sig, prices, form25_by_cik, today: date):
    D = date.fromisoformat(sig["D"])
    entry = next_us_open(D)
    exit_d = nth_us_open_after(entry, HORIZON)
    if exit_d >= today:
        return None
    t = sig["ticker"]
    c_in = close_on(prices, t, entry.isoformat())
    c_out = close_on(prices, t, exit_d.isoformat())
    s_in = close_on(prices, "SPY", entry.isoformat())
    s_out = close_on(prices, "SPY", exit_d.isoformat())
    f25 = form25_by_cik.get(str(int(float(sig["cik"]))), [])
    has25 = any(entry.isoformat() <= d <= exit_d.isoformat() for d in f25)
    status = "ok"
    net = ""
    if has25 or c_in is None or c_out is None:
        status = "stroket"
    elif s_in is None or s_out is None or not c_in or not s_in:
        status = "mangler"
    else:
        net = f"{(c_out / c_in - 1) - (s_out / s_in - 1) - COST:.6f}"
    return {
        "radtype": "utfall",
        "D": sig["D"],
        "ticker": t,
        "cik": sig["cik"],
        "iss12": "",
        "kvintil": "",
        "kilde": "",
        "close_D": "",
        "spy_D": "",
        "hentet": "",
        "close_20": "" if c_out is None else _fmt(c_out),
        "spy_20": "" if s_out is None else _fmt(s_out),
        "net20": net if status == "ok" else "",
        "status": status,
    }


def _fmt(x) -> str:
    return f"{float(x):.6f}".rstrip("0").rstrip(".")


def shares_from_records(records):
    dei = defaultdict(list)
    wa = defaultdict(list)
    for row, v in enumerate(records):
        try:
            val = float(v.get("val"))
            cik = str(int(float(v.get("cik"))))
        except Exception:
            continue
        if val <= 0:
            continue
        tag = v.get("tag")
        form = str(v.get("form") or "")
        start = str(v.get("start") or "")[:10]
        end = str(v.get("end") or "")[:10]
        filed = str(v.get("filed") or "")[:10]
        unit = str(v.get("unit") or "shares")
        if unit and unit != "shares":
            continue
        if tag == "EntityCommonStockSharesOutstanding":
            dei[cik].append((filed, end, val, row))
        elif tag == "WeightedAverageNumberOfDilutedSharesOutstanding":
            if form not in ("10-Q", "10-K", "10-Q/A", "10-K/A"):
                continue
            if not start or not end:
                continue
            dur = (date.fromisoformat(end) - date.fromisoformat(start)).days
            if dur < 75 or dur > 105:
                continue
            wa[cik].append((filed, end, val, row))
    return dei, wa


def extract_shares_zip(zip_path: Path):
    return shares_from_records(_zip_records(zip_path))


def _zip_records(zip_path: Path):
    from signaltool.sec_bulk import _cik_from_filename
    with zipfile.ZipFile(zip_path) as z:
        for name in sorted(z.namelist()):
            if not name.lower().endswith(".json"):
                continue
            raw = z.read(name)
            if not raw or not raw.strip():
                continue
            try:
                doc = json.loads(raw.decode("utf-8-sig"))
            except Exception:
                continue
            if not isinstance(doc, dict):
                continue
            try:
                cik = int(doc["cik"]) if doc.get("cik") not in (None, "") else _cik_from_filename(name)
            except Exception:
                cik = _cik_from_filename(name)
            if cik is None:
                continue
            facts = doc.get("facts") or {}
            for taxonomy, tag in (
                ("dei", "EntityCommonStockSharesOutstanding"),
                ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
            ):
                node = (facts.get(taxonomy) or {}).get(tag) or {}
                for unit, vals in (node.get("units") or {}).items():
                    for v in vals:
                        yield {
                            "cik": cik, "tag": tag, "unit": unit, "val": v.get("val"),
                            "start": v.get("start"), "end": v.get("end"), "filed": v.get("filed"),
                            "form": v.get("form"),
                        }


def load_local_shares(folder: Path):
    records = []
    for p in sorted(folder.glob("companyfacts_*.csv.gz")):
        records.extend(_read_csv(p))
    return shares_from_records(records)


def load_local_prices(folder: Path):
    prices = {}
    parts = sorted(folder.glob("prices_yfinance_*_part*.csv.gz"))
    for p in parts:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                t = r["ticker"]
                if t == "AXP.AX":
                    continue
                slot = prices.setdefault(t, {"dato": [], "close": [], "volume": []})
                slot["dato"].append(r["dato"][:10])
                slot["close"].append(float(r["close"]))
                slot["volume"].append(float(r["volume"] or 0))
    for t, slot in prices.items():
        order = sorted(range(len(slot["dato"])), key=lambda i: slot["dato"][i])
        for k in ("dato", "close", "volume"):
            slot[k] = [slot[k][i] for i in order]
    return prices


def download_prices(tickers: list[str], start: str = "2005-01-01"):
    """Henter korte kursperioder. Uløst ratebegrensning avbryter før noe skrives (utfall fylles aldri inn senere)."""
    import ast
    import logging
    import math
    import time
    import yfinance as yf
    from signaltool import sec_bulk as sb

    out = {}
    splits = defaultdict(list)
    errors: dict[str, str] = {}

    class Handler(logging.Handler):
        def emit(self, record):
            msg = record.getMessage()
            if not sb._is_rate_limit_err(msg):
                return
            left = msg.split(": YFRateLimitError", 1)[0].strip()
            try:
                syms = ast.literal_eval(left)
            except Exception:
                syms = []
            if isinstance(syms, str):
                syms = [syms]
            if isinstance(syms, (list, tuple)):
                for sym in syms:
                    errors[str(sym)] = msg

    logger = logging.getLogger("yfinance")
    handler = Handler(level=logging.ERROR)
    logger.addHandler(handler)

    def take(t, df, n):
        if df is None or getattr(df, "empty", True):
            return False
        close = sb._series(df, t, "Close", n)
        if close is None:
            return False
        close = close.dropna()
        if close.empty:
            return False
        vol = sb._series(df, t, "Volume", n)
        vmap = {} if vol is None else dict(zip(vol.index, vol.values))
        dates, closes, vols = [], [], []
        for idx, c in close.items():
            dates.append(idx.strftime("%Y-%m-%d"))
            closes.append(float(c))
            v = vmap.get(idx)
            vols.append(float(v) if v is not None and not math.isnan(float(v)) else float("nan"))
        out[t] = {"dato": dates, "close": closes, "volume": vols}
        sp = sb._series(df, t, "Stock Splits", n)
        splits[t] = []
        if sp is not None:
            for idx, fct in sp.dropna().items():
                if float(fct) != 0.0:
                    splits[t].append((idx.strftime("%Y-%m-%d"), float(fct)))
        return True

    try:
        others = sorted({t for t in tickers if t and sb.is_queryable_ticker(t)} - {"SPY"})
        batch = 25
        batches = [["SPY"]] + [others[i:i + batch] for i in range(0, len(others), batch)]
        unresolved = []
        backoffs = (60, 120, 240, 360)
        print(f"Henter kurser for {len(others) + 1} tickere fra {start}", flush=True)
        for bi, chunk in enumerate(batches):
            pending = list(chunk)
            for attempt in range(len(backoffs) + 1):
                errors.clear()
                failed = False
                limited_all = False
                df = None
                try:
                    df = yf.download(
                        pending, start=start, auto_adjust=False, actions=True,
                        progress=False, threads=2, group_by="ticker",
                    )
                except Exception as e:
                    failed = True
                    limited_all = sb._is_rate_limit_err(e)
                retry = []
                for t in pending:
                    if take(t, df, len(pending)):
                        continue
                    if limited_all or failed or t in errors:
                        retry.append(t)
                if not retry:
                    break
                if attempt < len(backoffs):
                    time.sleep(backoffs[attempt])
                    pending = retry
                else:
                    unresolved.extend(retry)
            if unresolved:
                raise RuntimeError(f"Yahoo-kurs mangler etter gjentatte forsøk for {len(unresolved)} tickere; skriver ingenting")
            if bi + 1 < len(batches):
                time.sleep(1.0 if len(chunk) == 1 else 4.0)
            if bi and bi % 40 == 0:
                print(f"priser {min(bi * batch, len(others))}/{len(others)}", flush=True)
    finally:
        logger.removeHandler(handler)
    return out, splits


def extend_forward_mapping(D: date, history: list[dict], current: list[dict], fresh: dict[int, list[tuple[str, str]]]):
    """Etter historikkens siste snapshot: fersk SEC company_tickers gir alle nåværende CIK-koblinger."""
    if D.isoformat() <= SNAPSHOT_END:
        return history, {(str(int(float(r["cik"]))), r["ticker"]) for r in current}
    pairs = set()
    for cik, tickers in fresh.items():
        for t, _title in tickers:
            t = str(t).strip().upper()
            if t:
                pairs.add((str(int(cik)), t))
    if not pairs:
        raise RuntimeError("SEC company_tickers er tom; skriver ingenting")
    fresh_tickers = {t for _c, t in pairs}
    # Behold forrige kobling hvis tickeren ikke finnes i fersk liste (f.eks. nylig strøket).
    for r in current:
        pair = (str(int(float(r["cik"]))), r["ticker"])
        if pair[1] not in fresh_tickers:
            pairs.add(pair)
    synthetic = [dict(h) for h in history]
    for cik, t in sorted(pairs):
        synthetic.append({"cik": cik, "ticker": t, "gyldig_fra": D.isoformat(), "gyldig_til": D.isoformat()})
    return synthetic, set()


def latest_form25_name() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "Feelwet/signal-tool")
    p = subprocess.run(
        ["gh", "release", "view", RELEASE, "-R", repo, "--json", "assets", "--jq", ".assets[].name"],
        check=True, capture_output=True, text=True,
    )
    names = [n.strip() for n in p.stdout.splitlines() if re.fullmatch(r"form25_\d{8}T\d{6}Z\.csv\.gz", n.strip())]
    if not names:
        raise RuntimeError("Fant ingen Form 25-fil på sec-data")
    return max(names)


def refresh_form25(fx, rows: list[dict], base_name: str, work: Path, today: date) -> list[dict]:
    """Supplerer lagret Form 25-fil med ferske EDGAR-indekser, så nye strykninger kommer med."""
    from signaltool import sec_form25 as f25
    from signaltool.sec_bulk import now_utc
    m = re.fullmatch(r"form25_(\d{8})T\d{6}Z\.csv\.gz", base_name)
    if not m:
        raise ValueError(base_name)
    start = datetime.strptime(m.group(1), "%Y%m%d").date()
    y, q = start.year, (start.month - 1) // 3 + 1
    last = (today.year, (today.month - 1) // 3 + 1)
    out = list(rows)
    seen = {(r["cik"], r["accession"], r["form_type"], r["filed_date"]) for r in out}
    root = json.loads(fx.get_text(f"{f25.BASE}/index.json"))
    years = {str(i.get("name", "")).strip("/") for i in root["directory"]["item"]}
    dirs = {}
    while (y, q) <= last:
        url = f"{f25.BASE}/{y}/QTR{q}/master.idx"
        if str(y) in years:
            if y not in dirs:
                d = json.loads(fx.get_text(f"{f25.BASE}/{y}/index.json"))
                dirs[y] = {str(i.get("name", "")).strip("/") for i in d["directory"]["item"]}
            published = f"QTR{q}" in dirs[y]
        else:
            published = False
        if published:
            pth = work / f"master_{y}_QTR{q}.idx"
            fx.get(url, pth)
            for r in f25.parse_master(pth.read_bytes(), url, now_utc()):
                key = (r["cik"], r["accession"], r["form_type"], r["filed_date"])
                if key not in seen:
                    seen.add(key)
                    out.append(r)
            pth.unlink()
        elif (y, q) != last:
            raise RuntimeError(f"EDGAR-indeks mangler for {y}Q{q}; skriver ingenting")
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


def _release_get(name: str, dest_dir: Path) -> Path:
    dest = dest_dir / name
    if dest.exists():
        return dest
    repo = os.environ.get("GITHUB_REPOSITORY", "Feelwet/signal-tool")
    subprocess.run(
        ["gh", "release", "download", RELEASE, "-R", repo, "-p", name, "-D", str(dest_dir)],
        check=True,
    )
    return dest


def run(today: date | None = None, dry_run: bool = False, log_path: Path = LOG,
        work: Path = Path("utv_work"), local_dir: Path | None = None, D_override: date | None = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    hentet = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    work.mkdir(parents=True, exist_ok=True)
    signal_day = is_first_trading_day_after_month_change(today) and today >= START
    if D_override is not None:
        D = D_override
        compute = True
    elif dry_run:
        D = last_completed_month_end(today)
        compute = True
    elif signal_day:
        D = prev_us_open(today)
        compute = True
    else:
        D = None
        compute = False

    log = load_log(log_path)
    done = {(r.get("D"), r.get("ticker")) for r in log if r.get("radtype") == "utfall"}
    already_logged = bool(D is not None and any(r.get("radtype") == "signal" and r.get("D") == D.isoformat() for r in log))
    if not dry_run and already_logged and signal_day and D_override is None:
        compute = False
    due = []
    if not dry_run:
        for sig in log:
            if sig.get("radtype") != "signal" or (sig["D"], sig["ticker"]) in done:
                continue
            exit_d = nth_us_open_after(next_us_open(date.fromisoformat(sig["D"])), HORIZON)
            if exit_d < today:
                due.append(sig)

    fresh = None
    fresh_mapping = None
    if not compute and not due:
        summary = {
            "today": today.isoformat(), "dry_run": dry_run, "signal_day": signal_day,
            "D": D.isoformat() if D else "", "nye_utfall": 0, "skrevet": 0,
        }
        print(json.dumps(summary, ensure_ascii=False))
        return summary

    if local_dir is not None:
        history = _read_csv(local_dir / HISTORY_NAME)
        current = _read_csv(local_dir / CURRENT_NAME)
        splits_file = _read_csv(local_dir / SPLITS_NAME)
        form25 = _read_csv(local_dir / FORM25_NAME)
        dei, wa = load_local_shares(local_dir) if compute else ({}, {})
        prices = load_local_prices(local_dir)
        yf_splits = {}
    else:
        from signaltool import sec_bulk as sb
        fx = sb.Fetcher(sb.user_agent())
        history, current, splits_file, form25 = [], [], [], []
        dei, wa = {}, {}
        needed = {r["ticker"] for r in due}
        if compute:
            history = _read_csv(_release_get(HISTORY_NAME, work))
            current = _read_csv(_release_get(CURRENT_NAME, work))
            splits_file = _read_csv(_release_get(SPLITS_NAME, work))
            zpath = work / "companyfacts.zip"
            print("Henter fersk companyfacts", flush=True)
            fx.get(COMPANYFACTS_URL, zpath)
            dei, wa = extract_shares_zip(zpath)
            zpath.unlink()
            print(f"companyfacts lest: dei {len(dei)} CIK, wa {len(wa)} CIK", flush=True)
            if not dei and not wa:
                raise RuntimeError("companyfacts ga ingen aksjetall; skriver ingenting")
            if D.isoformat() > SNAPSHOT_END:
                cp = work / "company_tickers.json"
                fx.get(sb.COMPANY_TICKERS_URL, cp)
                fresh = sb.parse_company_tickers(cp.read_bytes())
                history, current_fwd = extend_forward_mapping(D, history, current, fresh)
                fresh_mapping = current_fwd
            for h in history:
                dn = D.isoformat()
                if h["gyldig_fra"] <= dn <= h["gyldig_til"]:
                    needed.add(h["ticker"])
        f25_name = latest_form25_name()
        form25 = _read_csv(_release_get(f25_name, work))
        form25 = refresh_form25(fx, form25, f25_name, work, today)
        dates = ([D] if compute and D is not None else []) + [date.fromisoformat(r["D"]) for r in due]
        # 183 dager + 14 måneder tilbake for aksjetall og splitter; minst 60 kursdager.
        start = (min(dates) - timedelta(days=800)).isoformat() if compute else (min(dates) - timedelta(days=7)).isoformat()
        prices, yf_splits = download_prices(sorted(needed), start=start)

    current_pairs = {(str(int(float(r["cik"]))), r["ticker"]) for r in current}
    if fresh_mapping is not None:
        current_pairs = fresh_mapping
    if local_dir is None and "SPY" not in prices:
        raise RuntimeError("SPY-kurs mangler; skriver ingenting")
    if local_dir is None and compute and close_on(prices, "SPY", D.isoformat()) is None:
        raise RuntimeError(f"SPY-kurs mangler for {D}; skriver ingenting")
    form25_by_cik = defaultdict(list)
    for r in form25:
        form25_by_cik[str(int(float(r["cik"])))].append(r["filed_date"][:10])
    splits_by = defaultdict(list)
    for r in splits_file:
        if r.get("dato") and r.get("faktor"):
            splits_by[r["ticker"]].append((r["dato"][:10], float(r["faktor"])))
    for t, ss in yf_splits.items():
        have = set(splits_by[t])
        for item in ss:
            if item not in have:
                splits_by[t].append(item)

    new_rows = []
    summary = {
        "today": today.isoformat(),
        "dry_run": dry_run,
        "signal_day": signal_day,
        "D": D.isoformat() if D else "",
    }

    if compute and D is not None:
        already = any(r.get("radtype") == "signal" and r.get("D") == D.isoformat() for r in log)
        uni = build_universe(D, history, prices, splits_by, dei, wa, current_pairs)
        if not uni and local_dir is None:
            raise RuntimeError(f"Universet for {D} er tomt; skriver ingenting")
        spy = prices.get("SPY", {})
        spy_d = None
        prevs = [(d, c) for d, c in zip(spy.get("dato", []), spy.get("close", [])) if d <= D.isoformat()]
        if prevs:
            spy_d = prevs[-1][1]
        summary["univers"] = len(uni)
        summary["q5"] = sum(1 for r in uni if r.get("kvintil") == "5")
        summary["kilde"] = {k: sum(1 for r in uni if r["kilde"] == k) for k in ("dei", "wa")}
        if not dry_run and signal_day and not already and today >= START:
            for r in sorted(uni, key=lambda x: (int(x["cik"]), x["ticker"])):
                new_rows.append({
                    "radtype": "signal", "D": D.isoformat(), "ticker": r["ticker"], "cik": r["cik"],
                    "iss12": f"{r['iss12']:.8f}", "kvintil": r["kvintil"], "kilde": r["kilde"],
                    "close_D": _fmt(r["pris"]), "spy_D": "" if spy_d is None else _fmt(spy_d),
                    "hentet": hentet, "close_20": "", "spy_20": "", "net20": "", "status": "",
                })

    signals = [r for r in log if r.get("radtype") == "signal"]
    done = {(r.get("D"), r.get("ticker")) for r in log if r.get("radtype") == "utfall"}
    n_out = 0
    if not dry_run:
        for sig in signals:
            if (sig["D"], sig["ticker"]) in done:
                continue
            oc = outcome_for(sig, prices, form25_by_cik, today)
            if oc is None:
                continue
            oc["hentet"] = hentet
            new_rows.append(oc)
            n_out += 1
    summary["nye_utfall"] = n_out
    if dry_run:
        summary["skrevet"] = 0
    else:
        summary["skrevet"] = append_rows(log_path, new_rows)
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def decision(log: list[dict]) -> dict:
    """Låst beslutningsregel for evaluering. Skriver ingenting."""
    signals = {(r["D"], r["ticker"]): r for r in log if r.get("radtype") == "signal"}
    groups = defaultdict(lambda: {"q5": [], "rest": []})
    outcomes = [r for r in log if r.get("radtype") == "utfall"]
    q5_events = 0
    bad = 0
    for o in outcomes:
        sig = signals.get((o["D"], o["ticker"]))
        if sig is None:
            continue
        is_q5 = sig.get("kvintil") == "5"
        if o.get("status") != "ok" or o.get("net20") in (None, ""):
            bad += 1
            continue
        groups[o["D"]]["q5" if is_q5 else "rest"].append(float(o["net20"]))
        if is_q5:
            q5_events += 1
    diffs = [
        sum(g["q5"]) / len(g["q5"]) - sum(g["rest"]) / len(g["rest"])
        for _, g in sorted(groups.items()) if g["q5"] and g["rest"]
    ]
    n = len(diffs)
    share = bad / len(outcomes) if outcomes else None
    result = {"datoer": n, "q5_hendelser": q5_events, "andel_stroket_mangler": share}
    if n < 12 or q5_events < 300:
        return {**result, "dom": "venter"}
    mean = sum(diffs) / n
    sd = (sum((x - mean) ** 2 for x in diffs) / (n - 1)) ** 0.5
    t = mean / (sd / n ** 0.5) if sd > 0 else None
    clear = mean < 0 and t is not None and t < -2 and share is not None and share < 0.20
    return {**result, "q5_minus_rest": mean, "t": t, "dom": "CLEAR" if clear else "FLAG"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--today", default="")
    ap.add_argument("--D", default="")
    ap.add_argument("--log", default=str(LOG))
    ap.add_argument("--work", default="utv_work")
    ap.add_argument("--local-dir", default="")
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else None
    D_override = date.fromisoformat(a.D) if a.D else None
    local = Path(a.local_dir) if a.local_dir else None
    try:
        run(today=today, dry_run=a.dry_run, log_path=Path(a.log), work=Path(a.work),
            local_dir=local, D_override=D_override)
    except (Exception, SystemExit) as e:
        import os as _os
        msg = str(e)
        secret = _os.environ.get("SEC_USER_AGENT_EMAIL", "").strip()
        if secret:
            msg = msg.replace(secret, "[REDACTED]")
        print(f"::warning::utvanning_fwd feilet: {type(e).__name__}: {msg}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
