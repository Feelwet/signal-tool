"""Flyt runde 2d (AnalBot 17:55 T1, UxBot 18:16 V1–V5, AnalBot 18:16 H1). Alle mål i ekte vindu: 1280×800 og 390×844."""
from __future__ import annotations

import copy
import json
import re
from collections import defaultdict

import pytest

from signaltool.config import ROOT
from signaltool.flyt_page import prepare_preview
from tests.test_flyt_r1_ui_2811 import SHOTS, _launch, _server
from tests.test_flyt_r2c_ui_2811 import FOKUSTEKST_JS, PRIKK_JS, _split
from tests.test_flyt_ux1644_2811 import LABS_JS, LINES_JS, ORD_DELT_JS, _seg_rect

pw = pytest.importorskip("playwright.sync_api")

VARER3 = ["vare:raaolje", "vare:naturgass", "vare:bauksitt"]
BUER_JS = """() => [...document.querySelectorAll('.flyt-2d svg path.flyt-bue')].map((p) => {
  const s = getComputedStyle(p);
  return { fra: p.dataset.fra, til: p.dataset.til, d: p.getAttribute('d'), stroke: s.stroke, w: s.strokeWidth,
           dash: s.strokeDasharray, fill: s.fill };
})"""


def _vindu(browser, url, w, path):
    pg = browser.new_page(viewport={"width": w, "height": 800 if w == 1280 else 844})
    pg.goto(f"{url}/flyt.html{path}", wait_until="networkidle")
    pg.wait_for_timeout(900)
    assert pg.evaluate("[innerWidth, innerHeight]") == [w, 800 if w == 1280 else 844]
    return pg


def _data():
    n = json.loads((ROOT / "flyt" / "noder.json").read_text(encoding="utf-8"))
    k = json.loads((ROOT / "flyt" / "kanter.json").read_text(encoding="utf-8"))
    nl = n["noder"] if isinstance(n, dict) else n
    kl = k["kanter"] if isinstance(k, dict) else k
    return {x["id"]: x for x in nl}, [e for e in kl if e.get("publisert") is True]


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    dest = tmp_path_factory.mktemp("flyt-r2d")
    prepare_preview(dest, fixture=False)
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


@pytest.fixture(scope="module")
def srv_t1(tmp_path_factory):
    """Kopi av dataene (bare i en midlertidig katalog) med to publiserte selskapskanter til bauksitt:
    SYN1 uten verdi og uten kobling (status «mangler»), SYN2 uten volum men med sidetall (status «kilde»)."""
    dest = tmp_path_factory.mktemp("flyt-r2d-t1")
    prepare_preview(dest, fixture=False)
    nf, kf = dest / "flyt" / "noder.json", dest / "flyt" / "kanter.json"
    noder = json.loads(nf.read_text(encoding="utf-8"))
    kanter = json.loads(kf.read_text(encoding="utf-8"))
    nl = noder["noder"] if isinstance(noder, dict) else noder
    kl = kanter["kanter"] if isinstance(kanter, dict) else kanter
    mal = next(n for n in nl if n["id"] == "ticker:EQNR.OL")
    emal = next(e for e in kl if e["id"] == "selskap:EQNR.OL-raaolje-rapport")
    for t, status, side in (("SYN1.OL", "mangler", ""), ("SYN2.OL", "kilde", "77")):
        nid = f"ticker:{t}"
        n = copy.deepcopy(mal)
        n.update({"id": nid, "navn": f"Syn {t}", "ticker": t})
        nl.append(n)
        e = copy.deepcopy(emal)
        e.update({"id": f"selskap:{t}-bauksitt-syn", "fra": nid, "til": "vare:bauksitt", "status": status, "side": side})
        kl.append(e)
    nf.write_text(json.dumps(noder, ensure_ascii=False), encoding="utf-8")
    kf.write_text(json.dumps(kanter, ensure_ascii=False), encoding="utf-8")
    from signaltool.flyt_aggregat import write_aggregates
    from signaltool.flyt_schema import universe_tickers
    write_aggregates(dest / "flyt", nl, kl, universe=universe_tickers())
    httpd, url = _server(dest)
    yield url
    httpd.shutdown()


# ---------------------------------------------------------------- T1
@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass", "vare:laks_fersk_filet", "vare:laks_fersk_hel"])
def test_t1_selskapskanter_uten_volum_viser_kobling_fra_arsrapport(srv, fokus, w):
    noder, kanter = _data()
    sel = [e for e in kanter if e["lag"] == "selskap" and e["til"] == fokus and e["verdi"] is None]
    assert sel, fokus
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            rader = pg.evaluate("[...document.querySelectorAll('#flyt-panel .flyt-strom-rad p:first-child')].map(e => e.innerText)")
            for e in sel:
                forventet = f"{noder[e['fra']]['navn']}: Kobling fra årsrapport (s. {e['side']}), uten volum"
                assert e["side"], e
                assert forventet in rader, (forventet, rader)
            for r in rader:
                for e in sel:
                    if r.startswith(noder[e["fra"]]["navn"] + ":"):
                        assert "Mangler data" not in r, r
            pg.close()
        finally:
            b.close()


