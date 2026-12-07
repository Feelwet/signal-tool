#!/usr/bin/env python3
"""Regn ut `nav` i papirportefølje-loggene på nytt fra fyllingene.

Kurskilde (ingen nett, ingen dikting):
  logs/portfolio_closes.csv
  kolonner: date, ticker, close, price_date, source
  (source = snapshot eller yahoo). Bruker close der price_date == raddatoen.

Fyllinger: logs/portfolio_*_trades.csv (event=fill), ev. korreksjoner i
  logs/portfolio_corrections.csv. Kostnader og handelsregler røres ikke;
  antall og fill-kurs står i loggen.

For hver eksisterende rad (samme datoer):
  - nav_v0 settes til den gamle nav-verdien hvis nav_v0 mangler (idempotent).
  - nav, cash, n_open, w_ose, w_us og bench_index regnes på nytt når alle
    åpne posisjoner har sluttkurs for raddatoen.
  - mangler kurs for minst én åpen posisjon: nav blir tom, og raden forklares
    på stdout.

Kjøring (fra repo-roten, uten nett):
  python3 scripts/recompute_nav.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from signaltool import portfolio as P  # noqa: E402

LOGS = ROOT / "logs"
BOOKS = [
    ("hoy_risiko_v1", LOGS / "portfolio_hoy_risiko_v1_nav.csv", LOGS / "portfolio_hoy_risiko_v1_trades.csv"),
    ("kontroll_tilfeldig_v1", LOGS / "portfolio_kontroll_tilfeldig_v1_nav.csv", LOGS / "portfolio_kontroll_tilfeldig_v1_trades.csv"),
    ("rules_v1", LOGS / "portfolio_nav.csv", LOGS / "portfolio_trades.csv"),
]


def recompute_book(nav_path: Path, trades_path: Path, closes: dict, corr: dict, fxmap: dict) -> dict:
    raw = P._read(nav_path)
    trades = P._read(trades_path) if trades_path.exists() else []
    out_rows = []
    changed = 0
    incomplete = []
    prev_complete = None
    for r in raw:
        D = r["date"]
        nav_v0 = r.get("nav_v0")
        if nav_v0 in (None, ""):
            nav_v0 = r.get("nav", "")
        st = P.state(P.fills_to(trades, D), corr)
        usd = P._f(r.get("usdnok")) or fxmap.get(D)
        nav, pos, missing = P.mark_on(st, closes, D, usd, fx=None, fxmap=fxmap)
        row = {k: r.get(k, "") for k in P.N_COLS}
        row["nav_v0"] = nav_v0
        row["cash"] = round(st["cash"], 2)
        row["n_open"] = len(st["open"])
        if missing or nav is None:
            row["nav"] = ""
            row["w_ose"] = r.get("w_ose", "")
            row["w_us"] = r.get("w_us", "")
            # bench_index beholdes som i loggen (ikke diktet)
            incomplete.append({"date": D, "missing": missing, "n_open": len(st["open"]),
                               "nav_v0": nav_v0})
        else:
            w_ose, w_us = P._weights(pos, nav)
            bench = {"osebx": P._f(r.get("osebx")), "spx": P._f(r.get("spx"))}
            row["nav"] = nav
            row["w_ose"] = round(w_ose, 4)
            row["w_us"] = round(w_us, 4)
            row["bench_index"] = P._next_bench(prev_complete, bench, w_ose, w_us)
            prev_complete = row
        if str(row.get("nav")) != str(r.get("nav")) or str(row.get("cash")) != str(r.get("cash")):
            changed += 1
        out_rows.append(row)
    with nav_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=P.N_COLS, lineterminator="\n")
        w.writeheader()
        for row in out_rows:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in P.N_COLS})
    return {"n": len(out_rows), "changed": changed, "incomplete": incomplete, "path": str(nav_path)}


def main() -> int:
    closes = P.close_map(LOGS / "portfolio_closes.csv")
    corr = P.load_corrections(LOGS / "portfolio_corrections.csv")
    fxmap = P.usdnok_on(LOGS)
    print("Kurskilde: logs/portfolio_closes.csv (close der price_date == raddato). Ingen nett.")
    print(f"unike tickere i closes: {len(closes)}, max price_date: "
          f"{max((d for m in closes.values() for d in m), default='')}")
    for book, nav_p, tr_p in BOOKS:
        if not nav_p.exists():
            print(f"{book}: mangler {nav_p.name}, hopper over")
            continue
        res = recompute_book(nav_p, tr_p, closes, corr, fxmap)
        print(f"{book}: {res['n']} rader, {res['changed']} endret, "
              f"{len(res['incomplete'])} uten komplett kurs")
        for inc in res["incomplete"]:
            miss = ",".join(inc["missing"]) if inc["missing"] else "(ukjent)"
            print(f"  {inc['date']}: tom nav, åpne={inc['n_open']}, mangler kurs: {miss}, nav_v0={inc['nav_v0']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
