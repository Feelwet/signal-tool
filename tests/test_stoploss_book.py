"""Offline enhetstester for «Signal-boka med stop loss» (signal_stoploss_v1) og kort nr. 4 på portefolje.html."""
from __future__ import annotations

import csv
import html as H
import re
from pathlib import Path

from signaltool import portfolio as P
from signaltool import portfolio_books as B
from signaltool import portfolio_page as PP
from signaltool import testbooks_page as TB
from signaltool.portfolio_rules import RULES, RULES_VERSION


def _tk(ticker: str, *, cat: str = "kjop", score: int = 8, close: float = 100.0, d: str = "2026-10-01", flags: dict | None = None) -> dict:
    return {
        "ticker": ticker,
        "category": cat,
        "score": score,
        "cat_flags": flags or {},
        "stats": {"close": close, "last_date": d, "ret_20d": 0.08},
    }


def _snap(day: str, *tickers: dict) -> dict:
    return {"date": day, "tickers": list(tickers)}


def _rows(p: Path) -> list[dict]:
    return list(csv.DictReader(p.open(newline=""))) if p.exists() else []


def _step_sl(tmp_path: Path, day: str, *tickers: dict):
    tp, npth = B.paths("signal_stoploss_v1", tmp_path)
    return P.step(
        _snap(day, *tickers),
        10.0,
        {"osebx": 1500.0, "spx": 6000.0},
        tp,
        npth,
        rules=B.BOOKS["signal_stoploss_v1"],
        logs=tmp_path,
    )


def _open_position(tmp_path: Path, ticker: str = "AAA.OL", entry_px: float = 100.0):
    """Legger kjøpsordre 2026-10-01 og fyller den til t+1 sluttkurs 2026-10-02."""
    _step_sl(tmp_path, "2026-10-01", _tk(ticker, cat="kjop", close=99.0, d="2026-10-01"))
    _step_sl(tmp_path, "2026-10-02", _tk(ticker, cat="kjop", close=entry_px, d="2026-10-02"))
    tp, _ = B.paths("signal_stoploss_v1", tmp_path)
    fills = [r for r in _rows(tp) if r["event"] == "fill" and r["side"] == "buy"]
    assert len(fills) == 1
    assert float(fills[0]["price"]) == entry_px
    assert fills[0]["price_date"] == "2026-10-02"
    assert abs(float(fills[0]["cost_nok"]) - float(fills[0]["nok_value"]) * 0.002) < 0.02
    return tp


def test_buy_matches_signal_book_t_plus_1_and_cost(tmp_path):
    """Samme kjøp som Signal-boka (kun Kjøp), t+1 sluttkurs, 0,2 % kostnad, urørt rules_v1."""
    assert RULES_VERSION == "rules_v1" and RULES["stop_loss"] is None and RULES["hold_trading_days"] == 60
    R = B.BOOKS["signal_stoploss_v1"]
    assert R["buy_category"] == "kjop" and R["cost_each_way"] == 0.002
    assert R["stop_loss"] == -0.10 and R["trailing_stop_loss"] == -0.12 and R["hold_trading_days"] == 252

    d1_ts = [_tk("K1.OL", cat="kjop", score=9, close=100.0, d="2026-10-01"),
             _tk("H1.OL", cat="hold", score=10, close=50.0, d="2026-10-01"),
             _tk("W1.OL", cat="watch", score=10, close=50.0, d="2026-10-01")]
    d2_ts = [_tk("K1.OL", cat="kjop", score=9, close=102.0, d="2026-10-02"),
             _tk("H1.OL", cat="hold", score=10, close=51.0, d="2026-10-02"),
             _tk("W1.OL", cat="watch", score=10, close=51.0, d="2026-10-02")]

    # Kjør bok 1 (rules_v1) og bok 4 (signal_stoploss_v1) parallelt
    P.step(_snap("2026-10-01", *d1_ts), 10.0, {"osebx": 1500.0, "spx": 6000.0},
           tmp_path / "portfolio_trades.csv", tmp_path / "portfolio_nav.csv", logs=tmp_path)
    P.step(_snap("2026-10-02", *d2_ts), 10.0, {"osebx": 1500.0, "spx": 6000.0},
           tmp_path / "portfolio_trades.csv", tmp_path / "portfolio_nav.csv", logs=tmp_path)

    _step_sl(tmp_path, "2026-10-01", *d1_ts)
    _step_sl(tmp_path, "2026-10-02", *d2_ts)

    b1 = _rows(tmp_path / "portfolio_trades.csv")
    b4 = _rows(B.paths("signal_stoploss_v1", tmp_path)[0])
    assert [(r["ticker"], r["event"], r["side"], r["price"]) for r in b1] == [
        ("K1.OL", "order", "buy", ""), ("K1.OL", "fill", "buy", "102.0")
    ]
    assert [(r["ticker"], r["event"], r["side"], r["price"]) for r in b4] == [
        ("K1.OL", "order", "buy", ""), ("K1.OL", "fill", "buy", "102.0")
    ]
    assert abs(float(b4[1]["cost_nok"]) - float(b4[1]["nok_value"]) * 0.002) < 0.02


