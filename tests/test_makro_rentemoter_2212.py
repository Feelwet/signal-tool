"""Feelwet 22.12: Makro viser eksakt dato for neste styringsrentemøte, også > 45 dager frem (over årsskiftet)."""
from datetime import date
from signaltool import inflation as I
from signaltool.collectors import calendar_cb as CB

T = date(2026, 12, 22)
S = {k: [[f"2026-{i:02d}", 2.0 + i / 10] for i in range(1, 12)] for k in ("NO", "SE", "DK", "EA", "UK", "US")}
INF = {"series": S, "cards": S, "forecasts": {}, "rates": {}}


def _html(cal=None, today=T):
    return I.html_block(INF, cal or [], today)


def test_official_inneholder_hver_bank():
    for src in ("Norges Bank", "Riksbank", "Bank of England", "Federal Reserve", "ECB"):
        assert any(e["source"] == src and e["date"] > "2026-12-22" for e in CB.OFFICIAL), src


def test_neste_mote_over_aarsskiftet_vises_med_dato():
    h = _html()
    for d in ("21.01.2027", "03.02.2027", "04.02.2027", "27.01.2027"):
        assert d in h, d
    assert "45 dagene" not in h


def test_dager_til_mote():
    h = _html()
    assert "om 30 dager" in h  # Norges Bank 21.01.2027 fra 22.12.2026


def test_ingen_45_dager_tekst_naar_dato_finnes():
    assert "ikke i kalenderen de neste 45 dagene" not in _html(today=date(2027, 3, 1))


def test_etter_siste_publiserte_dato_ingen_gjetning():
    h = _html(today=date(2028, 1, 15))
    assert "ikke publisert ennå" in h
    assert "2028" not in h.split("Neste møte")[1][:60] if "Neste møte" in h else True


def test_kalender_foran_official():
    cal = [{"date": "2026-12-30", "time": "", "source": "Norges Bank", "title": "Rentebeslutning", "kind": "sentralbank",
            "url": CB.NB_URL}]
    assert "30.12.2026" in _html(cal)


def test_danmark_folger_ecb():
    assert "følger ECB" in _html()
