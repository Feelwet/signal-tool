"""Flyt runde 2c (UxBot 28.11 17:55): vare-fokus ved 1280 = samme oppsett som 390, bredere; prikker, streker, farger."""
from __future__ import annotations

import copy
import json
import re

import pytest

from signaltool.config import ROOT
from signaltool.flyt_page import prepare_preview
from tests.test_flyt_r1_ui_2811 import SHOTS, _launch, _server
from tests.test_flyt_ux1644_2811 import LABS_JS, LINES_JS, ORD_DELT_JS, _seg_rect

pw = pytest.importorskip("playwright.sync_api")

VARER3 = ["vare:raaolje", "vare:naturgass", "vare:bauksitt"]
PRIKK_JS = """() => [...document.querySelectorAll('.flyt-2d svg circle.flyt-prikk')]
  .map((c) => ({ id: c.dataset.id, cx: +c.getAttribute('cx'), cy: +c.getAttribute('cy'), r: +c.getAttribute('r') }))"""


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    dest = tmp_path_factory.mktemp("flyt-r2c")
    prepare_preview(dest, fixture=False)
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


@pytest.fixture(scope="module")
def srv_syn(tmp_path_factory):
    """Kopi av de offisielle dataene med 3 ekstra selskaper på bauksitt (bare i denne midlertidige katalogen)."""
    dest = tmp_path_factory.mktemp("flyt-r2c-syn")
    prepare_preview(dest, fixture=False)
    nf, kf = dest / "flyt" / "noder.json", dest / "flyt" / "kanter.json"
    noder = json.loads(nf.read_text(encoding="utf-8"))
    kanter = json.loads(kf.read_text(encoding="utf-8"))
    nl = noder["noder"] if isinstance(noder, dict) else noder
    kl = kanter["kanter"] if isinstance(kanter, dict) else kanter
    mal = next(n for n in nl if n["id"] == "ticker:EQNR.OL")
    emal = next(e for e in kl if e["id"] == "selskap:EQNR.OL-raaolje-rapport")
    for t in ("EQNR.OL", "AKRBP.OL", "VAR.OL", "MOWI.OL", "NHY.OL", "SYN1.OL", "SYN2.OL", "SYN3.OL"):
        nid = f"ticker:{t}"
        if not any(n["id"] == nid for n in nl):
            n = copy.deepcopy(mal)
            n.update({"id": nid, "navn": f"Syn {t}", "ticker": t})
            nl.append(n)
        e = copy.deepcopy(emal)
        e.update({"id": f"selskap:{t}-bauksitt-syn", "fra": nid, "til": "vare:bauksitt"})
        kl.append(e)
    nf.write_text(json.dumps(noder, ensure_ascii=False), encoding="utf-8")
    kf.write_text(json.dumps(kanter, ensure_ascii=False), encoding="utf-8")
    from signaltool.flyt_aggregat import write_aggregates
    from signaltool.flyt_schema import universe_tickers
    write_aggregates(dest / "flyt", nl, kl, universe=universe_tickers())  # oversikt.json og fokus/*.json fra de endrede dataene
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


def _visit(browser, url, w, path):
    """Ekte vindu (UxBot 18:16): 1280×800 og 390×844."""
    pg = browser.new_page(viewport={"width": w, "height": 800 if w == 1280 else 844})
    pg.goto(f"{url}/flyt.html{path}", wait_until="networkidle")
    pg.wait_for_timeout(900)
    return pg


FOKUSTEKST_JS = """() => {
  const sc = document.querySelector('#flyt-scene').getBoundingClientRect();
  const f = document.querySelector('.flyt-lab.vtop');
  const g = document.createRange(); g.selectNodeContents(f);
  const r = g.getBoundingClientRect();
  return { l: r.left - sc.left, r: r.right - sc.left, top: r.top - sc.top, b: r.bottom - sc.top };
}"""