def test_sell_trigger_1_fixed_floor_minus_10_pct_next_close(tmp_path):
    """Salgsutløser 1: sluttkurs <= -10 % fra kjøpskurs -> salgsordre, fylles på neste sluttkurs (t+1)."""
    tp = _open_position(tmp_path, "AAA.OL", 100.0)
    # -9,9 % utløser IKKE salg
    _step_sl(tmp_path, "2026-10-05", _tk("AAA.OL", cat="hold", close=90.1, d="2026-10-05"))
    assert not [r for r in _rows(tp) if r["side"] == "sell"]

    # Eksakt -10 % (90,0) utløser salgsordre (men ikke fill samme dag)
    _step_sl(tmp_path, "2026-10-06", _tk("AAA.OL", cat="hold", close=90.0, d="2026-10-06"))
    sells = [r for r in _rows(tp) if r["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["event"] == "order" and "−10 %" in sells[0]["reason"]

    # Fylles på neste sluttkurs (t+1 = 88,5) med 0,2 % kostnad
    _step_sl(tmp_path, "2026-10-07", _tk("AAA.OL", cat="hold", close=88.5, d="2026-10-07"))
    fills = [r for r in _rows(tp) if r["side"] == "sell" and r["event"] == "fill"]
    assert len(fills) == 1 and float(fills[0]["price"]) == 88.5 and fills[0]["price_date"] == "2026-10-07"
    assert abs(float(fills[0]["cost_nok"]) - float(fills[0]["nok_value"]) * 0.002) < 0.02


def test_sell_trigger_2_trailing_minus_12_pct_from_peak_next_close(tmp_path):
    """Salgsutløser 2: sluttkurs <= -12 % fra høyeste sluttkurs etter kjøp -> salg på neste sluttkurs."""
    tp = _open_position(tmp_path, "BBB.OL", 100.0)
    # Stiger til ny topp 120,0
    _step_sl(tmp_path, "2026-10-05", _tk("BBB.OL", cat="hold", close=120.0, d="2026-10-05"))
    # Faller til 106,0 (-11,67 % fra 120) -> IKKE salg
    _step_sl(tmp_path, "2026-10-06", _tk("BBB.OL", cat="hold", close=106.0, d="2026-10-06"))
    assert not [r for r in _rows(tp) if r["side"] == "sell"]

    # Faller til 105,6 (eksakt -12 % fra topp 120,0, selv om +5,6 % over kjøpskurs 100!) -> salgsordre
    _step_sl(tmp_path, "2026-10-07", _tk("BBB.OL", cat="hold", close=105.6, d="2026-10-07"))
    sells = [r for r in _rows(tp) if r["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["event"] == "order" and "−12 %" in sells[0]["reason"]

    # Fylles på neste sluttkurs (t+1 = 104,0)
    _step_sl(tmp_path, "2026-10-08", _tk("BBB.OL", cat="hold", close=104.0, d="2026-10-08"))
    fills = [r for r in _rows(tp) if r["side"] == "sell" and r["event"] == "fill"]
    assert len(fills) == 1 and float(fills[0]["price"]) == 104.0 and fills[0]["price_date"] == "2026-10-08"


def test_sell_trigger_3_red_flag_next_close(tmp_path):
    """Salgsutløser 3: rødt flagg -> salgsordre, fylles på neste sluttkurs."""
    tp = _open_position(tmp_path, "CCC.OL", 100.0)
    _step_sl(tmp_path, "2026-10-05", _tk("CCC.OL", cat="hold", close=105.0, d="2026-10-05", flags={"red": "emisjon"}))
    sells = [r for r in _rows(tp) if r["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["event"] == "order" and sells[0]["reason"] == "rødt flagg"

    _step_sl(tmp_path, "2026-10-06", _tk("CCC.OL", cat="hold", close=103.0, d="2026-10-06"))
    fills = [r for r in _rows(tp) if r["side"] == "sell" and r["event"] == "fill"]
    assert len(fills) == 1 and float(fills[0]["price"]) == 103.0


def test_sell_trigger_4_category_drop_to_folg_or_lower_next_close(tmp_path):
    """Salgsutløser 4: kategorifall til Følg (watch) eller lavere -> salg på neste sluttkurs. Hold selges IKKE."""
    tp = _open_position(tmp_path, "DDD.OL", 100.0)
    _step_sl(tmp_path, "2026-10-05", _tk("DDD.OL", cat="hold", close=101.0, d="2026-10-05"))
    assert not [r for r in _rows(tp) if r["side"] == "sell"]

    _step_sl(tmp_path, "2026-10-06", _tk("DDD.OL", cat="watch", close=101.0, d="2026-10-06"))
    sells = [r for r in _rows(tp) if r["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["event"] == "order" and sells[0]["reason"] == "under Hold"

    _step_sl(tmp_path, "2026-10-07", _tk("DDD.OL", cat="watch", close=100.5, d="2026-10-07"))
    fills = [r for r in _rows(tp) if r["side"] == "sell" and r["event"] == "fill"]
    assert len(fills) == 1 and float(fills[0]["price"]) == 100.5


def test_sell_trigger_5_max_252_trading_days_and_book1_unchanged(tmp_path):
    """Salgsutløser 5: maks 252 handelsdager (mens urørt rules_v1 fortsatt selger ved 60 handelsdager og ikke på -10 %)."""
    tp4 = _open_position(tmp_path, "EEE.OL", 100.0)
    # 60 handelsdager etter 2026-10-02 er 2026-12-25 -> 2026-12-28 (61 busdays): bok 4 skal IKKE selge ennå
    _step_sl(tmp_path, "2026-12-28", _tk("EEE.OL", cat="hold", close=102.0, d="2026-12-28"))
    assert not [r for r in _rows(tp4) if r["side"] == "sell"]

    # 251 handelsdager etter 2026-10-02 er 2027-09-20 -> IKKE salg; 252 handelsdager er 2027-09-21/22 (beregnes med numpy)
    import numpy as np
    d251 = str(np.busday_offset("2026-10-02", 251))
    d252 = str(np.busday_offset("2026-10-02", 252))
    d253 = str(np.busday_offset("2026-10-02", 253))
    _step_sl(tmp_path, d251, _tk("EEE.OL", cat="hold", close=103.0, d=d251))
    assert not [r for r in _rows(tp4) if r["side"] == "sell"]
    _step_sl(tmp_path, d252, _tk("EEE.OL", cat="hold", close=103.0, d=d252))
    sells = [r for r in _rows(tp4) if r["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["event"] == "order" and sells[0]["reason"] == "252 handelsdager"
    _step_sl(tmp_path, d253, _tk("EEE.OL", cat="hold", close=104.0, d=d253))
    fills = [r for r in _rows(tp4) if r["side"] == "sell" and r["event"] == "fill"]
    assert len(fills) == 1 and float(fills[0]["price"]) == 104.0

    # Verifiser at urørt rules_v1 IKKE selger på -15 % fall (ingen stop loss) men selger på 60 handelsdager
    tp1, np1 = tmp_path / "b1_t.csv", tmp_path / "b1_n.csv"
    P.step(_snap("2026-10-01", _tk("FFF.OL", cat="kjop", close=99.0, d="2026-10-01")), 10.0, {}, tp1, np1, logs=tmp_path)
    P.step(_snap("2026-10-02", _tk("FFF.OL", cat="kjop", close=100.0, d="2026-10-02")), 10.0, {}, tp1, np1, logs=tmp_path)
    P.step(_snap("2026-10-05", _tk("FFF.OL", cat="hold", close=85.0, d="2026-10-05")), 10.0, {}, tp1, np1, logs=tmp_path)
    assert not [r for r in _rows(tp1) if r["side"] == "sell"]
    P.step(_snap("2026-12-28", _tk("FFF.OL", cat="hold", close=85.0, d="2026-12-28")), 10.0, {}, tp1, np1, logs=tmp_path)
    s1 = [r for r in _rows(tp1) if r["side"] == "sell"]
    assert len(s1) == 1 and s1[0]["reason"] == "60 handelsdager"


def test_portefolje_html_four_cards_lock_and_rules():
    """UxBot spec + AnalBot CLEAR: 4 kort med eksakte titler/undertekster, 30-lukkede-lås, regler-tekst og ingen synlig book-id på kortene."""
    snap = {"date": "2026-12-21", "tickers": [_tk("K1.OL", cat="kjop", close=100.0, d="2026-12-21")]}
    sec = TB.section_html(snap=snap)
    rules = TB.rules_html()
    full = PP.html(snap)

    # CSS: 2x2 på PC, 1 kol på mobil, 10px gap, min 12px skrift (ingen 11px)
    assert "grid-template-columns:minmax(0,1fr);gap:10px" in TB.CSS
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in TB.CSS
    assert "font-size:11px" not in TB.CSS
    assert ".tb-sub{margin:4px 0 0;font-size:12px;line-height:16px;color:#cbd5e1}" in TB.CSS

    # Eksakte 4 korttitler og undertekster (med ekte U+2212)
    expected = [
        ("Signal-boka", "Standard · ingen stop loss"),
        ("Signal-boka med stop loss", "Selger ved −12 % fra topp eller −10 % fra kjøp (kun risikostyring)"),
        ("Høy risiko", "Topp 10 etter score · 20 handelsdager"),
        ("Kontroll: tilfeldige kjøp", "Tilfeldig utvalg fra samme univers · sammenligning"),
    ]
    sec_text = H.unescape(re.sub("<[^>]+>", " ", sec))
    for title, sub in expected:
        assert f"<b>{title}</b>" in sec
        assert f'<p class="tb-sub">{sub}</p>' in sec

    # Ingen synlige tekniske ID-er på kortene (kun inne i sammenklappet Regler)
    for tech_id in ("rules_v1", "rules_v2", "signal_stoploss_v1", "hoy_risiko_v1", "kontroll_tilfeldig_v1"):
        assert tech_id not in sec_text

    # 30-lukkede-lås og ingen NAV-graf i testportefølje-seksjonen
    assert "<svg" not in sec and "polyline" not in sec
    assert "0 av 30 lukkede" in sec_text

    # Sammenklappet «Regler»-boks for stop loss-boka med påkrevd AnalBot-tekst og teknisk ID inne i <details>
    assert 'id="regler-signal_stoploss_v1"' in rules
    assert "<code>signal_stoploss_v1</code>" in rules
    rules_txt = H.unescape(re.sub("<[^>]+>", " ", rules))
    assert "neste sluttkurs" in rules_txt
    assert "rødt flagg" in rules_txt
    assert "kategorifall til Følg eller lavere" in rules_txt
    assert "maks 252 handelsdager" in rules_txt
    assert "halverte største enkelttap i historisk test" in rules_txt
    assert "ikke dokumentert høyere avkastning" in rules_txt
    assert 'id="tb-signal_stoploss_v1"' in full and 'id="regler-signal_stoploss_v1"' in full
