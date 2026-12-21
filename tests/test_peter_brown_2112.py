"""Peter Brown-siden (peter-brown.html): UxBot-oppsett og AnalBots ordrette tekster/statusord."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from signaltool import peter_brown_page as PBP
from signaltool import site as S
from signaltool import site_layout as L
from signaltool import tabbar as TB


def _build():
    mkt = PBP.load_market()
    snap = {"generated": "2026-12-21 01:00"}
    body = PBP.html_page(snap, market=mkt, now=datetime(2026, 12, 21, 1, 0, tzinfo=ZoneInfo("Europe/Oslo")))
    return S.page("Peter Brown", body, 0, snap)


def test_nav_and_tabbar_placement():
    nav_pairs = [(lbl, href) for lbl, href, _ in L.NAV]
    i_sb = nav_pairs.index(("Signal-boka", "portefolje.html"))
    assert nav_pairs[i_sb + 1] == ("Peter Brown", "peter-brown.html")
    assert ("peter-brown.html", "Peter Brown") in TB.MORE
    assert "peter-brown.html" in TB.MORE_ON


def test_title_subtitle_and_block_order():
    h = _build()
    assert "<h1>Peter Brown</h1>" in h
    assert "Våre regler, inspirert av Peter Brown. Ikke hans strategi. Ikke råd." in h
    order = [
        'id="pb-status"',
        'id="pb-metode"',
        'id="pb-risiko"',
        'id="pb-sektorer"',
        'id="pb-drivere"',
        'id="pb-tickere"',
        'id="pb-geo"',
    ]
    pos = [h.index(k) for k in order]
    assert pos == sorted(pos)


def test_analbot_verbatim_texts_and_statuses():
    h = _build()
    for st in (
        "ikke bestått",
        "FLAG, for få signalmåneder",
        "EPS-delen ikke bestått, omsetningsdelen ikke testet",
        "ikke testet",
    ):
        assert st in h
    # AnalBot 15.12 ordrette tekster for «Om metoden» og «Risiko og kostnader»
    for exact in (
        "Peter Brown, daglig leder i Renaissance Technologies, har sagt at selskapet ser etter mange små signaler som bare stemmer litt over halvparten av gangene. Sterke signaler ville for lengst vært handlet bort.",
        "Brown beskriver målet som å maksimere avkastningen ved et akseptabelt risikonivå, og sier at selskapet legger stor vekt på å kontrollere risiko.",
        "Brown sier at handelskostnader kan spise opp gevinsten hvis detaljene ikke er på plass.",
        "Bloomberg skriver at Renaissance legger stor vekt på handelskostnader og på hvordan egen handel påvirker markedet. For hvert nytt signal spør de om det faktisk er nytt, eller om det allerede ligger i det de har.",
        "R3 er målt etter 0,2 % kostnad. R1 og R2 er målt uten kostnad, fordi de ikke besto på bruttotall.",
        "Ingen av reglene er målt som en samlet portefølje med risiko. En kombinasjon av svake signaler er ikke testet.",
    ):
        assert exact in h
    # Ikke skriv at Renaissance brukte kurs og volum
    metode_sec = h[h.index('id="pb-metode"'):h.index('id="pb-risiko"')]
    assert "kurs og volum" not in metode_sec.lower()


def test_sectors_drivers_tickers_geo_neutrality():
    h = _build()
    sec = h[h.index('id="pb-sektorer"'):h.index('id="pb-drivere"')]
    for bad in ("medvind", "motvind", "sterk", "class=\"up\"", "class=\"down\""):
        assert bad not in sec.lower()
    assert "(amerikansk ETF)" in sec
    assert "Shipping" in sec and "Sjømat" in sec
    geo = h[h.index('id="pb-geo"'):]
    assert "oppmerksomhet, ikke bevist" in geo
