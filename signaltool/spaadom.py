"""Spådomslogg (AnalBot CLEAR 29.12): nye aksjer på kandidatlista.

logs/spaadom.csv (append-only, raden endres aldri):
  dato,ticker,marked,kategori,p,indeks,entry_close,price_date,p_versjon,p_kilde
  dato = opptaksdag = dato i logs/list_members.csv der tickeren står, men ikke på forrige loggede listedato.
  Bare listedatoer etter START (siste listedato da loggen ble innført) gir nye rader; historikken fylles ikke inn.
  kategori og entry_close/price_date leses fra logs/categories.csv slik den er lagret for opptaksdagen.
  entry_close = lagret kurs bare når price_date er opptaksdagen (sluttkurs på opptaksdagen); ellers tom.
  p = kategoriens grunnrate for «slår indeks over 20 handelsdager etter 0,4 % kostnad», fra P_TABLE[P_VERSION].
  AnalBot CLEAR 29.12: p_v1 = 0,50 for hold, watch og tema. Andre kategorier: p tom.
  Ny versjon = nye rader med ny p_versjon; gamle rader endres aldri.

logs/spaadom_utfall.csv (egen append-only fil; hovedfila røres ikke):
  ticker,opptaksdato,utfall,meravkastning_netto,sluttdato,grunn
  Når 20 handelsdager er gått etter price_date: meravkastning_netto = aksjeavkastning − indeksavkastning − 0,4 %,
  utfall = 1 hvis meravkastning_netto > 0, ellers 0.
  Kurser tas BARE fra egne loggede sluttkurser, aldri ny nedlasting:
    aksjer og SPY: logs/price_log_times.csv (price_date, price), utfylt av logs/price_source.csv og logs/categories.csv
    OSEBX: logs/portfolio_closes.csv og logs/portfolio_closes_backfill.csv (ticker OSEBX.OL, price_date, close)
  Mangler logget kurs for aksjen eller indeksen på price_date eller sluttdato: utfall, meravkastning_netto og sluttdato
  skrives, men utfall og meravkastning_netto er tomme og grunn = mangler_logget_kurs. Sluttdato = 20. åpne børsdag
  etter price_date etter signaltool.handelskalender.

Feil: ingen rader skrives, og feilen logges i logs/dq_flags.jsonl.
"""
from __future__ import annotations

import csv
import logging
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType

from .config import LOGS
from .store_bevegelser import DQ_FLAGS, log_dq_error
from . import handelskalender as HK

log = logging.getLogger(__name__)

SPAADOM = LOGS / "spaadom.csv"
UTFALL = LOGS / "spaadom_utfall.csv"
MEMBERS = LOGS / "list_members.csv"
CATEGORIES = LOGS / "categories.csv"
PRICE_TIMES = LOGS / "price_log_times.csv"
PRICE_SOURCE = LOGS / "price_source.csv"
PORT_CLOSES = LOGS / "portfolio_closes.csv"
PORT_CLOSES_BACKFILL = LOGS / "portfolio_closes_backfill.csv"

S_COLS = ["dato", "ticker", "marked", "kategori", "p", "indeks", "entry_close", "price_date", "p_versjon", "p_kilde"]
U_COLS = ["ticker", "opptaksdato", "utfall", "meravkastning_netto", "sluttdato", "grunn"]

START = "2026-12-29"          # siste listedato ved innføring; bare senere listedatoer gir nye spådomsrader
HORIZON = 20                  # handelsdager
COST = 0.004                  # 0,4 % rundtur
MISSING = "mangler_logget_kurs"

# Versjonert p-tabell (AnalBot CLEAR 29.12). Ny versjon legges til som ny nøkkel; eksisterende versjoner endres ikke.
P_VERSION = "p_v1"
P_KILDE = "logg 27.09–29.12, ingen kategori signifikant ≠ 0,5"
P_TABLE = MappingProxyType({
    "p_v1": MappingProxyType({"hold": 0.50, "watch": 0.50, "tema": 0.50}),
})


def p_for(category: str, version: str = P_VERSION) -> str:
    v = P_TABLE.get(version, {}).get((category or "").strip())
    return "" if v is None else f"{v:.2f}"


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
        rows.append({"dato": d, "ticker": t, "marked": marked, "kategori": kategori,
                     "p": p_for(kategori), "indeks": indeks,
                     "entry_close": entry, "price_date": price_date if entry else "",
                     "p_versjon": P_VERSION, "p_kilde": P_KILDE})
        existing.add((d, t))
    return rows


