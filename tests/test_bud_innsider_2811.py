"""AnalBot 28.11 runde 2: 1a bud/oppkjøp = 0 poeng, 1b innsidepoeng bare for kjøp."""
import pandas as pd
from signaltool.collectors import newsweb as NW
from signaltool import pipeline as P

JACK = [
    "Announcement of recommended conditional cash purchase order with the intention of acquiring all shares in Jacktel AS",
    "Extension of recommended cash purchase order for shares in Jacktel AS",
    "Settlement of recommended cash purchase order for shares in Jacktel AS completed",
    "Tvangsinnløsning av gjenværende aksjer",
    "Pliktig tilbud om kjøp av aksjene",
    "Mandatory offer for all shares in X ASA",
]
REAL = ["DOF awarded new contract in Brazil", "Kongsberg receives order worth NOK 500 million", "Framework agreement signed with Equinor"]


def _df(titles):
    t = pd.Series(titles).str.lower()
    return pd.DataFrame({"title": titles,
                         "contract": t.apply(lambda x: any(w in x for w in NW.CONTRACT_WORDS) and not NW.NOT_CONTRACT.search(x))})


def test_bud_er_ikke_kontrakt():
    d = NW.mark_bids(_df(JACK + REAL))
    assert d["bid"].iloc[:len(JACK)].all()
    assert not d["contract"].iloc[:len(JACK)].any()
    assert d["contract"].iloc[len(JACK):].all() and not d["bid"].iloc[len(JACK):].any()
    assert NW.BID_LABEL == "Bud/oppkjøp"


def test_mark_bids_idempotent_og_tom():
    d = NW.mark_bids(_df(JACK + REAL))
    d2 = NW.mark_bids(d.copy())
    assert (d["contract"] == d2["contract"]).all()
    assert NW.mark_bids(pd.DataFrame()).empty


class FakeNWI:
    def __init__(self, bodies): self.b = bodies
    def body(self, mid): return self.b.get(mid)
    def classify(self, text):
        from signaltool.collectors.newsweb_insider import classify
        return classify(text)


def test_innsidepoeng_bare_kjop():
    from signaltool.collectors.newsweb_insider import classify
    rows = pd.DataFrame({"id": [1, 2, 3, 4], "title": ["Mandatory notification of trade"] * 4})
    bodies = {1: "Primary insider X has today bought 10,000 shares at NOK 12.",
              2: "Primary insider Y has today sold 5,000 shares at NOK 12.",
              3: "Primary insider Z has been granted 1,000 restricted share units under the incentive programme."}
    kinds = {k: classify("Mandatory notification of trade. " + v)["kind"] for k, v in bodies.items()}
    assert kinds[1] == "kjøp" and kinds[2] == "salg" and kinds[3] != "kjøp"
    assert P.insider_buys(rows, FakeNWI(bodies)) == 1          # bare kjøpet teller; ukjent (id 4, ingen tekst) teller ikke
    assert P.insider_buys(rows.iloc[1:], FakeNWI(bodies)) == 0  # salg/annet/ukjent → 0 poeng


def test_kurs_json_minimal():
    from signaltool import flyt_page as FY
    snap = {"date": "2026-11-28", "tickers": [{"ticker": "A", "stats": {"ret_5d": 0.01, "ret_20d": -0.02, "close": 5}, "_risk": {"level": "Høy", "x": 1},
                                               "flags": ["f"], "decision": {"marketCap": 1}, "evidence": [{"text": "privat?"}]}]}
    k = FY.kurs_json(snap)
    assert k["tickers"] == [{"ticker": "A", "stats": {"ret_5d": 0.01, "ret_20d": -0.02}, "_risk": {"level": "Høy"}, "flags": ["f"]}]
    assert FY.KURS_PATH == "flyt/kurs.json"