def test_t1_navngitte_selskaper_og_sidetall(srv):
    """EQNR s. 12, AKRBP s. 3, VAR s. 6 (rå- og naturgass), MOWI s. 242 (fersk filet) – sidetallet kommer fra kanten."""
    noder, kanter = _data()
    forventet = {("ticker:EQNR.OL", "vare:raaolje"): "12", ("ticker:EQNR.OL", "vare:naturgass"): "12",
                 ("ticker:AKRBP.OL", "vare:raaolje"): "3", ("ticker:AKRBP.OL", "vare:naturgass"): "3",
                 ("ticker:VAR.OL", "vare:raaolje"): "6", ("ticker:VAR.OL", "vare:naturgass"): "6",
                 ("ticker:MOWI.OL", "vare:laks_fersk_filet"): "242"}
    ekte = {(e["fra"], e["til"]): str(e["side"]) for e in kanter if e["lag"] == "selskap"}
    for k, side in forventet.items():
        assert ekte[k] == side, (k, ekte.get(k))
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            srvurl = srv
            for (fra, til), side in forventet.items():
                pg = _vindu(b, srvurl, 1280, f"?fokus={til}")
                rader = pg.evaluate("[...document.querySelectorAll('#flyt-panel .flyt-strom-rad p:first-child')].map(e => e.innerText)")
                assert f"{noder[fra]['navn']}: Kobling fra årsrapport (s. {side}), uten volum" in rader, (fra, til, rader)
                pg.close()
        finally:
            b.close()


def test_t1_mangler_data_bare_der_verdi_faktisk_mangler(srv_t1):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv_t1, 1280, "?fokus=vare:bauksitt")
            rader = pg.evaluate("[...document.querySelectorAll('#flyt-panel .flyt-strom-rad p:first-child')].map(e => e.innerText)")
            assert "Syn SYN1.OL: Mangler data" in rader, rader
            assert "Syn SYN2.OL: Kobling fra årsrapport (s. 77), uten volum" in rader, rader
            assert not any(r.startswith("Syn SYN2.OL") and "Mangler data" in r for r in rader)
            # kanter MED volum viser fortsatt tallet (landkanter i råolje-panelet)
            pg.close()
            pg = _vindu(b, srv_t1, 1280, "?fokus=vare:raaolje")
            rader = pg.evaluate("[...document.querySelectorAll('#flyt-panel .flyt-strom-rad p:first-child')].map(e => e.innerText)")
            land = [r for r in rader if r.startswith("Norge:")]
            assert land and re.search(r"\d", land[0]) and "Mangler data" not in land[0], rader
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- V1, V2
@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", VARER3)
def test_v1_v2_zoomknapper_skjult_kolonner_16px_streker_8px_under_teksten(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            # V1: +, − og Tilbakestill skjult i vare-fokus, 2D (ingen canvas)
            for i in ("flyt-zoom-in", "flyt-zoom-out", "flyt-reset"):
                assert not pg.locator(f"#{i}").is_visible(), i
            assert pg.evaluate("document.querySelectorAll('#flyt-scene canvas').length") == 0
            assert pg.evaluate("document.querySelectorAll('.flyt-2d svg').length") == 1
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            for kol in (ven, hoy):
                if kol:
                    assert abs(kol[0]["top"] - (top["b"] + 16)) <= 1.5, (kol[0]["top"], top["b"])
            # V2: ingen egen prikk på fokusnoden; streker starter 8 px under underkanten av fokusteksten
            dots = pg.evaluate(PRIKK_JS)
            assert fokus not in [d["id"] for d in dots]
            ft = pg.evaluate(FOKUSTEKST_JS)
            lines = pg.evaluate(LINES_JS)
            fl = [ln for ln in lines if fokus in (ln["fra"], ln["til"])]
            assert fl
            for ln in fl:
                assert abs(ln["p1"][1] - (ft["b"] + 8)) <= 1.0, (ln, ft)
                assert abs(ln["p1"][0] - (top["l"] + top["r"]) / 2) <= 1.0, ln
                for L in [x for x in labs if x["id"] != fokus] + [ft]:
                    assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L)
            pg.close()
        finally:
            b.close()


