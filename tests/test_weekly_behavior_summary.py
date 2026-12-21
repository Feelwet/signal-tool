"""Offline enhetstester for scripts/weekly_behavior_summary.py (AnalBots 5 bindende krav + ScanBots spec)."""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import weekly_behavior_summary as WBS  # noqa: E402


def _make_weekdays(start: str, n: int) -> list[str]:
    cur = date.fromisoformat(start)
    out: list[str] = []
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _flat_series(days: list[str], price: float = 100.0) -> dict[str, float]:
    return {d: price for d in days}


def test_krav1_unique_intakes_and_reentry_gap():
    days = _make_weekdays("2026-09-01", 60)
    rows = [
        {"date": days[0], "ticker": "AAA.OL", "types": "ose_contracts", "score": "3.0", "rank": "1", "is_canonical": "false"},
        {"date": days[1], "ticker": "AAA.OL", "types": "ose_contracts", "score": "3.0", "rank": "1", "is_canonical": "true"},
        {"date": days[7], "ticker": "AAA.OL", "types": "ose_contracts", "score": "3.0", "rank": "1", "is_canonical": "true"},
        {"date": days[27], "ticker": "AAA.OL", "types": "ose_contracts", "score": "3.0", "rank": "1", "is_canonical": "true"},
        {"date": days[48], "ticker": "AAA.OL", "types": "ose_contracts|pead", "score": "4.0", "rank": "2", "is_canonical": "true"},
        {"date": days[1], "ticker": "NVDA", "types": "pead", "score": "5.0", "rank": "1", "is_canonical": "true"},
    ]
    events = WBS.extract_unique_intakes(rows)
    assert len(events) == 3
    assert [(e["ticker"], e["event_date"], e["reentry"]) for e in events] == [
        ("AAA.OL", days[1], False),
        ("NVDA", days[1], False),
        ("AAA.OL", days[48], True),
    ]
    assert events[2]["gap_trading_days"] == 20

    px = {
        "AAA.OL": _flat_series(days, 100.0),
        "NVDA": _flat_series(days, 100.0),
        "OSEBX.OL": _flat_series(days, 1000.0),
        "SPY": _flat_series(days, 500.0),
    }
    summary = WBS.build_summary(rows, [], [], [], px, as_of=days[-1])
    tot = summary["intakes"]["total"]
    assert tot["n_events"] == 3
    assert tot["n_tickers"] == 2
    assert tot["n_dates"] == 2


def test_krav2_max_drop_excess_buckets_and_red_flags():
    days = _make_weekdays("2026-09-01", 35)

    def make_path(entry_px: float, dip_px: float, end_px: float) -> dict[str, float]:
        s = {d: entry_px for d in days}
        s[days[5]] = dip_px
        s[days[6]] = end_px
        s[days[11]] = end_px
        s[days[21]] = end_px
        return s

    rows = [
        {"date": days[0], "ticker": "UP.OL", "types": "ose_contracts", "is_canonical": "true"},
        {"date": days[0], "ticker": "REC.OL", "types": "ose_contracts", "is_canonical": "true"},
        {"date": days[0], "ticker": "KNIFE", "types": "pead", "is_canonical": "true"},
        {"date": days[0], "ticker": "FLAT", "types": "theme_attention", "is_canonical": "true"},
    ]
    cats = [
        {"date": days[0], "ticker": "UP.OL", "flags": ""},
        {"date": days[0], "ticker": "REC.OL", "flags": "crash|illiquid"},
        {"date": days[0], "ticker": "KNIFE", "flags": ""},
        {"date": days[0], "ticker": "FLAT", "flags": "weak_px"},
    ]
    osebx = _flat_series(days, 100.0)
    osebx[days[21]] = 102.0
    spy = _flat_series(days, 100.0)
    spy[days[21]] = 104.0

    px = {
        "UP.OL": make_path(100.0, 98.0, 110.0),
        "REC.OL": make_path(100.0, 90.0, 102.0),
        "KNIFE": make_path(100.0, 88.0, 90.0),
        "FLAT": make_path(100.0, 98.0, 101.0),
        "OSEBX.OL": osebx,
        "SPY": spy,
    }
    summary = WBS.build_summary(rows, [], [], cats, px, as_of=days[-1])
    b20 = summary["intakes"]["total"]["buckets_20d"]["counts"]
    assert list(b20.keys()) == ["rett opp", "fall-og-henting", "fallende kniv", "øvrig"]
    assert b20["rett opp"]["count"] == 1
    assert b20["fall-og-henting"]["count"] == 1
    assert b20["fallende kniv"]["count"] == 1
    assert b20["øvrig"]["count"] == 1

    oslo_20 = summary["intakes"]["by_market"]["oslo"]["returns"]["20d"]
    usa_20 = summary["intakes"]["by_market"]["usa"]["returns"]["20d"]
    assert abs(oslo_20["excess_mean"] - 0.04) < 1e-6
    assert abs(usa_20["excess_mean"] - (-0.085)) < 1e-6

    rf = summary["intakes"]["total"]["red_flags"]
    assert rf["count"] == 2
    assert rf["checked"] == 4
    assert rf["share_of_events"] == 0.5
    assert rf["share_of_checked"] == 0.5
    assert rf["by_flag"]["crash"] == 1
    assert rf["by_flag"]["weak_px"] == 1


