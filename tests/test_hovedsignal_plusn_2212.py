"""UxBot 22.12: ingen «+n»-kolonne; «(+N)» dempet etter hovedsignalet, delpoeng/teststatus på linje 2."""
import re

from signaltool import nav0612 as NAV6, site as S


def _e(points, **kw):
    e = {"ticker": "EQNR.OL", "name": "Equinor ASA", "score": 2.17, "points": points,
         "stats": {"close": 300.0, "ret_5d": 0.028, "ret_20d": -0.001}, "_since": {"since": "2026-11-23"},
         "_risk": {"level": "Lav", "in_universe": 1}, "_flag": None, "evidence": [], "themes": []}
    e.update(kw)
    return e


def _sg(h):
    return h.split('<td class="sg-c">')[1].split("</td>")[0]


def test_ingen_pluss_n_kolonne():
    ch = NAV6.colhead("", "r", "p")
    assert "n6-c-pn" not in ch and ">+n<" not in ch
    h = S.ticker_row(_e({"theme": 1.2, "volume": 0.8, "insider": 0.4}))
    assert "n6-pn" not in h and "data-m=" not in h
    assert " pn " not in NAV6.CSS and "td.n6-pn" not in NAV6.CSS and "grid-template-columns:minmax(150px,1fr) 84px 72px 64px 150px 60px 64px 108px 48px 44px!important;column-gap:10px!important" in NAV6.CSS


def test_sig_more_med_title_bare_n_minst_1():
    sg = _sg(S.ticker_row(_e({"theme": 1.2, "volume": 0.8, "insider": 0.4})))
    m = re.search(r'<span class="sig-more" title="([^"]+)">\(\+2\)</span>', sg)
    assert m and m.group(1).count(",") == 1
    sg1 = _sg(S.ticker_row(_e({"theme": 1.2})))
    assert "sig-more" not in sg1 and "(+0)" not in sg1


def test_delpoeng_paa_linje_2():
    sg = _sg(S.ticker_row(_e({"theme": 1.2, "volume": 0.8})))
    l1 = sg.split('<span class="sg-l1">')[1].split('<span class="sg-l2">')[0]
    assert "1.2" not in l1 and "1,2" not in l1 and "(+1)" in l1
    assert '<span class="sg-l2">1,2' in sg


def test_css_sig_more():
    assert "white-space:nowrap;margin-left:4px;font-size:12px;font-weight:500;color:var(--muted" in NAV6.CSS


# Alternativ A (UxBot + AnalBot CLEAR 22.12)
def test_alt_a_ingen_bestatt_fjerner_linje_2_og_gir_fotnote():
    rows = '<td class="sg-c"><span class="sg-l1">X</span><span class="sg-l2">3.0 · Ikke bestått</span></td>'
    r, note = S.alt_a(rows)
    assert "sg-l2" not in r and "sg-l1" in r and S.SG_NOTE in note and "sg-note" in note


def test_alt_a_blanding_med_bestatt_beholder_rad_status():
    rows = ('<span class="sg-l2" data-clear="1">2.0 · Bestått</span>'
            '<span class="sg-l2">3.0 · Ikke bestått</span>')
    r, note = S.alt_a(rows)
    assert r == rows and note == ""


def test_hovedsignal_title_har_full_evidens():
    h = S.ticker_row(_e({"theme": 1.2}))
    assert '<span class="sg-nm" title="' in h


def test_flagg_kort_med_ebit_i_title():
    from signaltool import tickerlist as TL, evidens as EV
    r = {"flags": {"neg_ebit": 1}}
    orig = EV.ntest
    EV.ntest = lambda _r: 3
    try:
        c = TL.chip(r)
    finally:
        EV.ntest = orig
    assert 'title="3 flagg + EBIT"' in c and '<span class="fchip-full">⚑ 3 flagg</span>' in c


def test_ingen_overlapp_css():
    assert "td.sg-c{{min-width:0!important;overflow:hidden!important".replace("{{", "{") in NAV6.CSS
    assert "td.n6-fl{overflow:visible!important}" in NAV6.CSS
