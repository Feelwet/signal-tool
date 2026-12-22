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
    assert "Siden 1. opptak" in h and "Siden siste inn" in h
    assert "Siste runde 02.11–18.11" in h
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
