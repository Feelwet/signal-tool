"""Spådomslogg (AnalBot CLEAR 29.12): nye aksjer på kandidatlista.

logs/spaadom.csv (append-only, raden endres aldri):
  dato,ticker,marked,kategori,p,indeks,entry_close,price_date
  dato = opptaksdag = dato i logs/list_members.csv der tickeren står, men ikke på forrige loggede listedato.
  Bare listedatoer etter START (siste listedato da loggen ble innført) gir nye rader; historikken fylles ikke inn.
  kategori og entry_close/price_date leses fra logs/categories.csv slik den er lagret for opptaksdagen.
  entry_close = lagret kurs bare når price_date er opptaksdagen (sluttkurs på opptaksdagen); ellers tom.
  p = kategoriens dokumenterte grunnrate for «slår indeks over 20 handelsdager etter 0,4 % kostnad».
  Ingen slik grunnrate per kategori er dokumentert (se GRUNNRATE), så p skrives tomt. Tall diktes ikke.

logs/spaadom_utfall.csv (egen append-only fil; hovedfila røres ikke):
  ticker,opptaksdato,utfall,meravkastning_netto,sluttdato
  Når 20 handelsdager er gått etter price_date: meravkastning_netto = aksjeavkastning − indeksavkastning − 0,4 %,
  utfall = 1 hvis meravkastning_netto > 0, ellers 0. Kurser: Yahoo daglig Close, auto_adjust=True, samme serie for
  inngang og utgang. Mangler kurs, skrives ingen utfallsrad (prøves igjen neste kjøring).

Feil: ingen rader skrives, og feilen logges i logs/dq_flags.jsonl.
"""
from __future__ import annotations

import csv
import logging
from datetime import date
from pathlib import Path

from .config import LOGS
from .store_bevegelser import DQ_FLAGS, log_dq_error

log = logging.getLogger(__name__)

SPAADOM = LOGS / "spaadom.csv"
UTFALL = LOGS / "spaadom_utfall.csv"
MEMBERS = LOGS / "list_members.csv"
CATEGORIES = LOGS / "categories.csv"

S_COLS = ["dato", "ticker", "marked", "kategori", "p", "indeks", "entry_close", "price_date"]
U_COLS = ["ticker", "opptaksdato", "utfall", "meravkastning_netto", "sluttdato"]

START = "2026-12-29"          # siste listedato ved innføring; bare senere listedatoer gir nye spådomsrader
HORIZON = 20                  # handelsdager
COST = 0.004                  # 0,4 % rundtur

# Dokumentert grunnrate per kategori for «slår indeks over 20 handelsdager etter 0,4 % kostnad»: ikke funnet.
# reports/backtest_categories.md og signaltool/backtest/base_rates.py er brutto (før kurtasje) og per signaltype/hendelse.
# data/cache/regeltest/*_cat.csv har kostnad 0,2 % (USA) / 0,5 % (Oslo), ikke 0,4 %, og er ikke en dokumentert grunnrate.
GRUNNRATE: dict[str, float] = {}


def market_of(ticker: str) -> tuple[str, str]:
    if ticker.endswith(".OL"):
        return "Oslo", "OSEBX"
    if "." not in ticker:
        return "USA", "SPY"
    suffix = ticker[ticker.rfind(".") + 1:]
    return suffix, ""          # andre børser: ingen definert indeks i spesifikasjonen


INDEX_TICKER = {"SPY": "SPY", "OSEBX": "OSEBX.OL"}


