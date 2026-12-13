#!/usr/bin/env python3
"""Fyll ventende NAV-rader (tom nav) fra lagrede filer: fills i trades-loggen, sluttkurser (closes + backfill) og Norges Banks USD/NOK.
Rører aldri en endelig (komplett) rad. Samme regnestykke som portfolio.step() punkt 5 (state, mark_on strict_fx, vekter, bench-kjede fra forrige
komplette rad). Mangler en sluttkurs: raden står tom og får en FLAG-rad (missing_close) i logs/portfolio_nav_flags.csv – ingen dikting.
Bruk (fra repo-roten):  python3 scripts/fill_pending_nav.py [--logs logs] [--as-of YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from signaltool import handelskalender as HK  # noqa: E402
from signaltool import portfolio as P  # noqa: E402

BOOKS = [("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"),
         ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv")]
FLAG_COLS = ["date", "book", "kind", "tickers", "n_open", "nav_v0"]


def fill_book(book: str, nav_path: Path, trades_path: Path, logs: Path, as_of: str) -> dict:
    closes = P.close_map(logs / P.CLOSES.name)
    fxmap, _kinds = P.fx_series(P.fx_rates(logs))
    kinds = _kinds
    corr = P.load_corrections(logs / P.CORR.name)
    trades = P._read(trades_path)
    out = {"filled": [], "missing": {}}
    for old in [r for r in P._read(nav_path) if r["date"] <= as_of and not P.complete_row(r) and not HK.is_weekend(r["date"])]:
        D = old["date"]
        st = P.state(P.fills_to(trades, D), corr)
        nav, pos, missing = P.mark_on(st, closes, D, None, fx=None, fxmap=fxmap, strict_fx=True)
        bm = P.bench_on(closes, D)
        if missing or nav is None or not (bm["osebx"] and bm["spx"]):
            out["missing"][D] = missing or ["bench"]
            continue
        w_ose, w_us = P._weights(pos, nav)
        prev = None
        for r in P._read(nav_path):
            if r["date"] < D and P._f(r.get("nav")) is not None and P._f(r.get("bench_index")) is not None and P._f(r.get("osebx")) and P._f(r.get("spx")):
                prev = r
        bi = P._next_bench(prev, bm, w_ose, w_us)
        row = {"rules_version": book, "date": D, "nav": nav, "nav_v0": "", "cash": round(st["cash"], 2), "n_open": len(st["open"]),
               "usdnok": fxmap.get(D), "osebx": bm["osebx"], "spx": bm["spx"], "w_ose": round(w_ose, 4), "w_us": round(w_us, 4),
               "bench_index": bi, "fx_kilde": kinds.get(D, "")}
        P._write_nav_row(nav_path, row)
        out["filled"].append((D, nav, round(st["cash"], 2), len(st["open"])))
    return out


def sync_flags(logs: Path, results: dict) -> None:
    """pending_close-FLAG fjernes når raden er komplett; missing_close legges til for rader som fortsatt er tomme (aldri tom nav uten FLAG)."""
    fp = logs / "portfolio_nav_flags.csv"
    flags = P._read(fp)
    keep = []
    for f in flags:
        nav_rows = {r["date"]: r for r in P._read(logs / dict((b, n) for b, n, _t in BOOKS)[f["book"]])} if f["book"] in dict((b, n) for b, n, _t in BOOKS) else {}
        r = nav_rows.get(f["date"])
        if r is not None and P.complete_row(r):
            continue
        keep.append(f)
    have = {(f["book"], f["date"]) for f in keep}
    for book, res in results.items():
        for D, miss in res["missing"].items():
            if (book, D) not in have:
                keep.append({"date": D, "book": book, "kind": "missing_close", "tickers": "|".join(miss), "n_open": "", "nav_v0": ""})
    if keep != flags:
        with fp.open("w", newline="") as f:
            import csv
            w = csv.DictWriter(f, fieldnames=FLAG_COLS, lineterminator="\n")
            w.writeheader()
            w.writerows([{k: r.get(k, "") for k in FLAG_COLS} for r in keep])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / "logs"))
    ap.add_argument("--as-of", default=None)
    a = ap.parse_args()
    logs = Path(a.logs)
    as_of = a.as_of or max(r["date"] for _b, n, _t in BOOKS for r in P._read(logs / n))
    results = {}
    for book, n, t in BOOKS:
        results[book] = fill_book(book, logs / n, logs / t, logs, as_of)
        print(book, "fylt:", results[book]["filled"], "mangler kurs:", results[book]["missing"])
    sync_flags(logs, results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
