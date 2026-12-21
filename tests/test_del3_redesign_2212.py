"""Del 3 redesign (22.12.2026): Sektorer, Sektor-detalj, Makro & kalender, Nyheter & temaer, Peter Brown."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from signaltool import first_entry as FE
from signaltool import nyheter_page as NP
from signaltool import peter_brown_page as PBP
from signaltool import sectors as SEC
from signaltool import site as S
from signaltool import sitecheck as SC


def test_sectors_index_distinguishes_oslo_basket_and_us_etf_without_jargon():
    h = SEC.index_html()
    assert "US-ETF (USD)" in h
    assert "Oslo-kurv (NOK)" in h
    assert "6 av 7; NRS.OL mangler kurs" in h
    assert "Oppfyller krav" in h
    for bad in ("◆ CLEAR", "CLEAR ≠", "rules_v1", "rules_v2", "theme_attention"):
        assert bad not in h


def test_sector_median_pe_rules():
    # Ignorerer <= 0, None, tekst; returnerer None hvis n < 3
    assert SEC.sector_median_pe([10.0, 12.0]) == (None, 2)
    assert SEC.sector_median_pe([-5.0, 0.0, None, "abc", 8.0, 14.0]) == (None, 2)
    # n >= 3 gir eksakt median
    med, n = SEC.sector_median_pe([-10.0, 0.0, 8.0, 12.0, 20.0])
    assert n == 3 and med == 12.0
    med2, n2 = SEC.sector_median_pe([6.0, 10.0, 14.0, 22.0])
    assert n2 == 4 and med2 == 12.0


def test_sector_detail_pe_n_lt_3_and_first_entry_column():
    snap_few = {
        "tickers": [
            {"ticker": "EQNR.OL", "decision": {"trailingPE": 9.5}},
            {"ticker": "AKRBP.OL", "decision": {"trailingPE": -4.0}},
            {"ticker": "VAR.OL", "decision": {"trailingPE": 11.2}},
        ]
    }
    fe_map = {
        "EQNR.OL": {"ret": -0.052, "first_date": "2026-10-15"},
        "AKRBP.OL": {"ret": 0.124, "first_date": "2026-11-02"},
        "VAR.OL": {"ret": None, "first_date": "2026-11-10"},  # f.eks. PRICE_HOLD / ubekreftet sluttkurs
    }
    h_few = SEC.sector_html("energi", snap=snap_few, fe_map=fe_map, ticker_pages={S.slug("EQNR.OL")})
    # n=2 (< 3) -> median skal vise «–» + fotnote om Yahoo trailing P/E
    assert "n=2 (&lt; 3 gyldige · viser «–»)" in h_few
    assert "Yahoo trailing P/E" in h_few
    # Siden 1. opptak med ekte minustegn U+2212 og fotnote
    assert "Siden 1. opptak" in h_few
    assert "\u22125,2" in h_few
    assert "+12,4" in h_few
    assert FE.FOOTNOTE in h_few
    assert f"../ticker/{S.slug('EQNR.OL')}.html" in h_few
    assert "Oppfyller krav" in h_few
    for bad in ("◆ CLEAR", "CLEAR ≠", "rules_v1", "rules_v2", "theme_attention"):
        assert bad not in h_few

    # Med n >= 3 gyldige P/E > 0 skal faktisk median vises
    snap_ok = {
        "tickers": [
            {"ticker": "EQNR.OL", "decision": {"trailingPE": 8.0}},
            {"ticker": "AKRBP.OL", "decision": {"trailingPE": 12.0}},
            {"ticker": "VAR.OL", "decision": {"trailingPE": 16.0}},
        ]
    }
    h_ok = SEC.sector_html("energi", snap=snap_ok, fe_map=fe_map)
    assert "12,0x" in h_ok
    assert "n=3 gyldige (Yahoo trailing P/E)" in h_ok


def test_makro_and_kalender_tabs_and_honest_fallbacks():
    snap = {
        "date": "2026-12-22",
        "generated": "2026-12-22 00:30",
        "macro": {
            "inflation": {
                "rates": {"NO": {"rate": 4.5, "date": "2026-12-18", "source": "Norges Bank"}},
                "cards": {"NO": [["2026-11", 3.3]]},
            },
            "series": [],
        },
        "nok_fx": {"EURNOK": [10.65, 10.70], "USDNOK": [9.95, 9.996]},
        "calendar": [{"date": "2027-01-27", "time": "20:00", "kind": "Sentralbank", "source": "Fed FOMC", "title": "Rentebeslutning"}],
    }
    h = S.makro_page(snap)
    assert "Makro &amp; kalender" in h
    assert 'data-mktab="makro"' in h and 'data-mktab="kalender"' in h
    assert "4,50 %" in h and "3,3 %" in h and "10,700" in h
    assert "Rentebeslutning" in h
    for bad in ("rules_v1", "rules_v2", "theme_attention"):
        assert bad not in h

    # Manglende tall gir «–», aldri oppdiktede verdier
    h_empty = S.makro_page({"date": "2026-12-22", "macro": {}, "calendar": []})
    assert "–" in h_empty


def test_nyheter_and_temaer_tabs_and_sitecheck_needles():
    h = NP.html({}, themes_html="<div>Temascore test</div>", themes_count=10)
    assert "Nyheter &amp; temaer" in h
    assert 'data-nntab="nyheter"' in h and 'data-nntab="temaer"' in h
    assert "Temascore test" in h
    for needle in SC.REQUIRED["nyheter.html"]:
        assert needle in h
    for bad in ("rules_v1", "rules_v2", "theme_attention"):
        assert bad not in h


def test_peter_brown_del3_frozen_label_and_norsk_badge():
    mkt = PBP.load_market()
    h = PBP.html_page({"generated": "2026-12-22 00:30"}, market=mkt, now=datetime(2026, 12, 22, 0, 30, tzinfo=ZoneInfo("Europe/Oslo")))
    assert "24.10.2026" in h
    assert "6 av 7; NRS.OL mangler kurs" in h
    assert "Oppfyller krav" in h
    assert 'data-pbtab="status"' in h and 'data-pbtab="drivere"' in h and 'data-pbtab="tickere"' in h and 'data-pbtab="metode"' in h
    assert "CLEAR fra AnalBot" not in h
    assert "◆ CLEAR" not in h
    for bad in ("rules_v1", "rules_v2", "theme_attention"):
        assert bad not in h