def _num(x) -> float | None:
    try:
        v = float(str(x).strip())
    except (TypeError, ValueError):
        return None
    return v if v == v and v > 0 else None


def load_logged_closes(
    price_times: Path = PRICE_TIMES,
    price_source: Path = PRICE_SOURCE,
    categories: Path = CATEGORIES,
    port_closes: Path = PORT_CLOSES,
    port_backfill: Path = PORT_CLOSES_BACKFILL,
) -> dict[tuple[str, str], float]:
    """{(ticker, price_date): sluttkurs} fra egne logger. Første kilde vinner; senere kilder fyller bare hull."""
    out: dict[tuple[str, str], float] = {}

    def add(ticker, price_date, value):
        t, d, v = (ticker or "").strip(), (price_date or "").strip()[:10], _num(value)
        if t and len(d) == 10 and v is not None and (t, d) not in out:
            out[(t, d)] = v

    for r in _read(price_times):
        add(r.get("ticker"), r.get("price_date"), r.get("price"))
    for r in _read(price_source):
        add(r.get("ticker"), r.get("price_date"), r.get("close"))
    for r in _read(categories):
        add(r.get("ticker"), r.get("price_date"), r.get("price"))
    for path in (port_closes, port_backfill):
        for r in _read(path):
            if (r.get("ticker") or "").strip() == "OSEBX.OL":
                add("OSEBX.OL", r.get("price_date"), r.get("close"))
    return out


def nth_open_after(ticker: str, d: str, n: int) -> str:
    ex = HK.exchange(ticker)
    x = date.fromisoformat(d)
    k = 0
    while k < n:
        x += timedelta(days=1)
        if HK.open_day(ex, x.isoformat()):
            k += 1
    return x.isoformat()


def build_outcomes(preds, done: set[tuple[str, str]], logged: dict[tuple[str, str], float], today: str) -> list[dict]:
    rows = []
    for r in preds:
        t, d0 = (r.get("ticker") or "").strip(), (r.get("dato") or "").strip()
        pdte, idx_name = (r.get("price_date") or "").strip(), (r.get("indeks") or "").strip()
        if not t or not d0 or (t, d0) in done or idx_name not in INDEX_TICKER:
            continue
        base = pdte or d0
        end = nth_open_after(t, base, HORIZON)
        if end >= today:
            continue                      # 20 handelsdager er ikke gått
        idx_t = INDEX_TICKER[idx_name]
        s0 = logged.get((t, pdte)) if pdte else None
        s1 = logged.get((t, end))
        b0 = logged.get((idx_t, pdte)) if pdte else None
        b1 = logged.get((idx_t, end))
        if None in (s0, s1, b0, b1):
            rows.append({"ticker": t, "opptaksdato": d0, "utfall": "", "meravkastning_netto": "",
                         "sluttdato": end, "grunn": MISSING})
        else:
            net = (s1 / s0 - 1) - (b1 / b0 - 1) - COST
            rows.append({"ticker": t, "opptaksdato": d0, "utfall": 1 if net > 0 else 0,
                         "meravkastning_netto": f"{net:.6f}", "sluttdato": end, "grunn": ""})
        done.add((t, d0))
    return rows


def run(
    members_path: Path = MEMBERS,
    categories_path: Path = CATEGORIES,
    spaadom_path: Path = SPAADOM,
    utfall_path: Path = UTFALL,
    dq_path: Path = DQ_FLAGS,
    logged: dict | None = None,
    start: str = START,
    today: str | None = None,
    price_times: Path = PRICE_TIMES,
    price_source: Path = PRICE_SOURCE,
    port_closes: Path = PORT_CLOSES,
    port_backfill: Path = PORT_CLOSES_BACKFILL,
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
        if logged is None:
            logged = load_logged_closes(price_times, price_source, categories_path, port_closes, port_backfill)
        outcomes = build_outcomes(all_preds, done, logged, today or date.today().isoformat())

        _append(spaadom_path, S_COLS, new_rows)
        _append(utfall_path, U_COLS, outcomes)
        return {"ok": True, "new_spaadom": len(new_rows), "new_utfall": len(outcomes), "p_versjon": P_VERSION}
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
