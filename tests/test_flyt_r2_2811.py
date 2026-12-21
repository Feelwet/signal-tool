"""Flyt runde 2 (28.11): YoY-utfall (AnalBot 17:25 pkt 1) og telling av «Selskapsdata for n av N» (pkt 2)."""
from __future__ import annotations
import pytest

import csv
import json

from signaltool.config import ROOT
from signaltool.flyt_page import meta_from
from signaltool.flyt_schema import coverage, ticker_of, universe_tickers

FLYT = ROOT / "flyt"
LOGG = FLYT / "utkast_2811" / "yoy_logg.csv"
OPPRINNELIG = "merket, forblir upublisert"


def _kanter():
    k = json.loads((FLYT / "kanter.json").read_text(encoding="utf-8"))
    return k["kanter"] if isinstance(k, dict) else k


def _noder():
    n = json.loads((FLYT / "noder.json").read_text(encoding="utf-8"))
    return n["noder"] if isinstance(n, dict) else n


def test_hver_publisert_yoy_merket_kant_har_utfallsrad_publisert():
    rader = list(csv.DictReader(LOGG.open(encoding="utf-8", newline="")))
    # de 174 opprinnelige radene står uendret
    orig = [r for r in rader if r["handling"] == OPPRINNELIG]
    assert len(orig) == 174
    assert all(r["publisert_for"] == "False" and r["publisert_etter"] == "False" for r in orig)
    pub_yoy = [e for e in _kanter() if e.get("publisert") is True and e.get("yoy_merke")]
    assert len(pub_yoy) == 174
    utfall = {}
    for r in rader:
        if r["handling"] != OPPRINNELIG:
            assert r["kant_id"] not in utfall, "én utfallsrad per kant: " + r["kant_id"]
            utfall[r["kant_id"]] = r
    for e in pub_yoy:
        r = utfall.get(e["id"])
        assert r is not None, e["id"]
        assert "publisert" in r["handling"] and "upublisert" not in r["handling"], r
        assert r["handling"] == "publisert etter a9d511c (begge årene kontrollert mot SSB)", r
        assert r["publisert_etter"] == "True"
        assert r["merke"] == e["yoy_merke"]
    # ingen utfallsrad for kanter som ikke er publisert og YoY-merket
    assert set(utfall) == {e["id"] for e in pub_yoy}
    assert len(rader) == 174 + 174
    # loggen stemmer med kantene: utfallsrad finnes bare for publiserte kanter
    pub_ids = {e["id"] for e in _kanter() if e.get("publisert") is True}
    assert set(utfall) <= pub_ids


def _ticker_nodes(noder):
    out = {}
    for n in noder:
        t = ticker_of(n)
        if t:
            out.setdefault(t, set()).add(n["id"])
    return out


def _uavhengig_selskap(noder, kanter, uni):
    """Uavhengig regel (samme som k, men bare selskapskanter): ≥1 publisert kant med lag=selskap innen to hopp."""
    pub = [e for e in kanter if e.get("publisert") is True]
    tn = _ticker_nodes(noder)
    ut = []
    for t in uni:
        seen = set(tn.get(t, ()))
        front = set(seen)
        funnet = False
        for _ in range(2):
            nxt = set()
            for e in pub:
                for a, b in ((e["fra"], e["til"]), (e["til"], e["fra"])):
                    if a in front:
                        if e.get("lag") == "selskap":
                            funnet = True
                        if b not in seen:
                            nxt.add(b)
            seen |= nxt
            front = nxt
        if funnet:
            ut.append(t)
    return ut


@pytest.mark.live_logs
def test_selskapsdata_teller_som_k_i_nattens_univers_uten_nhy():
    noder, kanter = _noder(), _kanter()
    uni = universe_tickers()
    assert uni, "logs/list_members.csv mangler"
    siste = max(r["date"] for r in csv.DictReader((ROOT / "logs" / "list_members.csv").open(encoding="utf-8")) if r.get("date"))
    fra_logg = sorted({r["ticker"] for r in csv.DictReader((ROOT / "logs" / "list_members.csv").open(encoding="utf-8")) if r["date"] == siste})
    assert uni == fra_logg  # universet = siste dato i list_members.csv
    cov = coverage(noder, kanter, uni)
    forventet = _uavhengig_selskap(noder, kanter, uni)
    assert cov["selskap"] == forventet
    assert cov["selskap_n"] == len(forventet)
    # Uten NHY.OL i universet telles den aldri
    cov_uten = coverage(noder, kanter, [t for t in uni if t != "NHY.OL"])
    assert "NHY.OL" not in cov_uten["selskap"] and "NHY.OL" not in cov_uten["med_kant"]
    # selskapsdata er en delmengde av k (tickere med minst én publisert kant)
    assert set(cov["selskap"]) <= set(cov["med_kant"])
    assert cov["selskap_n"] <= cov["k"]
    # bare selskaper som er i nattens univers telles (universet skifter med list_members.csv; 28.11 er bare VAR.OL med)
    assert sorted(cov["selskap"]) == sorted({"AKRBP.OL", "EQNR.OL", "MOWI.OL", "NHY.OL", "VAR.OL"} & set(uni))
    assert cov["statuslinje"] == f"Råvaredata for {cov['råvare_n']} av {len(uni)} · Selskapsdata for {len(forventet)} av {len(uni)}"
    assert cov["statuslinje"].endswith(f"Selskapsdata for {len(forventet)} av {len(uni)}")


def test_selskapsdata_inkluderer_ikke_ticker_utenfor_universet():
    """Også om NHY.OL legges inn i universet teller regelen bare universet; uten NHY i universet er det n, med NHY n + 1."""
    noder, kanter = _noder(), _kanter()
    uni = [t for t in universe_tickers() if t != "NHY.OL"]
    med = coverage(noder, kanter, uni + ["NHY.OL"])
    uten = coverage(noder, kanter, uni)
    assert med["selskap_n"] == uten["selskap_n"] + 1 and uten["selskap_n"] == len(_uavhengig_selskap(noder, kanter, uni))
    assert set(med["selskap"]) - set(uten["selskap"]) == {"NHY.OL"}


def test_statuslinjen_i_siden_kommer_fra_samme_regel():
    uni = universe_tickers()
    meta = meta_from(universe=uni, noder=_noder(), kanter=_kanter())
    cov = meta["coverage"]
    assert cov["selskap_n"] == len(_uavhengig_selskap(_noder(), _kanter(), uni))
    assert f"Selskapsdata for {cov['selskap_n']} av {len(uni)}" in cov["statuslinje"]
