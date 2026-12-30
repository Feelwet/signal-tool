"""Feelwet 22.12: børsmerke for tickere utenfor Oslo Børs på tickere.html."""
import re
import pytest
from signaltool import site as S


def _row(t, name="Navn AS"):
    e = {"ticker": t, "name": name, "points": {}, "score": 0.0, "stats": {}}
    return S.ticker_row(e)


def _tkcell(html):
    # UxBot 29.12: børsmerket står i ticker-kolonnen (n6-tk) som «TICKER · BØRS», ikke i navn-kolonnen
    return re.search(r'<td class="n6-tk">(.*?)</td>', html).group(1)


@pytest.mark.parametrize("t,b", [("NVDA", "USA"), ("BA.L", "Storbritannia"), ("SAAB-B.ST", "Sverige"), ("RHM.DE", "Tyskland")])
def test_utenlandsk_viser_bors(t, b):
    r = _row(t)
    c = _tkcell(r)
    assert f"{t} · " in c and f'>{b}</span>' in c
    if b == "USA":
        assert 'class="tk-ex"' in c
    else:
        from signaltool.bors import CODES
        assert f'class="tk-ex ex-desktop" title="{b}">{CODES[b]}</span>' in c
    assert "tk-ex" not in re.search(r'<td class="n6-nm"[^>]*>(.*?)</td>', r).group(1)


def test_uten_navn_viser_fortsatt_bors():
    r = _row("RHM.DE", name="")
    c = _tkcell(r)
    # UxBot 30.12 r2: mangler navnet, står tickeren bare i navnekolonnen; ticker-kolonnen viser bare børsmerket
    assert "RHM.DE" not in c and ">Tyskland</span>" in c
    assert '<span class="nm" title="RHM.DE">RHM.DE</span>' in r


@pytest.mark.parametrize("t", ["DFENS.OL", "KOG.OL"])
def test_oslo_uten_merke(t):
    assert "tk-ex" not in _row(t)


def test_ukjent_suffiks_gjettes_ikke():
    assert "tk-ex" not in _row("ABC.XYZ")


def test_exited_row_viser_bors():
    html = S.exited_ticker_row("RHM.DE", {"rounds": 1})
    assert ">Tyskland</span>" in html
    assert "tk-ex" not in S.exited_ticker_row("KOG.OL", {"rounds": 1})
