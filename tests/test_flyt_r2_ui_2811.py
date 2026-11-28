"""Flyt runde 2 (UxBot 28.11 17:05): vare-fokus ved 390, «+n andre» i nodefarge, panelet «Strømmer koblet hit» med alle strømmer."""
from __future__ import annotations

import json

import pytest

from signaltool.config import ROOT
from signaltool.flyt_page import prepare_preview
from tests.test_flyt_r1_ui_2811 import SHOTS, _launch, _server
from tests.test_flyt_ux1644_2811 import LABS_JS, LINES_JS, ORD_DELT_JS, _seg_rect, _visit

pw = pytest.importorskip("playwright.sync_api")

VARER = ["vare:raaolje", "vare:naturgass"]


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    dest = tmp_path_factory.mktemp("flyt-r2")
    prepare_preview(dest, fixture=False)
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


def _kanter():
    k = json.loads((ROOT / "flyt" / "kanter.json").read_text(encoding="utf-8"))
    return [e for e in (k["kanter"] if isinstance(k, dict) else k) if e.get("publisert") is True]


def _ids(L, prefix):
    return [x for x in L if (x["id"] or "").startswith(prefix)]


@pytest.mark.parametrize("fokus", VARER)
def test_vare_fokus_390_layout(srv, fokus):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 390, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W = labs[0]["sceneW"]
            top = [x for x in labs if x["id"] == fokus]
            assert len(top) == 1
            top = top[0]
            # fokusnode: egen rad øverst, sentrert, 44 px
            assert abs(top["h"] - 44) <= 0.5, top
            assert abs((top["l"] + top["r"]) / 2 - W / 2) <= 2, top
            andre = [x for x in labs if x["id"] != fokus]
            assert andre
            assert all(x["top"] >= top["b"] + 8 - 0.5 for x in andre), (top, andre)  # ingen deler raden med fokusnoden
            venstre = [x for x in andre if (x["l"] + x["r"]) / 2 < W / 2]
            hoyre = [x for x in andre if (x["l"] + x["r"]) / 2 >= W / 2]
            assert venstre and hoyre
            # to kolonner à 170 px, uten å krysse midtlinja
            for x in venstre + hoyre:
                assert 160 <= x["w"] <= 172, x
            assert all(x["r"] <= W / 2 for x in venstre) and all(x["l"] >= W / 2 for x in hoyre)
            # selskaper til venstre, land til høyre, maks 6 + «+n andre»
            sel_pref = ("ticker:", "selskap:", "andre:opp", "verk:")
            for x in venstre:
                assert (x["id"] or "").startswith(sel_pref), x
            for x in hoyre:
                assert (x["id"] or "").startswith(("land:", "andre:ned")), x
            for kol in (venstre, hoyre):
                faste = [x for x in kol if not (x["id"] or "").startswith("andre:")]
                assert len(faste) <= 6 and len(kol) - len(faste) <= 1, kol
            names = {x["t"] for x in venstre}
            assert {"Equinor ASA", "Aker BP ASA", "Vår Energi ASA"} <= names, names
            assert "Norge" in {x["t"] for x in hoyre}
            # «+n andre» på land: tallet stemmer med det som ikke vises
            andre_h = [x for x in hoyre if (x["id"] or "").startswith("andre:")]
            assert andre_h and andre_h[0]["t"].startswith("+") and andre_h[0]["t"].endswith("andre")
            # ingen overlapp, ingen delte ord, alt over 788, ingen hscroll
            for i, a in enumerate(labs):
                for c in labs[i + 1:]:
                    ox = min(a["r"], c["r"]) - max(a["l"], c["l"])
                    oy = min(a["b"], c["b"]) - max(a["top"], c["top"])
                    assert not (ox > 1 and oy > 1), (a, c)
            assert pg.evaluate(ORD_DELT_JS) == []
            assert max(x["bottom"] for x in labs) <= 788.5
            assert all(x["l"] >= 3.5 and x["r"] <= W - 3.5 for x in labs)
            assert pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
            # ingen strek gjennom tekst
            lines = pg.evaluate(LINES_JS)
            for ln in lines:
                for L in labs:
                    assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L)
            assert len(lines) >= 1
            pg.close()
        finally:
            b.close()


def test_vare_fokus_390_andre_apner_filtrert_liste(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 390, "?fokus=vare:raaolje")
            pg.locator('.flyt-lab[data-id="andre:ned"]').click()
            pg.wait_for_timeout(500)
            assert pg.evaluate("document.querySelector('#flyt-liste').getAttribute('aria-pressed')") == "true"
            pg.close()
        finally:
            b.close()


