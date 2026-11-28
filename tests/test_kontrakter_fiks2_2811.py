"""AnalBot 28.11 17:33: forventet/ikke tildelt ut, LOI = 0 poeng (letter of award teller),
«previously awarded» ut bare når den opprinnelige tildelingen ligger i 14-dagersvinduet."""
import json
from datetime import date
from pathlib import Path
import pandas as pd
from signaltool.collectors import newsweb as NW

FX_DIR = Path(__file__).parent / "fixtures"
R3 = {r["id"]: r for r in json.loads((FX_DIR / "kontrakter_2811.json").read_text())}
FX = {r["id"]: r for r in json.loads((FX_DIR / "kontrakter_fiks2_2811.json").read_text())}
NOW = pd.Timestamp("2026-11-28 17:33:00+00:00")


def _row(rec):
    return {k: rec[k] for k in ("id", "published", "issuer", "title")}


def _df(recs):
    d = pd.DataFrame([_row(r) for r in recs])
    d["published"] = pd.to_datetime(d["published"], utc=True, format="mixed")
    t = d["title"].str.lower()
    d["contract"] = t.apply(lambda x: any(w in x for w in NW.CONTRACT_WORDS) and not NW.NOT_CONTRACT.search(x))
    return NW.mark_bids(d)


def _bodies(*groups):
    out = {}
    for g in groups:
        out.update(g)
    return {i: (r.get("body") or "") for i, r in out.items()}


def _run(recs, now=NOW, extra_bodies=None):
    bodies = _bodies(R3, FX)
    if extra_bodies:
        bodies.update(extra_bodies)
    d = _df(recs)
    return NW.mark_contracts(d, lambda mid: bodies.get(int(mid), ""), now=now)


def test_k1_forventet_ikke_tildelt_ut():
    d = _run([FX[687624], FX[687578]]).set_index("id")   # EIOF expected extension; SUBC awarded extension (kontroll)
    assert not d.loc[687624, "contract"] and d.loc[687624, "excluded_reason"] == NW.REASON_EXPECTED
    assert d.loc[687578, "contract"] and d.loc[687578, "excluded_reason"] == ""
    assert NW.EXPECTED.search("Expected contract extension for Seven Viking")
    assert NW.EXPECTED.search("Forventet kontraktforlengelse") is None  # «kontraktforlengelse» er ett ord; tittel bruker «forlengelse»
    assert NW.EXPECTED.search("Forventet forlengelse av kontrakt")
    assert not NW.EXPECTED.search("Subsea7 awarded contract extension offshore Norway")


def test_k2_loi_null_poeng_letter_of_award_teller():
    d = _run([FX[686660], FX[686855], FX[687164]]).set_index("id")  # AKSO LOI, HUDL LOI, AKSO letter of award
    assert not d.loc[686660, "contract"] and d.loc[686660, "excluded_reason"] == NW.REASON_LOI
    assert not d.loc[686855, "contract"] and d.loc[686855, "excluded_reason"] == NW.REASON_LOI
    assert d.loc[687164, "contract"] and d.loc[687164, "excluded_reason"] == ""
    assert NW.LOI.search("letter of intent") and NW.LOI.search("Letter of Intent (LOI)")
    assert not NW.LOI.search("Aker Solutions receives a letter of award")


def test_k3_previously_awarded_med_opprinnelig_i_vinduet():
    """Opprinnelig tildeling 20.11 ligger i vinduet 14.11–28.11 → signeringen 23.11 tas ut."""
    orig = dict(FX[900001])
    sign = dict(FX[900002])
    d = _run([orig, sign], now=NOW).set_index("id")
    assert d.loc[900001, "contract"] and d.loc[900001, "excluded_reason"] == ""
    assert not d.loc[900002, "contract"] and d.loc[900002, "excluded_reason"] == NW.REASON_PREV


def test_k3_previously_awarded_uten_opprinnelig_i_vinduet():
    """SCANA 23.11: opprinnelig tildeling er 664614 / 664613 2. februar 2026, utenfor vinduet → signeringen beholdes.
    Samme resultat om den opprinnelige meldingen ligger i datasettet (for gammel) eller ikke."""
    sign = R3[687180]
    assert "2 February 2026" in sign["body"]
    assert NW.announced_dates(sign["body"]) == [date(2026, 2, 2)]
    d1 = _run([sign], now=NOW).set_index("id")
    assert d1.loc[687180, "contract"] and d1.loc[687180, "excluded_reason"] == ""
    d2 = _run([FX[664614], sign], now=NOW).set_index("id")
    assert d2.loc[687180, "contract"] and d2.loc[687180, "excluded_reason"] == ""
    assert d2.loc[664614, "contract"]   # utenfor 14-dagers poengvindu, men fortsatt en ekte tildeling


def test_k3_ulik_kontrakt_i_vinduet_tar_ikke_ut_signering():
    """SCANA har et avrop 20.11 (AI-datasenter) i vinduet, men det er en annen kontrakt enn Megawatt Charging."""
    d = _run([R3[687067], R3[687180]], now=NOW).set_index("id")
    assert d["contract"].all()


def test_announced_dates_norsk_og_engelsk():
    assert NW.announced_dates("børsmeldt 2. februar 2026") == [date(2026, 2, 2)]
    assert NW.announced_dates("kunngjort 4. november 2026") == [date(2026, 11, 4)]
    assert NW.announced_dates("announced on 20 November 2026") == [date(2026, 11, 20)]
