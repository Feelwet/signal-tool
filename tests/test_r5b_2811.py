"""R5b (AnalBot 20:53, UxBot 20:49): Tickere bruker ranked_candidates(); tickerside bruker shown_level."""
from __future__ import annotations

import re
from pathlib import Path

from signaltool import ikke_rangert
from signaltool import nokkeltall as NK
from signaltool import overview as OV
from signaltool import site as S
from signaltool import site_risk as RK
from signaltool import tickerlist as TL

ROOT = Path(__file__).resolve().parents[1]


def _snap():
    """Blanding: aksjer, ETF-er og tvangsinnløst. n hardkodes ikke i testene."""
    return {
        "date": "2026-11-28",
        "tickers": [
            {"ticker": "VAR.OL", "name": "Vår Energi", "score": 5.0, "points": {"theme_attention": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Lav", "in_universe": 1, "market": "Oslo"}},
            {"ticker": "TSM", "name": "TSMC", "score": 4.0, "points": {"pead": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Middels", "in_universe": 0, "market": "US"}},
            {"ticker": "BBIO", "name": "BridgeBio", "score": 3.0, "points": {"unusual_volume": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Høy", "in_universe": 0, "market": "US"}},
            {"ticker": "SPY", "name": "SPDR", "score": 6.0, "points": {"price_move": 1.0},
             "decision": {"quoteType": "ETF"}, "_risk": {"level": "Lav", "in_universe": 1, "market": "US"}},
            {"ticker": "GDX", "name": "VanEck Gold", "score": 2.0, "points": {"price_move": 1.0},
             "decision": {"quoteType": "ETF"}},
            {"ticker": "EWZ", "name": "iShares Brazil", "score": 2.0, "points": {"price_move": 1.0},
             "decision": {"quoteType": "ETF"}},
            {"ticker": "JACK.OL", "name": "Jack", "score": 9.0, "points": {"theme_attention": 1.0},
             "decision": {"quoteType": "EQUITY"}},
        ],
        "oslo_universe_flags": [],
    }


def test_listed_tickers_is_ranked_candidates_drops_etf_and_tvangsinnlosning():
    src = Path("signaltool/tickerlist.py").read_text()
    assert "ranked_candidates" in src[src.index("def listed_tickers"):src.index("def listed_count")]
    s = _snap()
    listed = TL.listed_tickers(s)
    ranked = OV.ranked_candidates(s)
    assert [e["ticker"] for e in listed] == [e["ticker"] for e in ranked]
    n = TL.listed_count(s)
    assert n == len(ranked) == len(listed)
    names = {e["ticker"] for e in listed}
    for e in s["tickers"]:
        if str((e.get("decision") or {}).get("quoteType") or "").strip().upper() == "ETF":
            assert e["ticker"] not in names
    excluded = ikke_rangert.excluded()
    assert "JACK.OL" in excluded
    for t in excluded:
        assert t not in names
    # n lik tabellen på Oversikt; tallet hardkodes ikke
    table = OV.candidates_table_html(s)
    rows = re.findall(r'<tr data-nf=', table)
    assert n == len(rows)
    assert f"{n} kandidat-tickere" in TL.tickere_intro(s)
    assert f"Viser {n} av {n}" in TL.filter_row(s)
    row_html = "".join(re.findall(r"<tr data-nf=.*?</tr>", table))
    for bad in ("SPY", "GDX", "EWZ", "JACK.OL"):
        assert bad not in row_html
    assert "VAR.OL" in row_html and "TSM" in row_html and "BBIO" in row_html


def test_list_tsm_still_ingen_risikonivaa():
    """Lista følger shown_level: TSM har Middels i loggen men in_universe=0 → «Ingen risikonivå»."""
    s = _snap()
    tsm = next(e for e in s["tickers"] if e["ticker"] == "TSM")
    assert RK.shown_level(tsm["_risk"], "TSM") is None
    chip = RK.chip(tsm["_risk"], ticker="TSM")
    assert "Risiko: Ingen risikonivå" in chip
    assert "Risiko: Middels" not in chip
    table = OV.candidates_table_html(s)
    row = [r for r in table.split("<tr ") if "TSM" in r][0]
    assert "Ingen risikonivå" in row
    assert "Risiko: Middels" not in row


def _page_entry(ticker, level, in_universe, market="US"):
    e = {
        "ticker": ticker, "name": ticker, "score": 4.0, "points": {"pead": 1.0},
        "evidence": [], "themes": [], "why": "", "risks": "", "flags": [],
        "stats": {}, "decision": {"quoteType": "EQUITY"},
        "_risk": {"level": level, "in_universe": in_universe, "date": "2026-11-27", "market": market},
        "_since": None, "_ret": None, "_px": None, "_px_date": None, "_analyst": None,
        "_congress": [], "_srcline": "", "unranked": False,
    }
    e["_nk"] = NK.compute(e)
    return e


def test_ticker_page_uses_shown_level_hides_level_outside_universe():
    src = Path("signaltool/site.py").read_text()
    start = src.index("def ticker_page")
    end = src.find("\ndef ", start + 1)
    page_fn = src[start:] if end < 0 else src[start:end]
    assert 'RK.chip(e.get("_risk"), ticker=e["ticker"])' in page_fn
    assert "RK.chip(e.get(\"_risk\"))" not in page_fn
    assert "RK.cell(" not in page_fn or "ticker=" in page_fn[page_fn.find("RK.cell("):page_fn.find("RK.cell(")+80]

    for tkr, level in (("TSM", "Middels"), ("BBIO", "Høy")):
        e = _page_entry(tkr, level, 0)
        shown = RK.shown_level(e["_risk"], e["ticker"])
        assert shown is None
        h = S.ticker_page(e, {})
        for lab in ("Middels", "Høy", "Lav"):
            assert f"Risiko: {lab}" not in h, (tkr, lab)
        list_chip = RK.chip(e["_risk"], ticker=e["ticker"])
        assert "Risiko: Ingen risikonivå" in list_chip
        assert "Risiko: Ingen risikonivå" in h
        # samme viste nivå som lista
        assert RK.NA_LABEL in h and (shown is None)

    # i universet vises nivået fortsatt
    inn = _page_entry("EQNR.OL", "Høy", 1, "Oslo")
    assert RK.shown_level(inn["_risk"], "EQNR.OL") == "Høy"
    h = S.ticker_page(inn, {})
    assert "Risiko: Høy" in h
    assert "Risiko: Ingen risikonivå" not in h
