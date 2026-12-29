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
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Lav", "in_universe": 1, "market": "Oslo", "date": "2026-11-27"}},
            {"ticker": "EQNR.OL", "name": "Equinor", "score": 4.5, "points": {"theme_attention": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Høy", "in_universe": 1, "market": "Oslo", "date": "2026-11-27"}},
            {"ticker": "TSM", "name": "TSMC", "score": 4.0, "points": {"pead": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Middels", "in_universe": 0, "market": "US", "date": "2026-11-27"}},
            {"ticker": "BBIO", "name": "BridgeBio", "score": 3.0, "points": {"unusual_volume": 1.0},
             "decision": {"quoteType": "EQUITY"}, "_risk": {"level": "Høy", "in_universe": 0, "market": "US", "date": "2026-11-27"}},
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
    assert "VAR.OL" in row_html and "EQNR.OL" in row_html and "TSM" in row_html and "BBIO" in row_html


def test_list_tsm_still_ingen_risikonivaa():
    """Oppdatert etter AnalBot CLEAR 29.12: TSM har Middels i loggen med in_universe=0 → nivået vises,
    med «rangert mot S&P 500» i tooltip. (Før 29.12: «ikke vurdert».)"""
    s = _snap()
    tsm = next(e for e in s["tickers"] if e["ticker"] == "TSM")
    assert RK.shown_level(tsm["_risk"], "TSM") == "Middels"
    chip = RK.chip(tsm["_risk"], ticker="TSM")
    assert "Risiko: Middels" in chip and 'title="rangert mot S&amp;P 500"' in chip
    assert "Risiko: ikke vurdert" not in chip
    table = OV.candidates_table_html(s)
    row = [r for r in table.split("<tr ") if "TSM" in r][0]
    assert "Middels" in row
    assert "ikke vurdert" not in row


def _for_page(e: dict) -> dict:
    """Utfyll felt ticker_page krever, uten å endre ticker/_risk/score."""
    out = {
        **e,
        "name": e.get("name") or e["ticker"],
        "points": dict(e.get("points") or {"pead": 1.0}),
        "evidence": list(e.get("evidence") or []),
        "themes": list(e.get("themes") or []),
        "why": e.get("why") or "",
        "risks": e.get("risks") or "",
        "flags": list(e.get("flags") or []),
        "stats": dict(e.get("stats") or {}),
        "decision": dict(e.get("decision") or {}),
        "_since": e.get("_since"),
        "_ret": e.get("_ret"),
        "_px": e.get("_px"),
        "_px_date": e.get("_px_date"),
        "_analyst": e.get("_analyst"),
        "_congress": list(e.get("_congress") or []),
        "_srcline": e.get("_srcline") or "",
        "unranked": bool(e.get("unranked")),
    }
    out["_nk"] = e.get("_nk") or NK.compute(out)
    return out


def _ticker_page_functions(src: str) -> dict[str, str]:
    out = {}
    for name in ("ticker_page", "tema_ticker_page"):
        key = f"def {name}"
        if key not in src:
            continue
        start = src.index(key)
        end = src.find("\ndef ", start + 1)
        out[name] = src[start:] if end < 0 else src[start:end]
    return out


def test_ticker_page_uses_shown_level_hides_level_outside_universe():
    """Synlig nivå på tickersiden = shown_level(r, ticker) for alle rader i lista.
    Hvert RK.chip/RK.cell/RK.src på tickersiden sender ticker=. ticker is None bare i enhetstester."""
    src = Path("signaltool/site.py").read_text()
    fns = _ticker_page_functions(src)
    assert "ticker_page" in fns
    call_re = re.compile(r"RK\.(chip|cell|src)\((?:[^()]|\([^()]*\))*\)")
    for name, body in fns.items():
        calls = call_re.findall(body)  # just names; check full matches
        for m in call_re.finditer(body):
            assert "ticker=" in m.group(0), (name, m.group(0))
        if name == "ticker_page":
            assert 'RK.chip(e.get("_risk"), ticker=e["ticker"])' in body
            assert 'RK.src(e.get("_risk"), ticker=e["ticker"])' in body
            assert "RK.src(e.get(\"_risk\"))" not in body
    # unntaket ticker is None står bare som standard i signaturen, dokumentert for enhetstester
    risk_src = Path("signaltool/site_risk.py").read_text()
    assert "Når ticker er None (enhetstester av chip/cell)" in risk_src
    for fn in ("def chip", "def cell", "def src", "def shown_level"):
        block = risk_src[risk_src.index(fn):]
        sig = block.split("\n", 1)[0]
        assert "ticker: str | None = None" in sig, sig

    s = _snap()
    listed = TL.listed_tickers(s)
    assert listed and listed == OV.ranked_candidates(s)
    n_hidden = n_shown = 0
    for e in listed:
        tkr = e["ticker"]
        rk = e.get("_risk") if isinstance(e.get("_risk"), dict) else None
        shown = RK.shown_level(rk, tkr)
        list_chip = RK.chip(rk, ticker=tkr)
        h = S.ticker_page(_for_page(e), {})
        if shown is None:
            n_hidden += 1
            assert "Risiko: ikke vurdert" in list_chip, tkr
            assert "Risiko: ikke vurdert" in h, tkr
            for lab in ("Middels", "Høy", "Lav"):
                assert f"Risiko: {lab}" not in h, (tkr, lab)
            assert RK.NA_LABEL in h
            srcs = re.findall(r'<p class="rk-src">[^<]*</p>', h)
            assert srcs == [], (tkr, srcs)  # ingen beregningsdato når nivået er skjult
            assert RK.src(rk, ticker=tkr) == ""
        else:
            n_shown += 1
            assert f"Risiko: {shown}" in list_chip, tkr
            assert f"Risiko: {shown}" in h, tkr
            assert "Risiko: ikke vurdert" not in h, tkr
            in_u = int((rk or {}).get("in_universe") or 0) == 1
            if in_u:
                assert "rangert mot" not in list_chip, (tkr, list_chip)
            else:
                tip = RK.rank_tip(rk, tkr)
                assert tip.startswith("rangert mot "), (tkr, tip)
                assert f'title="{tip.replace("&", "&amp;")}"' in list_chip, (tkr, list_chip)
            date = RK._dm((rk or {}).get("date"))
            expect = f'<p class="rk-src">Beregnet fra kursdata · {date}</p>'
            assert expect in h, (tkr, h[h.find("rk-src")-20:h.find("rk-src")+80] if "rk-src" in h else "no rk-src")
            assert RK.src(rk, ticker=tkr) == expect
    # AnalBot CLEAR 29.12: in_universe=0 skjuler ikke lenger nivået, så fiksturen har ingen skjult rad.
    assert n_hidden == 0 and n_shown >= 1, (n_hidden, n_shown, [e["ticker"] for e in listed])
    # Skjult nivå fortsatt: annen børs enn Oslo/USA, eller manglende nivå → «ikke vurdert», ingen beregningsdato.
    for tkr, rk in (("BA.L", {"level": "Lav", "in_universe": 0, "market": "US", "date": "2026-11-27"}),
                    ("SOMA.OL", None)):
        assert RK.shown_level(rk, tkr) is None
        assert "Risiko: ikke vurdert" in RK.chip(rk, ticker=tkr)
        assert RK.src(rk, ticker=tkr) == ""


def test_rk_src_date_only_when_shown_level():
    """Vist nivå viser datoen som før; skjult nivå (annen børs) ingen beregningsdato. Ingen ny forklaringstekst.
    Oppdatert etter AnalBot CLEAR 29.12: in_universe=0 på USA/Oslo viser nivå og dato."""
    inn = {"level": "Høy", "in_universe": 1, "market": "Oslo", "date": "2026-11-27"}
    assert RK.shown_level(inn, "EQNR.OL") == "Høy"
    assert RK.src(inn, ticker="EQNR.OL") == '<p class="rk-src">Beregnet fra kursdata · 27.11</p>'
    ut = {"level": "Middels", "in_universe": 0, "market": "US", "date": "2026-11-27"}
    assert RK.shown_level(ut, "TSM") == "Middels"
    assert RK.src(ut, ticker="TSM") == '<p class="rk-src">Beregnet fra kursdata · 27.11</p>'
    annen = {"level": "Lav", "in_universe": 0, "market": "US", "date": "2026-11-27"}
    assert RK.shown_level(annen, "BA.L") is None
    assert RK.src(annen, ticker="BA.L") == ""
    assert "Beregnet fra kursdata" not in RK.src(annen, ticker="BA.L")
