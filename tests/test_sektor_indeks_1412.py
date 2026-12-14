"""14.12: Indeks-blokk på sektorkortene (sektorer.html)."""
import re
from datetime import datetime, timezone
from signaltool import sector_index as SI, sectors as S



def _series(n=300, last_day="2026-12-11"):
    import pandas as pd
    idx = pd.bdate_range(end=last_day, periods=n)
    return [[str(d.date()), 100.0 + i] for i, d in enumerate(idx)]


def test_intradag_brukes_ikke():
    doc = {"fetched": "2026-12-14T17:45:27+00:00", "closes": {"XLE": _series() + [["2026-12-14", 999.0]]}}   # hentet 12:45 ET
    c = SI.closed(doc, "XLE")
    assert c[-1][0] == "2026-12-11"
    doc2 = {"fetched": "2026-12-14T22:45:00+00:00", "closes": {"XLE": _series() + [["2026-12-14", 120.0]]}}  # 17:45 ET = stenging + 105 min
    assert SI.closed(doc2, "XLE")[-1][0] == "2026-12-14"


def test_perioder_som_kursgrafen():
    from signaltool.pricechart import PERIODS
    assert dict(PERIODS)["1M"] == SI.N_1M and dict(PERIODS)["1Å"] == SI.N_1A
    s = [(str(i), float(i + 1)) for i in range(300)]
    m = SI.metrics(s)
    assert abs(m["m1"] - (300 / (300 - SI.N_1M + 1) - 1)) < 1e-12
    assert abs(m["y1"] - (300 / (300 - SI.N_1A + 1) - 1)) < 1e-12
    assert len(m["spark"]) == SI.N_1M


def test_html_innhold():
    h = S.index_html()
    assert h.count('class="sidx"') == 7
    for k, t in SI.ETF.items():
        assert f'href="https://finance.yahoo.com/quote/{t}"' in h
    assert h.count('title="ingen norsk sektorindeks tilgjengelig ennå"') == 7   # rommet 14.12: Norge «–» på alle 7
    assert "OSESX" not in h and "SSENP" not in h
    assert "<a class=\"scard\"" not in h and h.count('<div class="scard"') == 7
    for key in S.SECTORS:
        card = re.search(rf'<div class="scard" id="{key}">(.*?)</a></div>', h, re.S).group(1)
        assert card.index("</h3>") < card.index('class="sidx"') < card.index("<ul")


def test_skjul_logikk_under_5(monkeypatch):
    monkeypatch.setattr(SI, "HIDE_NO_FEW", True)
    faa = [k for k in S.SECTORS if SI.n_oslo(k) < 5]
    assert faa == ["forsvar", "materialer"]
    for k in S.SECTORS:
        assert ('sidx-none" title="ingen norsk' in SI.block(k, {})) == (k not in faa)