def test_andre_har_vanlig_nodefarge(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w, path in [(390, ""), (1280, ""), (390, "?fokus=NHY.OL"), (390, "?fokus=vare:raaolje"), (1280, "?fokus=NHY.OL")]:
                pg = _visit(b, srv, w, path)
                labs = pg.evaluate(LABS_JS)
                andre = [x for x in labs if (x["id"] or "").startswith("andre:")]
                assert andre, (w, path)
                ref = next(x for x in labs if x["t"] in ("Norsk Hydro", "Naturgass", "Norge", "Råolje") or (x["id"] or "").startswith("land:"))
                for x in andre:
                    assert x["op"] == 1.0, (w, path, x)
                    assert x["col"] == ref["col"], (w, path, x, ref)
                pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("fokus", VARER + ["vare:bauksitt"])
@pytest.mark.parametrize("w", [390, 1280])
def test_strommer_panel_lister_alle_strommer(srv, fokus, w):
    flows = [e for e in _kanter() if e["fra"] == fokus or e["til"] == fokus]
    assert flows
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, w, f"?fokus={fokus}")
            rader = pg.evaluate("[...document.querySelectorAll('#flyt-panel .flyt-strom-rad')].map(e => e.innerText.split('\\n')[0])")
            assert len(rader) == len(flows), (rader, len(flows))
            navn = {n["id"]: n["navn"] for n in json.loads((ROOT / "flyt" / "noder.json").read_text(encoding="utf-8"))}
            for e in flows:
                annen = e["til"] if e["fra"] == fokus else e["fra"]
                assert any(r.startswith(navn[annen] + ":") for r in rader), (annen, rader)
            tittel = pg.evaluate("[...document.querySelectorAll('#flyt-panel h3')].map(e => e.innerText.toLowerCase())")
            assert "strømmer koblet hit" in tittel
            # panelet viser alle strømmene selv om kartet skjuler noen streker
            synlige = len(pg.evaluate(LINES_JS))
            if w == 390 and fokus in VARER:
                assert synlige < len(flows), (synlige, len(flows))
            pg.close()
        finally:
            b.close()


def test_strommer_panel_synlig_etter_klikk_390(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, 390, "?fokus=vare:raaolje")
            pg.locator('.flyt-lab[data-id="vare:raaolje"]').click()
            pg.wait_for_timeout(500)
            vis = pg.evaluate("""() => [...document.querySelectorAll('#flyt-panel .flyt-strom-rad')].filter(e => {
              const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).length""")
            assert vis == len([e for e in _kanter() if "vare:raaolje" in (e["fra"], e["til"])])
            pg.close()
        finally:
            b.close()



def knyttet_til_vare(vare_id):
    """Samme regel som flyt.js: publisert kant til fokusvaren, eller publisert kant med fokusvarens HS-kode."""
    noder = json.loads((ROOT / "flyt" / "noder.json").read_text(encoding="utf-8"))
    if isinstance(noder, dict):
        noder = noder["noder"]
    typ = {n["id"]: n.get("type") for n in noder}
    pub = _kanter()
    hs = {str(e["hs_kode"]) for e in pub if e.get("hs_kode") and vare_id in (e["fra"], e["til"])}
    sel, land = set(), set()
    for e in pub:
        if vare_id not in (e["fra"], e["til"]) and str(e.get("hs_kode") or "") not in hs:
            continue
        for end in (e["fra"], e["til"]):
            if end == vare_id:
                continue
            t = typ.get(end) or end.split(":")[0]
            if t in ("selskap", "ticker") or end.startswith("ticker:") or end.startswith("selskap:"):
                sel.add(end)
            elif t == "land" or end.startswith("land:"):
                land.add(end)
    return sel, land


@pytest.mark.parametrize("fokus", VARER + ["vare:laks_fersk_filet"])
@pytest.mark.parametrize("w", [390, 1280])
def test_vare_fokus_bare_koblede_selskaper_og_land(srv, fokus, w):
    sel, land = knyttet_til_vare(fokus)
    assert sel and land
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _visit(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            # ingen andre varer enn fokusnoden
            andre_varer = [x for x in labs if (x["id"] or "").startswith("vare:") and x["id"] != fokus]
            assert andre_varer == [], andre_varer
            kol = [x for x in labs if x["id"] != fokus]
            viste_sel = [x for x in kol if (x["id"] or "").startswith(("ticker:", "selskap:"))]
            viste_land = [x for x in kol if (x["id"] or "").startswith("land:")]
            for x in viste_sel:
                assert x["id"] in sel, x
            for x in viste_land:
                assert x["id"] in land, x
            # ingen noder utenom selskaper, land, verk knyttet hit, og «+n andre»
            for x in kol:
                i = x["id"] or ""
                assert i.startswith(("ticker:", "selskap:", "land:", "andre:", "verk:")), x
            n_andre = 0
            for x in kol:
                if (x["id"] or "").startswith("andre:"):
                    import re
                    m = re.match(r"\+(\d+) andre", x["t"])
                    assert m, x
                    n_andre += int(m.group(1))
            viste = len(viste_sel) + len(viste_land)
            koblet = len(sel) + len(land)
            assert n_andre == koblet - viste, (fokus, w, n_andre, koblet, viste, [x["t"] for x in kol])
            assert viste + n_andre == koblet
            # hop-2-land med HS-kode får stå (Storbritannia/Tyskland for råolje)
            if fokus == "vare:raaolje" and "land:GB" in land:
                ids = {x["id"] for x in labs}
                # vises direkte eller inngår i «+n»
                assert "land:GB" in ids or n_andre >= 1
            pg.close()
        finally:
            b.close()


def test_r2_skjermbilder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                for fokus, navn in (("vare:raaolje", "raaolje"), ("vare:naturgass", "naturgass"), ("NHY.OL", "nhy")):
                    pg = _visit(b, srv, w, f"?fokus={fokus}")
                    pg.screenshot(path=str(SHOTS / f"r2_lokal_{w}_{navn}.png"))
                    pg.screenshot(path=str(SHOTS / f"r2b_lokal_{w}_{navn}.png"))
                    pg.close()
        finally:
            b.close()
