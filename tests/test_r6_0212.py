"""R6 02.12 (AnalBot 10:16, UxBot): evs/evidens-ⓘ bare ved vist nivå; nowrap, 12 px, H1 to linjer."""
from __future__ import annotations

import re
from pathlib import Path

from signaltool import evidens_status as ES
from signaltool import names as NM
from signaltool import nokkeltall as NK
from signaltool import overview as OV
from signaltool import site as S
from signaltool import site_risk as RK
from signaltool import site_sector as SC
from signaltool import since as SN
from signaltool import tickerlist as TL

from tests.test_r5b_2811 import _for_page, _snap

ROOT = Path(__file__).resolve().parents[1]


def _intro(h: str) -> str:
    """Risikolinja og kildelinjene over første kort. Legenden i «Signaler og bevis» har evs/Bestått uansett."""
    return h.split('<div class="card"', 1)[0]


def test_hidden_level_drops_evs_and_bestatt_everywhere_chip_cell_and_ticker_page():
    """For hver listed_tickers()-rad: skjult nivå → 0 evs og 0 «Bestått» i introen på tickersiden
    og i radens chip/cell. Vist nivå → chip/cell/src byte-lik tidligere, evs-innhold uendret (kun evs-unit rundt)."""
    s = _snap()
    listed = TL.listed_tickers(s)
    assert listed and listed == OV.ranked_candidates(s)
    n_hidden = n_shown = 0
    evs_html = ES.for_key("risk", short=True)
    assert "evs" in evs_html and "Bestått" in evs_html
    for e in listed:
        tkr = e["ticker"]
        rk = e.get("_risk") if isinstance(e.get("_risk"), dict) else None
        shown = RK.shown_level(rk, tkr)
        chip = RK.chip(rk, ticker=tkr)
        cell = RK.cell(rk, ticker=tkr)
        src = RK.src(rk, ticker=tkr)
        h = S.ticker_page(_for_page(e), {})
        intro = _intro(h)
        # chip/cell har aldri evs/Bestått (verken vist eller skjult)
        assert "evs" not in chip and "Bestått" not in chip, tkr
        assert "evs" not in cell and "Bestått" not in cell, tkr
        if shown is None:
            n_hidden += 1
            assert "evs" not in intro, (tkr, intro)
            assert "Bestått" not in intro, (tkr, intro)
            assert "evs-unit" not in intro
            assert evs_html not in intro
        else:
            n_shown += 1
            # chip/cell/src er de samme funksjonene som før (byte-uendret)
            # 29.12 (AnalBot): in_universe=0 SKAL ha «rangert mot …» i title; in_universe=1 SKAL mangle den.
            in_u = int((rk or {}).get("in_universe") or 0) == 1
            if in_u:
                assert chip == f'<span class="rk rk-{RK.KEY[shown]}">Risiko: {shown}</span>', (tkr, chip)
                assert "rangert mot" not in chip, (tkr, chip)
            else:
                tip = RK.rank_tip(rk, tkr)
                assert tip.startswith("rangert mot "), (tkr, tip)
                assert chip == f'<span class="rk-w" title="{tip.replace("&", "&amp;")}"><span class="rk rk-{RK.KEY[shown]}">Risiko: {shown}</span></span>', (tkr, chip)
            assert f'data-v="{RK.ORDER[shown]}"' in cell and f">{shown}</span>" in cell
            assert "rk-na" not in cell and "ikke vurdert" not in cell
            date = RK._dm((rk or {}).get("date"))
            assert src == f'<p class="rk-src">Beregnet fra kursdata · {date}</p>'
            assert evs_html in intro, tkr
            assert f'<span class="evs-unit">{evs_html}</span>' in intro, tkr
            # unwrapped risk-line extras equal the old concatenation
            line = re.search(r'<p class="since mut rk-line has-sec">.*?</p>', intro, re.S)
            assert line, tkr
            raw = line.group(0)
            assert raw.count("evs-unit") == 1
            unwrapped = raw.replace(f'<span class="evs-unit">{evs_html}</span>', evs_html, 1)
            assert evs_html in unwrapped and "evs-unit" not in unwrapped, tkr
            assert f"Risiko: {shown}" in intro
            assert "Bestått" in intro
    # AnalBot CLEAR 29.12: in_universe=0 skjuler ikke lenger nivået, så fiksturen har ingen skjult rad.
    assert n_hidden == 0 and n_shown >= 1, (n_hidden, n_shown, [e["ticker"] for e in listed])
    # Skjult nivå fortsatt for annen børs enn Oslo/USA: ingen evs/Bestått ved risikolinjen.
    ba = _for_page({"ticker": "BA.L", "name": "BAE", "score": 2.0, "_risk": {"level": "Lav", "in_universe": 0, "market": "US", "date": "2026-11-13"}})
    assert RK.shown_level(ba["_risk"], "BA.L") is None
    intro_ba = _intro(S.ticker_page(ba, {}))
    assert "evs" not in intro_ba and "Bestått" not in intro_ba and "Risiko: ikke vurdert" in intro_ba


def test_ux_nowrap_secsrc_12px_h1_clamp():
    """UxBot: Bestått+ⓘ som én nowrap-enhet (row-gap 4 px allerede på has-sec);
    .sec-src og .nksrc 12 px; H1 maks 2 linjer med title, ingen ellipse ved 390."""
    assert ".evs-unit{display:inline-flex;align-items:center;flex:none;white-space:nowrap}" in ES.CSS
    assert "p.since.rk-line.has-sec{flex-wrap:wrap;row-gap:4px}" in SC.CSS
    assert ".sec-src{margin:0;font-size:12px;line-height:16px;color:#8b949e}" in SC.CSS
    assert "font-size:11px" not in SC.CSS
    assert ".nksrc{font-size:12px;text-align:right;white-space:nowrap;flex-shrink:0}" in NK.CSS
    assert ".nksrc{font-size:11px" not in NK.CSS
    assert "display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden" in NM.CSS
    nm1 = next(b for b in NM.CSS.split("}") if ".thead .nm1{" in b or ".thead .nm1{" in b.replace(" ", ""))
    assert "text-overflow:ellipsis" not in nm1
    # since.py skal ikke lenger tvinge ellipse på H1 ved 390
    assert ".thead h1.nm1{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}" not in SN.CSS

    s = _snap()
    tsm = next(e for e in TL.listed_tickers(s) if e["ticker"] == "TSM")
    h = S.ticker_page(_for_page(tsm), {})
    # names.json gir det lange navnet; title og tekst skal være like
    name = NM.name("TSM", tsm.get("name"))
    assert f'<h1 class="nm1" title="{name}">{name}</h1>' in h
    eq = next(e for e in TL.listed_tickers(s) if e["ticker"] == "EQNR.OL")
    hq = S.ticker_page(_for_page(eq), {})
    qn = NM.name("EQNR.OL", eq.get("name"))
    assert f'<h1 class="nm1" title="{qn}">{qn}</h1>' in hq
