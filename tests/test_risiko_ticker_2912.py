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
    assert '<td class="n6-nm" title="Alfa Corp.">' in h
    nm_td = re.search(r'<td class="n6-nm"[^>]*>(.*?)</td>', h).group(1)
    tk_td = re.search(r'<td class="n6-tk">(.*?)</td>', h).group(1)
    assert 'title="Alfa Corp.">Alfa Corp.</span>' in nm_td
    assert "tk-ex" not in nm_td                                 # UxBot 29.12: USA-merket flyttet ut av navn-kolonnen
    assert "AAA · " in tk_td and 'class="tk-ex"' in tk_td and ">USA</span>" in tk_td
    h2 = _row("BBB", name="")                                   # navn mangler: tickeren i begge kolonner
    assert 'title="BBB">BBB</span>' in h2
    assert "BBB · " in re.search(r'<td class="n6-tk">(.*?)</td>', h2).group(1)
    h3 = _row("CCC.OL", name="CCC.OL")                          # Oslo: bare ticker uten børsmerke
    assert '<td class="n6-tk">CCC.OL</td>' in h3


def test_dash_always_has_reason_when_prices_show_short_or_notrade(monkeypatch):
    """AnalBot 29.12: når kursdata viser < 252 kursdager eller ingen handel siste 5 dager,
    SKAL «–» rendres med tilhørende grunn i title (feiler hvis «–» rendres uten grunn)."""
    from signaltool import overview as OV
    fake_px = {
        "SHORT.OL": [["2026-11-06", 10.0]] * 50,
        "STALE.OL": [["2025-01-01", 10.0]] * 300 + [["2026-12-20", None]] * 5,
    }
    monkeypatch.setattr(RK, "_PX", fake_px)
    for tkr, want in (("SHORT.OL", "under 252 kursdager"), ("STALE.OL", "ingen handel siste 5 dager")):
        d = RK.dash(tkr)
        assert f'title="{want}"' in d, (tkr, d)
        row = _row(tkr, risk=None)
        rk_td = re.search(r'<td class="rk-c"[^>]*>(.*?)</td>', row).group(1)
        assert f'title="{want}"' in rk_td and ">–<" in rk_td, (tkr, rk_td)
        pill, cls = OV._risk_pill({"ticker": tkr, "_risk": None})
        assert cls == "na" and f'title="{want}"' in pill and ">–<" in pill, (tkr, pill)


def test_day1_shows_opptaksdag_never_0_0_pct_pc_and_mobile():
    """UxBot 29.12: når inntaksdato == siste kursdag (f.eks. VOW.OL 29.12), vises «– (opptaksdag)»,
    aldri 0,0 %, både på PC og mobil (Oversikt og Tickere)."""
    from signaltool import first_entry as FE
    from signaltool import overview as OV
    fe_day1 = {
        "ticker": "VOW.OL",
        "first_date": "2026-12-29",
        "first_category": "Følg",
        "first_price_date": "2026-12-29",
        "last_list_date": "2026-12-29",
        "rounds": 1,
        "days_on_list": 1,
        "on_list": True,
        "entry_price": 2.255,
        "last_price": 2.255,
        "last_price_date": "2026-12-29",
        "ret": 0.0,
        "state": "ok",
        "reason": "",
    }
    for mode in ("overview", "tickere"):
        c = FE.cell_html(fe_day1, mode=mode)
        assert FE.DAY1_TXT in c and "0,0" not in c and 'data-fe=""' in c, (mode, c)
    m = FE.mobile_inline_html(fe_day1)
    assert FE.DAY1_TXT in m and "0,0" not in m, m
    snap = {
        "date": "2026-12-29",
        "generated": "2026-12-29 17:11",
        "tickers": [{"ticker": "VOW.OL", "name": "Vow ASA", "score": 3.46, "points": {"price_move": 2.0},
                     "stats": {"ret_5d": 0.2, "last_date": "2026-12-29"}, "_risk": {"level": "Høy", "in_universe": 1}}],
        "_fe": {"VOW.OL": fe_day1},
        "oslo_universe_flags": [],
        "themes": [],
        "calendar": [],
    }
    ov = OV.overview_v2_html(snap)
    fe_vals = re.findall(r'class="fe-val[^"]*">([^<]+)<', ov)
    assert fe_vals == [FE.DAY1_TXT, FE.DAY1_TXT], fe_vals
