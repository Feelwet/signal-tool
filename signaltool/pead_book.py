"""DEL B (AnalBot CLEAR): PEAD-papirbok portfolio_pead_us_v1 (låst fra 04.01.2027).

Frosne regler (endres aldri uten ny versjon; vernet av pytest-test):
  - Univers: US (S&P 500 via data/cache/earn + us.pkl, Yahoo Finance / yfinance uten API-nøkkel).
  - Kjøpssignal: EPS-overraskelse >= EPS_SURPRISE_MIN (%) OG kursreaksjon mot SPY (ear) >= REACTION_MIN
    på reaksjonsdagen d0. Faste terskler = 80-persentilen av alle rapporter i pead_scan-dataene med
    rapportdato 30.12.2025–31.12.2026 (scripts/pead_freeze_thresholds.py, krav >= 800 rapporter).
    AnalBot FLAG 29.12: rullerende persentil er fjernet. Fram til endelig frysing 02.01.2027 er begge None,
    og boka handler ikke (logger pead_book_terskel_ikke_frosset i dq_flags).
  - Likviditet: gjennomsnittlig dagsomsetning siste 20 handelsdager >= 20 MUSD.
  - Inngang: neste sluttkurs (d0 + 1 handelsdag).
  - Utgang: etter 60 handelsdager ELLER -12 % stop-loss (målt i USD mot innkurs), fylt på neste sluttkurs.
  - Kostnad: 0,4 % rundtur (0,2 % per vei).
  - Referanseindeks: SPY (normalisert til 100 på første NAV-dag).
  - Startdato: 2027-01-04. Før 2027-01-04 eksisterer boka tom (kun header, ingen handler eller NAV-rader).
  - Vises IKKE på den offentlige nettsiden ennå.
"""
from __future__ import annotations

import argparse
import csv
import logging
from datetime import date
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd

from . import pead_roll
from .config import LOGS
from .portfolio import N_COLS, T_COLS
from .store_bevegelser import DQ_FLAGS, log_dq_error

log = logging.getLogger(__name__)

# ---- Frosne regelkonstanter (vernet av test_pead_book_frozen_constants) ----
BOOK_ID = "pead_us_v1"
START_DATE = "2027-01-04"
# Faste terskler. None = ikke frosset ennå (endelig frysing 02.01.2027). Ikke sett foreløpige tall.
EPS_SURPRISE_MIN = None   # prosent, 80-persentil av EPS-overraskelse 30.12.2025–31.12.2026
REACTION_MIN = None       # andel, 80-persentil av kursreaksjon mot SPY samme periode
ENTRY_LAG_TRADING_DAYS = 1
MIN_ADV20_USD = 20_000_000.0
HOLD_TRADING_DAYS = 60
STOP_LOSS_PCT = -0.12
ROUND_TRIP_COST = 0.004
COST_EACH_WAY = 0.002
BENCHMARK = "SPY"
START_CAPITAL_NOK = 1_000_000.0
POS_PCT = 0.05
MAX_OPEN = 20

FROZEN_RULES = MappingProxyType({
    "book_id": BOOK_ID,
    "start_date": START_DATE,
    "eps_surprise_min": EPS_SURPRISE_MIN,
    "reaction_min": REACTION_MIN,
    "entry_lag_trading_days": ENTRY_LAG_TRADING_DAYS,
    "min_adv20_usd": MIN_ADV20_USD,
    "hold_trading_days": HOLD_TRADING_DAYS,
    "stop_loss_pct": STOP_LOSS_PCT,
    "round_trip_cost": ROUND_TRIP_COST,
    "cost_each_way": COST_EACH_WAY,
    "benchmark": BENCHMARK,
    "start_capital_nok": START_CAPITAL_NOK,
    "pos_pct": POS_PCT,
    "max_open": MAX_OPEN,
})

TRADES_LOG = LOGS / f"portfolio_{BOOK_ID}_trades.csv"
NAV_LOG = LOGS / f"portfolio_{BOOK_ID}_nav.csv"
FX_LOG = LOGS / "portfolio_fx_norgesbank.csv"

