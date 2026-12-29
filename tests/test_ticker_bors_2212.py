"""Feelwet 22.12: børsmerke for tickere utenfor Oslo Børs på tickere.html."""
import re
import pytest
from signaltool import site as S


def _row(t, name="Navn AS"):
    e = {"ticker": t, "name": name, "points": {}, "score": 0.0, "stats": {}}
    return S.ticker_row(e)


def _tkcell(html):
    # merket står i navnecellen (n6-nm) så tickerkolonnen forblir ren (test_nav_0712)
    return re.search(r'<td class="n6-nm">(.*?)</td>', html).group(1)


@pytest.mark.parametrize("t,b", [("NVDA", "USA"), ("BA.L", "Storbritannia"), ("SAAB-B.ST", "Sverige"), ("RHM.DE", "Tyskland")])
def test_utenlandsk_viser_bors(t, b):
    c = _tkcell(_row(t))
    assert f'class="tk-ex"' in c and f'>{b}</span>' in c


def test_uten_navn_viser_fortsatt_bors():
    r = _row("RHM.DE", name="")
    assert '<td class="n6-tk">RHM.DE</td>' in r and '>Tyskland</span>' in r   # 29.12: ticker-kolonnen alltid fylt


@pytest.mark.parametrize("t", ["DFENS.OL", "KOG.OL"])
def test_oslo_uten_merke(t):
    assert "tk-ex" not in _row(t)


def test_ukjent_suffiks_gjettes_ikke():
    assert "tk-ex" not in _row("ABC.XYZ")


def test_exited_row_viser_bors():
    html = S.exited_ticker_row("RHM.DE", {"rounds": 1})
    assert ">Tyskland</span>" in html
    assert "tk-ex" not in S.exited_ticker_row("KOG.OL", {"rounds": 1})
