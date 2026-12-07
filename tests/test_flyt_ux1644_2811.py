"""UxBot 28.11 16:44: ingen delte ord, kolonnebredder, strek utenfor etikettbokser, Verk (13) som øvrige noder."""
from __future__ import annotations

import pytest

from signaltool.flyt_page import prepare_preview
from tests.test_flyt_r1_ui_2811 import SHOTS, _launch, _server

pw = pytest.importorskip("playwright.sync_api")

ORD_DELT_JS = """() => {
  const out = [];
  for (const lab of document.querySelectorAll('.flyt-lab')) {
    const walker = document.createTreeWalker(lab, NodeFilter.SHOW_TEXT);
    let tn;
    while ((tn = walker.nextNode())) {
      const re = /\\S+/g; let m;
      while ((m = re.exec(tn.data))) {
        const r = document.createRange();
        r.setStart(tn, m.index); r.setEnd(tn, m.index + m[0].length);
        const rects = [...r.getClientRects()].filter((x) => x.width > 0);
        if (rects.length > 1 && Math.max(...rects.map((x) => x.top)) - Math.min(...rects.map((x) => x.top)) > 4)
          out.push(m[0] + ' @ ' + lab.innerText.replace(/\\n/g, ' / '));
      }
    }
  }
  return out;
}"""

LABS_JS = """() => {
  const sc = document.querySelector('#flyt-scene').getBoundingClientRect();
  return [...document.querySelectorAll('.flyt-lab')].map((e) => {
    const r = e.getBoundingClientRect();
    return { id: e.dataset.id, t: e.innerText.split('\\n')[0], l: r.left - sc.left, r: r.right - sc.left,
             top: r.top - sc.top, b: r.bottom - sc.top, w: r.width, h: r.height,
             sceneW: sc.width, bottom: r.bottom,
             op: parseFloat(getComputedStyle(e).opacity),
             col: getComputedStyle(e.querySelector('.n') || e).color,
             kids: e.className };
  });
}"""

LINES_JS = """() => [...document.querySelectorAll('.flyt-2d svg line[data-fra]')]
  .filter((l) => l.getAttribute('visibility') !== 'hidden')
  .map((l) => ({ fra: l.dataset.fra, til: l.dataset.til,
                 p1: [+l.getAttribute('x1'), +l.getAttribute('y1')], p2: [+l.getAttribute('x2'), +l.getAttribute('y2')] }))"""


def _seg_rect(p1, p2, b):
    t0, t1 = 0.0, 1.0
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    for pp, qq in ((-dx, p1[0] - b["l"]), (dx, b["r"] - p1[0]), (-dy, p1[1] - b["top"]), (dy, b["b"] - p1[1])):
        if pp == 0:
            if qq < 0:
                return False
            continue
        r = qq / pp
        if pp < 0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
    return t0 < t1


def _dist_to_rect(p, b):
    dx = max(b["l"] - p[0], 0, p[0] - b["r"])
    dy = max(b["top"] - p[1], 0, p[1] - b["b"])
    return (dx * dx + dy * dy) ** 0.5


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    dest = tmp_path_factory.mktemp("flyt-ux1644")
    prepare_preview(dest, fixture=False)
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


def _visit(browser, url, w, path):
    pg = browser.new_page(viewport={"width": w, "height": 844})
    pg.goto(f"{url}/flyt.html{path}", wait_until="networkidle")
    pg.wait_for_timeout(900)
    return pg


FOKUS = ["?fokus=NHY.OL", "?fokus=EQNR.OL", "?fokus=AKRBP.OL", "?fokus=VAR.OL", "?fokus=MOWI.OL"]


