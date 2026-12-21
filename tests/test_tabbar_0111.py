from signaltool import tabbar as TB
from signaltool import site as S


def test_tabbar_tabs_and_more_sheet():
    h = TB.html("sektorer.html", "")
    for lab in ("Oversikt", "Kandidater", "Signal-boka", "Marked", "Mer"):
        assert f"<span>{lab}</span>" in h
    assert 'class="tb-t tb-more on active"' in h                 # aktiv side under Mer lyser Mer-fanen
    for href in ("sektorer.html", "nyheter.html", "peter-brown.html", "metode.html"):
        assert f'href="{href}"' in h
    assert h.count('class="ms-r') == 4                           # kun 4 punkter i Mer-arket (UxBot 21.12)
    assert "Åpne alle områder" not in h and "Lukk alle områder" not in h
    assert 'aria-current=page' in TB.html("tickere.html", "../") and 'href="../tickere.html"' in TB.html("tickere.html", "../")


def test_ham_nav_pages_all_reachable_on_mobile():
    from signaltool import site_layout as L
    hrefs = {h for _, h, sub in L.NAV if h} | {h for _, h, sub in L.NAV if not h for h, _ in sub}
    reach = {h for h, _, _ in TB.TABS} | {h.split("?")[0].split("#")[0] for h, _ in TB.MORE}
    assert hrefs <= reach


def test_tabbar_css_and_page():
    c = TB.CSS
    assert "@media(max-width:768px)" in c and "60px + env(safe-area-inset-bottom" in c
    assert "grid-template-columns:repeat(5,1fr)" in c
    assert "76px + env(safe-area-inset-bottom" in c and ".side-toggle" in c and "height:48px" in c and "height:40px" in c and "height:32px" in c
    html = S.page("Oversikt", "<p>x</p>", 0, {"generated": "2026-11-01 21:19"})
    assert 'class="tabbar mob-tabbar"' in html and 'id="more-sheet"' in html


def test_oversikt_is_first_tab_and_min_width_fits_390():
    assert TB.TABS[0] == ("index.html", "Oversikt", "home")
    assert "min-width:44px" in TB.CSS and "min-height:48px" in TB.CSS
    from signaltool import site_layout as L
    assert L.NAV[0][0] == "I dag" and L.NAV[0][2][0] == ("index.html", "Oversikt")
