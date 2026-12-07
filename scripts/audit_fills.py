#!/usr/bin/env python3
"""Revisjon av fills (endrer ingenting): fill-pris mot Yahoo-sluttkurs for price_date, og fill-dato mot ordredato.

Skriver logs/archive/portfolio_fills_audit_0712.csv (én rad per fill i hoy_risiko_v1 og kontroll_tilfeldig_v1) og skriver en oppsummering.
Kolonner:
  order_run_date      dagen ordren ble lagt (kjøringsdato)       order_price_date  sluttkursdatoen signalet bygger på (ordreradens price_date)
  fill_price_date     sluttkursdatoen fillen er satt til           fill_price / yahoo_close / diff_pct   fill-pris mot Yahoo-sluttkurs (auto_adjust=False)
  same_day_as_order   fill_price_date == order_run_date («samme dags sluttkurs» som ordredatoen)
  not_after_signal    fill_price_date <= order_price_date (fillen bruker signalets egen sluttkurs eller eldre: regelbrudd mot «dagen etter signalet»)
  in_replaced_closes  (ticker, fill_price_date) er blant de 32 closes-radene som ble erstattet av Yahoo-sluttkurs (yahoo_close_0712)
Krever nett (Yahoo). Resultatet er lagret; ingen test leser nettet.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from signaltool import portfolio as P  # noqa: E402

LOGS = ROOT / "logs"
OUT = LOGS / "archive" / "portfolio_fills_audit_0712.csv"
COLS = ["book", "order_id", "ticker", "side", "order_run_date", "order_signal_date", "order_price_date", "fill_run_date", "fill_price_date",
        "fill_price", "yahoo_close", "diff_pct", "price_differs_gt_0_1pct", "same_day_as_order", "not_after_signal", "in_replaced_closes"]
BOOKS = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1"), ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1"))


def main() -> int:
    import yfinance as yf
    trades = {b: P._read(LOGS / f"{stem}_trades.csv") for b, stem in BOOKS}
    tickers = sorted({r["ticker"] for rows in trades.values() for r in rows if r["event"] == "fill"})
    raw = yf.download(tickers, start="2026-10-20", end=(date.today() + timedelta(days=2)).isoformat(), progress=False, auto_adjust=False)["Close"]
    y = {t: {str(i)[:10]: float(v) for i, v in raw[t].dropna().items()} for t in tickers if t in raw}
    repl = {(r["ticker"], r["price_date"]) for r in P._read(LOGS / P.BACKFILL) if r["source"] == P.REPLACE_SRC}
    out = []
    for b, rows in trades.items():
        orders = {r["order_id"]: r for r in rows if r["event"] == "order"}
        for f in rows:
            if f["event"] != "fill":
                continue
            o = orders.get(f["order_id"], {})
            yc = y.get(f["ticker"], {}).get(f["price_date"])
            px = float(f["price"])
            diff = (px / yc - 1) * 100 if yc else None
            out.append({"book": b, "order_id": f["order_id"], "ticker": f["ticker"], "side": f["side"], "order_run_date": o.get("run_date", ""),
                        "order_signal_date": o.get("signal_date", ""), "order_price_date": o.get("price_date", ""), "fill_run_date": f["run_date"],
                        "fill_price_date": f["price_date"], "fill_price": f["price"], "yahoo_close": "" if yc is None else repr(yc),
                        "diff_pct": "" if diff is None else f"{diff:+.2f}", "price_differs_gt_0_1pct": "" if diff is None else int(abs(diff) > 0.1),
                        "same_day_as_order": int(bool(o) and f["price_date"] == o["run_date"]),
                        "not_after_signal": int(bool(o.get("price_date")) and f["price_date"] <= o["price_date"]),
                        "in_replaced_closes": int((f["ticker"], f["price_date"]) in repl)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    for b, _ in BOOKS:
        rs = [r for r in out if r["book"] == b]
        c = Counter()
        for r in rs:
            c["fills"] += 1
            c["differs"] += r["price_differs_gt_0_1pct"] == 1
            c["nodata"] += r["price_differs_gt_0_1pct"] == ""
            c["same_day"] += r["same_day_as_order"]
            c["not_after_signal"] += r["not_after_signal"]
            c["in_replaced"] += r["in_replaced_closes"]
        print(b, dict(c))
        for r in rs:
            if r["price_differs_gt_0_1pct"] == 1 or r["not_after_signal"]:
                print("   ", r["fill_price_date"], r["ticker"], r["side"], "fill", r["fill_price"], "yahoo", r["yahoo_close"], r["diff_pct"], "% | ordre", r["order_run_date"], "ordre-price_date", r["order_price_date"], "not_after_signal", r["not_after_signal"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
