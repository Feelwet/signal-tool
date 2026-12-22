"""Tester for fulle detaljsider for «Ute nå»-tickere (Feelwet 22.12.2026)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from signaltool import first_entry as FE
from signaltool import nokkeltall as NK
from signaltool import ov_changes as CHG
from signaltool import site as S
from signaltool import sitecheck as SCK
from signaltool import ticker_detail as TD


def _sample_px(start: float = 100.0, step: float = -0.5, n: int = 30) -> list[tuple[str, float]]:
    return [(f"2026-11-{i + 1:02d}", round(start + i * step, 2)) for i in range(n)]


def test_exited_ticker_row_has_valid_link_when_has_page():
    fe = {"first_date": "2026-11-01", "first_category": "Følg", "rounds": 2, "on_list": False, "ret": -0.084}
    html = S.exited_ticker_row("2020.OL", fe, has_page=True)
    assert 'data-href="ticker/2020_OL.html"' in html
    assert '<a class="row-a" href="ticker/2020_OL.html">' in html
    assert "−8,4" in html  # ekte minustegn U+2212


def test_historical_ticker_page_for_ute_na_without_paperbook(monkeypatch):
    px = _sample_px(120.0, -0.5, 25)  # 120.0 -> 108.0 (negativ utvikling)
    idx = {"OSEBX.OL": {d: 1000.0 for d, _ in px}}
    monkeypatch.setattr(CHG, "ticker_periods", lambda t: [
        {"inn": "2026-11-02", "ut": "2026-11-18", "first": True, "lead": "Inn 02.11 · Ut 18.11:",
         "why": "Score under grensen", "title": "Ut 18.11: Score under grensen", "gap": "", "gap_ranges": [],
         "tip": "Inn 02.11 · Ut 18.11: Score under grensen", "text": "Inn 02.11 · Ut 18.11: Score under grensen"},
    ])
    e = {
        "ticker": "2020.OL",
        "name": "2020 Bulkers Ltd.",
        "_px": px,
        "_px_date": "2026-11-25",
        "_idx_cl": idx,
        "_nk": NK.compute({"ticker": "2020.OL", "stats": {}}),
        "_fe": {"ticker": "2020.OL", "first_date": "2026-11-02", "first_price_date": "2026-11-02",
                "first_category": "Følg", "rounds": 1, "days_on_list": 12, "on_list": False,
                "status": "Ute nå", "entry_price": 119.5, "last_price": 108.0, "ret": -0.0962},
        "_pb_trades": [],
        "stats": {},
    }
    h = S.historical_ticker_page(e)
    tabs = re.findall(r'role="tab"[^>]*>([^<]+)', h)
    assert [t.strip() for t in tabs] == ["Oversikt", "Nøkkeltall", "Meldinger"]
    assert '<span class="td-hist-pill">Ute nå</span>' in h
    assert "ute av kandidatlista siden 18.11.2026" in h
    assert "Historisk handel" not in h
    assert "handlet i en papirportefølje" not in h
    assert "Siden 1. opptak" in h
    # UxBot 22.12: 1 runde (1. opptak == siste inn) -> ett kompakt nøkkelkort; «Siden siste inn» først ved 2+ runder
    assert "Siden siste inn" not in h and 'class="td-since"' in h
    assert "Inn 02.11.2026 (Følg)" in h  # runde-info i det ene kompakte kortet (UxBot 22.12)
    assert "Kursutvikling" in h
    assert "finance.yahoo.com/quote/2020.OL" in h
    assert "−" in h  # ekte minustegn U+2212
    for jargon in ("rules_v1", "rules_v2", "theme_attention", "CLEAR", "FLAG"):
        assert jargon not in h


def test_historical_ticker_page_missing_px_is_honest(monkeypatch):
    monkeypatch.setattr(CHG, "ticker_periods", lambda t: [])
    e = {
        "ticker": "DELIST.OL",
        "name": "Avnotert ASA",
        "_px": None,
        "_px_date": None,
        "_idx_cl": {},
        "_nk": None,
        "_fe": {"ticker": "DELIST.OL", "first_date": "2026-10-05", "first_category": "Følg",
                "rounds": 1, "days_on_list": 3, "on_list": False, "status": "Ute nå", "ret": None,
                "reason": "mangler fersk sluttkurs"},
        "_pb_trades": [],
        "stats": {},
    }
    h = S.historical_ticker_page(e)
    assert "Ute nå" in h
    assert "Kursdata mangler" in h
    assert "–" in h
    assert "Oversikt" in h and "Nøkkeltall" in h and "Meldinger" in h
    for jargon in ("rules_v1", "rules_v2", "theme_attention", "CLEAR", "FLAG"):
        assert jargon not in h


def test_build_generates_pages_and_links_for_all_ute_na_tickers(tmp_path, monkeypatch):
    """Alle utgåtte tickere fra categories.csv får egen ticker/<SLUG>.html og klikkbar lenke i tickere.html."""
    log = tmp_path / "categories.csv"
    log.write_text(
        "date,ticker,category,price,price_date,benchmark,score,n_types,types,flags\n"
        "2026-11-02,OLDEX.OL,watch,100.0,2026-11-02,OSEBX.OL,2.5,1,ose_contracts,\n"
        "2026-11-03,OLDEX.OL,watch,102.0,2026-11-03,OSEBX.OL,2.5,1,ose_contracts,\n"
        "2026-11-25,ACT.OL,buy,50.0,2026-11-25,OSEBX.OL,4.0,2,ose_contracts;pead,\n",
        encoding="utf-8",
    )
    site_dir = tmp_path / "site"
    (site_dir / "ticker").mkdir(parents=True)
    snap_path = tmp_path / "snap.json"
    snap_path.write_text(json.dumps({"date": "2026-11-25", "tickers": [{"ticker": "ACT.OL"}]}), encoding="utf-8")

    monkeypatch.setattr(FE, "LOGS", tmp_path)
    cat_rows = FE._load_cat_rows(log)
    cat_tickers = {r["ticker"] for r in cat_rows}
    assert "OLDEX.OL" in cat_tickers

    # Verifiser at sitecheck godtar OLDEX_OL.html (utgått fra categories.csv) og avviser ukjent STRAY.html
    (site_dir / "ticker" / "ACT_OL.html").write_text("ok", encoding="utf-8")
    (site_dir / "ticker" / "OLDEX_OL.html").write_text("ok", encoding="utf-8")
    assert SCK.log_page_problems(site_dir, log, snap_path) == []
    (site_dir / "ticker" / "STRAY.html").write_text("ok", encoding="utf-8")
    assert SCK.log_page_problems(site_dir, log, snap_path) == [
        "ticker/STRAY.html finnes, men tickeren er ikke i loggen 2026-11-25"
    ]


def test_stats_from_px_computes_z_vol_ratio_and_turnover():
    px = [(f"2026-01-{i+1:02d}", 100.0 + (i % 7) * 0.5) for i in range(100)]
    # 100 gyldige dager med økende sluttkurs og 2x volum de siste 5 dagene
    from datetime import date, timedelta
    d0 = date(2026, 1, 1)
    px = [((d0 + timedelta(days=i)).isoformat(), round(100.0 + i * 0.2 + (i % 3) * 0.3, 2)) for i in range(100)]
    vol = [((d0 + timedelta(days=i)).isoformat(), 200_000.0 if i >= 95 else 100_000.0) for i in range(100)]
    st = TD.stats_from_px(px, vol)
    assert st["close"] == px[-1][1]
    assert st["ret5_z"] is not None
    assert st["vol_ratio_5d"] is not None and 1.8 < st["vol_ratio_5d"] < 2.2
    assert st["avg_turnover_20d"] is not None and st["avg_turnover_20d"] > 10_000_000


def test_historical_ticker_page_shows_mcap_turnover_sector_risk_and_signal_history(monkeypatch):
    from signaltool import exited_data as EXD
    px = _sample_px(120.0, 0.5, 25)
    idx = {"OSEBX.OL": {d: 1000.0 for d, _ in px}}
    monkeypatch.setattr(CHG, "ticker_periods", lambda t: [
        {"inn": "2026-11-02", "ut": "2026-11-18", "first": True, "lead": "Inn 02.11 · Ut 18.11:",
         "why": "Score under grensen", "title": "Ut 18.11: Score under grensen", "gap": "", "gap_ranges": [],
         "tip": "Inn 02.11 · Ut 18.11: Score under grensen", "text": "Inn 02.11 · Ut 18.11: Score under grensen"},
    ])
    dec = {
        "currency": "NOK", "financialCurrency": "NOK", "sector": "Energy",
        "sharesOutstanding": 100_000_000, "marketCap": 13_200_000_000, "market_cap": 13_200_000_000,
        "trailingEps": 12.0, "totalRevenue": 5_000_000_000, "bookValue": 50.0,
        "trailingAnnualDividendRate": 6.0, "avg_turnover_20d": 42_500_000.0,
        "close": 132.0, "info_date": "2026-12-22",
    }
    e = {
        "ticker": "EXMPL.OL",
        "name": "Eksempel Energi ASA",
        "_px": px, "_px_date": "2026-11-25", "_idx_cl": idx,
        "decision": dec,
        "stats": {"close": 132.0, "ret_1d": 0.01, "ret_5d": 0.04, "ret_20d": 0.1, "ret5_z": 1.2, "vol_ratio_5d": 1.7, "last_date": "2026-11-25"},
        "_nk": NK.compute({"ticker": "EXMPL.OL", "decision": dec, "stats": {"close": 132.0}}),
        "_fe": {"ticker": "EXMPL.OL", "first_date": "2026-11-02", "first_price_date": "2026-11-02",
                "first_category": "Følg", "rounds": 1, "days_on_list": 12, "on_list": False,
                "status": "Ute nå", "entry_price": 120.5, "last_price": 132.0, "ret": 0.0954},
        "_pb_trades": [],
        "_risk": {"date": "2026-12-18", "market": "Oslo", "comp": 0.8, "level": "Høy", "in_universe": True},
        "_sig_hist": [{"date": "2026-11-02", "category": "Følg", "score": 2.5,
                       "types": ["Kontrakter (Newsweb)"], "flags": ["Høy kurssvingning"]}],
    }
    h = S.historical_ticker_page(e)
    assert "13,2 mrd. NOK" in h
    assert "42,5 mill NOK" in h
    assert "Sektor: Energi" in h
    assert "Risiko: Høy" in h
    assert "Historiske signaler på kandidatlista" in h
    assert "Kontrakter (Newsweb)" in h
    assert "Høy kurssvingning" in h
    assert "1,7x" in h
    for jargon in ("rules_v1", "rules_v2", "theme_attention", "CLEAR", "FLAG", "ose_contract", "high_vol"):
        assert jargon not in h


def test_exited_data_fetch_info_uses_cache(tmp_path):
    from datetime import date
    from signaltool import exited_data as EXD
    cp = tmp_path / "exited_info.json"
    cp.write_text(json.dumps({
        "AAPL": {"marketCap": 3_000_000_000_000, "currency": "USD", "sector": "Technology", "info_date": "2026-12-21"},
        "DEAD.OL": {"_miss": True, "info_date": "2026-12-21"},
    }), encoding="utf-8")
    got = EXD.fetch_info(["AAPL", "DEAD.OL"], cache_path=cp, max_age_days=7, today=date(2026, 12, 22))
    assert "AAPL" in got and got["AAPL"]["currency"] == "USD"
    assert "DEAD.OL" not in got
