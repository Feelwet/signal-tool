#!/usr/bin/env python3
"""Ukentlig intern atferdsoppsummering (logs/weekly_behavior_summary.json + .md).

Oppfyller AnalBots 5 bindende krav og ScanBots innholdsspesifikasjon:
1. Unike inntakshendelser: første dag en ticker kommer inn, eller tilbake etter minst
   20 handelsdager ute av listen. Rapporterer n_events, n_tickers og n_dates totalt og per utsnitt.
2. Maks fall på aksjens egen sluttkurs fra entry (t+1 sluttkurs), endelig meravkastning mot
   indeks (OSEBX.OL for .OL-tickere, SPY for US-tickere), bøtte 4 kalt eksakt "øvrig", og
   rød-flagg-andel logget separat.
3. Både snitt og median for avkastningstall, med automatisk FLAG (felt + grunn i JSON og MD)
   når n_events < 30 ELLER færre enn 3 ikke-overlappende 20-dagersvinduer.
4. Eksplisitt missing_price_count (totalt, inntak og utganger).
5. Sluttkurser ved t+5, t+10 og t+20 hentes direkte fra Yahoo for ALLE førstegangsinntak og
   ALLE utganger i list_exits.csv / learn_exits.csv (ikke bare rader som fortsatt ligger i learn_raw.csv).

Kun intern logg – rører ingen offentlige sidefiler.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from signaltool import handelskalender as HK  # noqa: E402

LOGS = ROOT / "logs"
OUT_JSON = LOGS / "weekly_behavior_summary.json"
OUT_MD = LOGS / "weekly_behavior_summary.md"

REENTRY_GAP_TRADING_DAYS = 20
MIN_EVENTS_FOR_OK = 30
MIN_NON_OVERLAPPING_20D_WINDOWS = 3
INSIDER_SPLIT_DATE = "2026-11-28"
HORIZONS = (5, 10, 20)
BUCKET_NAMES = ("rett opp", "fall-og-henting", "fallende kniv", "øvrig")

BUCKET_THRESHOLDS: dict[str, dict[str, float]] = {
    "5d": {
        "rett_opp_min_ret": 0.03,
        "rett_opp_max_drop_gt": -0.03,
        "fall_og_henting_max_drop_le": -0.03,
        "fall_og_henting_min_ret": 0.0,
        "fallende_kniv_max_ret": -0.03,
    },
    "20d": {
        "rett_opp_min_ret": 0.05,
        "rett_opp_max_drop_gt": -0.05,
        "fall_og_henting_max_drop_le": -0.05,
        "fall_og_henting_min_ret": 0.0,
        "fallende_kniv_max_ret": -0.05,
    },
}

_NON_US_SUFFIXES = (".OL", ".L", ".CO", ".DE", ".ST", ".PA", ".AS", ".HE", ".MI", ".MC", ".SW", ".TO")


def market_of(ticker: str) -> str:
    t = str(ticker or "").strip()
    if t.endswith(".OL"):
        return "oslo"
    if "." not in t:
        return "usa"
    if any(t.endswith(suf) for suf in _NON_US_SUFFIXES):
        return "other"
    # US aksjeklasser som BRK.B, MOG.A
    parts = t.split(".")
    if len(parts) == 2 and len(parts[1]) == 1 and parts[1].isalpha():
        return "usa"
    return "other"


def benchmark_of(ticker: str) -> str:
    return "OSEBX.OL" if str(ticker or "").strip().endswith(".OL") else "SPY"


def exchange_of(ticker: str) -> str | None:
    m = market_of(ticker)
    if m == "oslo":
        return "OSLO"
    if m == "usa":
        return "US"
    return None


def trading_days_between(d_start: str, d_end: str, ex: str | None = None) -> int:
    """Antall åpne handelsdager strengt mellom d_start og d_end (d_start < d < d_end)."""
    s = date.fromisoformat(d_start[:10])
    e = date.fromisoformat(d_end[:10])
    if e <= s + timedelta(days=1):
        return 0
    cur = s + timedelta(days=1)
    n = 0
    while cur < e:
        if HK.open_day(ex, cur.isoformat()):
            n += 1
        cur += timedelta(days=1)
    return n


def trading_days_elapsed(d_start: str, d_end: str, ex: str | None = None) -> int:
    """Antall åpne handelsdager i intervallet (d_start, d_end]."""
    s = date.fromisoformat(d_start[:10])
    e = date.fromisoformat(d_end[:10])
    if e <= s:
        return 0
    cur = s + timedelta(days=1)
    n = 0
    while cur <= e:
        if HK.open_day(ex, cur.isoformat()):
            n += 1
        cur += timedelta(days=1)
    return n


def _is_canonical(row: dict[str, str]) -> bool:
    v = (row.get("is_canonical") or "").strip().lower()
    return v != "false"


def _parse_types(raw: str | None) -> list[str]:
    return sorted({x.strip() for x in str(raw or "").split("|") if x.strip()})


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def extract_unique_intakes(
    learn_raw_rows: list[dict[str, str]],
    gap_trading_days: int = REENTRY_GAP_TRADING_DAYS,
) -> list[dict[str, Any]]:
    """Unike inntakshendelser: første dag tickeren kommer inn, eller tilbake etter >=20 handelsdager ute."""
    by_dt: dict[tuple[str, str], dict[str, str]] = {}
    for r in learn_raw_rows:
        if not _is_canonical(r):
            continue
        d = (r.get("date") or "").strip()[:10]
        t = (r.get("ticker") or "").strip()
        if not d or not t:
            continue
        by_dt[(d, t)] = r  # siste kanoniske rad på dagen vinner

    by_ticker: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
    for (d, t), r in by_dt.items():
        by_ticker[t].append((d, r))

    events: list[dict[str, Any]] = []
    for t in sorted(by_ticker):
        rows = sorted(by_ticker[t], key=lambda x: x[0])
        ex = exchange_of(t)
        prev_d: str | None = None
        for d, r in rows:
            if prev_d is None:
                events.append({
                    "event_date": d,
                    "ticker": t,
                    "market": market_of(t),
                    "benchmark": benchmark_of(t),
                    "types": _parse_types(r.get("types")),
                    "score": _to_float(r.get("score")),
                    "rank": _to_int(r.get("rank")),
                    "reentry": False,
                    "gap_trading_days": None,
                })
            else:
                gap = trading_days_between(prev_d, d, ex)
                if gap >= gap_trading_days:
                    events.append({
                        "event_date": d,
                        "ticker": t,
                        "market": market_of(t),
                        "benchmark": benchmark_of(t),
                        "types": _parse_types(r.get("types")),
                        "score": _to_float(r.get("score")),
                        "rank": _to_int(r.get("rank")),
                        "reentry": True,
                        "gap_trading_days": gap,
                    })
            prev_d = d

    events.sort(key=lambda e: (e["event_date"], e["ticker"]))
    return events


def extract_exits(
    list_exits_rows: list[dict[str, str]],
    learn_exits_rows: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Alle unike (date, ticker)-utganger fra list_exits.csv og kanoniske rader i learn_exits.csv."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}

    for r in list_exits_rows:
        d = (r.get("date") or "").strip()[:10]
        t = (r.get("ticker") or "").strip()
        if not d or not t:
            continue
        item = merged.setdefault((d, t), {
            "event_date": d,
            "ticker": t,
            "market": market_of(t),
            "benchmark": benchmark_of(t),
            "sources": set(),
            "code": "",
            "reason": "",
        })
        item["sources"].add("list_exits")
        if r.get("code"):
            item["code"] = r["code"].strip()

    for r in learn_exits_rows:
        if not _is_canonical(r):
            continue
        d = (r.get("date") or "").strip()[:10]
        t = (r.get("ticker") or "").strip()
        if not d or not t:
            continue
        item = merged.setdefault((d, t), {
            "event_date": d,
            "ticker": t,
            "market": market_of(t),
            "benchmark": benchmark_of(t),
            "sources": set(),
            "code": "",
            "reason": "",
        })
        item["sources"].add("learn_exits")
        if r.get("reason"):
            item["reason"] = r["reason"].strip()

    out = []
    for k in sorted(merged):
        item = merged[k]
        item["sources"] = sorted(item["sources"])
        out.append(item)
    return out


def build_red_flag_index(categories_rows: list[dict[str, str]]) -> dict[str, list[tuple[str, list[str]]]]:
    by_dt: dict[tuple[str, str], list[str]] = {}
    for r in categories_rows:
        d = (r.get("date") or "").strip()[:10]
        t = (r.get("ticker") or "").strip()
        if not d or not t:
            continue
        flags = sorted({x.strip() for x in (r.get("flags") or "").split("|") if x.strip()})
        by_dt[(d, t)] = flags
    idx: dict[str, list[tuple[str, list[str]]]] = defaultdict(list)
    for (d, t), flags in by_dt.items():
        idx[t].append((d, flags))
    for t in idx:
        idx[t].sort(key=lambda x: x[0])
    return idx


def lookup_red_flags(
    red_flag_index: dict[str, list[tuple[str, list[str]]]],
    ticker: str,
    event_date: str,
    max_lookback_days: int = 3,
) -> tuple[bool, list[str]]:
    """Returnerer (checked, red_flags) fra categories.csv på eller inntil 3 dager før event_date."""
    rows = red_flag_index.get(ticker)
    if not rows:
        return False, []
    ev_d = date.fromisoformat(event_date[:10])
    best: tuple[str, list[str]] | None = None
    for d, flags in rows:
        if d <= event_date:
            best = (d, flags)
        else:
            break
    if best is None:
        return False, []
    delta = (ev_d - date.fromisoformat(best[0])).days
    if delta > max_lookback_days:
        return False, []
    return True, best[1]


def classify_bucket(ret: float | None, max_drop: float | None, horizon_key: str) -> str | None:
    if ret is None or max_drop is None:
        return None
    th = BUCKET_THRESHOLDS[horizon_key]
    if ret >= th["rett_opp_min_ret"] and max_drop > th["rett_opp_max_drop_gt"]:
        return "rett opp"
    if max_drop <= th["fall_og_henting_max_drop_le"] and ret >= th["fall_og_henting_min_ret"]:
        return "fall-og-henting"
    if ret <= th["fallende_kniv_max_ret"]:
        return "fallende kniv"
    return "øvrig"


def _nearest_prior_close(
    bench_series: list[tuple[str, float]],
    target_date: str,
    max_lag_days: int = 5,
) -> float | None:
    if not bench_series:
        return None
    td = date.fromisoformat(target_date[:10])
    best_d: str | None = None
    best_c: float | None = None
    for d, c in bench_series:
        if d <= target_date:
            best_d, best_c = d, c
        else:
            break
    if best_d is None or best_c is None:
        return None
    if (td - date.fromisoformat(best_d)).days > max_lag_days:
        return None
    return best_c


def evaluate_event(
    event: dict[str, Any],
    price_map: dict[str, dict[str, float]],
    as_of: str,
    bench_sorted_cache: dict[str, list[tuple[str, float]]] | None = None,
) -> dict[str, Any]:
    """Beregner entry (t+1 sluttkurs), avkastning, maks fall og meravkastning for t+5, t+10 og t+20."""
    ticker = event["ticker"]
    event_date = event["event_date"]
    bench = event["benchmark"]
    ex = exchange_of(ticker)

    raw_px = price_map.get(ticker) or {}
    series = sorted(
        (d, float(v))
        for d, v in raw_px.items()
        if d <= as_of and v is not None and float(v) > 0
    )

    if bench_sorted_cache is not None and bench in bench_sorted_cache:
        bench_series = bench_sorted_cache[bench]
    else:
        b_raw = price_map.get(bench) or {}
        bench_series = sorted(
            (d, float(v))
            for d, v in b_raw.items()
            if d <= as_of and v is not None and float(v) > 0
        )
        if bench_sorted_cache is not None:
            bench_sorted_cache[bench] = bench_series

    entry_idx: int | None = None
    for i, (d, _c) in enumerate(series):
        if d > event_date:
            entry_idx = i
            break

    res = dict(event)
    res["entry_date"] = None
    res["entry_close"] = None
    res["missing_price"] = False
    res["missing_reasons"] = []
    res["pending_horizons"] = []
    res["horizons"] = {}

    if entry_idx is None:
        if trading_days_elapsed(event_date, as_of, ex) >= 1:
            res["missing_price"] = True
            res["missing_reasons"].append("missing_entry_t+1")
        else:
            res["pending_horizons"] = [f"t+{h}" for h in HORIZONS]
        for h in HORIZONS:
            res["horizons"][f"{h}d"] = {
                "end_date": None,
                "end_close": None,
                "ret": None,
                "bench_ret": None,
                "excess": None,
                "max_drop": None,
                "status": "missing" if res["missing_price"] else "pending",
            }
        res["bucket_5d"] = None
        res["bucket_20d"] = None
        return res

    entry_date, entry_close = series[entry_idx]
    res["entry_date"] = entry_date
    res["entry_close"] = round(entry_close, 6)

    b_entry = _nearest_prior_close(bench_series, entry_date)

    for h in HORIZONS:
        end_idx = entry_idx + h
        hkey = f"{h}d"
        if end_idx < len(series):
            end_date, end_close = series[end_idx]
            ret = end_close / entry_close - 1.0
            win_closes = [c for _d, c in series[entry_idx : end_idx + 1]]
            max_drop = min(win_closes) / entry_close - 1.0
            b_end = _nearest_prior_close(bench_series, end_date)
            if b_entry is not None and b_end is not None and b_entry > 0:
                bench_ret = b_end / b_entry - 1.0
                excess = ret - bench_ret
                status = "ok"
            else:
                bench_ret = None
                excess = None
                status = "missing_benchmark"
                res["missing_price"] = True
                res["missing_reasons"].append(f"missing_benchmark_{bench}_t+{h}")
            res["horizons"][hkey] = {
                "end_date": end_date,
                "end_close": round(end_close, 6),
                "ret": round(ret, 6),
                "bench_ret": round(bench_ret, 6) if bench_ret is not None else None,
                "excess": round(excess, 6) if excess is not None else None,
                "max_drop": round(max_drop, 6),
                "status": status,
            }
        else:
            if trading_days_elapsed(entry_date, as_of, ex) >= h:
                res["missing_price"] = True
                res["missing_reasons"].append(f"missing_t+{h}")
                st = "missing"
            else:
                res["pending_horizons"].append(f"t+{h}")
                st = "pending"
            res["horizons"][hkey] = {
                "end_date": None,
                "end_close": None,
                "ret": None,
                "bench_ret": None,
                "excess": None,
                "max_drop": None,
                "status": st,
            }

    h5 = res["horizons"]["5d"]
    h20 = res["horizons"]["20d"]
    res["bucket_5d"] = classify_bucket(h5["ret"], h5["max_drop"], "5d")
    res["bucket_20d"] = classify_bucket(h20["ret"], h20["max_drop"], "20d")
    return res


def count_non_overlapping_20d_windows(dates: list[str], ex: str | None = None) -> int:
    """Maks antall ikke-overlappende 20-handelsdagersvinduer blant sorterte datoer (grådig intervalltelling)."""
    uniq = sorted({d[:10] for d in dates if d})
    if not uniq:
        return 0
    count = 1
    cur = uniq[0]
    for d in uniq[1:]:
        if trading_days_elapsed(cur, d, ex) >= 20:
            count += 1
            cur = d
    return count


def _stats(vals: list[float]) -> tuple[float | None, float | None]:
    if not vals:
        return None, None
    return round(sum(vals) / len(vals), 6), round(float(statistics.median(vals)), 6)


def summarize_slice(
    records: list[dict[str, Any]],
    *,
    include_buckets: bool = True,
    include_red_flags: bool = True,
    ex_for_windows: str | None = None,
) -> dict[str, Any]:
    n_events = len(records)
    n_tickers = len({r["ticker"] for r in records})
    dates = [r["event_date"] for r in records]
    n_dates = len(set(dates))
    matured_20d_dates = [r["event_date"] for r in records if r["horizons"]["20d"]["ret"] is not None]
    windows_20d = count_non_overlapping_20d_windows(matured_20d_dates, ex=ex_for_windows)

    flag_reasons: list[str] = []
    if n_events < MIN_EVENTS_FOR_OK:
        flag_reasons.append(f"n_events < {MIN_EVENTS_FOR_OK} ({n_events})")
    if windows_20d < MIN_NON_OVERLAPPING_20D_WINDOWS:
        flag_reasons.append(
            f"færre enn {MIN_NON_OVERLAPPING_20D_WINDOWS} ikke-overlappende 20-dagersvinduer ({windows_20d})"
        )
    flag = bool(flag_reasons)

    missing_count = sum(1 for r in records if r.get("missing_price"))
    pending_count = sum(1 for r in records if r.get("pending_horizons"))

    returns_block: dict[str, Any] = {}
    for h in HORIZONS:
        hkey = f"{h}d"
        rets = [r["horizons"][hkey]["ret"] for r in records if r["horizons"][hkey]["ret"] is not None]
        excs = [r["horizons"][hkey]["excess"] for r in records if r["horizons"][hkey]["excess"] is not None]
        drops = [r["horizons"][hkey]["max_drop"] for r in records if r["horizons"][hkey]["max_drop"] is not None]
        r_mean, r_med = _stats(rets)
        e_mean, e_med = _stats(excs)
        d_mean, d_med = _stats(drops)
        returns_block[hkey] = {
            "n": len(rets),
            "mean": r_mean,
            "median": r_med,
            "excess_n": len(excs),
            "excess_mean": e_mean,
            "excess_median": e_med,
            "max_drop_mean": d_mean,
            "max_drop_median": d_med,
        }

    out: dict[str, Any] = {
        "n_events": n_events,
        "n_tickers": n_tickers,
        "n_dates": n_dates,
        "non_overlapping_20d_windows": windows_20d,
        "flag": flag,
        "status": "FLAG" if flag else "OK",
        "flag_reasons": flag_reasons,
        "missing_price_count": missing_count,
        "pending_horizon_event_count": pending_count,
        "returns": returns_block,
    }

    if include_buckets:
        for hkey, field in (("5d", "bucket_5d"), ("20d", "bucket_20d")):
            classified = [r[field] for r in records if r.get(field) is not None]
            cnt = Counter(classified)
            n_cls = len(classified)
            out[f"buckets_{hkey}"] = {
                "n_classified": n_cls,
                "counts": {
                    b: {
                        "count": cnt.get(b, 0),
                        "share": round(cnt.get(b, 0) / n_cls, 6) if n_cls else None,
                    }
                    for b in BUCKET_NAMES
                },
            }

    if include_red_flags:
        checked = [r for r in records if r.get("red_flag_checked")]
        flagged = [r for r in records if r.get("has_red_flag")]
        by_flag: Counter[str] = Counter()
        for r in flagged:
            for fl in r.get("red_flags") or []:
                by_flag[fl] += 1
        out["red_flags"] = {
            "count": len(flagged),
            "checked": len(checked),
            "share_of_events": round(len(flagged) / n_events, 6) if n_events else None,
            "share_of_checked": round(len(flagged) / len(checked), 6) if checked else None,
            "by_flag": dict(sorted(by_flag.items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    return out


def _top_bottom(records: list[dict[str, Any]], hkey: str, k: int = 5) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    valid = [r for r in records if r["horizons"][hkey]["ret"] is not None]
    valid.sort(key=lambda r: (r["horizons"][hkey]["ret"], r["event_date"], r["ticker"]))

    def fmt(r: dict[str, Any]) -> dict[str, Any]:
        hd = r["horizons"][hkey]
        return {
            "event_date": r["event_date"],
            "entry_date": r["entry_date"],
            "ticker": r["ticker"],
            "market": r["market"],
            "benchmark": r["benchmark"],
            "types": r.get("types") or [],
            "ret": hd["ret"],
            "excess": hd["excess"],
            "max_drop": hd["max_drop"],
            "bucket": r.get(f"bucket_{hkey}"),
            "has_red_flag": bool(r.get("has_red_flag")),
        }

    bottom = [fmt(r) for r in valid[:k]]
    top = [fmt(r) for r in reversed(valid[-k:])] if valid else []
    return top, bottom


def build_summary(
    learn_raw_rows: list[dict[str, str]],
    list_exits_rows: list[dict[str, str]],
    learn_exits_rows: list[dict[str, str]],
    categories_rows: list[dict[str, str]],
    price_map: dict[str, dict[str, float]],
    as_of: str,
) -> dict[str, Any]:
    intakes_raw = extract_unique_intakes(learn_raw_rows)
    exits_raw = extract_exits(list_exits_rows, learn_exits_rows)
    rf_index = build_red_flag_index(categories_rows)

    bench_cache: dict[str, list[tuple[str, float]]] = {}
    intakes: list[dict[str, Any]] = []
    for ev in intakes_raw:
        checked, flags = lookup_red_flags(rf_index, ev["ticker"], ev["event_date"])
        ev_eval = evaluate_event(ev, price_map, as_of, bench_sorted_cache=bench_cache)
        ev_eval["red_flag_checked"] = checked
        ev_eval["red_flags"] = flags
        ev_eval["has_red_flag"] = bool(flags)
        intakes.append(ev_eval)

    exits: list[dict[str, Any]] = [
        evaluate_event(ex, price_map, as_of, bench_sorted_cache=bench_cache)
        for ex in exits_raw
    ]

    intakes_missing = [r for r in intakes if r["missing_price"]]
    exits_missing = [r for r in exits if r["missing_price"]]

    by_market_intakes: dict[str, Any] = {
        "oslo": summarize_slice([r for r in intakes if r["market"] == "oslo"], ex_for_windows="OSLO"),
        "usa": summarize_slice([r for r in intakes if r["market"] == "usa"], ex_for_windows="US"),
    }
    other_intakes = [r for r in intakes if r["market"] == "other"]
    if other_intakes:
        by_market_intakes["other"] = summarize_slice(other_intakes)

    all_types = sorted({t for r in intakes for t in r.get("types") or []})
    by_signal_type = {
        st: summarize_slice([r for r in intakes if st in (r.get("types") or [])])
        for st in all_types
    }

    insider_events = [r for r in intakes if "ose_insider_notices" in (r.get("types") or [])]
    insider_split = {
        "split_date": INSIDER_SPLIT_DATE,
        "before": summarize_slice([r for r in insider_events if r["event_date"] < INSIDER_SPLIT_DATE]),
        "from_split_date": summarize_slice([r for r in insider_events if r["event_date"] >= INSIDER_SPLIT_DATE]),
    }

    ta_events = [r for r in intakes if "theme_attention" in (r.get("types") or [])]
    theme_attention_split = {
        "confirmation_rule": "med bekreftelse = theme_attention sammen med minst én annen signaltype i learn_raw.types; uten bekreftelse = kun theme_attention",
        "with_confirmation": summarize_slice([r for r in ta_events if len(r["types"]) > 1]),
        "without_confirmation": summarize_slice([r for r in ta_events if r["types"] == ["theme_attention"]]),
    }

    top5_20d, bottom5_20d = _top_bottom(intakes, "20d", 5)
    top5_5d, bottom5_5d = _top_bottom(intakes, "5d", 5)

    by_market_exits: dict[str, Any] = {
        "oslo": summarize_slice([r for r in exits if r["market"] == "oslo"], include_buckets=False, include_red_flags=False, ex_for_windows="OSLO"),
        "usa": summarize_slice([r for r in exits if r["market"] == "usa"], include_buckets=False, include_red_flags=False, ex_for_windows="US"),
    }
    other_exits = [r for r in exits if r["market"] == "other"]
    if other_exits:
        by_market_exits["other"] = summarize_slice(other_exits, include_buckets=False, include_red_flags=False)

    by_source_exits = {
        "list_exits": summarize_slice([r for r in exits if "list_exits" in r["sources"]], include_buckets=False, include_red_flags=False),
        "learn_exits": summarize_slice([r for r in exits if "learn_exits" in r["sources"]], include_buckets=False, include_red_flags=False),
    }

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": as_of,
        "rules": {
            "reentry_gap_trading_days": REENTRY_GAP_TRADING_DAYS,
            "entry_price": "t+1 sluttkurs (første lukkede handelsdag etter event_date)",
            "horizons": "t+5, t+10 og t+20 målt som 5, 10 og 20 handelsdager etter t+1 entry-sluttkurs",
            "benchmarks": {"oslo": "OSEBX.OL", "usa": "SPY", "other": "SPY"},
            "flag_rule": f"FLAG når n_events < {MIN_EVENTS_FOR_OK} ELLER færre enn {MIN_NON_OVERLAPPING_20D_WINDOWS} ikke-overlappende 20-dagersvinduer",
            "bucket_names": list(BUCKET_NAMES),
            "bucket_thresholds": BUCKET_THRESHOLDS,
        },
        "missing_price_count": {
            "total": len(intakes_missing) + len(exits_missing),
            "intakes": len(intakes_missing),
            "exits": len(exits_missing),
            "intakes_tickers": sorted({r["ticker"] for r in intakes_missing}),
            "exits_tickers": sorted({r["ticker"] for r in exits_missing}),
        },
        "intakes": {
            "total": summarize_slice(intakes),
            "by_market": by_market_intakes,
            "top5_20d": top5_20d,
            "bottom5_20d": bottom5_20d,
            "top5_5d": top5_5d,
            "bottom5_5d": bottom5_5d,
            "by_signal_type": by_signal_type,
            "insider_split": insider_split,
            "theme_attention_split": theme_attention_split,
        },
        "exits": {
            "total": summarize_slice(exits, include_buckets=False, include_red_flags=False),
            "by_market": by_market_exits,
            "by_source": by_source_exits,
        },
    }


def _pct(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v * 100:+.2f} %"


def _share(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v * 100:.1f} %"


def _flag_txt(s: dict[str, Any]) -> str:
    if s["flag"]:
        return f"FLAG ({'; '.join(s['flag_reasons'])})"
    return "OK"


def _slice_row(label: str, s: dict[str, Any], hkey: str) -> str:
    r = s["returns"][hkey]
    return (
        f"| {label} | {s['n_events']} | {s['n_tickers']} | {s['n_dates']} | "
        f"{s['non_overlapping_20d_windows']} | {r['n']} | {_pct(r['mean'])} | {_pct(r['median'])} | "
        f"{_pct(r['excess_mean'])} | {_pct(r['excess_median'])} | {_pct(r['max_drop_median'])} | {_flag_txt(s)} |"
    )


def _bucket_table(title: str, slices: list[tuple[str, dict[str, Any]]], hkey: str) -> list[str]:
    lines = [
        f"### {title} ({hkey})",
        "",
        "| Utsnitt | Klassifisert | rett opp | fall-og-henting | fallende kniv | øvrig | Status |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for label, s in slices:
        b = s[f"buckets_{hkey}"]
        c = b["counts"]
        cells = [f"{c[name]['count']} ({_share(c[name]['share'])})" for name in BUCKET_NAMES]
        lines.append(f"| {label} | {b['n_classified']} | {' | '.join(cells)} | {_flag_txt(s)} |")
    lines.append("")
    return lines


def render_markdown(summary: dict[str, Any]) -> str:
    tot = summary["intakes"]["total"]
    ex_tot = summary["exits"]["total"]
    mp = summary["missing_price_count"]
    rf = tot["red_flags"]

    lines: list[str] = [
        "# Ukentlig atferdsoppsummering (intern logg)",
        "",
        f"- **Per dato (`as_of`):** {summary['as_of']}",
        f"- **Generert (UTC):** {summary['generated_at']}",
        f"- **Samlet inntaksstatus:** {_flag_txt(tot)}",
        f"- **Samlet utgangsstatus:** {_flag_txt(ex_tot)}",
        "",
        "## Nøkkeltall",
        "",
        f"- **Unike inntakshendelser:** `n_events={tot['n_events']}`, `n_tickers={tot['n_tickers']}`, `n_dates={tot['n_dates']}`, ikke-overlappende 20d-vinduer={tot['non_overlapping_20d_windows']}",
        f"- **Rød-flagg-andel (inntak, logget separat):** {rf['count']} av {tot['n_events']} hendelser ({_share(rf['share_of_events'])}); {rf['count']} av {rf['checked']} sjekket i `categories.csv` ({_share(rf['share_of_checked'])})",
        f"- **Utganger (`list_exits.csv` + kanonisk `learn_exits.csv`):** `n_events={ex_tot['n_events']}`, `n_tickers={ex_tot['n_tickers']}`, `n_dates={ex_tot['n_dates']}`, ikke-overlappende 20d-vinduer={ex_tot['non_overlapping_20d_windows']}",
        f"- **Manglende kurser (`missing_price_count`):** totalt **{mp['total']}** (inntak: {mp['intakes']}, utganger: {mp['exits']})",
        "",
        "## Definisjoner og bøtteterskler",
        "",
        f"- **Unikt inntak:** Første dag en ticker kommer inn i kanonisk `learn_raw.csv`, eller tilbake etter minst {REENTRY_GAP_TRADING_DAYS} åpne handelsdager ute av listen.",
        "- **Entry og horisonter:** Entry er `t+1` sluttkurs (første handelsdag etter hendelsesdato). `t+5`, `t+10` og `t+20` måles 5, 10 og 20 handelsdager etter entry. Maks fall måles på aksjens egen sluttkurs fra `t+1` entry. Meravkastning måles mot `OSEBX.OL` (`.OL`) og `SPY` (USA/øvrige).",
        f"- **Automatisk FLAG:** Utløses når `n_events < {MIN_EVENTS_FOR_OK}` ELLER færre enn {MIN_NON_OVERLAPPING_20D_WINDOWS} ikke-overlappende 20-dagersvinduer.",
        "- **Bøtter 5d:** `rett opp` (ret ≥ +3 %, maks fall > −3 %), `fall-og-henting` (maks fall ≤ −3 % og ret ≥ 0 %), `fallende kniv` (ret ≤ −3 %), `øvrig` (alle andre).",
        "- **Bøtter 20d:** `rett opp` (ret ≥ +5 %, maks fall > −5 %), `fall-og-henting` (maks fall ≤ −5 % og ret ≥ 0 %), `fallende kniv` (ret ≤ −5 %), `øvrig` (alle andre).",
        "",
        "## Inntak – avkastning og meravkastning",
        "",
    ]

    market_slices: list[tuple[str, dict[str, Any]]] = [
        ("Samlet", tot),
        ("Oslo (.OL vs OSEBX.OL)", summary["intakes"]["by_market"]["oslo"]),
        ("USA (vs SPY)", summary["intakes"]["by_market"]["usa"]),
    ]
    if "other" in summary["intakes"]["by_market"]:
        market_slices.append(("Øvrige børser (vs SPY)", summary["intakes"]["by_market"]["other"]))

    for hkey in ("5d", "10d", "20d"):
        lines.append(f"### Horisont {hkey}")
        lines.append("")
        lines.append("| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for label, s in market_slices:
            lines.append(_slice_row(label, s, hkey))
        lines.append("")

    lines.append("## Bøtter – Oslo vs USA (og samlet)")
    lines.append("")
    lines.extend(_bucket_table("Bøttefordeling", market_slices, "5d"))
    lines.extend(_bucket_table("Bøttefordeling", market_slices, "20d"))

    for hkey, title in (("20d", "Topp 5 og bunn 5 (20d)"), ("5d", "Topp 5 og bunn 5 (5d)")):
        lines.append(f"## {title}")
        lines.append("")
        for grp_label, key in (("Topp 5", f"top5_{hkey}"), ("Bunn 5", f"bottom5_{hkey}")):
            rows = summary["intakes"][key]
            lines.append(f"### {grp_label}")
            lines.append("")
            if not rows:
                lines.append("_Ingen ferdige hendelser ennå._")
                lines.append("")
                continue
            lines.append("| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |")
            lines.append("|---|---|---|---:|---:|---:|---|---|---|")
            for r in rows:
                lines.append(
                    f"| {r['event_date']} | {r['ticker']} | {r['market']} | {_pct(r['ret'])} | "
                    f"{_pct(r['excess'])} | {_pct(r['max_drop'])} | {r['bucket'] or '–'} | "
                    f"{'ja' if r['has_red_flag'] else 'nei'} | {', '.join(r['types']) or '–'} |"
                )
            lines.append("")

    lines.append("## Per signaltype (20d, snitt + median)")
    lines.append("")
    lines.append("| Signaltype | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for st, s in summary["intakes"]["by_signal_type"].items():
        lines.append(_slice_row(st, s, "20d"))
    lines.append("")

    ins = summary["intakes"]["insider_split"]
    ta = summary["intakes"]["theme_attention_split"]
    lines.append("## Spesialsplitt: innsidevarsler og theme_attention (20d)")
    lines.append("")
    lines.append("| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    lines.append(_slice_row(f"ose_insider_notices (< {INSIDER_SPLIT_DATE})", ins["before"], "20d"))
    lines.append(_slice_row(f"ose_insider_notices (>= {INSIDER_SPLIT_DATE})", ins["from_split_date"], "20d"))
    lines.append(_slice_row("theme_attention med bekreftelse", ta["with_confirmation"], "20d"))
    lines.append(_slice_row("theme_attention uten bekreftelse", ta["without_confirmation"], "20d"))
    lines.append("")

    lines.append("## Avkastning etter utgang (`list_exits.csv` + `learn_exits.csv`)")
    lines.append("")
    ex_slices: list[tuple[str, dict[str, Any]]] = [
        ("Alle utganger", ex_tot),
        ("Oslo (.OL vs OSEBX.OL)", summary["exits"]["by_market"]["oslo"]),
        ("USA (vs SPY)", summary["exits"]["by_market"]["usa"]),
        ("Kilde: list_exits.csv", summary["exits"]["by_source"]["list_exits"]),
        ("Kilde: learn_exits.csv", summary["exits"]["by_source"]["learn_exits"]),
    ]
    for hkey in ("5d", "10d", "20d"):
        lines.append(f"### Etter utgang – {hkey}")
        lines.append("")
        lines.append("| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for label, s in ex_slices:
            lines.append(_slice_row(label, s, hkey))
        lines.append("")

    lines.append("## Manglende kurser (`missing_price_count`)")
    lines.append("")
    lines.append(f"- Totalt: **{mp['total']}** (inntak: {mp['intakes']}, utganger: {mp['exits']})")
    if mp["intakes_tickers"]:
        lines.append(f"- Inntak-tickere med manglende kurs: {', '.join(mp['intakes_tickers'])}")
    if mp["exits_tickers"]:
        lines.append(f"- Utgang-tickere med manglende kurs: {', '.join(mp['exits_tickers'])}")
    lines.append("")
    return "\n".join(lines)


def fetch_yahoo_closes(
    tickers: list[str],
    start_date: str,
    end_date: str,
    batch_size: int = 80,
) -> dict[str, dict[str, float]]:
    """Henter daglige sluttkurser (auto_adjust=False) direkte fra Yahoo via yfinance."""
    import pandas as pd
    import yfinance as yf

    uniq = sorted({t.strip() for t in tickers if t and t.strip()})
    out: dict[str, dict[str, float]] = {t: {} for t in uniq}
    if not uniq:
        return out

    for i in range(0, len(uniq), batch_size):
        batch = uniq[i : i + batch_size]
        try:
            raw = yf.download(
                batch,
                start=start_date,
                end=end_date,
                progress=False,
                auto_adjust=False,
                threads=True,
            )
        except Exception as ex:
            print(f"[warn] yf.download batch {i}..{i+len(batch)} feilet: {ex}", file=sys.stderr)
            continue
        if raw is None or len(raw) == 0:
            continue
        if "Close" not in raw:
            continue
        close_df = raw["Close"]
        if isinstance(close_df, pd.Series):
            sym = batch[0]
            out[sym] = {str(idx)[:10]: float(val) for idx, val in close_df.dropna().items() if float(val) > 0}
        else:
            for sym in batch:
                if sym in close_df.columns:
                    col = close_df[sym].dropna()
                    out[sym] = {str(idx)[:10]: float(val) for idx, val in col.items() if float(val) > 0}
    return out


def _to_float(v: Any) -> float | None:
    try:
        s = str(v or "").strip()
        return float(s) if s else None
    except ValueError:
        return None


def _to_int(v: Any) -> int | None:
    try:
        s = str(v or "").strip()
        return int(float(s)) if s else None
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Bygg intern ukentlig atferdsoppsummering fra signal-tool-logger.")
    ap.add_argument("--as-of", default=date.today().isoformat(), help="Skjæringsdato YYYY-MM-DD (default: i dag)")
    ap.add_argument("--out-json", default=str(OUT_JSON))
    ap.add_argument("--out-md", default=str(OUT_MD))
    args = ap.parse_args(argv)

    as_of = args.as_of[:10]
    learn_raw = read_csv_rows(LOGS / "learn_raw.csv")
    list_exits = read_csv_rows(LOGS / "list_exits.csv")
    learn_exits = read_csv_rows(LOGS / "learn_exits.csv")
    categories = read_csv_rows(LOGS / "categories.csv")

    intakes_preview = extract_unique_intakes(learn_raw)
    exits_preview = extract_exits(list_exits, learn_exits)

    all_dates = [e["event_date"] for e in intakes_preview] + [e["event_date"] for e in exits_preview]
    min_date = min(all_dates) if all_dates else as_of
    start_fetch = (date.fromisoformat(min_date) - timedelta(days=10)).isoformat()
    end_fetch = (date.fromisoformat(as_of) + timedelta(days=2)).isoformat()

    tickers = sorted(
        {e["ticker"] for e in intakes_preview}
        | {e["ticker"] for e in exits_preview}
        | {"OSEBX.OL", "SPY"}
    )
    print(f"Henter Yahoo-sluttkurser for {len(tickers)} tickere ({start_fetch} .. {end_fetch})...", flush=True)
    price_map = fetch_yahoo_closes(tickers, start_fetch, end_fetch)

    summary = build_summary(learn_raw, list_exits, learn_exits, categories, price_map, as_of)
    md = render_markdown(summary)

    out_json = Path(args.out_json)
    out_md = Path(args.out_md)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(md, encoding="utf-8")

    tot = summary["intakes"]["total"]
    ex_tot = summary["exits"]["total"]
    mp = summary["missing_price_count"]
    print(
        f"Skrevet {out_json} og {out_md} | "
        f"inntak: n_events={tot['n_events']} n_tickers={tot['n_tickers']} n_dates={tot['n_dates']} status={tot['status']} | "
        f"utganger: n_events={ex_tot['n_events']} | missing_price_count={mp['total']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
