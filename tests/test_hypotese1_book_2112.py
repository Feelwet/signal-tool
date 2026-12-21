"""Enhetstester for Hypotese 1 (likviditet + kvalitet uten røde flagg) — AnalBot CLEAR 21.12.2026."""
from __future__ import annotations

import csv
import re
from datetime import date, timedelta
from pathlib import Path

from signaltool import logmerge as LM
from signaltool import paperbook_history as PBH
from signaltool import portfolio as P
from signaltool import portfolio_books as B
from signaltool import portfolio_page as PP
from signaltool import testbooks_page as T
from signaltool.portfolio_rules import RULES


def _mk_ticker(
    ticker: str,
    *,
    category: str = "watch",
    score: float = 5.0,
    cat_types: dict | None = None,
    cat_flags: list | None = None,
    cat_flag_keys: list | None = None,
    close: float = 100.0,
    sma50: float = 90.0,
    ret_5d: float = 0.03,
    ret_20d: float = 0.08,
    adv20: float | None = -1.0,
    last_date: str = "2026-12-10",
    decision: dict | None = None,
    points: dict | None = None,
) -> dict:
    if adv20 == -1.0:
        adv20 = 10_000_000.0 if ticker.endswith(".OL") else 30_000_000.0
    return {
        "ticker": ticker,
        "category": category,
        "score": score,
        "cat_types": {"ose_contract": "Newsweb"} if cat_types is None else cat_types,
        "cat_flags": [] if cat_flags is None else cat_flags,
        "cat_flag_keys": [] if cat_flag_keys is None else cat_flag_keys,
        "cat_benchmark": "OSEBX.OL" if ticker.endswith(".OL") else "SPY",
        "points": points or {},
        "decision": decision or {},
        "stats": {
            "close": close,
            "sma50": sma50,
            "ret_5d": ret_5d,
            "ret_20d": ret_20d,
            "adv20": adv20,
            "last_date": last_date,
        },
    }


BENCH_RET20 = {"OSEBX.OL": 0.02, "SPY": 0.03}


def test_entry_event_signals_and_no_theme_attention():
    # Alle fire konkrete hendelsessignaler godtas
    for kind in ("ose_contract", "gov_contract", "pead", "pead_tt"):
        e = _mk_ticker("EQNR.OL", cat_types={kind: "kilde"})
        assert B.hyp1_qualifies(e, BENCH_RET20), f"{kind} skal godtas"

    # Ren temaoppmerksomhet / tema_market / insider / volum skal ALDRI godtas
    for bad_types, pts in (
        ({}, {"theme_attention": 4.0}),
        ({"theme_market": "olje"}, {"theme_attention": 3.0}),
        ({"insider_cluster": "CEO"}, {}),
        ({"tema_kat": "tema"}, {}),
        ({}, {"unusual_volume": 2.0, "price_move": 2.0}),
    ):
        e = _mk_ticker("EQNR.OL", cat_types=bad_types, points=pts)
        assert not B.hyp1_qualifies(e, BENCH_RET20), f"{bad_types}/{pts} skal avvises"


def test_entry_red_flags_ma50_rel20_and_no_200d_requirement():
    # Røde flagg blokkerer
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", cat_flags=["kort fall"]), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", cat_flag_keys=["crash"]), BENCH_RET20)

    # Under eller lik 50d-snitt blokkerer
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", close=90.0, sma50=90.0), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", close=89.0, sma50=90.0), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", close=100.0, sma50=None), BENCH_RET20)

    # Svakere enn eller lik indeks siste 20d blokkerer
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", ret_20d=0.02), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", ret_20d=0.01), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", ret_20d=0.08), {})

    # Ingen 200d-krav: godtas selv om sma200 mangler eller kurs < sma200
    e_no200 = _mk_ticker("KOG.OL", close=100.0, sma50=90.0, ret_20d=0.05, decision={"sma200": 150.0})
    assert B.hyp1_qualifies(e_no200, BENCH_RET20)


