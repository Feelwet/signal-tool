#!/usr/bin/env python3
"""Backfill av manglende daglige sluttkurser til logs/portfolio_closes_backfill.csv (egen fil; eksisterende closes-rader endres ikke).

Kilde: Yahoo Finance via yfinance (daglige barer, auto_adjust=False), hentet 2026-12-07. Krever nett – kjøres bare for å fylle hull; resultatet
ligger i repoet, og scripts/recompute_nav.py og testene bruker bare den lagrede filen (uten nett).

Hva som fylles (bare kurser som mangler i logs/portfolio_closes.csv for price_date == raddato):
  - åpne posisjoner i bok hoy_risiko_v1 og kontroll_tilfeldig_v1 per eksisterende hverdagsrad i NAV-loggene
  - referanseindeksene OSEBX.OL og ^GSPC for hver hverdag fra 2026-10-29
Regler (ingen dikting):
  - Yahoo har lukket bar for datoen            -> source = yahoo_backfill_0712, ref_date = datoen
  - børsen stengt (signaltool/handelskalender)  -> source = market_closed, close = forrige åpne dags sluttkurs, ref_date = den dagen
                                                    (bare når den finnes; NYSE var stengt 26.11.2026 (Thanksgiving), Oslo var åpen)
  - ellers (børsen åpen, ingen bar)             -> ingen rad. Datoen får tom nav og FLAG i logs/portfolio_nav_flags.csv
  - dagens bar før børsen har stengt (+30 min)  -> ingen rad (closedbars.ok): venter
Idempotent: eksisterende (ticker, price_date) i backfill-filen røres ikke.
"""
from __future__ import annotations

import csv
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from signaltool import closedbars as CB  # noqa: E402
from signaltool import handelskalender as HK  # noqa: E402
from signaltool import portfolio as P  # noqa: E402

LOGS = ROOT / "logs"
OUT = LOGS / P.BACKFILL
START = "2026-10-29"
BENCH = (("OSEBX.OL", "OSEBX.OL"), ("^GSPC", "SPY"))     # (symbol, proxy for stengetid i closedbars)
BOOKS = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1"), ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1"))
SRC = "yahoo_backfill_0712"


def weekdays(d0: str, d1: str):
    x = date.fromisoformat(d0)
    while x.isoformat() <= d1:
        if x.weekday() < 5:
            yield x.isoformat()
        x += timedelta(days=1)


def needed(prim: dict, corr: dict, now: datetime):
    """[(D, ticker, proxy)] som mangler: åpne posisjoner per hverdagsrad + indekser per hverdag."""
    out = []
    last_day = date.today().isoformat()
    for _book, stem in BOOKS:
        trades = P._read(LOGS / f"{stem}_trades.csv")
        for r in P._read(LOGS / f"{stem}_nav.csv"):
            D = r["date"]
            if D < START or HK.is_weekend(D) or D > last_day:
                continue
            for t in P.state(P.fills_to(trades, D), corr)["open"]:
                if D not in prim.get(t, {}):      # fysisk rad finnes ikke (også market_closed skrives som egen rad)
                    out.append((D, t, t))
    for D in weekdays(START, last_day):
        for sym, proxy in BENCH:
            if D not in prim.get(sym, {}):
                out.append((D, sym, proxy))
    return sorted(set(out))


def main() -> int:
    import yfinance as yf
    now = datetime.now(timezone.utc)
    prim = P.close_map(LOGS / "portfolio_closes.csv", backfill=False)
    corr = P.load_corrections(LOGS / "portfolio_corrections.csv")
    have = {(r["ticker"], r["price_date"]) for r in P._read(OUT)}
    need = [x for x in needed(prim, corr, now) if (x[1], x[0]) not in have]
    if not need:
        print("Ingenting å fylle.")
        return 0
    tickers = sorted({t for _, t, _ in need} | {s for s, _ in BENCH})
    d0 = (date.fromisoformat(START) - timedelta(days=8)).isoformat()
    d1 = (date.today() + timedelta(days=2)).isoformat()
    raw = yf.download(tickers, start=d0, end=d1, progress=False, auto_adjust=False)["Close"]
    ser = {t: {str(i)[:10]: float(v) for i, v in raw[t].dropna().items()} for t in tickers if t in raw}
    # kryssjekk: eksisterende closes-rader mot Yahoo (samme datoer)
    diffs = []
    for t, m in prim.items():
        for d, c in m.items():
            y = (ser.get(t) or {}).get(d)
            if y and d >= START and abs(y / c - 1) > 0.001:
                diffs.append((t, d, c, y))
    print(f"Kryssjekk eksisterende closes mot Yahoo (>0,1 %): {len(diffs)} avvik")
    for x in diffs[:25]:
        print("  avvik:", x)
    rows, flags = [], []
    for D, t, proxy in need:
        y = ser.get(t, {}).get(D)
        ex = HK.exchange(t)
        reason = HK.closed_reason(ex, D)
        if y is not None and CB.ok(proxy, D, now) and not reason:
            rows.append({"date": D, "ticker": t, "close": repr(y), "price_date": D, "source": SRC, "ref_date": D})
        elif reason:
            pd_ = HK.prev_open_day(ex, D)
            c = prim.get(t, {}).get(pd_) or ser.get(t, {}).get(pd_)
            if c is not None and y is None:
                rows.append({"date": D, "ticker": t, "close": repr(c), "price_date": D, "source": "market_closed", "ref_date": pd_})
            else:
                flags.append((D, t, "FLAG: børsen stengt, men forrige dags kurs mangler" if c is None else "FLAG: kalender mot Yahoo-bar"))
        elif not CB.ok(proxy, D, now):
            flags.append((D, t, "venter: dagens bar ikke lukket"))
        else:
            flags.append((D, t, "FLAG: ingen Yahoo-bar, børsen åpen"))
    P._append(OUT, P.BF_COLS, sorted(rows, key=lambda r: (r["price_date"], r["ticker"])))
    n_y = sum(1 for r in rows if r["source"] == SRC)
    n_c = sum(1 for r in rows if r["source"] == "market_closed")
    print(f"Skrev {len(rows)} rader til {OUT.relative_to(ROOT)}: {n_y} yahoo_backfill_0712, {n_c} market_closed")
    for D, t, why in flags:
        print(f"  {D} {t}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
