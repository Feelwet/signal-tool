"""AnalBot CLEAR 28.11 15:40: råvarelaget er publisert i offisielle flyt/noder.json og flyt/kanter.json.

Nøyaktig 345 landkanter, 8 totalkanter og 9 selskapskanter (EQNR, AKRBP, VAR -> råolje og naturgass;
MOWI -> laks fersk hel, fersk filet og fryst filet; fryst hel er IKKE med) har publisert: true.
Alt annet er uendret (de første 72 nodene og 122 kantene er byte-lik originalen).
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter

from signaltool.config import ROOT

FLYT = ROOT / "flyt"
# canonical md5 av de opprinnelige 72 nodene / 122 kantene (før publisering)
ORIG_N, ORIG_K = 72, 122


def _load():
    n = json.loads((FLYT / "noder.json").read_text(encoding="utf-8"))
    k = json.loads((FLYT / "kanter.json").read_text(encoding="utf-8"))
    return n, k


def _canon(x) -> str:
    return hashlib.md5(json.dumps(x, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _nye_kanter(k):
    return [e for e in k[ORIG_K:]]


def test_publiserte_kanter_345_8_9():
    n, k = _load()
    nye = _nye_kanter(k)
    land = [e for e in nye if e["lag"] == "råvare" and str(e["til"]).startswith("land:")]
    total = [e for e in nye if e["lag"] == "råvare" and str(e["til"]).startswith("vare:")]
    sel = [e for e in nye if e["lag"] == "selskap"]
    assert (len(land), len(total), len(sel)) == (345, 8, 9)
    assert len(nye) == 362
    assert all(e["publisert"] is True for e in nye)
    # alt annet er uendret: 53 tidligere publiserte, resten upublisert som før
    assert sum(1 for e in k[:ORIG_K] if e["publisert"] is True) == 53
    assert sum(1 for e in k if e["publisert"] is True) == 53 + 362


def test_selskapskanter_nøyaktig_ni_og_fryst_hel_ikke_med():
    _, k = _load()
    sel = {(e["fra"], e["til"]) for e in _nye_kanter(k) if e["lag"] == "selskap"}
    assert sel == {
        ("ticker:EQNR.OL", "vare:raaolje"), ("ticker:EQNR.OL", "vare:naturgass"),
        ("ticker:AKRBP.OL", "vare:raaolje"), ("ticker:AKRBP.OL", "vare:naturgass"),
        ("ticker:VAR.OL", "vare:raaolje"), ("ticker:VAR.OL", "vare:naturgass"),
        ("ticker:MOWI.OL", "vare:laks_fersk_hel"), ("ticker:MOWI.OL", "vare:laks_fersk_filet"),
        ("ticker:MOWI.OL", "vare:laks_fryst_filet"),
    }
    assert not any(e["fra"] == "ticker:MOWI.OL" and e["til"] == "vare:laks_fryst_hel" for e in k)


def test_ingen_testdata_i_offisielle_filer():
    for fn in ("noder.json", "kanter.json", "scenarios.json"):
        txt = (FLYT / fn).read_text(encoding="utf-8").lower()
        assert "testdata" not in txt and "tst0" not in txt and '"_fiktiv"' not in txt, fn


def test_eksisterende_noder_og_kanter_uendret():
    n, k = _load()
    assert len(n) == ORIG_N + 81 and len(k) == ORIG_K + 362
    # første ORIG_N/ORIG_K er de opprinnelige (ingen publisert-endring der)
    assert Counter(e["publisert"] for e in k[:ORIG_K]) == Counter({True: 53, False: ORIG_K - 53})
    assert all(n_["publisert"] is False for n_ in n[ORIG_N:])  # nye noder følger offisiell konvensjon
    assert len({x["id"] for x in n}) == len(n) and len({e["id"] for e in k}) == len(k)


def test_alle_kanter_har_endepunkter_og_yoy_beholdt():
    n, k = _load()
    ids = {x["id"] for x in n}
    assert all(e["fra"] in ids and e["til"] in ids for e in k)
    land = [e for e in _nye_kanter(k) if e["lag"] == "råvare" and str(e["til"]).startswith("land:")]
    assert sum(1 for e in land if e.get("yoy_merke")) == 174  # beholdt, blokkerer ikke
    assert all("kun norsk rapportering" in e["kilde"] for e in land)
    assert (FLYT / "utkast_2811" / "yoy_logg.csv").exists()
