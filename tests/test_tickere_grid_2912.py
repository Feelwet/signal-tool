"""UxBot 29.12: Tickere PC-rutenett. Bare faste testdata."""
import shutil

import pytest

from signaltool import names as NM
from signaltool import nav0612 as NAV6
from signaltool import site as S
from signaltool import site_risk as RK

GRID = "grid-template-columns:minmax(150px,1fr) 84px 72px 64px 150px 60px 64px 108px 48px 44px!important;column-gap:10px!important"


def test_pc_grid_css_uten_gamle_min_bredder():
    css = NAV6.CSS
    assert css.count(GRID) == 1
    assert "minmax(200px" not in css and "minmax(64px,64px)" not in css
    pc = css.split("@media(min-width:769px){\n body.pg-tickere .tf-wrap .tf-top", 1)[1].split(".fchip .fchip-n{display:none}", 1)[0]
    assert GRID in pc
    num = pc.split("td.n6-20{", 1)[1].split("}", 1)[0]
    assert "text-align:right" in num and "white-space:nowrap!important" in num and "min-width:64px" not in num
    assert "td.n6-nm{min-width:0!important;overflow:hidden!important;white-space:nowrap!important;text-overflow:ellipsis!important}" in pc
    assert ".sg-l1{display:-webkit-box!important;-webkit-box-orient:vertical;-webkit-line-clamp:2;" in pc
    assert ".lowchip{font-size:12px!important}" in pc
    assert 'grid-template-columns:minmax(0,1fr) auto auto auto 44px!important;' in css


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="ingen headless Chrome")
def test_pc_og_mobil_beregnet_oppsett(monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(NM, "_load", lambda: {"AAA": {"name": "Et svært langt fast selskapsnavn for testing ASA"}})
    monkeypatch.setattr(RK, "_PX", {})
    e = {"ticker": "AAA", "name": "", "points": {"theme": 1.2, "volume": 0.8}, "score": 1.0,
         "stats": {"close": 10, "ret_5d": 0.01, "ret_20d": 1.286}, "decision": {},
         "_risk": {"level": "Lav", "in_universe": 1}, "_ret": {"new": False}}
    row = S.ticker_row(e)
    page = ('<!doctype html><html><head><style>' + S.full_css() + '</style></head><body class="pg-tickere">'
            '<div id="tf-table"><div style="width:986px;max-width:100%"><table class="n6t"><tbody>' + row +
            '</tbody></table></div></div><span class="lowchip">Registrert hendelse · for lite data (1/7)</span></body></html>')
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        try:
            out = {}
            for w in (1280, 1366, 390):
                pg = b.new_page(viewport={"width": w, "height": 900})
                pg.set_content(page)
                out[w] = pg.evaluate("""() => {
                  const r=document.querySelector('tr.rowlink'), cs=e=>getComputedStyle(r.querySelector(e));
                  return {cols:getComputedStyle(r).gridTemplateColumns,gap:getComputedStyle(r).columnGap,
                    title:r.querySelector('td.n6-nm').getAttribute('title'),ell:cs('td.n6-nm').textOverflow,
                    clamp:cs('.sg-l1').webkitLineClamp,
                    nums:['td.n6-5','td.n6-20'].map(s=>[cs(s).whiteSpace,cs(s).textAlign,cs(s).minWidth]),
                    low:parseFloat(getComputedStyle(document.querySelector('body>.lowchip')).fontSize),
                    sw:document.documentElement.scrollWidth};
                }""")
                pg.close()
        finally:
            b.close()
    for w in (1280, 1366):
        d = out[w]
        cols = d["cols"].split()
        assert len(cols) == 10 and float(cols[0][:-2]) >= 150, d
        assert cols[1:] == [f"{n}px" for n in (84, 72, 64, 150, 60, 64, 108, 48, 44)], d
        assert d["gap"] == "10px"
        assert d["title"] == "Et svært langt fast selskapsnavn for testing ASA" and d["ell"] == "ellipsis"
        assert d["clamp"] == "2"
        assert d["nums"] == [["nowrap", "right", "0px"], ["nowrap", "right", "0px"]], d
        assert d["low"] >= 12
        assert d["sw"] == w
    m = out[390]
    assert len(m["cols"].split()) == 5 and m["gap"] == "4px"
    assert m["low"] >= 12         # UxBot 29.12: alle merker/piller på Tickere mobil minst 12 px
