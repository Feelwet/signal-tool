"""AnalBot 28.11 runde 3 (1): egne bestillinger, kvartalsrapporter og norsk/engelsk tvillinger er ikke «Kontrakter».
Fixtures = de faktiske Newsweb-meldingene (NSKOG Valmet, IWS, ELABS, SCANA 20.11 og 23.11, poLight som kontrollmelding)."""
import json
from pathlib import Path
import pandas as pd
from signaltool.collectors import newsweb as NW

FX = {r["id"]: r for r in json.loads((Path(__file__).parent / "fixtures" / "kontrakter_2811.json").read_text())}


def _df(ids):
    d = pd.DataFrame([{k: FX[i][k] for k in ("id", "published", "issuer", "title")} for i in ids])
    d["published"] = pd.to_datetime(d["published"], utc=True, format="mixed")
    t = d["title"].str.lower()
    d["contract"] = t.apply(lambda x: any(w in x for w in NW.CONTRACT_WORDS) and not NW.NOT_CONTRACT.search(x))
    return NW.mark_bids(d)


def _run(ids):
    return NW.mark_contracts(_df(ids), lambda mid: FX[mid]["body"])


def test_a_selskapet_er_selv_kjoper():
    d = _run([687278, 687033]).set_index("id")      # NSKOG places order with Valmet; IWS «four newbuildings ordered»
    assert not d["contract"].any()
    assert d.loc[687278, "excluded_reason"] == NW.REASON_SELF and d.loc[687033, "excluded_reason"] == NW.REASON_SELF


def test_b_kvartalsrapport():
    d = _run([686880]).set_index("id")               # ELABS Q3 2026 «… contract …»
    assert not d["contract"].any() and d.loc[686880, "excluded_reason"] == NW.REASON_Q
    assert NW.QUARTERLY.search("Integrated Wind Solutions Q3 2026: Record") and not NW.QUARTERLY.search("Q3 results announced")


def test_c_norsk_og_engelsk_telles_en_gang():
    for en, no in ((687067, 687068), (687180, 687181)):     # SCANA 20.11 og 23.11
        d = _run([en, no]).set_index("id")
        assert int(d["contract"].sum()) == 1 and d.loc[en, "contract"] and not d.loc[no, "contract"]
        assert d.loc[no, "twin_of"] == en and d.loc[no, "excluded_reason"] == NW.REASON_TWIN


def test_ulike_meldinger_slas_ikke_sammen():
    d = _run([687067, 687181])            # samme utsteder, ulik dag og innhold
    assert int(d["contract"].sum()) == 2
    d2 = _run([687067, 687180])           # samme utsteder, ulik dag
    assert int(d2["contract"].sum()) == 2
    assert not NW.same_content("", "x 1 2 3"), "uten tekst slås ikke sammen"


def test_ekte_kontrakter_beholdes_og_idempotent():
    d = _run([687327])                    # poLight follow-on purchase order
    assert d["contract"].all()
    all_ids = [687067, 687068, 687180, 687181, 687033, 686880, 687278, 687327]
    a = _run(all_ids); b = NW.mark_contracts(a.copy(), lambda mid: FX[mid]["body"])
    assert list(a["contract"]) == list(b["contract"]) and int(a["contract"].sum()) == 3   # SCANA ×2 + poLight
