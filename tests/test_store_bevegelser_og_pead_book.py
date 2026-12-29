"""Fast-data-tester for DEL A (store_bevegelser + spor_grunnrate) og DEL B (portfolio_pead_us_v1)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from signaltool import logmerge, pead_book, store_bevegelser as SB


def _make_df(dates, closes, volumes):
    return pd.DataFrame(
        {"Close": [float(c) for c in closes], "Volume": [float(v) for v in volumes]},
        index=pd.to_datetime(dates),
    )


def _write_csv(path: Path, header: list[str], rows: list[list]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def _read_dicts(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_repo_csv_headers_present_and_exact():
    root = Path(__file__).resolve().parent.parent / "logs"
    with open(root / "store_bevegelser.csv", encoding="utf-8") as f:
        assert f.readline().strip().split(",") == SB.STORE_COLS
    with open(root / "spor_grunnrate.csv", encoding="utf-8") as f:
        assert f.readline().strip().split(",") == SB.GRUNNRATE_COLS
    with open(root / "portfolio_pead_us_v1_trades.csv", encoding="utf-8") as f:
        assert f.readline().strip().split(",") == pead_book.PEAD_T_COLS
    with open(root / "portfolio_pead_us_v1_nav.csv", encoding="utf-8") as f:
        assert f.readline().strip().split(",") == pead_book.PEAD_N_COLS


def test_store_bevegelser_rules_dedup_spike_hull_turnover_and_grunnrate(tmp_path):
    # 50 handelsdager: dag 0 for sluttdato idx=49 er idx=29; 20 dager før dag 0 er idx=9..28
    dates = pd.bdate_range("2026-10-01", periods=50)
    d_start = dates[29].date().isoformat()
    d_end = dates[49].date().isoformat()

    # Oslo 1: A.OL stiger +40 % (100 -> 140), normal volum 1000 før dag 0 -> snitt omsetning = 100_000 NOK
    closes_a = [100.0] * 30 + [100.0 + 2.0 * k for k in range(1, 21)]
    vols_a = [1000.0] * 50

    # Oslo 2: B.OL stiger +25 % (ikke over 1.30 -> skal IKKE logges)
    closes_b = [100.0] * 30 + [125.0] * 20
    vols_b = [1000.0] * 50

    # Oslo 3: C.OL har enkeltdagshopp +35 % med volum 0 -> skal logges med mulig_datafeil
    closes_c = [100.0] * 35 + [135.0] * 15
    vols_c = [500.0] * 35 + [0.0] + [500.0] * 14

    # USA: US1 stiger +50 % (200 -> 300), volum 2000 før dag 0 -> snitt omsetning = 400_000 USD
    closes_u = [200.0] * 30 + [300.0] * 20
    vols_u = [2000.0] * 50

    prices_oslo = {
        "A.OL": _make_df(dates, closes_a, vols_a),
        "B.OL": _make_df(dates, closes_b, vols_b),
        "C.OL": _make_df(dates, closes_c, vols_c),
    }
    prices_us = {
        "US1": _make_df(dates, closes_u, vols_u),
    }

    cat_path = tmp_path / "categories.csv"
    _write_csv(
        cat_path,
        ["date", "ticker", "category", "score", "types"],
        [
            [d_start, "A.OL", "hold", "4.0", "ose_contract"],
            [d_start, "B.OL", "watch", "2.0", "theme_market"],
        ],
    )
    earn_path = tmp_path / "us30_yahoo_dates_log.csv"
    _write_csv(
        earn_path,
        ["fetched", "ticker", "earn_date_1", "earn_date_2", "eps_avg", "err"],
        [["2026-11-15T10:00:00", "US1", d_start, "", "2.5", ""]],
    )
    lr_path = tmp_path / "learn_raw.csv"
    _write_csv(lr_path, ["date", "ticker", "types"], [])

    store_p = tmp_path / "store_bevegelser.csv"
    grunn_p = tmp_path / "spor_grunnrate.csv"
    dq_p = tmp_path / "dq_flags.jsonl"

    res = SB.run(
        prices_oslo=prices_oslo,
        prices_us=prices_us,
        oslo_universe=["A.OL", "B.OL", "C.OL"],
        us_universe=["US1"],
        store_path=store_p,
        grunnrate_path=grunn_p,
        categories_path=cat_path,
        learn_raw_path=lr_path,
        us_earn_path=earn_path,
        dq_path=dq_p,
        now_utc="2026-12-29T05:20:00Z",
    )
    assert res["ok"] is True
    assert res["new_moves"] == 3

    rows = {r["ticker"]: r for r in _read_dicts(store_p)}
    assert set(rows.keys()) == {"A.OL", "C.OL", "US1"}

    assert rows["A.OL"]["marked"] == "Oslo"
    assert rows["A.OL"]["valuta"] == "NOK"
    assert rows["A.OL"]["startdato"] == d_start
    assert rows["A.OL"]["sluttdato"] == d_end
    assert rows["A.OL"]["oppgang_pct"] == "40.00"
    assert rows["A.OL"]["fanget"] == "ja"
    assert rows["A.OL"]["utloser"] == "kontrakt"
    assert rows["A.OL"]["snitt_omsetning_20d"] == "100000.00"

    assert rows["C.OL"]["fanget"] == "nei"
    assert "mulig_datafeil" in rows["C.OL"]["fanget_kilde"]
    assert rows["C.OL"]["utloser"] == "ukjent"

    assert rows["US1"]["marked"] == "USA"
    assert rows["US1"]["valuta"] == "USD"
    assert rows["US1"]["fanget"] == "nei"
    assert rows["US1"]["utloser"] == "kvartalstall"
    assert rows["US1"]["utloser_kilde"] == "scripts/us_earnings/us30_yahoo_dates_log.csv"
    assert rows["US1"]["snitt_omsetning_20d"] == "400000.00"

    # Spor-grunnrate sjekk
    gr = {(r["dato"], r["marked"], r["spor"]): (int(r["n_univers"]), int(r["n_med_spor"])) for r in _read_dicts(grunn_p)}
    assert gr[(d_start, "Oslo", "ose_contract")] == (3, 1)
    assert gr[(d_start, "Oslo", "alle_kategorier")] == (3, 2)
    assert gr[(d_start, "USA", "alle_kategorier")] == (1, 0)

    # Deduplisering: ny kjøring 5 handelsdager senere (startdato innen 20 handelsdager) skal ikke duplisere A.OL
    dates2 = pd.bdate_range("2026-10-01", periods=55)
    prices_oslo2 = {"A.OL": _make_df(dates2, closes_a + [150.0] * 5, [1000.0] * 55)}
    res2 = SB.run(
        prices_oslo=prices_oslo2,
        prices_us={},
        oslo_universe=["A.OL"],
        us_universe=[],
        store_path=store_p,
        grunnrate_path=grunn_p,
        categories_path=cat_path,
        learn_raw_path=lr_path,
        us_earn_path=earn_path,
        dq_path=dq_p,
        now_utc="2026-12-30T05:20:00Z",
    )
    assert res2["ok"] is True
    assert res2["new_moves"] == 0


def test_store_bevegelser_ukjent_hull_and_etterfylt_and_error_logging(tmp_path):
    dates = pd.bdate_range("2026-11-18", periods=30)
    closes = [100.0] * 10 + [150.0] * 20
    vols = [1000.0] * 30
    cat_path = tmp_path / "categories.csv"
    # categories.csv mangler dag 0 (hull, f.eks. 16.-18.12)
    _write_csv(cat_path, ["date", "ticker", "category", "score", "types"], [["2026-12-15", "HULL.OL", "hold", "3.0", "pead"]])
    store_p = tmp_path / "store_bevegelser.csv"
    grunn_p = tmp_path / "spor_grunnrate.csv"
    dq_p = tmp_path / "dq_flags.jsonl"

    res = SB.run(
        prices_oslo={"HULL.OL": _make_df(dates, closes, vols)},
        prices_us={},
        oslo_universe=["HULL.OL"],
        us_universe=[],
        as_of=dates[25].date().isoformat(),
        etterfylt=True,
        store_path=store_p,
        grunnrate_path=grunn_p,
        categories_path=cat_path,
        learn_raw_path=tmp_path / "missing_lr.csv",
        us_earn_path=tmp_path / "missing_earn.csv",
        dq_path=dq_p,
    )
    assert res["ok"] is True
    rows = _read_dicts(store_p)
    assert len(rows) == 1
    assert rows[0]["fanget"] == "ukjent_hull"
    assert "etterfylt" in rows[0]["fanget_kilde"]
    assert rows[0]["sluttdato"] == dates[25].date().isoformat()
    # Ingen grunnrate-rader skrives for en hulldato
    assert _read_dicts(grunn_p) == []

    # Feilhåndtering: ved unntak skrives ingen rader og feilen logges i dq_flags.jsonl
    res_err = SB.run(
        prices_oslo={"BAD": "ikke_en_dataframe"},  # type: ignore[dict-item]
        prices_us={},
        oslo_universe=["BAD"],
        us_universe=[],
        store_path=store_p,
        grunnrate_path=grunn_p,
        categories_path=cat_path,
        dq_path=dq_p,
    )
    assert res_err["ok"] is False
    assert len(_read_dicts(store_p)) == 1
    dq_lines = [json.loads(l) for l in dq_p.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(x["type"] == "store_bevegelser_error" for x in dq_lines)


def test_pead_book_frozen_constants():
    """Verner de frosne reglene for portfolio_pead_us_v1. Enhver endring skal feile denne testen."""
    assert pead_book.BOOK_ID == "pead_us_v1"
    assert pead_book.START_DATE == "2027-01-04"
    # Ikke frosset før 02.01.2027: begge skal være None. Når de fryses, låses de faktiske tallene her.
    assert pead_book.EPS_SURPRISE_MIN is None
    assert pead_book.REACTION_MIN is None
    assert pead_book.ENTRY_LAG_TRADING_DAYS == 1
    assert pead_book.MIN_ADV20_USD == 20_000_000.0
    assert pead_book.HOLD_TRADING_DAYS == 60
    assert pead_book.STOP_LOSS_PCT == -0.12
    assert pead_book.ROUND_TRIP_COST == 0.004
    assert pead_book.COST_EACH_WAY == 0.002
    assert pead_book.BENCHMARK == "SPY"
    assert pead_book.START_CAPITAL_NOK == 1_000_000.0
    assert pead_book.POS_PCT == 0.05
    assert pead_book.MAX_OPEN == 20


def _synthetic_pead_history(n=220, end_before="2027-01-04"):
    # 220 historiske rapporter i 2026: surprise 1..220 -> p80 ~ 176.2; ear 0.001..0.220 -> p80 ~ 0.1762
    dates = pd.date_range("2026-03-01", periods=n, freq="D")
    return pd.DataFrame({
        "ticker": [f"HIST{i}" for i in range(n)],
        "date": dates,
        "surprise": [float(i + 1) for i in range(n)],
        "ear": [float(i + 1) / 1000.0 for i in range(n)],
    })


def test_pead_book_empty_before_start_date_and_lifecycle_after(tmp_path, monkeypatch):
    monkeypatch.setattr(pead_book, "EPS_SURPRISE_MIN", 176.0)
    monkeypatch.setattr(pead_book, "REACTION_MIN", 0.176)
    trades_p = tmp_path / "portfolio_pead_us_v1_trades.csv"
    nav_p = tmp_path / "portfolio_pead_us_v1_nav.csv"
    dq_p = tmp_path / "dq_flags.jsonl"

    # Før 2027-01-04: boka skal eksistere tom uten handler eller NAV-rader
    r_pre = pead_book.step(as_of="2026-12-29", trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r_pre["ok"] is True
    assert r_pre["status"] == "waiting_for_start_date"
    assert _read_dicts(trades_p) == []
    assert _read_dicts(nav_p) == []

    # Bygg syntetisk prisserie fra 2026-12-01 til 2027-04-30 (nok til 20d adv + 65 handelsdager)
    bdays = pd.bdate_range("2026-12-01", periods=100)
    idx_start = int(bdays.searchsorted(pd.Timestamp("2027-01-04")))
    d0 = bdays[idx_start].date().isoformat()
    d1 = bdays[idx_start + 1].date().isoformat()
    d2 = bdays[idx_start + 2].date().isoformat()
    d3 = bdays[idx_start + 3].date().isoformat()
    d61 = bdays[idx_start + 61].date().isoformat()
    d62 = bdays[idx_start + 62].date().isoformat()

    # WIN: kvalifiserer (høy surprise, høy ear, adv20 = 30 MUSD), holder i 60 handelsdager
    win_c = [100.0] * 100
    win_v = [300_000.0] * 100  # 100 * 300k = 30 MUSD

    # STOP: kvalifiserer, men faller -15 % på d2 -> stop-loss på d2, selges på d3
    stop_c = [100.0] * (idx_start + 2) + [85.0] * (100 - idx_start - 2)
    stop_v = [300_000.0] * 100

    # ILLIQ: høy surprise og ear, men adv20 = 5 MUSD (< 20 MUSD) -> skal IKKE kjøpes
    illiq_c = [50.0] * 100
    illiq_v = [100_000.0] * 100  # 5 MUSD

    spy_c = [500.0 + 0.5 * i for i in range(100)]
    prices = {
        "SPY": _make_df(bdays, spy_c, [1_000_000.0] * 100),
        "WIN": _make_df(bdays, win_c, win_v),
        "STOP": _make_df(bdays, stop_c, stop_v),
        "ILLIQ": _make_df(bdays, illiq_c, illiq_v),
    }

    hist = _synthetic_pead_history()
    today_ev = pd.DataFrame([
        {"ticker": "WIN", "date": pd.Timestamp(d0), "surprise": 210.0, "ear": 0.21},
        {"ticker": "STOP", "date": pd.Timestamp(d0), "surprise": 205.0, "ear": 0.20},
        {"ticker": "ILLIQ", "date": pd.Timestamp(d0), "surprise": 215.0, "ear": 0.22},
    ])
    events_df = pd.concat([hist, today_ev], ignore_index=True)
    fx_map = {d.date().isoformat(): 10.0 for d in bdays}

    # Dag d0 (2027-01-04): legger kjøpsordrer for WIN og STOP, men IKKE ILLIQ
    r0 = pead_book.step(as_of=d0, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r0["ok"] is True
    t0 = _read_dicts(trades_p)
    assert [r["ticker"] for r in t0 if r["event"] == "order"] == ["WIN", "STOP"]

    # Dag d1: fyller begge kjøpsordrene på neste sluttkurs (d0 + 1) med 0,2 % kostnad
    r1 = pead_book.step(as_of=d1, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r1["ok"] is True and r1["n_open"] == 2
    fills1 = [r for r in _read_dicts(trades_p) if r["event"] == "fill" and r["side"] == "buy"]
    assert len(fills1) == 2
    for fl in fills1:
        assert fl["price_date"] == d1
        assert abs(float(fl["cost_nok"]) / float(fl["nok_value"]) - 0.002) < 1e-4

    # Dag d2: STOP har falt -15 % (<= -12 %) -> legger salgsordre
    r2 = pead_book.step(as_of=d2, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r2["ok"] is True
    sells2 = [r for r in _read_dicts(trades_p) if r["event"] == "order" and r["side"] == "sell"]
    assert len(sells2) == 1 and sells2[0]["ticker"] == "STOP" and "stop_loss" in sells2[0]["reason"]

    # Dag d3: STOP fylles ut
    r3 = pead_book.step(as_of=d3, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r3["ok"] is True and r3["n_open"] == 1

    # Dag d61 (60 handelsdager etter fill på d1): WIN får tidsutgang-ordre
    r61 = pead_book.step(as_of=d61, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r61["ok"] is True
    win_sell_orders = [r for r in _read_dicts(trades_p) if r["event"] == "order" and r["side"] == "sell" and r["ticker"] == "WIN"]
    assert len(win_sell_orders) == 1 and "60 handelsdager" in win_sell_orders[0]["reason"]

    # Dag d62: WIN fylles ut -> 0 åpne
    r62 = pead_book.step(as_of=d62, prices=prices, events_df=events_df, fx_map=fx_map, trades_path=trades_p, nav_path=nav_p, dq_path=dq_p)
    assert r62["ok"] is True and r62["n_open"] == 0

    navs = _read_dicts(nav_p)
    assert float(navs[0]["bench_index"]) == 100.0
    assert float(navs[-1]["bench_index"]) > 100.0


def test_logmerge_store_bevegelser_and_spor_grunnrate_append_only():
    head = ",".join(SB.STORE_COLS)
    origin = head + "\nA.OL,Oslo,2026-11-01,2026-12-01,35.00,nei,categories.csv,ukjent,,,2026-12-01T05:00:00Z,100000.00,NOK\n"
    ours = (
        head
        + "\nA.OL,Oslo,2026-11-01,2026-12-01,99.99,ja,changed,ukjent,,,2026-12-01T06:00:00Z,100000.00,NOK"
        + "\nA.OL,Oslo,2026-12-10,2027-01-10,42.00,ja,categories.csv,kontrakt,,,2027-01-10T05:00:00Z,150000.00,NOK\n"
    )
    merged = logmerge.merge(ours, origin, "logs/store_bevegelser.csv").splitlines()
    assert len(merged) == 3
    assert "35.00" in merged[1]  # origin-raden er urørt
    assert "2026-12-10" in merged[2]  # ny startdato for samme ticker bevart

    ghead = ",".join(SB.GRUNNRATE_COLS)
    g_origin = ghead + "\n2026-12-01,Oslo,ose_contract,270,5\n"
    g_ours = ghead + "\n2026-12-01,Oslo,ose_contract,270,99\n2026-12-01,Oslo,pead,270,2\n"
    g_merged = logmerge.merge(g_ours, g_origin, "logs/spor_grunnrate.csv").splitlines()
    assert len(g_merged) == 3
    assert g_merged[1] == "2026-12-01,Oslo,ose_contract,270,5"
    assert g_merged[2] == "2026-12-01,Oslo,pead,270,2"
