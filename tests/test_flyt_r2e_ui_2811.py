"""Flyt runde 2e (UxBot 20:12 r2d-måling): vare-fokus ved 390, bauksitt begge bredder, NHY ved 1280.
Alle mål i ekte vindu: 1280×800 og 390×844. Ingen testside på 840.
"""
from __future__ import annotations

import json
import re

import pytest

from signaltool.config import ROOT
from signaltool.flyt_page import prepare_preview
from tests.test_flyt_r1_ui_2811 import SHOTS, _launch, _server
from tests.test_flyt_r2c_ui_2811 import FOKUSTEKST_JS, PRIKK_JS, _split
from tests.test_flyt_r2d_ui_2811 import BUER_JS
from tests.test_flyt_ux1644_2811 import LABS_JS, LINES_JS, ORD_DELT_JS, _seg_rect

pw = pytest.importorskip("playwright.sync_api")

VARER = ["vare:raaolje", "vare:naturgass", "vare:bauksitt"]
FOKUS4 = VARER + ["ticker:NHY.OL"]
FOKUS_Q = {
    "vare:raaolje": "vare:raaolje",
    "vare:naturgass": "vare:naturgass",
    "vare:bauksitt": "vare:bauksitt",
    "ticker:NHY.OL": "NHY.OL",
}


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    dest = tmp_path_factory.mktemp("flyt-r2e")
    prepare_preview(dest, fixture=False)
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


def _vindu(browser, url, w, path):
    pg = browser.new_page(viewport={"width": w, "height": 800 if w == 1280 else 844})
    pg.goto(f"{url}/flyt.html{path}", wait_until="networkidle")
    pg.wait_for_timeout(900)
    assert pg.evaluate("[innerWidth, innerHeight]") == [w, 800 if w == 1280 else 844]
    return pg


def _kanter():
    k = json.loads((ROOT / "flyt" / "kanter.json").read_text(encoding="utf-8"))
    return [e for e in (k["kanter"] if isinstance(k, dict) else k) if e.get("publisert") is True]


def _noder():
    n = json.loads((ROOT / "flyt" / "noder.json").read_text(encoding="utf-8"))
    return n["noder"] if isinstance(n, dict) else n


def knyttet_til_vare_anlegg(vare_id: str) -> set[str]:
    """Samme regel som flyt.js knyttetTilVare(vareId).anlegg i vare-fokus:
    anlegg med publisert kant til varen selv."""
    by = {x["id"]: x for x in _noder()}
    anlegg: set[str] = set()
    for e in _kanter():
        if vare_id not in (e.get("fra"), e.get("til")):
            continue
        for nid in (e["fra"], e["til"]):
            if nid == vare_id:
                continue
            typ = (by.get(nid) or {}).get("type")
            if typ in ("verk", "anlegg"):
                anlegg.add(nid)
    return anlegg