def test_ingen_ord_delt_og_kolonnebredder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                for path in [""] + FOKUS:
                    pg = _visit(b, srv, w, path)
                    assert pg.evaluate(ORD_DELT_JS) == [], (w, path)
                    labs = pg.evaluate(LABS_JS)
                    for L in labs:
                        assert L["l"] >= 3.5 and L["r"] <= L["sceneW"] - 3.5, (w, path, L)
                        assert L["bottom"] <= 788.5, (w, path, L)
                    assert pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"), (w, path)
                    if w == 390:
                        if path == "":
                            land = [L for L in labs if L["id"] and L["id"].startswith("land:")]
                            assert land and all(L["w"] >= 88 - 0.5 for L in land), land
                        else:
                            foc = [L for L in labs if "foc" in L["kids"].split()]
                            assert foc and all(L["w"] >= 120 - 0.5 for L in foc), foc
                    pg.close()
        finally:
            b.close()


def test_fokus_390_strek_utenfor_og_krysser_ikke_tekst(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            vist = 0
            for path in FOKUS:
                pg = _visit(b, srv, 390, path)
                labs = pg.evaluate(LABS_JS)
                lines = pg.evaluate(LINES_JS)
                vist += len(lines)
                for ln in lines:
                    for L in labs:
                        assert not _seg_rect(ln["p1"], ln["p2"], L), (path, ln, L)
                    # begge ender ligger ≥ 8 px utenfor boksen til sin etikett
                    ends = {ln["fra"]: None, ln["til"]: None}
                    for nid in ends:
                        own = [L for L in labs if L["id"] == nid]
                        assert own, (path, nid)
                        d = min(_dist_to_rect(ln["p1"], own[0]), _dist_to_rect(ln["p2"], own[0]))
                        assert abs(d - 8) <= 0.6, (path, ln, nid, d)
                pg.close()
            assert vist >= 3  # strekene finnes (ikke bare skjult)
        finally:
            b.close()


def test_nhy_fokus_390_hoyre_kolonne_og_screenshot(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 390, "?fokus=NHY.OL")
            labs = pg.evaluate(LABS_JS)
            # L["l"] er relativt til #flyt-scene. UxBot 16:44: høyre kolonne midt W-78, 124 px bred.
            # UxBot 07.12: 16 px yttermargin gjør scenen smalere, så venstre kant er W-140 (ikke fast 249).
            hoyre = [L for L in labs if L["l"] > L["sceneW"] / 2 and L["id"] not in (None,)]
            assert hoyre
            for L in hoyre:
                exp_l = L["sceneW"] - 140
                assert abs(L["l"] - exp_l) <= 2 and L["r"] <= L["sceneW"] - 16 + 0.5, (L, exp_l)
            assert len(pg.evaluate(LINES_JS)) >= 3
            pg.screenshot(path=str(SHOTS / "pub2_lokal_390_fokus.png"))
            pg.close()
        finally:
            b.close()


def test_verk_gruppe_som_andre_noder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 390, "?fokus=NHY.OL")
            labs = pg.evaluate(LABS_JS)
            verk = [L for L in labs if (L["id"] or "").startswith("verk:")]
            assert verk and verk[0]["t"].startswith("Verk (")
            v = verk[0]
            hovedn = next((L for L in labs if L["t"] == "Norsk Hydro"), None)
            assert v["op"] == 1.0, v
            assert hovedn and v["col"] == hovedn["col"], (v, hovedn)
            assert v["w"] >= 44 and v["h"] >= 44, v
            # treffflata er klikkbar: elementet midt i boksen er verk-etiketten
            hit = pg.evaluate(
                """(id) => { const e = document.querySelector('.flyt-lab[data-id="'+id+'"]'); const r = e.getBoundingClientRect();
                 const t = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2); return !!(t && (t === e || e.contains(t))); }""",
                v["id"])
            assert hit
            pg.close()
        finally:
            b.close()


def test_oversikt_skjermbilder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                pg = _visit(b, srv, w, "")
                pg.screenshot(path=str(SHOTS / f"pub2_lokal_{w}.png"))
                pg.close()
        finally:
            b.close()