def _split(labs, fokus):
    W = labs[0]["sceneW"]
    top = next(x for x in labs if x["id"] == fokus)
    kol = [x for x in labs if x["id"] != fokus]
    ven = sorted([x for x in kol if (x["l"] + x["r"]) / 2 < W / 2], key=lambda x: x["top"])
    hoy = sorted([x for x in kol if (x["l"] + x["r"]) / 2 >= W / 2], key=lambda x: x["top"])
    return W, top, ven, hoy


@pytest.mark.parametrize("fokus", VARER3)
def test_1280_oppsett_prikker_streker(srv, fokus):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 1280, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            # 1. fokusnode: egen rad øverst, sentrert, 44 px
            assert abs(top["h"] - 44) <= 0.5, top
            assert abs((top["l"] + top["r"]) / 2 - W / 2) <= 1.5, top
            assert top["top"] <= 9
            # kolonner: 200 px, start 16 px under fokusnoden (UxBot 18:16 V1; var 56 px i 17:55), ≥240 mellom, sentrert under fokusnoden
            for x in ven + hoy:
                assert abs(x["w"] - 200) <= 0.6, x
            for kol in (ven, hoy):
                if kol:
                    assert abs(kol[0]["top"] - (top["b"] + 16)) <= 1.5, (kol[0], top)
            if ven:
                assert abs((ven[0]["l"] + ven[0]["r"]) / 2 - (W / 2 - 220)) <= 1.5
            if hoy:
                assert abs((hoy[0]["l"] + hoy[0]["r"]) / 2 - (W / 2 + 220)) <= 1.5
            if ven and hoy:
                mellom = min(x["l"] for x in hoy) - max(x["r"] for x in ven)
                assert mellom >= 240 - 1.5, mellom
            # 2. prikk inntil egen etikett, vertikalt sentrert, på siden mot fokusnoden
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            assert set(dots) == {x["id"] for x in ven + hoy if not x["id"].startswith("andre:")}  # V5: ingen prikk på «+n andre»
            for x in ven + hoy:
                if x["id"].startswith("andre:"):
                    continue
                d = dots[x["id"]]
                assert abs(d["cy"] - (x["top"] + x["b"]) / 2) <= 1, (x, d)
                if x in ven:
                    assert d["cx"] > x["r"]
                    gap = (d["cx"] - d["r"]) - x["r"]
                else:
                    assert d["cx"] < x["l"]
                    gap = x["l"] - (d["cx"] + d["r"])
                assert 0 <= gap <= 8, (x, d, gap)
            # 3. streker: fra fokusnodens underkant til prikken; ingen krysser en etikett eller fokusteksten
            lines = pg.evaluate(LINES_JS)
            assert lines
            ft = pg.evaluate(FOKUSTEKST_JS)  # selve fokusteksten (etikettboksen har luft under teksten)
            for ln in lines:
                for L in [x for x in labs if x["id"] != fokus] + [ft]:
                    assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L)
                if fokus in (ln["fra"], ln["til"]):
                    assert abs(ln["p1"][1] - (ft["b"] + 8)) <= 1.5 and abs(ln["p1"][0] - (top["l"] + top["r"]) / 2) <= 1.5, ln
                    annen = ln["til"] if ln["fra"] == fokus else ln["fra"]
                    assert abs(ln["p2"][0] - dots[annen]["cx"]) <= 0.6 and abs(ln["p2"][1] - dots[annen]["cy"]) <= 0.6, ln
            # laveste kant under 788, ingen overlapp, ingen delte ord, ingen hscroll
            assert max(x["bottom"] for x in labs) < 788
            for i, a in enumerate(labs):
                for c in labs[i + 1:]:
                    ox = min(a["r"], c["r"]) - max(a["l"], c["l"])
                    oy = min(a["b"], c["b"]) - max(a["top"], c["top"])
                    assert not (ox > 1 and oy > 1), (a, c)
            assert pg.evaluate(ORD_DELT_JS) == []
            assert pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass", "vare:laks_fersk_filet"])