def _read(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _ensure(path: Path, cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerow(cols)


def _append(path: Path, cols: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    _ensure(path, cols)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def new_entries(members: list[dict[str, str]], start: str = START) -> list[tuple[str, str]]:
    by: dict[str, set[str]] = {}
    for r in members:
        d, t = (r.get("date") or "").strip(), (r.get("ticker") or "").strip()
        if d and t:
            by.setdefault(d, set()).add(t)
    dates = sorted(by)
    out = []
    for prev, d in zip(dates, dates[1:]):
        if d <= start:
            continue
        for t in sorted(by[d] - by[prev]):
            out.append((d, t))
    return out


def build_rows(entries, categories: list[dict[str, str]], existing: set[tuple[str, str]]) -> list[dict]:
    cat = {((r.get("date") or "").strip(), (r.get("ticker") or "").strip()): r for r in categories}
    rows = []
    for d, t in entries:
        if (d, t) in existing:
            continue
        c = cat.get((d, t)) or {}
        marked, indeks = market_of(t)
        kategori = (c.get("category") or "").strip()
        price_date = (c.get("price_date") or "").strip()
        price = (c.get("price") or "").strip()
        entry = price if price and price_date == d else ""
        p = GRUNNRATE.get(kategori, "")
        rows.append({"dato": d, "ticker": t, "marked": marked, "kategori": kategori,
                     "p": "" if p == "" else p, "indeks": indeks,
                     "entry_close": entry, "price_date": price_date if entry else ""})
        existing.add((d, t))
    return rows


def download_closes(tickers: list[str]) -> dict[str, "object"]:
    import pandas as pd
    from . import http as _http
    out = {}
    tickers = sorted(set(tickers))
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        d = _http.yf_download(chunk, period="6mo", progress=False, auto_adjust=True, group_by="ticker", threads=True)
        if d is None or len(d) == 0:
            continue
        for t in chunk:
            try:
                s = d["Close"] if len(chunk) == 1 and not isinstance(d.columns, pd.MultiIndex) else d[t]["Close"]
            except KeyError:
                continue
            s = s.dropna()
            if len(s):
                s.index = pd.to_datetime(s.index).tz_localize(None)
                out[t] = s.sort_index()
    return out


def build_outcomes(preds: list[dict[str, str]], done: set[tuple[str, str]], closes: dict) -> list[dict]:
    import pandas as pd
    rows = []
    for r in preds:
        t, d0 = (r.get("ticker") or "").strip(), (r.get("dato") or "").strip()
        pdte, idx_name = (r.get("price_date") or "").strip(), (r.get("indeks") or "").strip()
        if not t or not d0 or not pdte or idx_name not in INDEX_TICKER or (t, d0) in done:
            continue
        s, b = closes.get(t), closes.get(INDEX_TICKER[idx_name])
        if s is None or b is None:
            continue
        ts = pd.Timestamp(pdte)
        if ts not in s.index or ts not in b.index:
            continue
        later = s.index[s.index > ts]
        if len(later) < HORIZON:
            continue
        end = later[HORIZON - 1]
        if end not in b.index:
            continue
        rs = float(s.loc[end]) / float(s.loc[ts]) - 1
        rb = float(b.loc[end]) / float(b.loc[ts]) - 1
        net = rs - rb - COST
        rows.append({"ticker": t, "opptaksdato": d0, "utfall": 1 if net > 0 else 0,
                     "meravkastning_netto": f"{net:.6f}", "sluttdato": pd.Timestamp(end).date().isoformat()})
        done.add((t, d0))
    return rows


def run(
    members_path: Path = MEMBERS,
    categories_path: Path = CATEGORIES,
    spaadom_path: Path = SPAADOM,
    utfall_path: Path = UTFALL,
    dq_path: Path = DQ_FLAGS,
    closes: dict | None = None,
    start: str = START,
) -> dict:
    try:
        _ensure(spaadom_path, S_COLS)
        _ensure(utfall_path, U_COLS)
        preds = _read(spaadom_path)
        existing = {((r.get("dato") or "").strip(), (r.get("ticker") or "").strip()) for r in preds}
        entries = new_entries(_read(members_path), start)
        new_rows = build_rows(entries, _read(categories_path), existing)

        all_preds = preds + new_rows
        done = {((r.get("ticker") or "").strip(), (r.get("opptaksdato") or "").strip()) for r in _read(utfall_path)}
        pending = [r for r in all_preds if (r.get("price_date") or "").strip()
                   and (r.get("indeks") or "") in INDEX_TICKER
                   and ((r.get("ticker") or "").strip(), (r.get("dato") or "").strip()) not in done]
        if closes is None and pending:
            need = [r["ticker"] for r in pending] + [INDEX_TICKER[r["indeks"]] for r in pending]
            closes = download_closes(need)
        outcomes = build_outcomes(pending, done, closes or {})

        _append(spaadom_path, S_COLS, new_rows)
        _append(utfall_path, U_COLS, outcomes)
        return {"ok": True, "new_spaadom": len(new_rows), "new_utfall": len(outcomes), "p_dokumentert": bool(GRUNNRATE)}
    except Exception as exc:
        log.exception("spaadom feilet – ingen rader skrevet")
        log_dq_error(f"{type(exc).__name__}: {exc}", kind="spaadom_error", dq_path=dq_path)
        return {"ok": False, "error": str(exc), "new_spaadom": 0, "new_utfall": 0}


def main() -> int:
    res = run()
    print(f"spaadom: {res}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
