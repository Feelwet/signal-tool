"""29.12: risiko for aksjer utenfor rangeringsuniverset (AnalBot CLEAR) og alltid fylt ticker-kolonne.

Bare faste testdata (regel 3b): ingen avhengighet av dagens rangerte liste eller dagens kurscache.
"""
from __future__ import annotations

import re

from signaltool import names as NM
from signaltool import site as S
from signaltool import site_risk as RK


def _row(t, name="", risk=None):
    e = {"ticker": t, "name": name, "points": {}, "score": 1.0, "stats": {"close": 10, "ret_5d": 0.01, "ret_20d": 0.02},
         "decision": {}, "_risk": risk, "_ret": {"new": False}}
    return S.ticker_row(e)


def test_in_universe_0_shows_level_with_rank_tip():
    us = {"level": "Høy", "in_universe": 0, "market": "US", "date": "2026-12-24"}
    assert RK.shown_level(us, "RBGLY") == "Høy"
    assert RK.rank_tip(us, "RBGLY") == "rangert mot S&P 500"
    h = _row("RBGLY", risk=us)
    assert 'title="rangert mot S&amp;P 500"' in h and ">Høy</span>" in h
    ol = {"level": "Middels", "in_universe": 0, "market": "Oslo", "date": "2026-12-23"}
    assert RK.rank_tip(ol, "SOMA.OL") == "rangert mot Oslo-universet"


def test_in_universe_1_has_no_rank_tip():
    r = {"level": "Lav", "in_universe": 1, "market": "US", "date": "2026-12-24"}
    assert RK.rank_tip(r, "CVX") == ""
    assert "rangert mot" not in _row("CVX", risk=r)


def test_other_exchange_never_shows_level():
    r = {"level": "Lav", "in_universe": 0, "market": "US", "date": "2026-11-13"}
    assert RK.shown_level(r, "BA.L") is None
    assert RK.rank_tip(r, "BA.L") == ""


def test_missing_level_is_grey_dash_with_reason_only_when_known():
    short = {"NEW.OL": [["2026-11-06", 1.0]] * 37}
    notrade = {"OLD.OL": [["2026-01-01", 1.0]] * 300 + [["2026-12-20", None]] * 5}
    ok = {"OK.OL": [["2026-01-01", 1.0]] * 300}
    assert RK.missing_reason("NEW.OL", short) == "under 252 kursdager"
    assert RK.missing_reason("OLD.OL", notrade) == "ingen handel siste 5 dager"
    assert RK.missing_reason("OK.OL", ok) == ""          # ukjent grunn: ingen gjettet tekst
    assert RK.missing_reason("NONE.OL", {}) == ""
    assert RK.missing_reason("BA.L", {"BA.L": [["2026-11-06", 1.0]] * 10}) == ""
    d = RK.dash("NEW.OL", short)
    assert d == '<span class="rk-dash" title="under 252 kursdager" aria-label="– under 252 kursdager">–</span>'
    assert "rk-na" not in d
    h = _row("BA.L", risk=None)
    assert '<td class="rk-c" data-v=""><span class="rk-dash"' in h   # sortering: tom data-v havner sist


def test_ticker_column_always_filled_and_name_from_names_json(monkeypatch):
    monkeypatch.setattr(NM, "_load", lambda: {"AAA": {"name": "Alfa Corp."}})
    h = _row("AAA", name="")
    assert 'title="Alfa Corp.">Alfa Corp.</span>' in h
    assert '<td class="n6-tk">AAA</td>' in h
    assert 'class="tk-ex"' in h and ">USA</span>" in h          # USA-merket står ved navnet
    h2 = _row("BBB", name="")                                   # navn mangler: tickeren i begge kolonner
    assert 'title="BBB">BBB</span>' in h2
    assert '<td class="n6-tk">BBB</td>' in h2
    h3 = _row("CCC", name="CCC")
    assert '<td class="n6-tk">CCC</td>' in h3
