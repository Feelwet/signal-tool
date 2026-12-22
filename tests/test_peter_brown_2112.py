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
    nav_hrefs = [h for _, href, sub in L.NAV for h in ([href] if href else [x for x, _ in sub])]
    assert "peter-brown.html" in nav_hrefs and "portefolje.html" in nav_hrefs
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
        "For få signalmåneder",
        "EPS-delen ikke bestått, omsetningsdelen ikke testet",
        "ikke testet",
    ):
        assert st in h
    for exact in (
        "Målet er å få mest mulig avkastning til et akseptabelt risikonivå («maximize return, which we call mu, at an acceptable level of risk, which we call sigma»).",
        "We don't impose our own judgment on how the markets behave",
        "the transaction costs will just eat you alive",
        "if there were signals that made a lot of sense that were very strong, they would have long ago been traded out.",
        "Is this really new, or is this somehow embedded in what we've done already?",
        "En kilde sier posisjoner holdes fra sekunder til flere sesonger.",
        "R3 er målt etter 0,2 % kostnad. R1 og R2 er målt uten kostnad, fordi de ikke besto på bruttotall. Ingen av reglene har vist en fordel etter kostnader, så siden viser ingen handelssignaler.",
        "Ingen av reglene er målt som en samlet portefølje med risiko. En test av flere svake signaler sammen etter kostnader er ikke kjørt, og startes bare etter ja fra Feelwet.",
    ):
        assert exact in h
    assert "https://web.archive.org/web/20170514081528/https://www.bloomberg.com/" in h
    assert "https://www.goldmansachs.com/pdfs/insights/podcasts/episodes/09-11-2023-peter-brown-f/transcript.pdf" in h
    metode_sec = h[h.index('id="pb-metode"'):h.index('id="pb-risiko"')]
    assert "kurs og volum" not in metode_sec.lower()


def test_sectors_drivers_tickers_geo_neutrality():
    h = _build()
    sec = h[h.index('id="pb-sektorer"'):h.index('id="pb-drivere"')]
    for bad in ("medvind", "motvind", "sterk", 'class="up"', 'class="down"'):
        assert bad not in sec.lower()
    assert "(amerikansk ETF)" in sec
    assert "Shipping" in sec and "Sjømat" in sec
    geo = h[h.index('id="pb-geo"'):]
    assert "oppmerksomhet, ikke bevist" in geo


def test_r2_badge_plain_norwegian_no_flag():
    h = _build()
    assert '<span class="pb-rstat pb-st-warn">For få signalmåneder</span>' in h
    assert "FLAG, for få signalmåneder" not in h
    assert ">FLAG" not in h
