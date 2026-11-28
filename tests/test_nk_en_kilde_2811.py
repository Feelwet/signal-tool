"""AnalBot 28.11 runde 2 (3a): Nøkkeltall er eneste kilde – Grunndata viser samme markedsverdi/P/E."""
import re
from signaltool import datacov as DC, nokkeltall as NK


def _txt(h):
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", h))


def _e(t, **d):
    base = {"close": 137.80, "sma50": 126.18, "currency": "NOK", "sector": "Industrials", "next_earnings": "2027-02-18",
            "numberOfAnalystOpinions": 6, "info_date": "2026-11-27"}
    return {"ticker": t, "stats": {"close": base["close"], "sma50": base["sma50"]}, "decision": {**base, **d}}


def test_dofg_pe_valutamiks_vises_ikke_i_grunndata():
    # Yahoo trailingPE 7,36 = NOK-kurs / USD-EPS → Nøkkeltall viser ikke P/E; Grunndata skal heller ikke
    e = _e("DOFG.OL", financialCurrency="USD", trailingEps=1.9, trailingPE=7.36, sharesOutstanding=246e6, marketCap=99e9)
    e["_nk"] = NK.compute(e)
    nk = {f["key"]: f["value"] for f in e["_nk"]["fields"]}
    h = _txt(DC.card(e))
    assert nk["pe"] is None and "7,36" not in h and "P/E Ikke tilgjengelig ennå" in h
    assert nk["mcap"] and f"Markedsverdi {nk['mcap']}" in h          # 246e6 × 137,80, ikke Yahoo marketCap
    assert "99,0" not in h


def test_2020_borsverdi_samme_overalt():
    e = _e("2020.OL", close=34.24, financialCurrency="NOK", trailingEps=2.0, sharesOutstanding=1_226_000_000, marketCap=12.5e9)
    e["_nk"] = NK.compute(e)
    nk = {f["key"]: f["value"] for f in e["_nk"]["fields"]}
    h = _txt(DC.card(e))
    assert f"Markedsverdi {nk['mcap']}" in h and f"P/E {nk['pe']}" in h
    assert "12,5" not in h


def test_header_teller_viste_felt():
    e = _e("DOFG.OL", financialCurrency="USD", trailingEps=1.9, trailingPE=7.36, sharesOutstanding=246e6)
    assert "6 av 7" in DC.card(e)
