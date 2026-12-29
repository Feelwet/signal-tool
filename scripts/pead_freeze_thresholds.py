"""Beregner de faste PEAD-tersklene for portfolio_pead_us_v1 reproduserbart (AnalBot FLAG 29.12).

EPS_SURPRISE_MIN og REACTION_MIN = 80-persentilen av EPS-overraskelse (%) og kursreaksjon mot SPY (ear)
for alle rapporter i pead_scan-dataene (data/cache/earn/<ticker>.pkl) med rapportdato (lokal New York-dato
for Earnings Date) fra og med --fra til og med --til. Reaksjonsdagen bestemmes som i pead_scan/pead_roll:
første handelsdag på eller etter rapportdatoen, og neste handelsdag hvis rapporten kom kl. 09:30 eller senere.
ear = aksjens avkastning reaksjonsdagen minus SPY sin. Kurs: data/cache/universe/us.pkl (Close, auto_adjust).

Skriver n, surprise_p80, reaction_p80 og datadekningen. Endrer ingen konstanter.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from signaltool.config import CACHE

FRA, TIL = "2025-12-30", "2026-12-31"
MIN_N, Q = 800, 80


def reports(earn_dir: Path, prices: dict) -> pd.DataFrame:
    C = pd.DataFrame({t: v["Close"] for t, v in prices.items()}).sort_index()
    if "SPY" not in C:
        raise RuntimeError("SPY mangler i kursdata")
    spy, idx = C["SPY"], C.index
    rows = []
    for p in sorted(earn_dir.glob("*.pkl")):
        t = p.stem
        if t not in C:
            continue
        d, _f = pickle.loads(p.read_bytes())
        if d is None or not len(d) or "Surprise(%)" not in d:
            continue
        d = d[~d.index.duplicated()].dropna(subset=["Surprise(%)"])
        c = C[t]
        for ts, s in d["Surprise(%)"].items():
            ts = pd.Timestamp(ts)
            local = ts.tz_convert("America/New_York") if ts.tzinfo else ts
            day = pd.Timestamp(local.date())
            i = idx.searchsorted(day)
            if local.hour + local.minute / 60 >= 9.5 and i < len(idx) and idx[i] == day:
                i += 1
            ear = np.nan
            if 1 <= i < len(idx) and not np.isnan(c.iloc[i]) and not np.isnan(c.iloc[i - 1]):
                ear = (c.iloc[i] / c.iloc[i - 1] - 1) - (spy.iloc[i] / spy.iloc[i - 1] - 1)
            rows.append({"ticker": t, "report_date": day, "reaction_date": idx[i] if i < len(idx) else pd.NaT,
                         "surprise": float(s), "ear": float(ear)})
    return pd.DataFrame(rows, columns=["ticker", "report_date", "reaction_date", "surprise", "ear"])


def summarize(R: pd.DataFrame, fra: str, til: str) -> dict:
    w = R[(R.report_date >= pd.Timestamp(fra)) & (R.report_date <= pd.Timestamp(til))]
    w = w.dropna(subset=["surprise", "ear"]).drop_duplicates(["ticker", "report_date"], keep="last")
    n = int(len(w))
    return {
        "fra": fra, "til": til, "n": n, "krav_n": MIN_N, "nok_rapporter": n >= MIN_N,
        "surprise_p80": round(float(np.nanpercentile(w.surprise, Q)), 3) if n else None,
        "reaction_p80": round(float(np.nanpercentile(w.ear, Q)), 5) if n else None,
        "forste_rapportdato": w.report_date.min().date().isoformat() if n else None,
        "siste_rapportdato": w.report_date.max().date().isoformat() if n else None,
        "siste_reaksjonsdato": w.reaction_date.max().date().isoformat() if n else None,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fra", default=FRA)
    ap.add_argument("--til", default=TIL)
    ap.add_argument("--earn-dir", default=str(CACHE / "earn"))
    ap.add_argument("--us-pkl", default=str(CACHE / "universe" / "us.pkl"))
    ap.add_argument("--kontroll", action="store_true", help="skriv også jan–jun 2026 (AnalBot: 14,8 %% og 5,65 %%, n=992)")
    a = ap.parse_args(argv)
    prices = pd.read_pickle(a.us_pkl)
    R = reports(Path(a.earn_dir), prices)
    out = summarize(R, a.fra, a.til)
    spy = prices["SPY"]
    out["kurs_siste_dato"] = pd.Timestamp(spy.index.max()).date().isoformat()
    if a.kontroll:
        out["kontroll_2026H1"] = summarize(R, "2026-01-01", "2026-06-30")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
