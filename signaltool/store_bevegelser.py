"""DEL A (ScanBot / AnalBot CLEAR): nattlig logg av store 20-dagers bevegelser og spor-grunnrate.

Skriver append-only til:
  - logs/store_bevegelser.csv
  - logs/spor_grunnrate.csv

Regler:
  - Bevegelse: justert sluttkurs i dag / justert sluttkurs 20 handelsdager tilbake > 1,30.
    startdato = dag 0 (20 handelsdager tilbake), sluttdato = siste handelsdag (price_date).
  - Univers: hele signaltool/oslo_universe.txt (Oslo, NOK) og US-universet fra us.pkl / S&P 500 (USA, USD).
    Ingen omsetningsgrense for inkludering.
  - snitt_omsetning_20d: gjennomsnittlig dagsomsetning (Close * Volume) de 20 handelsdagene FØR dag 0.
  - Deduplisering: ny rad skrives bare hvis aksjen ikke allerede har en rad med startdato innen de siste 20 handelsdagene.
  - Datavask: enkeltdagshopp > 30 % med null eller manglende volum -> flagg «mulig_datafeil» i fanget_kilde (raden skrives uansett).
  - fanget: kun lest fra logs/categories.csv slik den ligger på origin (aldri omregnet med dagens kode).
    Sjekker dag 0-snapshotet og de 20 handelsdagene før dag 0. Mangler dag 0-snapshotet (hull, f.eks. 16.–18.12) -> «ukjent_hull».
  - utloser: settes automatisk kun når egne logger (logs/categories.csv, logs/learn_raw.csv,
    scripts/us_earnings/us30_yahoo_dates_log.csv) har en hendelse i [startdato - 5 kalenderdager, sluttdato]; ellers «ukjent».
  - Feil i jobben: dagens rader skrives ikke, og feilen logges i logs/dq_flags.jsonl.
  - Etterfylling (etterfylt=True): bruker eksakt price_date og merker fanget_kilde med «etterfylt».
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from .config import CACHE, LOGS, ROOT

log = logging.getLogger(__name__)

STORE_LOG = LOGS / "store_bevegelser.csv"
GRUNNRATE_LOG = LOGS / "spor_grunnrate.csv"
CATEGORIES_LOG = LOGS / "categories.csv"
LEARN_RAW_LOG = LOGS / "learn_raw.csv"
US_EARN_LOG = ROOT / "scripts" / "us_earnings" / "us30_yahoo_dates_log.csv"
OSLO_UNIVERSE_FILE = ROOT / "signaltool" / "oslo_universe.txt"
DQ_FLAGS = LOGS / "dq_flags.jsonl"

STORE_COLS = [
    "ticker", "marked", "startdato", "sluttdato", "oppgang_pct",
    "fanget", "fanget_kilde", "utloser", "utloser_kilde", "utloser_dato",
    "registrert_tid", "snitt_omsetning_20d", "valuta",
]
GRUNNRATE_COLS = ["dato", "marked", "spor", "n_univers", "n_med_spor"]

MOVE_RATIO = 1.30
LOOKBACK_DAYS = 20
DEDUP_TRADING_DAYS = 20
TRIGGER_PRE_CALENDAR_DAYS = 5
SINGLE_DAY_SPIKE_RATIO = 1.30


def _ensure_csv(path: Path, cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(cols)


def _read_csv_dicts(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append_csv_rows(path: Path, cols: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    _ensure_csv(path, cols)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def log_dq_error(err: str, kind: str = "store_bevegelser_error", dq_path: Path = DQ_FLAGS) -> None:
    try:
        dq_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "date": date.today().isoformat(),
            "type": kind,
            "error": str(err)[:500],
            "logged_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with open(dq_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        log.exception("Kunne ikke skrive til %s", dq_path)


def load_oslo_universe(path: Path = OSLO_UNIVERSE_FILE) -> list[str]:
    if not path.exists():
        return []
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s == "OSEBX.OL":
            continue
        out.append(s)
    return sorted(set(out))


def load_us_universe(us_pkl: Path | None = None) -> list[str]:
    us_pkl = us_pkl or (CACHE / "universe" / "us.pkl")
    exclude = {"SPY"}
    try:
        from .backtest.universe import SECTOR_ETF
        exclude |= set(SECTOR_ETF.values())
    except Exception:
        pass
    if us_pkl.exists():
        data = pd.read_pickle(us_pkl)
        if isinstance(data, dict) and data:
            return sorted(t for t in data.keys() if t not in exclude and not t.startswith("^"))
    sp500 = CACHE / "universe" / "sp500.csv"
    if not sp500.exists():
        from .backtest import universe
        universe.sp500_members()
    if sp500.exists():
        syms = pd.read_csv(sp500)["Symbol"].astype(str).str.replace(".", "-", regex=False).tolist()
        return sorted(t for t in set(syms) if t not in exclude)
    return []


def download_prices(tickers: list[str], period: str = "4mo") -> dict[str, pd.DataFrame]:
    """Henter justerte sluttkurser og volum (auto_adjust=True) i bolker på 100 via signaltool.http.yf_download."""
    from . import http as _http
    out: dict[str, pd.DataFrame] = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        if not chunk:
            continue
        d = _http.yf_download(
            chunk, period=period, progress=False, auto_adjust=True, group_by="ticker", threads=True
        )
        if d is None or len(d) == 0:
            continue
        if len(chunk) == 1 and not isinstance(d.columns, pd.MultiIndex):
            t = chunk[0]
            cols = [c for c in ("Close", "Volume") if c in d.columns]
            if "Close" in cols:
                df = d[cols].dropna(subset=["Close"]).copy()
                df.index = pd.to_datetime(df.index).tz_localize(None)
                out[t] = df.sort_index()
            continue
        for t in chunk:
            try:
                sub = d[t]
            except KeyError:
                continue
            if "Close" not in sub:
                continue
            cols = [c for c in ("Close", "Volume") if c in sub.columns]
            df = sub[cols].dropna(subset=["Close"]).copy()
            if len(df):
                df.index = pd.to_datetime(df.index).tz_localize(None)
                out[t] = df.sort_index()
    return out


def _has_zero_vol_spike(df: pd.DataFrame, i0: int, i_end: int) -> bool:
    """True hvis minst én dag i (i0, i_end] har enkeltdagshopp > 30 % med volum == 0 eller NaN/mangler."""
    close = df["Close"].astype(float)
    vol = df["Volume"].astype(float) if "Volume" in df.columns else None
    for j in range(i0 + 1, i_end + 1):
        c_prev, c_cur = float(close.iloc[j - 1]), float(close.iloc[j])
        if c_prev > 0 and (c_cur / c_prev) > SINGLE_DAY_SPIKE_RATIO:
            v = np.nan if vol is None else float(vol.iloc[j])
            if np.isnan(v) or v <= 0:
                return True
    return False


def _avg_turnover_20d_before(df: pd.DataFrame, i0: int) -> str:
    """Gjennomsnittlig dagsomsetning (Close * Volume) de 20 handelsdagene strengt før dag 0 (i0)."""
    if "Volume" not in df.columns or i0 <= 0:
        return ""
    start = max(0, i0 - LOOKBACK_DAYS)
    sub = df.iloc[start:i0]
    if sub.empty:
        return ""
    tv = (sub["Close"].astype(float) * sub["Volume"].astype(float)).replace([np.inf, -np.inf], np.nan).dropna()
    if tv.empty:
        return ""
    return f"{float(tv.mean()):.2f}"


def _is_deduped(
    ticker: str,
    marked: str,
    startdato: str,
    idx: pd.DatetimeIndex,
    i0: int,
    existing_starts: dict[tuple[str, str], list[str]],
) -> bool:
    """True hvis ticker+marked allerede har en rad med startdato innen de siste 20 handelsdagene (inkl. samme dato)."""
    prev_dates = existing_starts.get((ticker, marked), [])
    if not prev_dates:
        return False
    if startdato in prev_dates:
        return True
    d0 = pd.Timestamp(startdato)
    for prev in prev_dates:
        dp = pd.Timestamp(prev)
        if dp > d0:
            continue
        pos = int(idx.searchsorted(dp))
        if pos < len(idx) and idx[pos] == dp:
            if (i0 - pos) <= DEDUP_TRADING_DAYS:
                return True
        else:
            # Fallback hvis eldre startdato ligger før prisindeksen eller på en ikke-handelsdag
            n_between = int(((idx > dp) & (idx <= d0)).sum())
            if n_between <= DEDUP_TRADING_DAYS and (d0 - dp).days <= 35:
                return True
    return False


def _load_categories_index(cat_path: Path) -> tuple[set[str], dict[str, list[dict[str, str]]], dict[str, list[dict[str, str]]]]:
    rows = _read_csv_dicts(cat_path)
    cat_dates: set[str] = set()
    by_ticker: dict[str, list[dict[str, str]]] = {}
    by_date: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        d = (r.get("date") or "").strip()
        t = (r.get("ticker") or "").strip()
        if not d or not t:
            continue
        cat_dates.add(d)
        by_ticker.setdefault(t, []).append(r)
        by_date.setdefault(d, []).append(r)
    return cat_dates, by_ticker, by_date


def _check_fanget(
    ticker: str,
    startdato: str,
    window_start: str,
    cat_dates: set[str],
    cat_by_ticker: dict[str, list[dict[str, str]]],
) -> tuple[str, str]:
    """Leser kun fra logs/categories.csv. Mangler dag 0-snapshotet -> ukjent_hull."""
    if startdato not in cat_dates:
        return "ukjent_hull", "categories.csv_mangler_dato"
    hits = [
        r for r in cat_by_ticker.get(ticker, [])
        if window_start <= (r.get("date") or "") <= startdato
    ]
    if not hits:
        return "nei", "categories.csv"
    hits.sort(key=lambda r: r.get("date", ""))
    last = hits[-1]
    types = (last.get("types") or "").strip()
    cat = (last.get("category") or "").strip()
    detail = types or cat or "registrert"
    return "ja", f"categories.csv:{last.get('date', '')}:{detail}"


def _load_us_earnings_events(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in _read_csv_dicts(path):
        t = (r.get("ticker") or "").strip()
        if not t:
            continue
        for col in ("earn_date_1", "earn_date_2"):
            d = (r.get(col) or "").strip()[:10]
            if len(d) == 10:
                out.setdefault(t, []).append(d)
    return {k: sorted(set(v)) for k, v in out.items()}


def _load_learn_raw_events(path: Path) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for r in _read_csv_dicts(path):
        t = (r.get("ticker") or "").strip()
        d = (r.get("date") or "").strip()[:10]
        types = (r.get("types") or "").strip()
        if t and len(d) == 10 and types:
            out.setdefault(t, []).append((d, types))
    return out


def _detect_utloser(
    ticker: str,
    startdato: str,
    sluttdato: str,
    cat_by_ticker: dict[str, list[dict[str, str]]],
    us_earn: dict[str, list[str]],
    learn_raw: dict[str, list[tuple[str, str]]],
) -> tuple[str, str, str]:
    """Automatisk utløser kun når egne logger har hendelse i [startdato - 5d, sluttdato]."""
    win_start = (date.fromisoformat(startdato) - timedelta(days=TRIGGER_PRE_CALENDAR_DAYS)).isoformat()
    win_end = sluttdato

    # 1. Kontrakt eller kvartalstall i logs/categories.csv
    cat_hits = sorted(
        (r for r in cat_by_ticker.get(ticker, []) if win_start <= (r.get("date") or "") <= win_end),
        key=lambda r: r.get("date", ""),
    )
    for r in cat_hits:
        tset = {x.strip() for x in (r.get("types") or "").split("|") if x.strip()}
        if tset & {"ose_contract", "gov_contract"}:
            return "kontrakt", "logs/categories.csv", r["date"]
        if tset & {"pead", "pead_tt"}:
            return "kvartalstall", "logs/categories.csv", r["date"]

    # 2. Kvartalstall fra scripts/us_earnings/us30_yahoo_dates_log.csv
    for ed in us_earn.get(ticker, []):
        if win_start <= ed <= win_end:
            return "kvartalstall", "scripts/us_earnings/us30_yahoo_dates_log.csv", ed

    # 3. Kontrakt / kvartalstall / innside i logs/learn_raw.csv
    lr_hits = sorted(
        (x for x in learn_raw.get(ticker, []) if win_start <= x[0] <= win_end),
        key=lambda x: x[0],
    )
    for d, types in lr_hits:
        tset = {x.strip() for x in types.split("|") if x.strip()}
        if tset & {"ose_contract", "gov_contract"}:
            return "kontrakt", "logs/learn_raw.csv", d
        if tset & {"pead", "pead_tt"}:
            return "kvartalstall", "logs/learn_raw.csv", d
        if any("insider" in x for x in tset):
            return "innside", "logs/learn_raw.csv", d

    return "ukjent", "", ""


def build_grunnrate_rows(
    dates_by_market: dict[str, set[str]],
    universes: dict[str, list[str]],
    cat_dates: set[str],
    cat_by_date: dict[str, list[dict[str, str]]],
    existing_keys: set[tuple[str, str, str]],
) -> list[dict]:
    """Bygger nye rader for logs/spor_grunnrate.csv for hver (dato, marked) som har snapshot i categories.csv."""
    new_rows: list[dict] = []
    for marked, dates in sorted(dates_by_market.items()):
        univ = set(universes.get(marked, []))
        n_univ = len(univ)
        if n_univ == 0:
            continue
        for d in sorted(dates):
            if d not in cat_dates:
                continue
            day_rows = [r for r in cat_by_date.get(d, []) if (r.get("ticker") or "").strip() in univ]
            by_spor: dict[str, set[str]] = {"alle_kategorier": set()}
            for r in day_rows:
                t = r["ticker"].strip()
                by_spor["alle_kategorier"].add(t)
                for sp in (r.get("types") or "").split("|"):
                    sp = sp.strip()
                    if sp:
                        by_spor.setdefault(sp, set()).add(t)
            for spor, tickers_set in sorted(by_spor.items()):
                key = (d, marked, spor)
                if key in existing_keys:
                    continue
                new_rows.append({
                    "dato": d,
                    "marked": marked,
                    "spor": spor,
                    "n_univers": n_univ,
                    "n_med_spor": len(tickers_set),
                })
                existing_keys.add(key)
    return new_rows


def run(
    prices_oslo: dict[str, pd.DataFrame] | None = None,
    prices_us: dict[str, pd.DataFrame] | None = None,
    oslo_universe: list[str] | None = None,
    us_universe: list[str] | None = None,
    as_of: str | None = None,
    etterfylt: bool = False,
    store_path: Path = STORE_LOG,
    grunnrate_path: Path = GRUNNRATE_LOG,
    categories_path: Path = CATEGORIES_LOG,
    learn_raw_path: Path = LEARN_RAW_LOG,
    us_earn_path: Path = US_EARN_LOG,
    dq_path: Path = DQ_FLAGS,
    now_utc: str | None = None,
) -> dict:
    """Kjører DEL A. Ved unntak skrives ingen rader og feilen logges i logs/dq_flags.jsonl."""
    try:
        _ensure_csv(store_path, STORE_COLS)
        _ensure_csv(grunnrate_path, GRUNNRATE_COLS)

        oslo_u = list(oslo_universe) if oslo_universe is not None else load_oslo_universe()
        us_u = list(us_universe) if us_universe is not None else load_us_universe()

        if prices_oslo is None:
            prices_oslo = download_prices(oslo_u) if oslo_u else {}
        if prices_us is None:
            prices_us = download_prices(us_u) if us_u else {}

        cat_dates, cat_by_ticker, cat_by_date = _load_categories_index(categories_path)
        us_earn = _load_us_earnings_events(us_earn_path)
        learn_raw = _load_learn_raw_events(learn_raw_path)

        existing_store = _read_csv_dicts(store_path)
        existing_starts: dict[tuple[str, str], list[str]] = {}
        for r in existing_store:
            k = ((r.get("ticker") or "").strip(), (r.get("marked") or "").strip())
            sd = (r.get("startdato") or "").strip()
            if k[0] and k[1] and sd:
                existing_starts.setdefault(k, []).append(sd)

        existing_grunnrate = {
            ((r.get("dato") or "").strip(), (r.get("marked") or "").strip(), (r.get("spor") or "").strip())
            for r in _read_csv_dicts(grunnrate_path)
        }

        reg_time = now_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        as_of_ts = pd.Timestamp(as_of) if as_of else None

        new_moves: list[dict] = []
        grunnrate_dates: dict[str, set[str]] = {"Oslo": set(), "USA": set()}

        market_specs = [
            ("Oslo", "NOK", oslo_u, prices_oslo),
            ("USA", "USD", us_u, prices_us),
        ]

        for marked, valuta, univ, pmap in market_specs:
            for ticker in univ:
                df = pmap.get(ticker)
                if df is None or df.empty or "Close" not in df.columns:
                    continue
                df = df.dropna(subset=["Close"]).sort_index()
                if as_of_ts is not None:
                    df = df[df.index <= as_of_ts]
                if len(df) <= LOOKBACK_DAYS:
                    continue

                i_end = len(df) - 1
                i0 = i_end - LOOKBACK_DAYS
                c_start = float(df["Close"].iloc[i0])
                c_end = float(df["Close"].iloc[i_end])
                if c_start <= 0 or np.isnan(c_start) or np.isnan(c_end):
                    continue

                startdato = pd.Timestamp(df.index[i0]).date().isoformat()
                sluttdato = pd.Timestamp(df.index[i_end]).date().isoformat()
                grunnrate_dates[marked].add(startdato)

                ratio = c_end / c_start
                if ratio <= MOVE_RATIO:
                    continue

                if _is_deduped(ticker, marked, startdato, df.index, i0, existing_starts):
                    continue

                i_pre = max(0, i0 - LOOKBACK_DAYS)
                window_start = pd.Timestamp(df.index[i_pre]).date().isoformat()
                fanget, fanget_kilde = _check_fanget(ticker, startdato, window_start, cat_dates, cat_by_ticker)

                flags: list[str] = []
                if _has_zero_vol_spike(df, i0, i_end):
                    flags.append("mulig_datafeil")
                if etterfylt:
                    flags.append("etterfylt")
                if flags:
                    fanget_kilde = "|".join([x for x in [fanget_kilde, *flags] if x])

                utloser, utloser_kilde, utloser_dato = _detect_utloser(
                    ticker, startdato, sluttdato, cat_by_ticker, us_earn, learn_raw
                )
                snitt_oms = _avg_turnover_20d_before(df, i0)

                row = {
                    "ticker": ticker,
                    "marked": marked,
                    "startdato": startdato,
                    "sluttdato": sluttdato,
                    "oppgang_pct": f"{(ratio - 1.0) * 100.0:.2f}",
                    "fanget": fanget,
                    "fanget_kilde": fanget_kilde,
                    "utloser": utloser,
                    "utloser_kilde": utloser_kilde,
                    "utloser_dato": utloser_dato,
                    "registrert_tid": reg_time,
                    "snitt_omsetning_20d": snitt_oms,
                    "valuta": valuta,
                }
                new_moves.append(row)
                existing_starts.setdefault((ticker, marked), []).append(startdato)

        new_grunnrate = build_grunnrate_rows(
            grunnrate_dates,
            {"Oslo": oslo_u, "USA": us_u},
            cat_dates,
            cat_by_date,
            existing_grunnrate,
        )

        # Skriv først etter at alt er beregnet uten feil
        _append_csv_rows(store_path, STORE_COLS, new_moves)
        _append_csv_rows(grunnrate_path, GRUNNRATE_COLS, new_grunnrate)

        return {
            "ok": True,
            "new_moves": len(new_moves),
            "new_grunnrate": len(new_grunnrate),
            "oslo_checked": len(prices_oslo),
            "us_checked": len(prices_us),
        }
    except Exception as exc:
        log.exception("store_bevegelser feilet – ingen rader skrevet")
        log_dq_error(f"{type(exc).__name__}: {exc}", kind="store_bevegelser_error", dq_path=dq_path)
        return {"ok": False, "error": str(exc), "new_moves": 0, "new_grunnrate": 0}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Nattlig logg av store 20-dagers bevegelser (DEL A)")
    ap.add_argument("--as-of", default=None, help="Kjør per dato YYYY-MM-DD (bruker eksakt price_date)")
    ap.add_argument("--etterfylt", action="store_true", help="Merk nye rader som etterfylt")
    args = ap.parse_args(argv)
    res = run(as_of=args.as_of, etterfylt=args.etterfylt)
    print(f"store_bevegelser: {res}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