def test_a_norge_hoyre_oeverst_selskaper_venstre(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            assert ven and hoy
            assert all((x["id"] or "").startswith(("ticker:", "selskap:", "andre:opp", "verk:")) for x in ven), ven
            assert all((x["id"] or "").startswith(("land:", "andre:ned")) for x in hoy), hoy
            assert hoy[0]["id"] == "land:NO", hoy[0]  # Norge øverst i landkolonnen
            faste = [x for x in hoy if (x["id"] or "").startswith("land:")]
            assert len(faste) == 6 and hoy[-1]["id"] == "andre:ned"
            if fokus == "vare:raaolje":
                assert hoy[-1]["t"] == "+17 andre", hoy[-1]  # 23 koblede land − 6 viste
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
def test_b_verk_nederst_i_venstre_kolonne_og_teller_i_maks_6(srv_syn, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv_syn, w, "?fokus=vare:bauksitt")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, "vare:bauksitt")
            ids = [x["id"] for x in ven]
            assert (ids[-1] or "").startswith("verk:"), ids  # Verk (n) nederst
            fast = [i for i in ids if (i or "").startswith(("ticker:", "selskap:"))]
            assert len(fast) == 5 and len(fast) + 1 <= 6  # maks 6 inkludert Verk
            assert ids[:5] == fast and ids[5].startswith("andre:opp"), ids
            assert next(x for x in ven if x["id"] == ids[5])["t"] == "+3 andre"  # 8 selskaper − 5 viste
            # rett under selskapene: ingen hull utover vanlig radavstand
            for a, c in zip(ven, ven[1:]):
                assert c["top"] - a["b"] <= 12, (a, c)
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass", "vare:laks_fersk_filet"])
def test_4_graa_landetiketter_minst_9ea9b5(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            land = [x for x in labs if (x["id"] or "").startswith("land:")]
            assert land
            for x in land:
                r, g, bl = (int(v) for v in re.findall(r"\d+", x["col"])[:3])
                assert x["op"] == 1.0, x
                assert r >= 0x9E and g >= 0xA9 and bl >= 0xB5, x
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass", "vare:laks_fersk_filet"])
def test_5_selskap_mangler_data_heltrukket_1px_3a4350(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, w, f"?fokus={fokus}")
            st = pg.evaluate("""() => [...document.querySelectorAll('.flyt-2d svg line.miss')].map((l) => {
              const s = getComputedStyle(l);
              return { fra: l.dataset.fra, stroke: s.stroke, w: s.strokeWidth, dash: s.strokeDasharray };
            })""")
            assert st, "ingen selskapskanter uten verdi"
            for s in st:
                assert (s["fra"] or "").startswith("ticker:"), s
                assert s["stroke"] == "rgb(58, 67, 80)", s
                assert s["w"] == "1px", s
                assert s["dash"] in ("none", ""), s  # heltrukket, ikke stiplet
            kant = {e["id"]: e for e in json.loads((ROOT / "flyt" / "kanter.json").read_text(encoding="utf-8"))}
            assert len(st) == len([e for e in kant.values() if e.get("publisert") and e["lag"] == "selskap" and e["til"] == fokus])
            pg.close()
        finally:
            b.close()


def test_nhy_fokus_uendret_ved_1280_og_390(srv):
    """Selskapsfokus (NHY) skal ikke endres: ingen vare-kolonner, ingen prikker, 3D/oppsett som før."""
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                pg = _visit(b, srv, w, "?fokus=NHY.OL")
                labs = pg.evaluate(LABS_JS)
                assert not any("vcol" in x["kids"] or "vtop" in x["kids"] for x in labs)
                assert pg.evaluate("document.querySelectorAll('circle.flyt-prikk').length") == 0
                assert {"Norsk Hydro", "Råaluminium", "Halvfabrikata av aluminium"} <= {x["t"] for x in labs}
                pg.close()
        finally:
            b.close()
