"""Del 2 (UxBot låst spec + AnalBot CLEAR 21.12.2026 + Spetalen):
- Siden 1. opptak (beregning, PRICE_HOLD, close_valid, farger/U+2212, fotnote)
- Plassering: index.html (erstatter 20d, 7 kolonner), tickere.html (sorterbar + Gjengangere 2+ + På lista nå|Ute nå|Alle),
  gatt-ut.html, ticker-detalj (rett ved siden av Siden siste inn + 1. opptak-markør), IKKE på portefolje.html
- Ticker-detalj: kun 3 faner (Oversikt, Nøkkeltall, Meldinger), Spetalen over-bretten stripe (Markedsverdi, Snitt dagsomsetning,
  Relativ utvikling vs OSEBX / S&P 500)
- Papirbok-historikk: vanlig norsk, resultat direkte fra logg, skjult når aldri handlet, 0 stk 404 for historiske tickere,
  historisk merking og «Kursdata mangler» ved manglende kursdata.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from signaltool import first_entry as FE
from signaltool import graf0612 as G6
from signaltool import overview as OV
from signaltool import paperbook_history as PBH
from signaltool import pricechart as PC
from signaltool import site as S
from signaltool import ticker_detail as TD


def _write_cat(tmp_path: Path, rows: list[dict]) -> Path:
    p = tmp_path / "categories.csv"
    cols = ["date", "ticker", "category", "price", "price_date", "benchmark", "score", "n_types", "types", "flags", "rangert"]
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    return p


def test_first_entry_multi_round_and_formatting(tmp_path):
    cat = _write_cat(tmp_path, [
        {"date": "2026-10-01", "ticker": "DFENS.OL", "category": "watch", "price": "10.0", "price_date": "2026-09-30"},
        {"date": "2026-10-02", "ticker": "DFENS.OL", "category": "hold", "price": "10.5", "price_date": "2026-10-01"},
        {"date": "2026-10-03", "ticker": "OTHER.OL", "category": "watch", "price": "20.0", "price_date": "2026-10-02"},
        {"date": "2026-10-04", "ticker": "DFENS.OL", "category": "kjop", "price": "11.0", "price_date": "2026-10-03"},
        {"date": "2026-10-05", "ticker": "OTHER.OL", "category": "watch", "price": "21.0", "price_date": "2026-10-04"},
        {"date": "2026-10-06", "ticker": "DFENS.OL", "category": "kjop", "price": "12.5", "price_date": "2026-10-05"},
        {"date": "2026-10-06", "ticker": "LOSER", "category": "watch", "price": "100.0", "price_date": "2026-10-02"},
        {"date": "2026-10-06", "ticker": "TEMA_ONLY", "category": "tema", "price": "50.0", "price_date": "2026-10-05"},
    ])
    pxs = {
        "DFENS.OL": [("2026-09-30", 10.0), ("2026-10-05", 12.5)],
        "OTHER.OL": [("2026-10-02", 20.0), ("2026-10-05", 22.0)],
        "LOSER": [("2026-10-02", 100.0), ("2026-10-05", 85.0)],
    }
    now = datetime(2026, 10, 6, 22, 0, tzinfo=timezone.utc)
    res = FE.compute_all(cat_path=cat, pxs=pxs, snap={"date": "2026-10-06", "tickers": []}, now=now, times={})

    assert "TEMA_ONLY" not in res
    df = res["DFENS.OL"]
    assert df["first_date"] == "2026-10-01"
    assert df["first_category"] == "Følg"
    assert df["rounds"] == 3
    assert df["days_on_list"] == 4
    assert df["on_list"] is True
    assert df["status"] == "På lista nå"
    assert df["ret"] == pytest.approx(0.25)

    txt, cls = FE.fmt_pct(df["ret"])
    assert txt == "+25,0 %" and cls == "up"
    assert FE.sub_overview(df) == "01.10 · 3 r."
    assert FE.sub_tickere(df) == "3 runder · 4 d"

    ot = res["OTHER.OL"]
    assert ot["on_list"] is False and ot["status"] == "Ute nå"

    ls = res["LOSER"]
    ltxt, lcls = FE.fmt_pct(ls["ret"])
    assert ltxt == "−15,0 %" and lcls == "down"  # ekte minustegn U+2212


def test_first_entry_price_hold_and_stale_and_unconfirmed(tmp_path):
    cat = _write_cat(tmp_path, [
        {"date": "2026-10-01", "ticker": "TECH.OL", "category": "watch", "price": "1.67", "price_date": "2026-09-30"},
        {"date": "2026-10-01", "ticker": "STALE.OL", "category": "watch", "price": "10.0", "price_date": "2026-09-30"},
        {"date": "2026-12-21", "ticker": "OPEN.OL", "category": "watch", "price": "10.0", "price_date": "2026-12-21"},
    ])
    pxs = {
        "TECH.OL": [("2026-09-30", 1.57), ("2026-12-18", 3.50)],
        "STALE.OL": [("2026-09-30", 10.0), ("2026-11-01", 12.0)],  # >10 dager gammel per 2026-12-21
        "OPEN.OL": [("2026-12-21", 11.0)],
    }
    # 10:00 UTC = 11:00 Oslo -> Oslo Børs ikke stengt ennå for 2026-12-21
    now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    res = FE.compute_all(cat_path=cat, pxs=pxs, snap={"date": "2026-12-21", "tickers": []}, now=now, times={})

    assert res["TECH.OL"]["ret"] is None and res["TECH.OL"]["state"] == "hold"
    assert "–" in FE.cell_html(res["TECH.OL"])
    assert res["STALE.OL"]["ret"] is None
    assert res["OPEN.OL"]["ret"] is None


def test_overview_replaces_20d_with_siden_1_opptak():
    snap = {
        "date": "2026-12-21",
        "generated": "2026-12-21 15:07",
        "tickers": [
            {"ticker": "DFENS.OL", "name": "Fjord Defence Group ASA", "score": 6.19, "points": {"ose_contracts": 3.0},
             "stats": {"ret_5d": 0.141, "ret_20d": 0.407, "last_date": "2026-12-18"}, "_risk": {"level": "Høy", "in_universe": 1}},
        ],
        "_fe": {
            "DFENS.OL": {"ticker": "DFENS.OL", "first_date": "2026-11-16", "first_category": "Følg",
                         "rounds": 3, "days_on_list": 18, "on_list": True, "status": "På lista nå", "ret": 0.335},
        },
        "themes": [],
    }
    h = OV.overview_v2_html(snap)
    assert '<th class="num">Siden 1. opptak</th>' in h
    assert '<th class="num">20d</th>' not in h
    # Beholder eksakt 7 kolonner i Toppkandidater-tabellen
    th_m = re.search(r'<table class="cand"><thead><tr>(.*?)</tr></thead>', h)
    assert th_m and len(re.findall(r"<th[ >]", th_m.group(1))) == 7
    assert "+33,5 %" in h
    assert "16.11 · 3 r." in h
    assert FE.FOOTNOTE in h


def test_paperbook_history_translations_and_log_result(tmp_path):
    tp = tmp_path / "portfolio_hoy_risiko_v1_trades.csv"
    cols = ["rules_version", "event", "order_id", "run_date", "signal_date", "ticker", "side", "reason",
            "price_date", "price", "currency", "fx", "shares", "nok_value", "cost_nok", "fx_effect_nok",
            "pnl_nok", "signal_types", "category"]
    with tp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerow({"rules_version": "hoy_risiko_v1", "event": "fill", "order_id": "o1", "run_date": "2026-11-01",
                    "ticker": "EQNR.OL", "side": "buy", "reason": "topp10 20d>0", "price_date": "2026-11-02",
                    "price": "250.0", "currency": "NOK", "shares": "100", "nok_value": "25000", "cost_nok": "50",
                    "signal_types": "ose_contract", "category": "watch"})
        w.writerow({"rules_version": "hoy_risiko_v1", "event": "fill", "order_id": "o2", "run_date": "2026-12-01",
                    "ticker": "EQNR.OL", "side": "sell", "reason": "20 handelsdager", "price_date": "2026-12-02",
                    "price": "275.0", "currency": "NOK", "shares": "100", "nok_value": "27500", "cost_nok": "55",
                    "pnl_nok": "2395"})

    res = PBH.load_all(logs=tmp_path)
    assert "EQNR.OL" in res and len(res["EQNR.OL"]) == 1
    tr = res["EQNR.OL"][0]
    assert tr["book"] == "Høy risiko"
    assert tr["status"] == "sold"
    # Resultat hentet direkte fra logg: 2395 / (25000 + 50) * 100 = 9.56...% (ikke rå 10.0%!)
    assert tr["pct"] == pytest.approx(100.0 * 2395 / 25050)
    assert "kontrakt (Newsweb)" in tr["buy_reason"]
    assert tr["sell_reason"] == "Solgt etter 20 handelsdager"

    html = PBH.box_html(res["EQNR.OL"])
    assert "Papirbok-historikk" in html
    assert "Høy risiko" in html
    assert "Solgt 02.12.2026" in html
    assert "rules_v1" not in html and "rules_v2" not in html and "theme_attention" not in html
    assert PBH.box_html([]) == ""

    # Kontroll-bok: ingen rå seed= i synlig tekst
    assert "seed" not in PBH.translate_buy_reason("kontroll_tilfeldig_v1", {"reason": "tilfeldig seed=219667133"}).lower()


def test_ticker_detail_3_tabs_spetalen_strip_and_historical_page():
    px = [(f"2026-11-{d:02d}", 100.0 + d) for d in range(1, 25)]
    idx = {"OSEBX.OL": [(f"2026-11-{d:02d}", 1000.0 + d * 2) for d in range(1, 25)]}
    e = {
        "ticker": "DFENS.OL", "name": "Fjord Defence Group ASA", "score": 6.19,
        "points": {"ose_contracts": 3.0}, "evidence": [{"text": "Kontrakt", "url": "https://example.com"}],
        "flags": [], "themes": [], "why": "Test", "risks": "Test",
        "stats": {"close": 124.0, "ret_1d": 0.01, "ret_5d": 0.05, "ret_20d": 0.2, "last_date": "2026-11-24"},
        "decision": {"avg_turnover_20d": 15_000_000, "market_cap": 1_200_000_000},
        "_px": px, "_px_date": "2026-11-24", "_idx_cl": idx,
        "_nk": {"ticker": "DFENS.OL", "fields": [{"key": "mcap", "label": "Børsverdi", "value": "1,2 mrd NOK"}], "date": "2026-11-24"},
        "_fe": {"ticker": "DFENS.OL", "first_date": "2026-11-05", "first_price_date": "2026-11-05",
                "first_category": "Følg", "rounds": 2, "days_on_list": 12, "on_list": True,
                "status": "På lista nå", "entry_price": 105.0, "last_price": 124.0, "ret": 0.181},
        "_pb_trades": [{"book": "Høy risiko", "status": "open", "buy_date": "2026-11-10", "buy_price": 110.0,
                        "currency": "NOK", "buy_reason": "Topp 10 med positiv 20d-utvikling",
                        "sell_date": None, "sell_price": None, "sell_reason": "–", "pct": 12.3}],
    }
    h = S.ticker_page(e, {})
    tabs = re.findall(r'role="tab"[^>]*>([^<]+)', h)
    assert [t.strip() for t in tabs] == ["Oversikt", "Nøkkeltall", "Meldinger"]
    assert "Markedsverdi" in h and "Snitt dagsomsetning" in h and "Relativ utvikling" in h and "OSEBX" in h
    assert "Siden 1. opptak" in h and "Siden siste inn" in h
    assert "1. opptak 05.11" in h
    assert "Kjøp 10.11" in h
    assert "Papirbok-historikk" in h
    assert FE.FOOTNOTE in h

    # Historisk / avnotert ticker uten kursdata: tydelig merket, aldri 0
    he = {"ticker": "OLD.OL", "name": "Gammelt AS", "_px": None, "_px_date": None, "_nk": None,
          "_fe": {"ticker": "OLD.OL", "first_date": "2026-10-01", "first_category": "Følg",
                  "rounds": 1, "days_on_list": 5, "on_list": False, "status": "Ute nå", "ret": None, "reason": "mangler fersk sluttkurs"},
          "_pb_trades": [{"book": "Kontroll", "status": "sold", "buy_date": "2026-10-02", "buy_price": 50.0,
                          "currency": "NOK", "buy_reason": "Tilfeldig trukket kontrollkjøp",
                          "sell_date": "2026-10-30", "sell_price": 45.0, "sell_reason": "Solgt etter 20 handelsdager", "pct": -10.4}]}
    hh = S.historical_ticker_page(he)
    assert "Historisk handel" in hh
    assert "ikke en aktiv kandidat i dag" in hh
    assert "Kursdata mangler" in hh
    assert "Papirbok-historikk" in hh


def test_gatt_ut_has_siden_1_opptak_and_portefolje_does_not():
    ex_html = G6.exits_html(
        [{"dato": "2026-12-18", "ticker": "DFENS.OL", "kode": "below_threshold", "arsak": "under grense",
          "horisont_lukket": "2027-01-15", "venter": True}],
        "2026-12-21",
        {"DFENS.OL"},
        fe_map={"DFENS.OL": {"first_date": "2026-11-16", "first_category": "Følg", "rounds": 3,
                             "days_on_list": 18, "on_list": False, "ret": 0.142}},
    )
    assert "Siden 1. opptak" in ex_html
    assert "+14,2 %" in ex_html
    assert FE.FOOTNOTE in ex_html

    # Signal-boka skal IKKE vise Siden 1. opptak
    pf_html = G6.portfolio_html(G6.portfolio_data(), "21.12")
    assert "Siden 1. opptak" not in pf_html


@pytest.mark.live_logs
def test_all_traded_paperbook_tickers_have_pages_zero_404():
    traded = PBH.all_traded_tickers()
    assert len(traded) > 0
    # Alle historisk handlede tickere oversettes uten rå tekniske navn
    pb = PBH.load_all()
    for t in traded:
        assert t in pb and len(pb[t]) >= 1
        html = PBH.box_html(pb[t])
        assert "rules_v1" not in html and "rules_v2" not in html and "theme_attention" not in html