PEAD_EXTRA_COLS = [
    "surprise_pct", "reaction_vs_spy", "surprise_p80", "reaction_p80",
    "adv20_usd", "bench", "bench_signal", "bench_entry",
]
PEAD_T_COLS = T_COLS + PEAD_EXTRA_COLS
PEAD_N_COLS = list(N_COLS)


def _ensure_csv(path: Path, cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(cols)


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    _ensure_csv(path, cols)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def _load_fx_map(fx_path: Path = FX_LOG) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in _read_csv(fx_path):
        d = (r.get("date") or "").strip()[:10]
        v = (r.get("usdnok") or "").strip()
        if d and v:
            try:
                out[d] = float(v)
            except ValueError:
                pass
    return out


def _fx_for_date(d: str, fx_map: dict[str, float]) -> tuple[float, str]:
    if d in fx_map:
        return fx_map[d], "norges_bank"
    prev = [k for k in fx_map.keys() if k <= d]
    if prev:
        return fx_map[max(prev)], "fx_forrige"
    if fx_map:
        return fx_map[min(fx_map.keys())], "fx_forrige"
    return 10.0, "fallback"


def _reconstruct_state(trades: list[dict[str, str]]) -> dict:
    cash = START_CAPITAL_NOK
    open_pos: dict[str, dict] = {}
    pending: dict[str, dict] = {}
    closed: list[dict] = []
    seq = 0

    for r in trades:
        ev = r.get("event", "")
        oid = r.get("order_id", "")
        if oid and "-" in oid:
            try:
                seq = max(seq, int(oid.rsplit("-", 1)[-1]))
            except ValueError:
                pass
        if ev == "order":
            pending[oid] = dict(r)
        elif ev == "cancel":
            pending.pop(oid, None)
        elif ev == "fill":
            pending.pop(oid, None)
            t = r["ticker"]
            side = r["side"]
            price = float(r["price"])
            shares = float(r["shares"])
            nok_val = float(r["nok_value"])
            cost = float(r["cost_nok"])
            fx = float(r["fx"])
            if side == "buy":
                cash -= (nok_val + cost)
                open_pos[t] = {
                    "ticker": t,
                    "shares": shares,
                    "entry_price": price,
                    "entry_fx": fx,
                    "entry_date": r["price_date"],
                    "nok_cost": nok_val + cost,
                }
            elif side == "sell":
                cash += (nok_val - cost)
                open_pos.pop(t, None)
                closed.append(dict(r))

    return {
        "cash": cash,
        "open": open_pos,
        "pending": pending,
        "closed": closed,
        "seq": seq,
    }


def _adv20_usd(df: pd.DataFrame, d0_ts: pd.Timestamp) -> float | None:
    if df is None or df.empty or "Close" not in df.columns or "Volume" not in df.columns:
        return None
    sub = df.loc[df.index <= d0_ts].tail(20)
    if sub.empty:
        return None
    tv = (sub["Close"].astype(float) * sub["Volume"].astype(float)).replace([np.inf, -np.inf], np.nan).dropna()
    if tv.empty:
        return None
    return float(tv.mean())


def _next_trading_bar(df: pd.DataFrame, after_date: str, max_date: str) -> tuple[str, float] | None:
    """Første handelsdag strengt etter after_date og <= max_date (d0 + 1)."""
    if df is None or df.empty or "Close" not in df.columns:
        return None
    after_ts = pd.Timestamp(after_date)
    max_ts = pd.Timestamp(max_date)
    sub = df.loc[(df.index > after_ts) & (df.index <= max_ts)].dropna(subset=["Close"])
    if sub.empty:
        return None
    ts = sub.index[0]
    return pd.Timestamp(ts).date().isoformat(), float(sub["Close"].iloc[0])


def _latest_bar(df: pd.DataFrame, max_date: str) -> tuple[str, float] | None:
    if df is None or df.empty or "Close" not in df.columns:
        return None
    max_ts = pd.Timestamp(max_date)
    sub = df.loc[df.index <= max_ts].dropna(subset=["Close"])
    if sub.empty:
        return None
    ts = sub.index[-1]
    return pd.Timestamp(ts).date().isoformat(), float(sub["Close"].iloc[-1])


def _trading_days_between(df: pd.DataFrame, start_date: str, end_date: str) -> int:
    if df is None or df.empty:
        return 0
    s_ts, e_ts = pd.Timestamp(start_date), pd.Timestamp(end_date)
    return int(((df.index > s_ts) & (df.index <= e_ts)).sum())


def _load_default_prices_and_events() -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    from .backtest import universe
    data, _ = universe.us()
    E = pead_roll.events()
    return data, E


def step(
    as_of: str | None = None,
    prices: dict[str, pd.DataFrame] | None = None,
    events_df: pd.DataFrame | None = None,
    fx_map: dict[str, float] | None = None,
    trades_path: Path = TRADES_LOG,
    nav_path: Path = NAV_LOG,
    fx_path: Path = FX_LOG,
    dq_path: Path = DQ_FLAGS,
) -> dict:
    """Kjører ett steg for PEAD-papirboka. Før START_DATE (2027-01-04) forblir boka tom uten handler."""
    try:
        _ensure_csv(trades_path, PEAD_T_COLS)
        _ensure_csv(nav_path, PEAD_N_COLS)

        day = as_of or date.today().isoformat()
        if day < START_DATE:
            return {
                "ok": True,
                "status": "waiting_for_start_date",
                "date": day,
                "start_date": START_DATE,
                "new_trades": 0,
                "new_nav": 0,
            }

        if EPS_SURPRISE_MIN is None or REACTION_MIN is None:
            log_dq_error("EPS_SURPRISE_MIN/REACTION_MIN er ikke frosset (None) – boka handler ikke",
                         kind="pead_book_terskel_ikke_frosset", dq_path=dq_path)
            return {"ok": True, "status": "thresholds_not_frozen", "date": day, "new_trades": 0, "new_nav": 0}

        nav_rows = _read_csv(nav_path)
        if any((r.get("date") or "") == day for r in nav_rows):
            return {"ok": True, "status": "already_ran", "date": day, "new_trades": 0, "new_nav": 0}

        if prices is None or events_df is None:
            def_prices, def_events = _load_default_prices_and_events()
            if prices is None:
                prices = def_prices
            if events_df is None:
                events_df = def_events

        if BENCHMARK not in prices or prices[BENCHMARK].empty:
            raise RuntimeError(f"Mangler kursdata for referanseindeks {BENCHMARK}")

        spy_bar = _latest_bar(prices[BENCHMARK], day)
        if spy_bar is None:
            raise RuntimeError(f"Ingen {BENCHMARK}-kurs <= {day}")
        spy_date, spy_close = spy_bar

        fx_dict = fx_map if fx_map is not None else _load_fx_map(fx_path)
        usdnok_day, fx_kilde_day = _fx_for_date(spy_date, fx_dict)

        trades = _read_csv(trades_path)
        st = _reconstruct_state(trades)
        new_trade_rows: list[dict] = []

        # 1. Fyll ventende ordrer på første handelsdag etter price_date (d0 + 1)
        for oid, o in sorted(st["pending"].items()):
            t = o["ticker"]
            side = o["side"]
            base_date = o.get("price_date") or o.get("signal_date") or o.get("run_date")
            bar = _next_trading_bar(prices.get(t), base_date, day)
            if bar is None:
                continue
            fill_date, fill_price = bar
            fx_fill, _ = _fx_for_date(fill_date, fx_dict)
            spy_on_fill = _latest_bar(prices[BENCHMARK], fill_date)
            bench_entry = round(spy_on_fill[1], 4) if spy_on_fill else ""

            if side == "sell":
                pos = st["open"].get(t)
                if not pos:
                    continue
                shares = pos["shares"]
                nok_val = shares * fill_price * fx_fill
                cost_nok = nok_val * COST_EACH_WAY
                pnl_nok = nok_val - cost_nok - pos["nok_cost"]
                fx_eff = shares * pos["entry_price"] * (fx_fill - pos["entry_fx"])
                st["cash"] += (nok_val - cost_nok)
                st["open"].pop(t, None)
                row = {
                    **o,
                    "event": "fill",
                    "run_date": day,
                    "price_date": fill_date,
                    "price": round(fill_price, 6),
                    "currency": "USD",
                    "fx": round(fx_fill, 6),
                    "shares": round(shares, 6),
                    "nok_value": round(nok_val, 2),
                    "cost_nok": round(cost_nok, 2),
                    "fx_effect_nok": round(fx_eff, 2),
                    "pnl_nok": round(pnl_nok, 2),
                    "bench_entry": bench_entry,
                }
                new_trade_rows.append(row)
                st["pending"].pop(oid, None)
            elif side == "buy":
                if t in st["open"]:
                    st["pending"].pop(oid, None)
                    continue
                nav_est = st["cash"] + sum(
                    p["shares"] * (_latest_bar(prices.get(pt), fill_date) or (fill_date, p["entry_price"]))[1] * fx_fill
                    for pt, p in st["open"].items()
                )
                target_total = min(nav_est * POS_PCT, st["cash"])
                if target_total <= 0:
                    continue
                nok_val = target_total / (1.0 + COST_EACH_WAY)
                cost_nok = nok_val * COST_EACH_WAY
                shares = nok_val / (fill_price * fx_fill)
                st["cash"] -= (nok_val + cost_nok)
                st["open"][t] = {
                    "ticker": t,
                    "shares": shares,
                    "entry_price": fill_price,
                    "entry_fx": fx_fill,
                    "entry_date": fill_date,
                    "nok_cost": nok_val + cost_nok,
                }
                row = {
                    **o,
                    "event": "fill",
                    "run_date": day,
                    "price_date": fill_date,
                    "price": round(fill_price, 6),
                    "currency": "USD",
                    "fx": round(fx_fill, 6),
                    "shares": round(shares, 6),
                    "nok_value": round(nok_val, 2),
                    "cost_nok": round(cost_nok, 2),
                    "fx_effect_nok": 0.0,
                    "pnl_nok": "",
                    "bench_entry": bench_entry,
                }
                new_trade_rows.append(row)
                st["pending"].pop(oid, None)

        # 2. Sjekk utgangsregler for åpne posisjoner (60 handelsdager ELLER -12 % stop-loss)
        pending_sell_tickers = {o["ticker"] for o in st["pending"].values() if o.get("side") == "sell"}
        for t, pos in sorted(st["open"].items()):
            if t in pending_sell_tickers:
                continue
            df = prices.get(t)
            bar = _latest_bar(df, day)
            if bar is None:
                continue
            cur_date, cur_price = bar
            held_days = _trading_days_between(df, pos["entry_date"], cur_date)
            ret_usd = (cur_price / pos["entry_price"]) - 1.0
            reason = None
            if ret_usd <= STOP_LOSS_PCT:
                reason = f"stop_loss {STOP_LOSS_PCT*100:.0f}% ({ret_usd*100:.2f}%)"
            elif held_days >= HOLD_TRADING_DAYS:
                reason = f"{HOLD_TRADING_DAYS} handelsdager ({held_days}d)"
            if reason:
                st["seq"] += 1
                oid = f"{day}-{st['seq']:04d}"
                order_row = {
                    "rules_version": BOOK_ID,
                    "event": "order",
                    "order_id": oid,
                    "run_date": day,
                    "signal_date": day,
                    "ticker": t,
                    "side": "sell",
                    "reason": reason,
                    "price_date": cur_date,
                    "price": "",
                    "currency": "USD",
                    "fx": "",
                    "shares": "",
                    "nok_value": "",
                    "cost_nok": "",
                    "fx_effect_nok": "",
                    "pnl_nok": "",
                    "bench": BENCHMARK,
                    "bench_signal": round(spy_close, 4),
                }
                new_trade_rows.append(order_row)
                st["pending"][oid] = order_row

        # 3. Nye PEAD-kandidater på dagens US-handelsdag (spy_date)
        if events_df is not None and not events_df.empty:
            d0_ts = pd.Timestamp(spy_date)
            day_events = events_df[pd.to_datetime(events_df["date"]) == d0_ts]
            pending_buy_tickers = {o["ticker"] for o in st["pending"].values() if o.get("side") == "buy"}
            cands = []
            for _, ev in day_events.iterrows():
                t = str(ev["ticker"])
                if t in st["open"] or t in pending_buy_tickers:
                    continue
                surp = float(ev["surprise"])
                ear = float(ev["ear"])
                if surp < EPS_SURPRISE_MIN or ear < REACTION_MIN:
                    continue
                adv20 = _adv20_usd(prices.get(t), d0_ts)
                if adv20 is None or adv20 < MIN_ADV20_USD:
                    continue
                cands.append((ear, surp, adv20, t))
            cands.sort(key=lambda x: (-x[0], x[3]))
            slots = MAX_OPEN - (len(st["open"]) + len(pending_buy_tickers))
            for ear, surp, adv20, t in cands[:max(0, slots)]:
                st["seq"] += 1
                oid = f"{day}-{st['seq']:04d}"
                order_row = {
                    "rules_version": BOOK_ID,
                    "event": "order",
                    "order_id": oid,
                    "run_date": day,
                    "signal_date": day,
                    "ticker": t,
                    "side": "buy",
                    "reason": "PEAD fast terskel overraskelse og reaksjon",
                    "price_date": spy_date,
                    "price": "",
                    "currency": "USD",
                    "fx": "",
                    "shares": "",
                    "nok_value": "",
                    "cost_nok": "",
                    "fx_effect_nok": "",
                    "pnl_nok": "",
                    "surprise_pct": round(surp, 3),
                    "reaction_vs_spy": round(ear, 5),
                    "surprise_p80": EPS_SURPRISE_MIN,
                    "reaction_p80": REACTION_MIN,
                    "adv20_usd": round(adv20, 2),
                    "bench": BENCHMARK,
                    "bench_signal": round(spy_close, 4),
                    "bench_entry": "",
                }
                new_trade_rows.append(order_row)
                st["pending"][oid] = order_row

        # 4. Beregn NAV + SPY bench_index (normalisert til 100 på første dag)
        eq_nok = 0.0
        for t, pos in st["open"].items():
            bar = _latest_bar(prices.get(t), day)
            px = bar[1] if bar else pos["entry_price"]
            eq_nok += pos["shares"] * px * usdnok_day
        nav = st["cash"] + eq_nok
        w_us = round(eq_nok / nav, 4) if nav > 0 else 0.0

        prev_nav = nav_rows[-1] if nav_rows else None
        if prev_nav and prev_nav.get("bench_index") and prev_nav.get("spx"):
            prev_b = float(prev_nav["bench_index"])
            prev_spy = float(prev_nav["spx"])
            bench_idx = round(prev_b * (spy_close / prev_spy), 4) if prev_spy > 0 else prev_b
        else:
            bench_idx = 100.0

        nav_row = {
            "rules_version": BOOK_ID,
            "date": day,
            "nav": round(nav, 2),
            "nav_v0": "",
            "cash": round(st["cash"], 2),
            "n_open": len(st["open"]),
            "usdnok": round(usdnok_day, 6),
            "osebx": "",
            "spx": round(spy_close, 4),
            "w_ose": 0.0,
            "w_us": w_us,
            "bench_index": bench_idx,
            "usdnok_v0": "",
            "kilde": "",
            "fx_kilde": fx_kilde_day,
        }

        _append_csv(trades_path, PEAD_T_COLS, new_trade_rows)
        _append_csv(nav_path, PEAD_N_COLS, [nav_row])

        return {
            "ok": True,
            "status": "stepped",
            "date": day,
            "new_trades": len(new_trade_rows),
            "new_nav": 1,
            "nav": nav_row["nav"],
            "n_open": nav_row["n_open"],
        }
    except Exception as exc:
        log.exception("pead_book feilet – ingen rader skrevet")
        log_dq_error(f"{type(exc).__name__}: {exc}", kind="pead_book_error", dq_path=dq_path)
        return {"ok": False, "error": str(exc), "new_trades": 0, "new_nav": 0}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PEAD-papirbok portfolio_pead_us_v1 (DEL B)")
    ap.add_argument("--as-of", default=None, help="Kjør per dato YYYY-MM-DD")
    args = ap.parse_args(argv)
    res = step(as_of=args.as_of)
    print(f"pead_book: {res}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