def test_entry_liquidity_floors_oslo_and_usa():
    # Oslo: >= 5 000 000 NOK
    assert B.hyp1_qualifies(_mk_ticker("KOG.OL", adv20=5_000_000.0), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", adv20=4_999_999.0), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("KOG.OL", adv20=None), BENCH_RET20)

    # USA: >= 20 000 000 USD
    assert B.hyp1_qualifies(_mk_ticker("NVDA", cat_types={"gov_contract": "DoD"}, adv20=20_000_000.0), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("NVDA", cat_types={"gov_contract": "DoD"}, adv20=19_999_999.0), BENCH_RET20)

    # ETF og ikke-Oslo/USA-børser avvises
    assert not B.hyp1_qualifies(_mk_ticker("SPY", cat_types={"gov_contract": "DoD"}, adv20=1e9), BENCH_RET20)
    assert not B.hyp1_qualifies(_mk_ticker("NKT.CO", cat_types={"ose_contract": "x"}, adv20=1e9), BENCH_RET20)


def test_logging_market_stretched_and_cost_model(tmp_path):
    """Logger marked (Oslo/USA) + strukket/ikke-strukket per handel, og bruker 0,2 % kostnad hver vei."""
    snap1 = {
        "date": "2026-12-10",
        "categories_meta": {"bench_ret20": BENCH_RET20},
        "tickers": [
            # Oslo, ikke-strukket
            _mk_ticker("KOG.OL", score=8.0, close=100.0, sma50=90.0, ret_5d=0.02, ret_20d=0.08, adv20=12_000_000.0, last_date="2026-12-10"),
            # USA, strukket (ret_5d >= 10 %)
            _mk_ticker("LMT", score=7.0, cat_types={"gov_contract": "DoD"}, close=100.0, sma50=90.0, ret_5d=0.12, ret_20d=0.09, adv20=50_000_000.0, last_date="2026-12-10"),
            # Avvises (ren temaoppmerksomhet)
            _mk_ticker("TEMA.OL", score=9.0, cat_types={}, points={"theme_attention": 5.0}, adv20=20_000_000.0, last_date="2026-12-10"),
        ],
    }
    snap2 = {
        "date": "2026-12-11",
        "categories_meta": {"bench_ret20": BENCH_RET20},
        "tickers": [
            _mk_ticker("KOG.OL", score=8.0, close=102.0, sma50=90.0, ret_5d=0.03, ret_20d=0.09, adv20=12_000_000.0, last_date="2026-12-11"),
            _mk_ticker("LMT", score=7.0, cat_types={"gov_contract": "DoD"}, close=105.0, sma50=90.0, ret_5d=0.14, ret_20d=0.11, adv20=50_000_000.0, last_date="2026-12-11"),
        ],
    }
    bench = {"osebx": 1400.0, "spx": 6000.0}
    tp, npth = B.paths("hypotese1_v1", tmp_path)
    ann = B.hyp1_annotator({})

    B.run(snap1, {}, 10.5, bench, logs=tmp_path, closed=None)
    B.run(snap2, {}, 10.5, bench, logs=tmp_path, closed=None)

    rows = P._read(tp)
    buys = [r for r in rows if r["event"] == "fill" and r["side"] == "buy"]
    assert {r["ticker"] for r in buys} == {"KOG.OL", "LMT"}

    by_t = {r["ticker"]: r for r in buys}
    assert by_t["KOG.OL"]["marked"] == "Oslo"
    assert by_t["KOG.OL"]["strukket"] == "ikke-strukket"
    assert by_t["LMT"]["marked"] == "USA"
    assert by_t["LMT"]["strukket"] == "strukket"

    # 0,2 % kostnad hver vei
    for r in buys:
        nok = float(r["nok_value"])
        cost = float(r["cost_nok"])
        assert abs(cost - round(nok * 0.002, 2)) <= 0.01

    # paperbook_history leser Hypotese 1 pent
    hist = PBH.load_all(tmp_path)
    assert "KOG.OL" in hist and "LMT" in hist
    hyp_rows = [x for x in hist["KOG.OL"] if x["book_key"] == "hypotese1_v1"]
    assert len(hyp_rows) == 1
    assert "Hypotese 1" in hyp_rows[0]["buy_reason"]


def test_exits_fixed_stoploss_trailing_stoploss_and_60d_max_hold(tmp_path):
    """Stop loss -10 % fra kjøp, -12 % trailing fra topp, og maks 60 handelsdager (selger IKKE på Følg)."""
    bench = {"osebx": 1400.0, "spx": 6000.0}

    def run_book(sub: str, days: list[tuple[str, float, list]]):
        d = tmp_path / sub
        d.mkdir()
        tp, npth = B.paths("hypotese1_v1", d)
        for i, (day, px, flags) in enumerate(days):
            e = _mk_ticker("KOG.OL", category="watch", close=px, sma50=80.0, ret_20d=0.08, adv20=10_000_000.0,
                           cat_flags=flags, last_date=day)
            snap = {"date": day, "categories_meta": {"bench_ret20": BENCH_RET20}, "tickers": [e]}
            picks = B.hyp1_candidates(snap) if i == 0 else []
            P.step(snap, 10.5, bench, tp, npth, rules=B.HYPOTESE1, picks=picks,
                   why_buy="Hypotese 1", cols=B.HYP1_COLS, annotate=B.hyp1_annotator({}),
                   logs=d, closed=None)
        return P._read(tp)

    # 1) Fast stop loss -10 % fra kjøp (kjøp på 100, fall til 90 -> salgsordre, fyll neste dag med 0,2 % kostnad)
    r_sl = run_book("sl", [
        ("2026-12-01", 100.0, []),
        ("2026-12-02", 100.0, []),   # fill buy @ 100
        ("2026-12-03", 90.0, []),    # -10 % -> sell order
        ("2026-12-04", 89.0, []),    # fill sell @ 89
    ])
    sells = [r for r in r_sl if r["side"] == "sell" and r["event"] == "order"]
    assert len(sells) == 1 and "−10 %" in sells[0]["reason"]
    sell_fill = [r for r in r_sl if r["side"] == "sell" and r["event"] == "fill"][0]
    assert abs(float(sell_fill["cost_nok"]) - round(float(sell_fill["nok_value"]) * 0.002, 2)) <= 0.01

    # 2) Trailing stop loss -12 % fra topp (kjøp på 100, topp 125, fall til 110 = -12 % fra 125)
    r_tr = run_book("tr", [
        ("2026-12-01", 100.0, []),
        ("2026-12-02", 100.0, []),   # fill buy @ 100
        ("2026-12-03", 125.0, []),   # ny topp 125
        ("2026-12-04", 110.0, []),   # 110 <= 125 * 0.88 -> trailing stop loss
        ("2026-12-07", 109.0, []),   # fill sell
    ])
    sells_tr = [r for r in r_tr if r["side"] == "sell" and r["event"] == "order"]
    assert len(sells_tr) == 1 and "−12 %" in sells_tr[0]["reason"]

    # 3) Maks 60 handelsdager (kjøp 2026-09-02, fortsatt åpen dag 59, selger på dag 60; selges IKKE på kategori watch)
    # 2026-09-02 -> 60 virkedager senere er 2026-11-25 (np.busday_count('2026-09-02', '2026-11-25') == 60)
    r_60 = run_book("h60", [
        ("2026-09-01", 100.0, []),
        ("2026-09-02", 100.0, []),   # fill buy
        ("2026-11-24", 105.0, []),   # 59 virkedager -> fortsatt åpen (selv med category='watch')
        ("2026-11-25", 105.0, []),   # 60 virkedager -> sell order
        ("2026-11-26", 105.0, []),   # fill sell
    ])
    sells_60 = [r for r in r_60 if r["side"] == "sell" and r["event"] == "order"]
    assert len(sells_60) == 1 and sells_60[0]["run_date"] == "2026-11-25" and "60 handelsdager" in sells_60[0]["reason"]


def test_portefolje_card_rules_30_lock_and_no_jargon(tmp_path):
    snap = {
        "date": "2026-12-21",
        "categories_meta": {"bench_ret20": BENCH_RET20},
        "tickers": [_mk_ticker("KOG.OL", adv20=10_000_000.0)],
    }
    sec = T.section_html(tmp_path, tmp_path / "gs.csv", snap=snap)
    rules = T.rules_html(tmp_path, tmp_path / "gs.csv")
    assert 'id="tb-hypotese1_v1"' in sec
    assert "Hypotese 1: hendelse og likviditet" in sec
    assert "under måling" in sec.lower()
    assert "0 av 30" in sec
    assert "<svg" not in sec

    assert 'id="regler-hypotese1_v1"' in rules
    rtxt = re.sub("<[^>]+>", " ", rules)
    for must in ("5 mill. NOK", "20 mill. USD", "−10 %", "−12 %", "60 handelsdager", "0,2 %", "Oslo eller USA", "strukket eller ikke-strukket"):
        assert must in rtxt, f"Mangler '{must}' i regelboksen"

    # Aldri intern sjargong i offentlig tekst
    for bad in ("theme_attention", "rules_v1", "rules_v2", "FLAG", "robust"):
        assert bad not in sec, f"Uønsket intern tekst '{bad}' i section_html"
        assert bad not in rtxt, f"Uønsket intern tekst '{bad}' i rules_html"


def test_frozen_signal_boka_untouched_and_logmerge_wired():
    assert RULES["version"] == "rules_v1"
    assert RULES["buy_category"] == "kjop"
    assert RULES["hold_trading_days"] == 60
    assert RULES["stop_loss"] is None
    assert RULES["sell_on_folg_or_lower"] is True
    assert RULES["cost_each_way"] == 0.002
    assert ("logs/portfolio_hypotese1_v1_trades.csv", "logs/portfolio_hypotese1_v1_nav.csv") in LM.BOOK_PAIRS