def test_krav3_mean_median_and_auto_flag():
    days = _make_weekdays("2026-07-01", 100)
    rows_one_window = [
        {"date": days[0], "ticker": f"T{i:02d}", "types": "pead", "is_canonical": "true"}
        for i in range(30)
    ]
    px = {"SPY": _flat_series(days, 100.0), "OSEBX.OL": _flat_series(days, 100.0)}
    for i in range(30):
        s = _flat_series(days, 100.0)
        s[days[21]] = 200.0 if i == 29 else 101.0
        px[f"T{i:02d}"] = s

    s1 = WBS.build_summary(rows_one_window, [], [], [], px, as_of=days[-1])
    t1 = s1["intakes"]["total"]
    assert t1["n_events"] == 30
    assert t1["non_overlapping_20d_windows"] == 1
    assert t1["flag"] is True
    assert t1["status"] == "FLAG"
    assert any("20-dagersvinduer" in r for r in t1["flag_reasons"])
    assert abs(t1["returns"]["20d"]["median"] - 0.01) < 1e-6
    assert t1["returns"]["20d"]["mean"] > t1["returns"]["20d"]["median"]

    rows_three_windows = [
        {"date": days[(i % 3) * 25], "ticker": f"T{i:02d}", "types": "pead", "is_canonical": "true"}
        for i in range(30)
    ]
    s2 = WBS.build_summary(rows_three_windows, [], [], [], px, as_of=days[-1])
    t2 = s2["intakes"]["total"]
    assert t2["n_events"] == 30
    assert t2["non_overlapping_20d_windows"] == 3
    assert t2["flag"] is False
    assert t2["status"] == "OK"
    assert t2["flag_reasons"] == []

    s3 = WBS.build_summary(rows_three_windows[:29], [], [], [], px, as_of=days[-1])
    t3 = s3["intakes"]["total"]
    assert t3["flag"] is True
    assert any("n_events < 30" in r for r in t3["flag_reasons"])


def test_krav4_and_5_missing_price_and_full_exit_coverage():
    days = _make_weekdays("2026-09-01", 35)
    learn_raw = [
        {"date": days[0], "ticker": "OK.OL", "types": "ose_insider_notices", "is_canonical": "true"},
        {"date": days[0], "ticker": "MISSING.OL", "types": "ose_contracts", "is_canonical": "true"},
    ]
    list_exits = [
        {"date": days[2], "ticker": "OLDEXIT", "code": "out_of_top60", "old_score": "2.5", "new_score": "0.5"},
    ]
    learn_exits = [
        {"date": days[2], "ticker": "OLDEXIT", "reason": "cut60", "is_canonical": "true"},
        {"date": days[2], "ticker": "GONE.OL", "reason": "for lite data", "is_canonical": "true"},
        {"date": days[2], "ticker": "IGN.OL", "reason": "cut60", "is_canonical": "false"},
    ]

    old_exit_px = _flat_series(days, 100.0)
    old_exit_px[days[8]] = 105.0
    old_exit_px[days[13]] = 110.0
    old_exit_px[days[23]] = 120.0

    px = {
        "OK.OL": _flat_series(days, 50.0),
        "OLDEXIT": old_exit_px,
        "OSEBX.OL": _flat_series(days, 1000.0),
        "SPY": _flat_series(days, 500.0),
    }

    summary = WBS.build_summary(learn_raw, list_exits, learn_exits, [], px, as_of=days[-1])
    mp = summary["missing_price_count"]
    assert mp["intakes"] == 1
    assert mp["exits"] == 1
    assert mp["total"] == 2
    assert mp["intakes_tickers"] == ["MISSING.OL"]
    assert mp["exits_tickers"] == ["GONE.OL"]

    ex_tot = summary["exits"]["total"]
    assert ex_tot["n_events"] == 2
    assert ex_tot["returns"]["5d"]["n"] == 1
    assert abs(ex_tot["returns"]["5d"]["mean"] - 0.05) < 1e-6
    assert abs(ex_tot["returns"]["10d"]["mean"] - 0.10) < 1e-6
    assert abs(ex_tot["returns"]["20d"]["mean"] - 0.20) < 1e-6

    md = WBS.render_markdown(summary)
    assert "FLAG" in md
    assert "øvrig" in md
    assert "missing_price_count" in md


def test_scanbot_insider_and_theme_attention_splits():
    days = _make_weekdays("2026-11-10", 35)
    learn_raw = [
        {"date": "2026-11-20", "ticker": "INS1.OL", "types": "ose_insider_notices", "is_canonical": "true"},
        {"date": "2026-11-28", "ticker": "INS2.OL", "types": "ose_insider_notices|price_move", "is_canonical": "true"},
        {"date": "2026-11-20", "ticker": "TA1", "types": "theme_attention", "is_canonical": "true"},
        {"date": "2026-11-20", "ticker": "TA2", "types": "theme_attention|pead", "is_canonical": "true"},
    ]
    px = {
        t: _flat_series(days, 100.0)
        for t in ("INS1.OL", "INS2.OL", "TA1", "TA2", "OSEBX.OL", "SPY")
    }
    summary = WBS.build_summary(learn_raw, [], [], [], px, as_of=days[-1])
    ins = summary["intakes"]["insider_split"]
    assert ins["split_date"] == "2026-11-28"
    assert ins["before"]["n_events"] == 1
    assert ins["from_split_date"]["n_events"] == 1

    ta = summary["intakes"]["theme_attention_split"]
    assert ta["without_confirmation"]["n_events"] == 1
    assert ta["with_confirmation"]["n_events"] == 1
