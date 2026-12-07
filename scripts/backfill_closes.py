#!/usr/bin/env python3
"""Backfill av daglige sluttkurser til logs/portfolio_closes_backfill.csv (egen fil; eksisterende rader i portfolio_closes.csv endres ikke).

Kilde: Yahoo Finance via yfinance (daglige barer, auto_adjust=False). Krever nett – kjøres bare for å fylle hull; resultatet ligger i
repoet, og scripts/recompute_nav.py og testene bruker bare de lagrede filene (uten nett).

Hva som fylles (bare kurser som mangler i logs/portfolio_closes.csv for price_date == raddato):
  - åpne posisjoner i hoy_risiko_v1 og kontroll_tilfeldig_v1 per NAV-rad og per utledet dag (portfolio.DERIVE_DAYS, uten kjøring)
  - referanseindeksene OSEBX.OL og ^GSPC for hver hverdag fra 2026-10-29
  - USDNOK (NOK=X) sluttkurs for hver ferdige hverdag fra 2026-10-29 (usdnok på NAV-radene; dagens bar teller ikke)
Regler (ingen dikting):
  - Yahoo har lukket bar for datoen            -> source = yahoo_backfill_0712, ref_date = datoen
  - børsen stengt (signaltool/handelskalender)  -> source = market_closed, close = forrige åpne dags sluttkurs, ref_date = den dagen
                                                    (bare når den finnes; NYSE var stengt 26.11.2026 (Thanksgiving), Oslo var åpen)
  - ellers (børsen åpen, ingen bar)             -> ingen rad. Datoen får tom nav og FLAG i logs/portfolio_nav_flags.csv
  - dagens bar før børsen har stengt (+30 min)  -> ingen rad (closedbars.ok): venter
Erstatning av intradag-kurser (07.12): eksisterende closes-rader (price_date ≥ 29.10) som avviker mer enn 0,1 % fra Yahoos lukkede
sluttkurs for samme dato får en erstatningsrad i backfill-filen (source = yahoo_close_0712, `replaces` = gammel kurs). Originalen
står uendret i portfolio_closes.csv og i logs/archive/portfolio_closes_intradag_v0_0712.csv. close_map() lar bare disse radene
overstyre en eksisterende kurs. Fills røres ikke.
Hopp: dagsbevegelse ≥ 40 % i en backfill-/erstatningskurs skrives ut som FLAG (ingen slik funnet 07.12, KOG.OL maks +13,0 % 29.10).
Idempotent: eksisterende (ticker, price_date, source) i backfill-filen røres ikke.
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
ARCH = LOGS / "archive" / "portfolio_closes_intradag_v0_0712.csv"
ARCH_COLS = ["date", "ticker", "close_v0", "price_date", "source_v0", "yahoo_close", "diff_pct", "replaced_by"]
START = "2026-10-29"
BENCH = (("OSEBX.OL", "OSEBX.OL"), ("^GSPC", "SPY"))     # (symbol, proxy for stengetid i closedbars)
BOOKS = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1"), ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1"))
SRC = "yahoo_backfill_0712"
REPLACE_SRC = P.REPLACE_SRC
REPLACE_TOL = 0.001
JUMP = 0.40


def weekdays(d0: str, d1: str):
    x = date.fromisoformat(d0)
    while x.isoformat() <= d1:
        if x.weekday() < 5:
            yield x.isoformat()
        x += timedelta(days=1)


def needed(prim: dict, corr: dict, now: datetime):
    """[(D, ticker, proxy)] som mangler: åpne posisjoner per NAV-rad/utledet dag, indekser per hverdag, NOK=X per ferdig hverdag."""
    out = []
    last_day = date.today().isoformat()
    for _book, stem in BOOKS:
        trades = P._read(LOGS / f"{stem}_trades.csv")
        days = {r["date"] for r in P._read(LOGS / f"{stem}_nav.csv")} | set(P.DERIVE_DAYS)
        for D in sorted(days):
            if D < START or HK.is_weekend(D) or D > last_day:
                continue
            for t in P.state(P.fills_to(trades, D), corr)["open"]:
                if D not in prim.get(t, {}):      # fysisk rad finnes ikke (også market_closed skrives som egen rad)
                    out.append((D, t, t))
    for D in weekdays(START, last_day):
        for sym, proxy in BENCH:
            if D not in prim.get(sym, {}):
                out.append((D, sym, proxy))
        if D < last_day and D not in prim.get(P.FX_SYM, {}):
            out.append((D, P.FX_SYM, None))
    return sorted(set(out), key=lambda x: (x[0], x[1]))


def read_rows(path: Path) -> list[dict]:
    return P._read(path) if path.exists() else []


def write_rows(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)      # csv-standard (CRLF) som resten av loggene
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})


def main() -> int:
    import yfinance as yf
    now = datetime.now(timezone.utc)
    raw_rows = read_rows(LOGS / "portfolio_closes.csv")
    prim = P.close_map(LOGS / "portfolio_closes.csv", backfill=False)
    corr = P.load_corrections(LOGS / "portfolio_corrections.csv")
    old_bf = read_rows(OUT)
    have = {(r["ticker"], r["price_date"], r["source"]) for r in old_bf}
    have_any = {(r["ticker"], r["price_date"]) for r in old_bf}
    need = [x for x in needed(prim, corr, now) if (x[1], x[0]) not in have_any]
    tickers = sorted({t for _, t, _ in need} | {s for s, _ in BENCH} | {P.FX_SYM} | {r["ticker"] for r in raw_rows if r.get("price_date", "") >= START})
    d0 = (date.fromisoformat(START) - timedelta(days=8)).isoformat()
    d1 = (date.today() + timedelta(days=2)).isoformat()
    raw = yf.download(tickers, start=d0, end=d1, progress=False, auto_adjust=False)["Close"]
    ser = {t: {str(i)[:10]: float(v) for i, v in raw[t].dropna().items()} for t in tickers if t in raw}
    rows, flags = [], []
    # 1) hull
    for D, t, proxy in need:
        y = ser.get(t, {}).get(D)
        if t == P.FX_SYM:
            if y is not None:
                rows.append({"date": D, "ticker": t, "close": repr(y), "price_date": D, "source": SRC, "ref_date": D})
            else:
                flags.append((D, t, "FLAG: ingen NOK=X-bar"))
            continue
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
    # 2) erstatt intradag-/øyeblikkskurser i closes-loggen (originalen røres ikke)
    arch_old = {(r["ticker"], r["price_date"]) for r in read_rows(ARCH)}
    repl, arch = [], []
    eff = {}                      # gjeldende rad per (ticker, price_date): siste rad vinner, som i close_map()
    for r in raw_rows:
        if r.get("ticker") and r.get("price_date") and P._f(r.get("close")):
            eff[(r["ticker"], r["price_date"])] = r
    for r in eff.values():
        t, d, c = r["ticker"], r.get("price_date") or "", P._f(r.get("close"))
        if not c or d < START or t in (P.FX_SYM,) or (t, d, REPLACE_SRC) in have or (t, d) in arch_old:
            continue
        y = ser.get(t, {}).get(d)
        proxy = dict(BENCH).get(t, t)
        if y is None or HK.closed_reason(HK.exchange(t), d) or not CB.ok(proxy, d, now):
            continue
        if abs(y / c - 1) > REPLACE_TOL:
            repl.append({"date": d, "ticker": t, "close": repr(y), "price_date": d, "source": REPLACE_SRC, "ref_date": d, "replaces": repr(c)})
            arch.append({"date": r["date"], "ticker": t, "close_v0": r["close"], "price_date": d, "source_v0": r["source"],
                         "yahoo_close": repr(y), "diff_pct": f"{100 * (y / c - 1):+.2f}", "replaced_by": REPLACE_SRC})
    # 3) hopp ≥ 40 % mellom påfølgende Yahoo-dager i kursene som skrives
    new_all = rows + repl
    for r in new_all:
        t, d = r["ticker"], r["price_date"]
        s = ser.get(t, {})
        ds = sorted(s)
        if d in s and ds.index(d) > 0:
            prev = s[ds[ds.index(d) - 1]]
            if abs(s[d] / prev - 1) >= JUMP:
                flags.append((d, t, f"FLAG: dagsbevegelse {100 * (s[d] / prev - 1):+.1f} % ≥ 40 %"))
    if not new_all and not old_bf:
        print("Ingenting å fylle.")
    merged = old_bf + sorted(new_all, key=lambda r: (r["price_date"], r["ticker"], r["source"]))
    write_rows(OUT, P.BF_COLS, merged)
    if arch:
        write_rows(ARCH, ARCH_COLS, read_rows(ARCH) + sorted(arch, key=lambda r: (r["price_date"], r["ticker"])))
    n = lambda src: sum(1 for r in rows if r["source"] == src)
    print(f"Skrev {len(rows)} hull-rader ({n(SRC)} yahoo_backfill_0712, {n('market_closed')} market_closed) og {len(repl)} erstatninger "
          f"({REPLACE_SRC}) til {OUT.relative_to(ROOT)}; {len(arch)} originaler arkivert i {ARCH.relative_to(ROOT)}")
    kog = ser.get("KOG.OL", {})
    kd = sorted(kog)
    kmax = max(((kog[b] / kog[a] - 1, a, b) for a, b in zip(kd, kd[1:]) if a >= START), key=lambda x: abs(x[0]))
    print(f"KOG.OL største dagsbevegelse i Yahoo-serien siden {START}: {100 * kmax[0]:+.2f} % ({kmax[1]} → {kmax[2]})")
    for D, t, why in flags:
        print(f"  {D} {t}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