# Indre kant av selve tekstetiketten (.n / .v), ikke den faste 200 px-boksen.
TEKST_KANT_JS = """(id) => {
  const sc = document.querySelector('#flyt-scene').getBoundingClientRect();
  const lab = document.querySelector('.flyt-lab[data-id="'+id+'"]');
  const bits = [...lab.querySelectorAll('.n, .v')];
  const rs = (bits.length ? bits : [lab]).map((el) => el.getBoundingClientRect());
  return { l: Math.min(...rs.map((r) => r.left)) - sc.left,
           r: Math.max(...rs.map((r) => r.right)) - sc.left };
}"""


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", FOKUS4)
def test_r2e_prikk_strek_tekst(srv, fokus, w):
    """Prikk høyst 8 px fra etiketten, 0 px vertikalt avvik, like mange synlige streker
    som synlige noder med kant, ingen strek gjennom tekst.
    NHY ved 390 er uendret (ingen prikker, ikke vcol) og sjekkes bare for strek gjennom tekst."""
    q = FOKUS_Q[fokus]
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={q}")
            labs = pg.evaluate(LABS_JS)
            lines = pg.evaluate(LINES_JS)
            if fokus == "ticker:NHY.OL" and w == 390:
                assert not any("vcol" in x["kids"] or "vtop" in x["kids"] for x in labs)
                assert pg.evaluate("document.querySelectorAll('circle.flyt-prikk').length") == 0
                for i in ("flyt-zoom-in", "flyt-zoom-out", "flyt-reset"):
                    assert pg.locator(f"#{i}").is_visible(), i
                for ln in lines:
                    for L in labs:
                        assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L)
                pg.close()
                return
            W, top, ven, hoy = _split(labs, fokus)
            assert abs(top["h"] - 44) <= 0.5, top
            assert abs((top["l"] + top["r"]) / 2 - W / 2) <= 1.5, top
            assert top["top"] <= 9
            for kol in (ven, hoy):
                if kol:
                    assert abs(kol[0]["top"] - (top["b"] + 16)) <= 1.5, (kol[0], top)
            if w == 390:
                for x in ven + hoy:
                    assert x["w"] <= 140 + 0.6, x
                    assert x["w"] >= 44 - 0.6, x
                if ven:
                    inner = max(x["r"] for x in ven)
                    for x in ven:
                        assert abs(x["r"] - inner) <= 1.5, (x, inner)  # høyrejustert mot gapet
                if hoy:
                    inner = min(x["l"] for x in hoy)
                    for x in hoy:
                        assert abs(x["l"] - inner) <= 1.5, (x, inner)  # venstrejustert mot gapet
                if ven and hoy:
                    assert min(x["l"] for x in hoy) - max(x["r"] for x in ven) > 16
            else:
                for x in ven + hoy:
                    assert abs(x["w"] - 200) <= 0.6, x
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            rader = [x for x in ven + hoy if not x["id"].startswith("andre:")]
            assert rader and set(dots) == {x["id"] for x in rader}
            for x in rader:
                d = dots[x["id"]]
                assert abs(d["cy"] - (x["top"] + x["b"]) / 2) <= 0.5, (x["id"], d)
                gap = (d["cx"] - d["r"]) - x["r"] if x in ven else x["l"] - (d["cx"] + d["r"])
                assert 0 <= gap <= 8, (x["id"], gap)
                if w == 1280:
                    tk = pg.evaluate(TEKST_KANT_JS, x["id"])
                    tgap = (d["cx"] - d["r"]) - tk["r"] if x in ven else tk["l"] - (d["cx"] + d["r"])
                    assert 0 <= tgap <= 8, (x["id"], tgap, tk)
            fl = [ln for ln in lines if fokus in (ln["fra"], ln["til"])]
            andre = {ln["til"] if ln["fra"] == fokus else ln["fra"] for ln in fl}
            med_kant = [x for x in rader if x["id"] in andre]
            # én synlig strek per synlig node med publisert kant til/fra fokus (ikke flere linjer samme par)
            assert len(fl) == len(andre) == len(med_kant) >= 1, (len(fl), andre, [x["id"] for x in med_kant])
            ft = pg.evaluate(FOKUSTEKST_JS)
            for ln in fl:
                assert abs(ln["p1"][1] - (ft["b"] + 8)) <= 1.0, (ln, ft)
                for L in [x for x in labs if x["id"] != fokus] + [ft]:
                    assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L.get("id", "fokustekst"))
            assert pg.evaluate(ORD_DELT_JS) == []
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
def test_r2e_bauksitt_fokus_oeverst_verk_venstre(srv, w):
    """AVVIK 2: Bauksitt i egen rad øverst, 44 px, sentrert; Verk (n) nederst i venstre kolonne.
    I vare-fokus er n = |knyttetTilVare(vareId).anlegg| (publiserte kanter til varen)."""
    forventet = knyttet_til_vare_anlegg("vare:bauksitt")
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, "?fokus=vare:bauksitt")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, "vare:bauksitt")
            assert abs(top["h"] - 44) <= 0.5 and top["t"] == "Bauksitt"
            assert abs((top["l"] + top["r"]) / 2 - W / 2) <= 1.5
            assert top["top"] <= 9
            verk = [x for x in ven if (x["id"] or "").startswith("verk:")]
            assert len(verk) == 1, ven
            m = re.fullmatch(r"Verk \((\d+)\)", verk[0]["t"].strip())
            assert m and int(m.group(1)) == len(forventet), (verk[0]["t"], len(forventet), sorted(forventet))
            assert verk[0]["top"] >= top["b"] + 16 - 1.5
            assert verk[0]["id"] == ven[-1]["id"]
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", VARER)
def test_r2e_vare_fokus_verk_n_equals_knyttet_til_vare_anlegg(srv, fokus, w):
    """I vare-fokus er n i «Verk (n)» lik |knyttetTilVare(vareId).anlegg|."""
    forventet = knyttet_til_vare_anlegg(fokus)
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            names = [x["t"].strip() for x in labs]
            verk = [x for x in labs if (x["id"] or "").startswith("verk:")]
            if not forventet:
                assert not verk
                assert not any(re.fullmatch(r"Verk \(\d+\)", t) for t in names)
            else:
                assert len(verk) == 1
                m = re.fullmatch(r"Verk \((\d+)\)", verk[0]["t"].strip())
                assert m and int(m.group(1)) == len(forventet), (fokus, verk[0]["t"], len(forventet), sorted(forventet))
            pg.close()
        finally:
            b.close()


@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass"])
def test_r2e_390_land_buer_kontrollpunkt_x_minus_24(srv, fokus):
    """AVVIK 1: land–land-buer i gapet ved 390, kontrollpunkt x−24, 1 px #3a4350, krysser ikke etiketter."""
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, 390, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            bue = pg.evaluate(BUER_JS)
            vist = [x["id"] for x in hoy if x["id"].startswith("land:") and x["id"] != "land:NO"]
            assert bue and len(bue) == len(vist), (bue, vist)
            assert all(a["fra"] == "land:NO" for a in bue)
            no = dots["land:NO"]
            for a in bue:
                m = re.match(r"M([\d.-]+),([\d.-]+) Q([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+)", a["d"])
                x0, y0, cx, cy, x1, y1 = (float(v) for v in m.groups())
                maal = dots[a["til"]]
                assert (x0, y0) == (no["cx"], no["cy"]) and (x1, y1) == (maal["cx"], maal["cy"]), a
                assert abs(cx - (x0 - 24)) < 0.01, a
                assert abs(cy - (y0 + y1) / 2) < 0.01, a
                assert a["stroke"] == "rgb(58, 67, 80)" and a["w"] == "1px" and a["dash"] in ("none", "") and a["fill"] == "none", a
                pts = []
                for k in range(0, 65):
                    t = k / 64
                    u = 1 - t
                    pts.append((u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1))
                for q in pts:
                    for L in labs:
                        assert not (L["l"] <= q[0] <= L["r"] and L["top"] <= q[1] <= L["b"]), (a, q, L["id"])
            pg.close()
        finally:
            b.close()


def test_r2e_skjermbilder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                for fokus, navn in (("vare:raaolje", "raaolje"), ("vare:naturgass", "naturgass"),
                                    ("vare:bauksitt", "bauksitt"), ("NHY.OL", "nhy")):
                    pg = _vindu(b, srv, w, f"?fokus={fokus}")
                    pg.screenshot(path=str(SHOTS / f"r2e_lokal_{w}_{navn}.png"))
                    pg.close()
        finally:
            b.close()
