#!/usr/bin/env python3
"""Fyll eller flagg ventende NAV-rader (tom nav) for alle papirbøker fra lagrede filer: fills i trades-loggen,
sluttkurser (closes + backfill) og Norges Banks USD/NOK. Rører aldri en endelig (komplett) rad.
Samme regnestykke som portfolio.step() punkt 5 (state, mark_on strict_fx, vekter, bench-kjede fra forrige
komplette rad). Mangler en sluttkurs/FX/indeks: raden står tom (variant A: tom nav_v0 fra 07.12) og får en
FLAG-rad (missing_close) i logs/portfolio_nav_flags.csv – ingen dikting, og aldri tom nav uten FLAG.
Bruk (fra repo-roten):  python3 scripts/fill_pending_nav.py [--logs logs] [--as-of YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from signaltool import handelskalender as HK  # noqa: E402
from signaltool import portfolio as P  # noqa: E402

BOOKS = [
    ("rules_v1", "portfolio_nav.csv", "portfolio_trades.csv"),
    ("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"),
    ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv"),
    ("signal_stoploss_v1", "portfolio_signal_stoploss_v1_nav.csv", "portfolio_signal_stoploss_v1_trades.csv"),
    ("hypotese1_v1", "portfolio_hypotese1_v1_nav.csv", "portfolio_hypotese1_v1_trades.csv"),
]
FLAG_COLS = P.FLAG_COLS


def fill_book(book: str, nav_path: Path, trades_path: Path, logs: Path, as_of: str) -> dict:
    out = {"filled": [], "missing": {}, "flagged": []}
    if not nav_path.exists():
        return out
    closes = P.close_map(logs / P.CLOSES.name)
    fxmap, kinds = P.fx_series(P.fx_rates(logs))
    corr = P.load_corrections(logs / P.CORR.name)
    trades = P._read(trades_path)
    flags_path = logs / P.NAV_FLAGS.name
    for old in [
        r for r in P._read(nav_path)
        if r["date"] <= as_of
        and not P.complete_row(r)
        and not HK.is_weekend(r["date"])
        and not (HK.closed_reason("OSLO", r["date"]) and HK.closed_reason("US", r["date"]))
    ]:
        D = old["date"]
        st = P.state(P.fills_to(trades, D), corr)
        nav, pos, missing = P.mark_on(st, closes, D, None, fx=None, fxmap=fxmap, strict_fx=True)
        bm = P.bench_on(closes, D)
        if missing or nav is None or not (bm["osebx"] and bm["spx"]):
            miss = list(missing or ["bench"])
            if P._f(old.get("nav")) is None:
                out["missing"][D] = miss
                act = P._sync_nav_flag(
                    flags_path, book, D, has_nav=False, missing=miss,
                    n_open=old.get("n_open", len(st["open"])),
                    nav_v0="" if D >= P.NAV_V0_UNTIL else old.get("nav_v0", ""),
                )
                if act == "flagged":
                    out["flagged"].append((D, miss))
            continue
        w_ose, w_us = P._weights(pos, nav)
        prev = None
        for r in P._read(nav_path):
            if (r["date"] < D and P._f(r.get("nav")) is not None and P._f(r.get("bench_index")) is not None
                    and P._f(r.get("osebx")) and P._f(r.get("spx"))):
                prev = r
        bi = P._next_bench(prev, bm, w_ose, w_us)
        row = {
            "rules_version": book, "date": D, "nav": nav,
            "nav_v0": "" if D >= P.NAV_V0_UNTIL else old.get("nav_v0", ""),
            "cash": round(st["cash"], 2), "n_open": len(st["open"]),
            "usdnok": fxmap.get(D), "osebx": bm["osebx"], "spx": bm["spx"],
            "w_ose": round(w_ose, 4), "w_us": round(w_us, 4),
            "bench_index": bi, "fx_kilde": kinds.get(D, ""),
        }
        P._write_nav_row(nav_path, row, flags_path=flags_path)
        out["filled"].append((D, nav, round(st["cash"], 2), len(st["open"])))
    return out


def sync_flags(logs: Path, results: dict) -> None:
    """pending_close/missing_close-FLAG fjernes når raden har nav; missing_close sikres for rader som fortsatt har tom nav."""
    fp = logs / P.NAV_FLAGS.name
    flags = P._read(fp) if fp.exists() else []
    nav_by_book = {b: {r["date"]: r for r in P._read(logs / n)} for b, n, _t in BOOKS if (logs / n).exists()}
    keep = []
    for f in flags:
        r = nav_by_book.get(f["book"], {}).get(f["date"])
        if r is not None and P._f(r.get("nav")) is not None:
            continue
        keep.append({k: f.get(k, "") for k in FLAG_COLS})
    have = {(f["book"], f["date"]) for f in keep}
    for book, res in results.items():
        for D, miss in res["missing"].items():
            if (book, D) not in have:
                r = nav_by_book.get(book, {}).get(D) or {}
                keep.append({
                    "date": D, "book": book, "kind": "missing_close",
                    "tickers": "|".join(miss), "n_open": r.get("n_open", ""),
                    "nav_v0": "" if D >= P.NAV_V0_UNTIL else r.get("nav_v0", ""),
                })
                have.add((book, D))
    if keep != [{k: f.get(k, "") for k in FLAG_COLS} for f in flags]:
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FLAG_COLS, lineterminator="\n")
            w.writeheader()
            w.writerows(keep)


def heal_all(logs: Path, as_of: str | None = None) -> dict[str, dict]:
    dates = [r["date"] for _b, n, _t in BOOKS if (logs / n).exists() for r in P._read(logs / n) if r.get("date")]
    cutoff = as_of or max(dates + [date.today().isoformat()])
    results = {}
    for book, n, t in BOOKS:
        results[book] = fill_book(book, logs / n, logs / t, logs, cutoff)
    sync_flags(logs, results)
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / "logs"))
    ap.add_argument("--as-of", default=None)
    a = ap.parse_args()
    logs = Path(a.logs)
    results = heal_all(logs, a.as_of)
    for book, res in results.items():
        if res["filled"] or res["missing"] or res["flagged"]:
            print(f"nav_heal {book}: fylt={res['filled']} flagget={res['flagged']} mangler={res['missing']}", flush=True)
    if not any(r["filled"] or r["missing"] or r["flagged"] for r in results.values()):
        print("nav_heal: ingen ventende NAV-rader å fylle eller flagge", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