def test_v1_selskapsfokus_beholder_knapper_ved_390(srv):
    """NHY ved 390 er uendret (UxBot 20:12 AVVIK 3): knapper synlige, ikke vcol/vtop."""
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, 390, "?fokus=NHY.OL")
            for i in ("flyt-zoom-in", "flyt-zoom-out", "flyt-reset"):
                assert pg.locator(f"#{i}").is_visible(), i
            labs = pg.evaluate(LABS_JS)
            assert not any("vcol" in x["kids"] or "vtop" in x["kids"] for x in labs)
            pg.close()
        finally:
            b.close()


def test_v1_nhy_1280_samme_2d_oppsett_som_vare_fokus(srv):
    """Selskapsfokus ved 1280: samme 2D-oppsett som vare-fokus. UxBot 07.12: zoom vises også her (erstatter 20:12 «knapper skjult»)."""
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, 1280, "?fokus=NHY.OL")
            for i in ("flyt-zoom-in", "flyt-zoom-out", "flyt-reset"):
                assert pg.locator(f"#{i}").is_visible(), i
            assert pg.evaluate("document.querySelectorAll('#flyt-scene canvas').length") == 0
            assert pg.evaluate("document.querySelectorAll('.flyt-2d svg').length") == 1
            labs = pg.evaluate(LABS_JS)
            assert any("vtop" in x["kids"] for x in labs)
            assert any("vcol" in x["kids"] for x in labs)
            W, top, ven, hoy = _split(labs, "ticker:NHY.OL")
            assert abs(top["h"] - 44) <= 0.5, top
            assert abs((top["l"] + top["r"]) / 2 - W / 2) <= 1.5, top
            assert top["top"] <= 9
            for x in ven + hoy:
                assert abs(x["w"] - 200) <= 0.6, x
            if ven:
                assert abs(ven[0]["top"] - (top["b"] + 16)) <= 1.5, (ven[0], top)
            assert any((x["id"] or "").startswith("verk:") for x in ven), ven
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- V3
@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", VARER3)
def test_v3_prikkregel_ved_begge_bredder(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            rader = [x for x in ven + hoy if not x["id"].startswith("andre:")]
            assert rader and set(dots) == {x["id"] for x in rader}
            for x in rader:
                d = dots[x["id"]]
                assert abs(d["cy"] - (x["top"] + x["b"]) / 2) <= 0.5, (x["id"], d)  # 0 px vertikalt avvik
                gap = (d["cx"] - d["r"]) - x["r"] if x in ven else x["l"] - (d["cx"] + d["r"])
                assert 0 <= gap <= 8, (x["id"], gap)
                assert (d["cx"] > x["r"]) if x in ven else (d["cx"] < x["l"])  # siden mot fokusnoden
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- V4
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass"])
def test_v4_norge_til_land_er_egne_buer_mot_venstre(srv, fokus):
    noder, kanter = _data()
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, 1280, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            bue = pg.evaluate(BUER_JS)
            vist = [x["id"] for x in hoy if x["id"].startswith("land:") and x["id"] != "land:NO"]
            assert len(bue) == len(vist) == 5, (bue, vist)
            assert sorted(a["til"] for a in bue) == sorted(vist)
            assert all(a["fra"] == "land:NO" for a in bue)
            # ingen synlig rett strek mellom landprikkene (ingen loddrett linje gjennom prikkene)
            for ln in pg.evaluate(LINES_JS):
                assert not (ln["fra"].startswith("land:") and ln["til"].startswith("land:")), ln
                assert abs(ln["p1"][0] - ln["p2"][0]) > 1, ln
            no = dots["land:NO"]
            for a in bue:
                m = re.match(r"M([\d.-]+),([\d.-]+) Q([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+)", a["d"])
                x0, y0, cx, cy, x1, y1 = (float(v) for v in m.groups())
                mål = dots[a["til"]]
                assert (x0, y0) == (no["cx"], no["cy"]) and (x1, y1) == (mål["cx"], mål["cy"]), a
                assert abs(cx - (x0 - 48)) < 0.01, a  # kontrollpunkt x−48 (mot venstre)
                assert abs(cy - (y0 + y1) / 2) < 0.01, a
                assert a["stroke"] == "rgb(58, 67, 80)" and a["w"] == "1px" and a["dash"] in ("none", "") and a["fill"] == "none", a
                pts = []
                for k in range(0, 65):
                    t = k / 64
                    u = 1 - t
                    pts.append((u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1))
                # buen går mot venstre (inn i tomrommet) og aldri gjennom andre prikker eller etiketter
                assert min(q[0] for q in pts) < x0 - 1 or abs(y1 - y0) < 1, a
                for q in pts:
                    for L in labs:
                        assert not (L["l"] <= q[0] <= L["r"] and L["top"] <= q[1] <= L["b"]), (a, q, L["id"])
                    for id_, d in dots.items():
                        if id_ in ("land:NO", a["til"]):
                            continue
                        assert ((q[0] - d["cx"]) ** 2 + (q[1] - d["cy"]) ** 2) ** 0.5 >= d["r"] + 1.5, (a, id_)
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- V5
@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus", ["vare:raaolje", "vare:naturgass"])
def test_v5_andre_uten_prikk_med_44px_trykkflate(srv, fokus, w):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            andre = [x for x in labs if x["id"].startswith("andre:")]
            assert andre
            dots = pg.evaluate(PRIKK_JS)
            assert not any(d["id"].startswith("andre:") for d in dots), dots
            for x in andre:
                assert x["w"] >= 44 - 0.5 and x["h"] >= 44 - 0.5, x
                assert x["t"].startswith("+") and x["t"].endswith(" andre"), x
            assert not any(ln["fra"].startswith("andre:") or ln["til"].startswith("andre:") for ln in pg.evaluate(LINES_JS))
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- H1
def _forventet_topp6(fokus):
    """Rangering fra kantene: HS-kodene hentes fra publiserte kanter til/fra varen; land med direkte kant til varen (Norge)
    først, deretter summert verdi på kanter med varens HS-kode, størst først."""
    noder, kanter = _data()
    hs = {str(e["hs_kode"]) for e in kanter if fokus in (e["fra"], e["til"]) and e.get("hs_kode")}
    assert hs
    direkte = {e["fra"] if e["til"] == fokus else e["til"] for e in kanter if fokus in (e["fra"], e["til"])}
    sum_ = defaultdict(float)
    for e in kanter:
        if str(e.get("hs_kode")) in hs and fokus not in (e["fra"], e["til"]):
            for id_ in (e["fra"], e["til"]):
                if noder[id_]["type"] == "land":
                    sum_[id_] += e["verdi"] or 0
    land = [i for i in direkte if noder[i]["type"] == "land"]
    land += [i for i in sum_ if i not in direkte]
    land.sort(key=lambda i: (i not in direkte, -sum_.get(i, 0)))
    return land[:6]


@pytest.mark.parametrize("w", [390, 1280])
@pytest.mark.parametrize("fokus,topp", [
    ("vare:raaolje", ["land:NO", "land:GB", "land:NL", "land:PL", "land:FI", "land:SE"]),
    ("vare:naturgass", ["land:NO", "land:DE", "land:GB", "land:FR", "land:BE", "land:DK"]),
])
def test_h1_topp6_land_laast(srv, fokus, topp, w):
    assert _forventet_topp6(fokus) == topp  # utledet fra kantene, ikke hardkodet i koden
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, w, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            assert [x["id"] for x in hoy if x["id"].startswith("land:")] == topp
            pg.close()
        finally:
            b.close()


# ---------------------------------------------------------------- ekte vindu 1280×800
@pytest.mark.parametrize("fokus", VARER3)
def test_1280_ekte_vindu_maal(srv, fokus):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            pg = _vindu(b, srv, 1280, f"?fokus={fokus}")
            labs = pg.evaluate(LABS_JS)
            W, top, ven, hoy = _split(labs, fokus)
            for x in ven + hoy:
                assert abs(x["w"] - 200) <= 0.6, x
            if ven and hoy:
                assert min(x["l"] for x in hoy) - max(x["r"] for x in ven) >= 240 - 1.5
            assert max(x["bottom"] for x in labs) < 788
            for ln in pg.evaluate(LINES_JS):
                for L in [x for x in labs if x["id"] != fokus] + [pg.evaluate(FOKUSTEKST_JS)]:
                    assert not _seg_rect(ln["p1"], ln["p2"], L), (ln, L["id"] if "id" in L else "fokustekst")
            dots = {d["id"]: d for d in pg.evaluate(PRIKK_JS)}
            for x in ven + hoy:
                if x["id"] in dots:
                    d = dots[x["id"]]
                    gap = (d["cx"] - d["r"]) - x["r"] if x in ven else x["l"] - (d["cx"] + d["r"])
                    assert 0 <= gap <= 8
            assert pg.evaluate(ORD_DELT_JS) == []
            pg.close()
        finally:
            b.close()


def test_r2d_skjermbilder(srv):
    with pw.sync_playwright() as p:
        b = _launch(p)
        try:
            for w in (390, 1280):
                for fokus, navn in (("vare:raaolje", "raaolje"), ("vare:naturgass", "naturgass"),
                                    ("vare:bauksitt", "bauksitt"), ("NHY.OL", "nhy")):
                    pg = _vindu(b, srv, w, f"?fokus={fokus}")
                    pg.screenshot(path=str(SHOTS / f"r2d_lokal_{w}_{navn}.png"))
                    pg.close()
        finally:
            b.close()
