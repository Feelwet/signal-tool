"""Oversikt/investor-runden 28.11 (UxBot-layout, AnalBot 4a–4c, 1a–1b): ETF-er i egen seksjon, felles risikotelling,
tvangsinnløsning datadrevet, «Kurser per … · kjørt …», statustekst i Hovedsignal, score-linje, tom Avkastning skjult,
Sektorer-varsellinja synlig uten JS."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from signaltool import overview as OV, site as S, site_risk as RK, ikke_rangert as IR
from signaltool.categories import ETFS

ROOT = Path(__file__).resolve().parent.parent


def snap():
    tk = [{"ticker": "A.OL", "name": "Alfa", "score": 6.9, "points": {"ose_contracts": 3.0}, "decision": {"quoteType": "EQUITY"},
           "_risk": {"level": "Lav", "in_universe": 1}, "stats": {"ret_5d": 0.1, "ret_20d": 0.05, "last_date": "2026-11-27", "shared_closed": True}},
          {"ticker": "X.OL", "name": "Xen", "score": 6.5, "points": {"ose_contracts": 3.0}, "decision": {"quoteType": "EQUITY"},
           "_risk": {"level": "Høy", "in_universe": 0}, "stats": {"last_date": "2026-11-27", "shared_closed": True}},
          {"ticker": "SPY", "name": "SPDR", "score": 6.0, "points": {"price_move": 1.0}, "decision": {"quoteType": "ETF"},
           "_risk": {"level": "Lav", "in_universe": 1}, "stats": {"ret_5d": 0.01, "last_date": "2026-11-27", "shared_closed": True}},
          {"ticker": "NEWFUND", "name": "Fond uten liste", "score": 5.0, "points": {}, "decision": {"quoteType": "etf"}, "stats": {}},
          {"ticker": "B.OL", "name": "Beta", "score": 4.0, "points": {"insider_cluster": 1.0}, "decision": {"quoteType": "EQUITY"},
           "_risk": {"level": "Middels", "in_universe": 1}, "stats": {"last_date": "2026-11-26", "shared_closed": True}},
          {"ticker": "C", "name": "Charlie", "score": 3.0, "points": {"price_move": 2.0}, "decision": {"quoteType": "EQUITY"},
           "_risk": {"level": "Lav", "in_universe": 1}, "stats": {"last_date": "2026-11-27", "shared_closed": True}},
          {"ticker": "D.OL", "name": "Delta", "score": 2.0, "points": {}, "decision": {}, "_risk": None, "stats": {}},
          {"ticker": "NOSCORE", "score": None}]
    return {"date": "2026-11-28", "generated": "2026-11-28 01:39", "tickers": tk, "oslo_universe_flags": [], "themes": [], "calendar": []}


def _row_tickers(html):
    return [re.search(r'class="tk">([^<]+)', r).group(1).strip() for r in re.findall(r'<tr data-nf="\d"[^>]*>(.*?)</tr>', html)]


# 1. ETF-er ut (Yahoo quoteType), aksjenes score og rekkefølge uendret
def test_etf_split_keeps_stock_scores_and_order_identical():
    s = snap()
    before = [(e["ticker"], e["score"]) for e in sorted([e for e in s["tickers"] if e.get("score") is not None], key=lambda e: -e["score"])]
    after = [(e["ticker"], e["score"]) for e in OV.ranked_candidates(s, excluded=frozenset())]
    assert after == [x for x in before if x[0] not in ("SPY", "NEWFUND")]   # samme score, samme innbyrdes rekkefølge
    assert [e["ticker"] for e in OV.funds(s)] == ["SPY", "NEWFUND"]


def test_etf_classification_only_from_quotetype_not_hand_list():
    s = snap()
    hand = sorted(ETFS)[0]
    s["tickers"].append({"ticker": hand, "score": 1.0, "decision": {"quoteType": "EQUITY"}})   # på håndlista, men Yahoo sier aksje
    assert hand in [e["ticker"] for e in OV.ranked_candidates(s, excluded=frozenset())]
    assert "NEWFUND" not in [e["ticker"] for e in OV.ranked_candidates(s, excluded=frozenset())]   # ikke på lista, Yahoo sier ETF
    src = Path(OV.__file__).read_text()
    body = src[src.index("def is_fund"):src.index("def ranked_candidates")]
    assert "ETFS" not in body and "quoteType" in body


def test_funds_section_closed_44px_unranked_below_score_line():
    t = OV.candidates_table_html(snap())
    assert "SPY" not in _row_tickers(t) and "NEWFUND" not in _row_tickers(t)
    assert '<details class="ov-funds"><summary>Fond og indekser (2)</summary>' in t   # lukket (ingen open)
    f = t[t.index('class="ov-funds"'):]
    assert 'class="sv"' not in f and "Score" not in f   # ikke rangert: ingen score
    assert t.index('class="ov-ct"') < t.index('class="ov-scoreline"') < t.index('class="ov-funds"')
    assert ".ov-funds>summary{display:flex;align-items:center;min-height:44px" in OV.CSS
    assert "Fond og indekser" not in OV.candidates_table_html({**snap(), "tickers": [e for e in snap()["tickers"] if e["ticker"] not in ("SPY", "NEWFUND")]})


# 2. Risikoboks og tabell: én felles funksjon, like tall per nivå
def test_risk_box_equals_table_per_level():
    s = snap()
    box = OV.strip_html(s)
    t = OV.candidates_table_html(s)
    chips = Counter(re.findall(r'class="rk rk-(\w+) rk-s">Risiko: ', t))
    m = re.search(r'aria-label="Lav (\d+), Middels (\d+), Høy (\d+)"', box)
    lav, mid, hoy = map(int, m.groups())
    assert (lav, mid, hoy) == (chips["lav"], chips["middels"], chips["hoy"])
    na = int(re.search(r'(\d+) uten risikonivå', box).group(1))
    assert na == chips["na"] == 2   # X.OL (in_universe=0, viste «Ingen risikonivå» men ble telt som Høy før) og D.OL
    src = Path(OV.__file__).read_text()
    assert 'RK.level_counts(tk)' in src and '.get("level") == k' not in src


def test_level_counts_uses_shown_level():
    rows = [{"ticker": "A.OL", "_risk": {"level": "Høy", "in_universe": 1}}, {"ticker": "B.OL", "_risk": {"level": "Høy", "in_universe": 0}},
            {"ticker": "C", "_risk": None}, {"ticker": "D.XX", "_risk": {"level": "Lav", "in_universe": 1}}]
    c = RK.level_counts(rows)
    assert c == {"Lav": 0, "Middels": 0, "Høy": 1, RK.NA_LABEL: 3} and sum(c.values()) == len(rows)
    for e in rows:   # samme svar som merket
        lv = RK.shown_level(e["_risk"], e["ticker"])
        assert (RK.NA_LABEL if lv is None else lv) in RK.chip(e["_risk"], ticker=e["ticker"])


# 3. Tvangsinnløsning: datadrevet, selskapet rangeres ikke
def test_compulsory_acquisition_not_ranked(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("ticker,kunngjort,kilde_url,sitat,lagt_inn\nX.OL,2026-11-25,https://newsweb.oslobors.no/message/1,\"will carry out a compulsory acquisition\",2026-11-28\n")
    ex = IR.excluded(p)
    assert ex == {"X.OL"}
    tk = [e["ticker"] for e in OV.ranked_candidates(snap(), excluded=ex)]
    assert "X.OL" not in tk and tk == ["A.OL", "B.OL", "C", "D.OL"]
    # rad uten kilde eller sitat gjelder ikke
    p.write_text("ticker,kunngjort,kilde_url,sitat,lagt_inn\nX.OL,2026-11-25,,,2026-11-28\nY.OL,2026-11-25,https://x,,2026-11-28\n")
    assert IR.excluded(p) == frozenset()


def test_compulsory_acquisition_file_has_source_and_no_ticker_in_code():
    rows = IR.load()
    assert "JACK.OL" in rows
    r = rows["JACK.OL"]
    assert r["kilde_url"] == "https://newsweb.oslobors.no/message/687439" and "compulsory acquisition" in r["sitat"]
    for f in ("signaltool/overview.py", "signaltool/ikke_rangert.py"):
        assert "JACK" not in (ROOT / f).read_text()
    # default i ranked_candidates leser fila
    s = snap(); s["tickers"].append({"ticker": "JACK.OL", "score": 9.0, "decision": {"quoteType": "EQUITY"}})
    assert "JACK.OL" not in [e["ticker"] for e in OV.ranked_candidates(s)]
    assert "JACK.OL" in [e["ticker"] for e in OV.candidates(s)]   # candidates() inkluderer JACK; write_members bruker ranked_candidates()


def test_status_line_counts_ranked_candidates():
    s = snap()
    assert OV.status_line_html(s).startswith(f'<p class="ov-status">{len(OV.ranked_candidates(s))} kandidater')


# 4. «Kurser per DD.MM (sluttkurs) · kjørt DD.MM HH:MM»
def test_data_per_line_dynamic():
    s = snap()
    assert S.kurs_per(s) == "2026-11-27"
    assert S.data_per_line(s) == '<p class="data-per">Kurser per 27.11 (sluttkurs) · kjørt 28.11 01:39</p>'
    h = S.page("Oversikt", "<p>x</p>", 0, s)
    assert re.search(r'</header><p id="stale-line"[^>]*>[^<]*</p><p class="data-per">Kurser per 27\.11 \(sluttkurs\) · kjørt 28\.11 01:39</p>', h)
    assert 'class="data-per"' not in S.page("Tickere", "<p>x</p>", 0, s)
    assert ".data-per{display:flex;align-items:center;box-sizing:border-box;height:44px" in S.CSS


def test_data_per_line_never_invents():
    s = snap()
    for e in s["tickers"]:
        (e.get("stats") or {}).pop("shared_closed", None)
    s["generated"] = None
    assert S.data_per_line(s) == ""
    s2 = snap(); s2["generated"] = None
    assert S.data_per_line(s2) == '<p class="data-per">Kurser per 27.11 (sluttkurs)</p>'


# 6. Hovedsignal: navn 15/20, status som tekst 13/18
def test_main_signal_name_and_status_text():
    t = OV.candidates_table_html(snap())
    a = re.search(r'<td class="sgt">(.*?)</td>', t).group(1)
    assert re.match(r'<span class="sgn" title="[^"]+">[^<]+</span><span class="sgs sgs-(fail|untested|pass|lown)" title="[^"]+"><i class="evd', a)
    assert re.search(r'>(ikke bestått|ikke testet|bestått|for lav n)</span>$', a)
    assert ".ov-ct .sgn{display:block;font-size:15px;line-height:20px" in OV.CSS
    assert ".ov-ct .sgs{display:flex;align-items:center;gap:4px;font-size:13px;line-height:18px" in OV.CSS
    assert ".ov-ct .sgs.sgs-fail{color:var(--mut,#94a3b8)}" in OV.CSS
    # Trender bruker fortsatt brikken
    assert 'class="sgc"' in OV._main_signal(snap()["tickers"][0])


# 7. Score-linja
def test_score_line_text_and_style():
    t = OV.candidates_table_html(snap())
    assert '<p class="ov-scoreline">Score = sum av signalpoeng. Rangeringen er ikke testet mot avkastning.</p>' in t
    assert ".ov-scoreline{margin:8px 0 0;font-size:13px;line-height:18px;color:var(--mut,#94a3b8)}" in OV.CSS


# 8. Tom Avkastning-kolonne skjules på Tickere
def test_empty_return_column_dropped():
    tk = [{"ticker": "A", "_ret": None}, {"ticker": "B", "_ret": {"r": None, "last": "2026-11-27"}}, {"ticker": "C", "_ret": {"r": 0.1, "new": True}}]
    row = '<tr><td>A</td><td class="ret-c" data-v=""><span class="rtx">Ingen innkurs ennå</span><span class="rex">–</span></td><td class="mcol">★</td></tr>'
    h = '<table>' + S.TICKER_HEAD + row + '<tr><td class="ret-c">–</td></tr></table>' + S.RET_NOTE
    assert S.ret_all_empty(tk)
    out = S.drop_empty_ret(h, tk)
    assert "ret-h" not in out and "ret-c" not in out and "Ingen innkurs ennå" not in out and S.RET_NOTE not in out
    assert '<td class="mcol">★</td>' in out and "Dato registrert" in out
    tk.append({"ticker": "D", "_ret": {"r": 0.02}})
    assert S.drop_empty_ret(h, tk) == h


# 9. Sektorer: varsellinja synlig i HTML-en når sektordataene er > 8 dager gamle ved bygging (runde 3; var 36 t)
def test_sector_stale_line_visible_without_js():
    oslo = ZoneInfo("Europe/Oslo")
    ref = datetime(2026, 11, 28, 1, 39, tzinfo=oslo)
    h = S.page("Sektorer", "<p>x</p>", 0, {"generated": "2026-10-24 15:47"},
               stale_text="Sektordataene er ikke oppdatert siden 24.10.", stale_ref=ref, stale_hours=192)
    assert '<p id="stale-line" class="stale-line" data-h="192">Sektordataene er ikke oppdatert siden 24.10.</p>' in h
    fresh = S.page("Sektorer", "<p>x</p>", 0, {"generated": "2026-11-27 20:00"},
                   stale_text="Sektordataene er ikke oppdatert siden 27.11.", stale_ref=ref, stale_hours=192)
    assert '<p id="stale-line" class="stale-line" data-h="192" hidden>' in fresh   # under 8 dager: skjult, JS avgjør senere
    src = (ROOT / "signaltool" / "site.py").read_text()
    assert 'f"Sektordataene er ikke oppdatert siden {_sdt:%d.%m}."' in src and "stale_text=_stxt, stale_ref=_sref, stale_hours=SEC.FUND_STALE_DAYS * 24" in src
    css = S.CSS[S.CSS.index(".stale-line{"):]
    assert "height:44px" in css.split("}")[0] and "background:#1f2733" in css.split("}")[0] and "border-left:3px solid var(--warn)" in css.split("}")[0]


# Endringsstripen regnes fra samme utvalg som tabellen (AnalBot 11.11: inn + står fortsatt == tabellens rader)
def test_change_strip_matches_ranked_table(tmp_path):
    from signaltool import ov_changes as CHG
    s = snap()
    s["tickers"].append({"ticker": "JACK.OL", "score": 1.5, "decision": {"quoteType": "EQUITY"}})
    tk = [e["ticker"] for e in OV.candidates(s)]
    m = tmp_path / "list_members.csv"
    m.write_text("date,ticker\n" + "".join(f"2026-11-27,{t}\n" for t in tk if t != "C") + "".join(f"2026-11-28,{t}\n" for t in tk))
    h = CHG.strip_html(s, members_path=m, exits_path=tmp_path / "none.csv") + OV.candidates_table_html(s)
    chk = CHG.strip_check(h)
    assert chk["ok"], chk
    assert chk["rows"] == len(OV.ranked_candidates(s)) == 5 and chk["text"] == "Siden 27.11: 1 inn · 0 ut · 4 står fortsatt"
