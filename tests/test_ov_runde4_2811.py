"""Oversikt-runde 4 (UxBot 17:01): Halvleder-lenke, Trender-alder/Uferdig/grafitt, font ≥12, trykk ≥44."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from signaltool import mstrip as MS
from signaltool import overview as OV
from signaltool import sectors as SEC
from signaltool import site_risk as RK
from signaltool import tabbar as TB
from signaltool import trender as TR
from signaltool import verdikjeder as VK
from signaltool import verden as VN

SHOTS = Path("/workspace/oversikt-investor-2811/r4c-shots")
CHAIN = ("TSM", "NVDA", "MU", "NOD.OL")


def _tk(ticker, name, score=5.0, level="Lav"):
    return {"ticker": ticker, "name": name, "score": score, "points": {}, "decision": {"quoteType": "EQUITY"},
            "_risk": {"level": level, "in_universe": 1},
            "stats": {"ret_5d": 0.01, "ret_20d": 0.02, "last_date": "2026-11-27", "shared_closed": True}}


def r4_snap():
    tk = [_tk("TSM", "TSMC", 8.0, "Lav"), _tk("NVDA", "NVIDIA", 7.5, "Middels"),
          _tk("MU", "Micron", 6.0, "Høy"), _tk("NOD.OL", "Nordic Semiconductor", 5.5, "Lav"),
          _tk("EQNR.OL", "Equinor", 4.0, "Middels")]
    mstrip = {"BZ=F": {"dates": ["2026-11-26", "2026-11-27"], "close": [70.0, 71.0]},
              "BTC-USD": {"dates": ["2026-11-26", "2026-11-27"], "close": [90000, 91000]}}
    return {"date": "2026-11-28", "generated": "2026-11-28 16:00", "tickers": tk,
            "oslo_universe_flags": [], "themes": [], "calendar": [], "mstrip": mstrip}


# --- 1. Kjede, alderslinje, Uferdig, grafitt --------------------------------

def test_halvledere_approved_after_line_25_correction():
    assert VK.approved()
    d = VK.load()
    assert d["checked"] == "2026-11-09"
    assert any(l.get("replaces") == 25 and l.get("line") == 34 for l in d["links"])
    for t in CHAIN:
        assert t in VK.listed_symbols()


def test_overview_chain_link_only_for_listed_tickers_when_approved():
    t = OV.candidates_table_html(r4_snap())
    assert t.count('<a class="ov-kj" href="trender.html#halvledere">Kjede: Halvledere</a>') == 4
    for sym in CHAIN:
        row = [r for r in t.split("<tr ") if f'class="tk">{sym}<' in r][0]
        assert "Kjede: Halvledere" in row
    assert t.count("Kjede: Halvledere") == 4
    assert [r for r in t.split("<tr ") if "Kjede: Halvledere" in r and ' class="kj"' not in r[:60] and 'kj' not in r[:60]] == []
    eq = [r for r in t.split("<tr ") if "EQNR.OL" in r][0]
    assert "Kjede: Halvledere" not in eq
    assert "ov-kj" not in eq


def test_overview_chain_link_hidden_when_not_approved(monkeypatch):
    monkeypatch.setattr(VK, "approved", lambda chain="halvledere", base=None: False)
    assert VK.overview_link("TSM") == ""
    assert "Kjede: Halvledere" not in OV.candidates_table_html(r4_snap())


def test_overview_chain_link_hidden_for_ticker_not_in_chain_data():
    assert VK.overview_link("AAPL") == ""
    assert "ASML" in VK.listed_symbols() and VK.overview_link("ASML") == ""   # i kjeden, men ikke blant de fire (UxBot)
    assert VK.OVERVIEW_TICKERS == CHAIN
    assert VK.overview_link("EQNR.OL") == ""


def test_aksje_cell_is_one_link_tv_and_chain_separate():
    e = _tk("TSM", "TSMC")
    h = OV._aksje_cell(e)
    assert h.startswith('<a class="ov-ak" href="ticker/TSM.html">')
    assert 'class="nm"' in h and 'class="tk">TSM</a>' not in h  # ticker er ikke egen lenke
    assert 'class="tk">TSM</span>' in h
    assert h.index("ov-ak") < h.index('class="tv"') < h.index("ov-kj")
    assert h.count("<a ") == 3  # aksje, TV, kjede
    assert "Likviditet" not in h and "Emisjon" not in h and "Penny" not in h
    assert ">Short<" not in h


def test_alle_tickere_has_press_class():
    t = OV.candidates_table_html(r4_snap())
    assert 'class="ov-all" href="tickere.html">Alle tickere →</a>' in t


def _gsnap(generated, **last):
    """Snapshot med bare kjedetickerne; last = {ticker: siste kursdato}."""
    return {"generated": generated, "tickers": [{"ticker": t, "stats": {"last_date": d}} for t, d in last.items()]}


def _line(snap):
    return TR.age_line(VK.load(), snap)


def test_trender_age_line_says_sluttkurs_and_uses_oldest_closed_date_across_markets():
    # alle lukket (USA stenger 16:00 ET = 22:00 Oslo, +30 min = 22:30): 27.11 hos alle
    s = _gsnap("2026-11-27 23:00", TSM="2026-11-27", NVDA="2026-11-27", MU="2026-11-27", **{"NOD.OL": "2026-11-27"})
    assert _line(s) == '<p class="tr-age">Kjede kontrollert 09.11 · Kurser per 27.11 (sluttkurs)</p>'
    # blandede markeder: Oslo har 27.11, USA bare 26.11 -> eldste, 26.11
    s = _gsnap("2026-11-27 17:30", TSM="2026-11-26", NVDA="2026-11-26", MU="2026-11-26", **{"NOD.OL": "2026-11-27"})
    assert "Kurser per 26.11 (sluttkurs)" in _line(s)
    # og omvendt: Oslo henger etter (26.11) mens USA har 27.11 -> 26.11
    s = _gsnap("2026-11-27 23:00", TSM="2026-11-27", NVDA="2026-11-27", MU="2026-11-27", **{"NOD.OL": "2026-11-26"})
    assert "Kurser per 26.11 (sluttkurs)" in _line(s)
    assert "Kurser per 27.11" not in _line(s)
    assert "(sluttkurs)" in _line(s) and "Kurser per 27.11 ·" not in _line(s)


def test_trender_age_line_rolls_only_after_close_plus_30_min_per_exchange():
    us = dict(TSM="2026-11-27", NVDA="2026-11-27", MU="2026-11-27")
    # USA 27.11: lukket først 22:30 Oslo (16:00 ET + 30 min)
    assert "Kurser per" not in _line(_gsnap("2026-11-27 22:29", **us))
    assert "Kurser per 27.11 (sluttkurs)" in _line(_gsnap("2026-11-27 22:31", **us))
    # Oslo 27.11: lukket først 16:55 (16:25 + 30 min)
    assert "Kurser per" not in _line(_gsnap("2026-11-27 16:54", **{"NOD.OL": "2026-11-27"}))
    assert "Kurser per 27.11 (sluttkurs)" in _line(_gsnap("2026-11-27 16:56", **{"NOD.OL": "2026-11-27"}))
    # en ikke-lukket bar blant flere gir aldri en nyere dato enn de lukkede
    mixed = _gsnap("2026-11-27 17:30", **us, **{"NOD.OL": "2026-11-27"})
    assert "Kurser per" not in _line(mixed)


def test_trender_age_line_never_invented():
    vk = VK.load()
    h = TR.age_line(vk, r4_snap())
    assert h == '<p class="tr-age">Kjede kontrollert 09.11 · Kurser per 27.11 (sluttkurs)</p>'
    only = TR.age_line(vk, {})
    assert only == '<p class="tr-age">Kjede kontrollert 09.11</p>'  # ingen dikta DD.MM
    assert TR.age_line(None, {}) == ""
    assert ".tr-page p.tr-age{font-size:13px;line-height:18px" in TR.CSS


def test_trender_uferdig_frame_on_trend_titles_not_on_halvledere():
    h = TR.html(snap=r4_snap())
    assert h.count('<span class="tr-uferdig">Uferdig</span>') >= 3
    assert "Sjeldne jordarter og permanentmagneter" in h and "Elektroblikk og transformatorer" in h and "Grafitt og batterianoder" in h
    # merket står i trend-kortenes h2, ikke i Halvledere-tittelen
    halv = h.split('id="halvledere"', 1)[1] if 'id="halvledere"' in h else h
    # Halvledere-panelet kommer typisk etter trendkortene; tittelen «Halvledere» skal ikke ha Uferdig
    assert 'Halvledere <span class="tr-uferdig">Uferdig</span>' not in h
    assert "tr-uferdig{display:inline-block" in TR.CSS
    assert "border:1px solid" in TR.CSS
    assert "background:transparent" in TR.CSS


def test_grafitt_empty_companies_verbatim():
    h = TR.html(snap=r4_snap())
    g = h.split('id="grafitt"', 1)[1]
    assert "Ingen børsnoterte selskaper i kjeden ennå" in g.split("</article>", 1)[0]
    assert "Dokumenterte selskapskoblinger: Mangler data." not in h


def test_no_unapproved_index_compare_and_badges_stay_hidden():
    t = OV.candidates_table_html(r4_snap())
    h = TR.html(snap=r4_snap())
    for s in ("Likviditet", "Emisjon", "Pennyaksje", "Stor bevegelse", "Lav omsetning"):
        assert s not in t and s not in h
    assert "5d mot indeks" not in t + h and "20d mot indeks" not in t + h




# --- 2–3 + R4b: CSS-lås og målinger mot den ekte sidens CSS -----------------

def test_css_fonts_at_least_12():
    assert "font-size:12px" in RK.CSS and ".rk.rk-s{" in RK.CSS
    assert "font-size:11px" not in RK.CSS.split(".rk.rk-s{", 1)[1].split("}", 1)[0]
    assert ".ms-s{font-size:12px" in MS.CSS and ".ms-t{font-size:12px" in MS.CSS
    assert "font:500 12px/16px" in TB.CSS
    assert ".sb.miss{font-size:12px" in SEC.CSS
    assert ".ov-list .tn .tk{font-size:12px}" in OV.CSS            # U3
    assert ".rk-src{margin:-6px 0 0;font-size:12px" in RK.CSS      # U3
    from signaltool import ux390 as U
    assert "td.sg-c>.pill:first-child" in U.CSS and "font-size:11px;line-height:16px;padding:1px 6px;margin:0" not in U.CSS   # Tickere-pillene


def test_sectors_no_loose_n_next_to_for_faa():
    h = SEC.index_html({"asof": "2026-11-28", "data": {}})
    assert 'n=4 <span class="sb miss">' not in h
    import re
    assert not re.search(r'n=\d+ <span class="sb miss">For få', h)
    assert re.search(r'<div class="src"><span class="sb miss">For få \(n=\d+\)</span></div>', h)


def test_ny_has_8px_before_and_tooltips_clamped_16():
    from signaltool import ov_changes as CHG, site as S, ux2
    assert ".ov-ct .dg-ny{display:inline-block;margin-left:8px;" in CHG.CSS and ".ov-ct td.dg .dg-ny{margin-left:8px}" in CHG.CSS
    assert "t.style.left=Math.max(16,Math.min(r.left+r.width/2-tw/2,W-tw-16))" in S.SCORE_I_JS
    assert "max-width:calc(100vw - 32px)" in ux2.CSS


def test_css_390_layout_1944_score_and_date_on_own_rows():
    mob = OV.CSS.split("@media(max-width:699px){", 1)[1]
    assert "grid-template-columns:auto auto minmax(0,1fr) 44px" in mob
    assert '"nm nm nm tv"' in mob
    assert '"sc sc sc sc"' in mob and '"rt rt rt rt"' in mob
    assert "td.dg:not(:has(.dgl)){display:none}" in mob
    assert '"sc sc sc rt rt"' not in mob


def test_css_press_targets_min_44():
    assert "a.ov-ak{display:flex" in OV.CSS and "min-height:44px" in OV.CSS.split("a.ov-ak{", 1)[1].split("}", 1)[0]
    assert "a.ov-kj{" in OV.CSS and "min-height:44px" in OV.CSS.split("a.ov-kj{", 1)[1].split("}", 1)[0]
    assert ".ov-all{" in OV.CSS and "min-height:44px" in OV.CSS.split(".ov-all{", 1)[1].split("}", 1)[0]
    assert "min-height:44px" in VN.CSS.split(".vn-more>summary{", 1)[1].split("}", 1)[0]
    assert "min-width:44px" in VN.CSS.split(".vn-l{", 1)[1].split("}", 1)[0]
    assert "min-height:44px" in VN.CSS.split(".vn-l{", 1)[1].split("}", 1)[0]


def _chrome():
    return shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")


def _inline(h):
    import re
    from signaltool import site as S
    return re.sub(r'<link rel="stylesheet" href="[^"]*style\.css[^"]*">', "<style>" + S.full_css() + "</style>", h)


def _verden_block():
    from signaltool.verden import _links as _ln, _wrap
    return _wrap("", [f'<div class="vn-sak"><p class="vn-t">Sak {i}</p><p class="vn-m">nrk.no{_ln(["https://example.test/x"])}</p></div>'
                      for i in range(7)])


def _pages(snap=None):
    """Ekte sider med ekte style.css (S.full_css), så målingene er de samme som på nett."""
    from signaltool import site as S
    from tests.test_layout_390_1111 import _e
    snap = snap or r4_snap()
    ov = _inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap))
    tr = _inline(S.page("Trender", TR.html(snap=snap), 0, snap))
    rows = "".join(S.ticker_row(_e(t, n)) for t, n in (("TSM", "TSMC"), ("NOD.OL", "Nordic Semiconductor"), ("EQNR.OL", "Equinor ASA")))
    tk = _inline(S.page("Tickere", '<h1>Tickere</h1><div id="tf-table">' + RK.status() + '<div class="card"><div class="tw"><table>'
                        + S.TICKER_HEAD + rows + "</table></div></div></div>", 0, snap))
    sec = _inline(S.page("Sektorer", SEC.index_html({"asof": "2026-11-28", "data": {}}), 0, snap))
    return {"oversikt": ov, "trender": tr, "tickere": tk, "sektorer": sec}


M_JS = """() => {
  const de = document.documentElement;
  const vis = e => {
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return false;
    const b = e.getBoundingClientRect();
    return b.width > 0 && b.height > 0;
  };
  const small = [], left = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const t = n.textContent.trim();
    const e = n.parentElement;
    if (!t || !vis(e) || e.closest('script,style')) continue;
    const f = parseFloat(getComputedStyle(e).fontSize);
    const r = document.createRange(); r.selectNodeContents(n);
    const b = r.getBoundingClientRect();
    if (f > 0 && f < 11.95) small.push({t: t.slice(0, 40), f: +f.toFixed(2), cls: e.className.toString().slice(0, 40)});
    if (f > 0 && b.width > 0 && e.closest('main')) left.push(+b.left.toFixed(1));
  }
  return {hscroll: de.scrollWidth - de.clientWidth, small, minLeft: left.length ? Math.min(...left.filter(x => x >= 0)) : null};
}"""

CARD_JS = """() => {
  const rows = [...document.querySelectorAll('.ov-ct tbody tr')].filter(r => r.getBoundingClientRect().height > 0);
  const vis = e => { if (!e) return false; const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  return rows.map(r => {
    const g = s => { const e = r.querySelector(s); if (!vis(e)) return null; const b = e.getBoundingClientRect(), c = r.getBoundingClientRect();
      return {t: +(b.top - c.top).toFixed(1), bot: +(b.bottom - c.top).toFixed(1), l: +(b.left - c.left).toFixed(1), r: +(c.right - b.right).toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1)}; };
    const nm = r.querySelector('.tn .nm');
    const lh = parseFloat(getComputedStyle(nm).lineHeight);
    const dg = r.querySelector('td.dg');
    const dash = !!(dg && vis(dg) && (dg.textContent || '').trim() === '–');
    const cand = r.closest('.ov-cand') || r;
    const cs = getComputedStyle(cand);
    const pad = (parseFloat(cs.paddingLeft)||0) + (parseFloat(cs.paddingRight)||0);
    const inner = cand.getBoundingClientRect().width - pad;
    return {tk: (r.querySelector('.tn .tk') || {}).textContent, h: +r.getBoundingClientRect().height.toFixed(1),
            inner: +inner.toFixed(1),
            kj: !!vis(r.querySelector('a.ov-kj')), ak: g('a.ov-ak'), tv: g('a.tv'), kjb: g('a.ov-kj'), dg: g('td.dg'),
            sc: g('td.sc'), rt: g('td.rt'), rk: g('td.rkc .rk, td.rkc'), fl: g('td.fl'),
            nmLines: Math.round(nm.getBoundingClientRect().height / lh), title: nm.getAttribute('title'), nmText: nm.textContent,
            nmTrunc: nm.scrollHeight > nm.clientHeight + 1, dash,
            ny: (() => { const y = r.querySelector('.dg-ny'), v = r.querySelector('.dgv'); if (!vis(y) || !vis(v)) return null;
                         return +(y.getBoundingClientRect().left - v.getBoundingClientRect().right).toFixed(1); })()};
  });
}"""

OVERLAP_JS = """() => {
  const ov = (a, b) => !(a.r <= b.l + 0.5 || b.r <= a.l + 0.5 || a.bot <= b.t + 0.5 || b.bot <= a.t + 0.5);
  const rows = [...document.querySelectorAll('.ov-ct tbody tr')].filter(r => r.getBoundingClientRect().height > 0);
  return rows.map(r => {
    const boxes = [];
    const w = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const t = n.textContent.replace(/\\s+/g, ' ').trim();
      if (!t) continue;
      const e = n.parentElement, cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      const b = rg.getBoundingClientRect();
      if (b.width < 0.5 || b.height < 0.5) continue;
      boxes.push({t, l: +b.left.toFixed(1), r: +b.right.toFixed(1), top: +b.top.toFixed(1), bot: +b.bottom.toFixed(1)});
    }
    const hits = [];
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (ov({l:a.l,r:a.r,t:a.top,bot:a.bot}, {l:b.l,r:b.r,t:b.top,bot:b.bot})) hits.push([a.t, b.t]);
    }
    return {tk: (r.querySelector('.tn .tk') || {}).textContent, n: boxes.length, hits, h: +r.getBoundingClientRect().height.toFixed(1)};
  });
}"""


def _launch(p):
    return p.chromium.launch(channel="chrome" if shutil.which("google-chrome") else None)


@pytest.mark.skipif(not _chrome(), reason="ingen headless Chrome")
def test_real_pages_hscroll_fonts_x0_tooltips_390_1280(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    SHOTS.mkdir(parents=True, exist_ok=True)
    pages = _pages()
    files = {}
    for k, h in pages.items():
        f = tmp_path / f"{k}.html"
        f.write_text(h)
        files[k] = f
    res = {}
    with pw.sync_playwright() as p:
        b = _launch(p)
        for w in (390, 1280):
            for k, f in files.items():
                pg = b.new_page(viewport={"width": w, "height": 1400})
                pg.goto(f.as_uri())
                res[(w, k)] = pg.evaluate(M_JS)
                pg.screenshot(path=str(SHOTS / f"{k}-{w}.png"), full_page=True)
                if k == "oversikt":
                    # U1: kildetooltips er skjult til de åpnes og holder seg 16 px innenfor når åpne
                    hidden_tips = pg.evaluate("() => [...document.querySelectorAll('.ms-f .tip')].map(t => getComputedStyle(t).display)")
                    assert hidden_tips and set(hidden_tips) == {"none"}, hidden_tips
                    tips = []
                    for i in range(len(hidden_tips)):
                        pg.evaluate("() => document.querySelectorAll('.ms-f .ri').forEach(b => b.setAttribute('aria-expanded', 'false'))")
                        pg.locator(".ms-f .ri").nth(i).click()
                        tips.append(pg.evaluate("""(i) => {const t = document.querySelectorAll('.ms-f .tip')[i], b = t.getBoundingClientRect();
                            return {l: +b.left.toFixed(1), r: +b.right.toFixed(1), shown: getComputedStyle(t).display !== 'none',
                                    hs: document.documentElement.scrollWidth - document.documentElement.clientWidth}}""", i))
                    res[(w, "tips")] = tips
                    pg.screenshot(path=str(SHOTS / f"oversikt-tips-{w}.png"))
                pg.close()
        b.close()
    for w in (390, 1280):
        for k in ("oversikt", "trender", "tickere", "sektorer"):
            assert res[(w, k)]["hscroll"] == 0, (w, k, res[(w, k)]["hscroll"])
        for t in res[(w, "tips")]:
            assert t["shown"] and t["hs"] == 0, t
            assert t["l"] >= 16 - 0.5 and t["r"] <= w - 16 + 0.5, (w, t)
        # U3: ingen synlig tekst under 12 px (skjult font-size 0 på radlenkene er ikke synlig tekst)
        for k in ("oversikt", "trender", "tickere", "sektorer"):
            assert res[(w, k)]["small"] == [], (w, k, res[(w, k)]["small"])
    # U5: UxBot krevde 16 px; main hadde padding 10 px under 600 px (Trender overstyrte til 16). Synlig tekst i main skal ligge minst 16 px fra kanten ved 390.
    for k in ("oversikt", "trender", "tickere", "sektorer"):
        assert res[(390, k)]["minLeft"] >= 15.5, (k, res[(390, k)]["minLeft"])
    (SHOTS / "measures-r4b.json").write_text(json.dumps({f"{w}-{k}": res[(w, k)] for w in (390, 1280) for k in ("oversikt", "trender", "tickere", "sektorer", "tips") if (w, k) in res},
                                                         indent=2, ensure_ascii=False))


def _six_snap():
    snap = r4_snap()
    snap["tickers"][0]["name"] = "Taiwan Semiconductor Manufacturing Company Limited"
    snap["tickers"].append(_tk("ASML", "ASML Holding", 3.0, "Lav"))
    return snap


def _stub_days(monkeypatch):
    from signaltool import ov_changes as CHG
    dmap = {"TSM": 3, "NVDA": 2, "MU": 1, "ASML": 4}
    since = {"TSM": "2026-11-05", "NVDA": "2026-11-10", "MU": "2026-11-28", "ASML": "2026-11-20"}
    monkeypatch.setattr(CHG, "days_ctx", lambda path=None, entry_path=None, members_path=None: (dmap, since))


@pytest.mark.skipif(not _chrome(), reason="ingen headless Chrome")
def test_real_card_height_arrow_row_name_two_lines_ny_gap_press_390(tmp_path, monkeypatch):
    """UxBot 19:44: ↗ øverst til høyre, dato på egen rad, score og kurs på hver sin linje, kjedelenke ≤ +44."""
    pw = pytest.importorskip("playwright.sync_api")
    from signaltool import site as S
    _stub_days(monkeypatch)
    snap = _six_snap()
    with_link = tmp_path / "with.html"
    with_link.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))
    monkeypatch.setattr(VK, "approved", lambda chain="halvledere", base=None: False)
    without = tmp_path / "without.html"
    without.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))
    SHOTS.mkdir(parents=True, exist_ok=True)
    out = {}
    with pw.sync_playwright() as p:
        b = _launch(p)
        for name, f in (("with", with_link), ("without", without)):
            pg = b.new_page(viewport={"width": 390, "height": 1400})
            pg.goto(f.as_uri())
            out[name] = pg.evaluate(CARD_JS)
            if name == "with":
                out["press"] = pg.evaluate("""() => { const bx = s => { const e = [...document.querySelectorAll(s)].find(x => x.getBoundingClientRect().height); if (!e) return null; const b = e.getBoundingClientRect(); return {w: +b.width.toFixed(1), h: +b.height.toFixed(1)}; };
                    return {ak: bx('a.ov-ak'), kj: bx('a.ov-kj'), tv: bx('a.tv'), alle: bx('a.ov-all'), visalle: bx('.vn-more > summary'), vnl: bx('a.vn-l')}; }""")
                pg.locator("#kandidater").screenshot(path=str(SHOTS / "kandidater-390.png"))
            pg.close()
        # 1280 candidates
        pg = b.new_page(viewport={"width": 1280, "height": 1400})
        pg.goto(with_link.as_uri())
        pg.locator("#kandidater").screenshot(path=str(SHOTS / "kandidater-1280.png"))
        pg.close()
        b.close()
    wl, wo = {r["tk"]: r for r in out["with"]}, {r["tk"]: r for r in out["without"]}
    assert set(wl) == {"TSM", "NVDA", "MU", "NOD.OL", "EQNR.OL", "ASML"}
    eq = wl["EQNR.OL"]["h"]
    assert wl["EQNR.OL"]["kj"] is False
    for sym in CHAIN:
        assert wl[sym]["kj"] and not wo[sym]["kj"]
        assert wl[sym]["h"] - wo[sym]["h"] <= 44.01, (sym, wl[sym]["h"], wo[sym]["h"])
        assert wl[sym]["kjb"]["h"] >= 44 - 0.5
    for sym, r in wl.items():
        assert abs(r["tv"]["w"] - 44) < 0.6 and abs(r["tv"]["h"] - 44) < 0.6, (sym, r["tv"])
        assert r["tv"]["t"] <= 10, (sym, r["tv"])
        assert r["tv"]["r"] <= 1, (sym, r["tv"])
        # navnebredde = indre kort − 52 (↗ 44 + gap 8)
        assert r["ak"]["w"] <= r["inner"] - 52 + 1.0, (sym, r["ak"]["w"], r["inner"])
        assert r["nmLines"] <= 2 and r["title"] == r["nmText"], (sym, r["nmLines"], r["title"], r["nmText"])
        assert r["ak"]["h"] >= 44 - 0.5, (sym, r["ak"])
        assert r["dash"] is False, (sym, "løs – vises")
        if sym in ("NOD.OL", "EQNR.OL"):
            assert r["dg"] is None, (sym, r["dg"])  # manglende dato: raden vises ikke
        else:
            assert r["dg"] is not None and r["dg"]["t"] >= r["ak"]["t"] + 20, (sym, r["dg"], r["ak"])
            assert r["dg"]["h"] >= 17.5, (sym, r["dg"])  # 13/18
        if r["ny"] is not None:
            assert r["ny"] >= 8 - 0.5, (sym, r["ny"])
        # score på egen linje, kurs under
        assert r["sc"] and r["rt"], (sym, r["sc"], r["rt"])
        assert r["sc"]["bot"] <= r["rt"]["t"] + 0.5, (sym, r["sc"], r["rt"])
        # «ikke sjekket» minst 8 px til høyre for risikopillen
        if r["rk"] and r["fl"]:
            assert r["fl"]["l"] - (r["rk"]["l"] + r["rk"]["w"]) >= 8 - 0.5, (sym, r["rk"], r["fl"])
    assert wl["TSM"]["nmLines"] == 2
    assert wl["MU"]["ny"] is not None and wl["MU"]["ny"] >= 8 - 0.5
    pr = out["press"]
    for k in ("ak", "kj", "tv", "alle", "visalle", "vnl"):
        assert pr[k] is not None and pr[k]["h"] >= 44 - 0.5, (k, pr[k])
    assert pr["tv"]["w"] >= 43.5 and pr["vnl"]["w"] >= 43.5
    (SHOTS / "cards-r4c.json").write_text(json.dumps({"with": out["with"], "without": out["without"], "press": out["press"]}, indent=2, ensure_ascii=False))


@pytest.mark.skipif(not _chrome(), reason="ingen headless Chrome")
def test_no_text_overlap_in_all_six_candidate_cards_390(tmp_path, monkeypatch):
    """UxBot 19:44: ingen to tekstbokser i et kort overlapper, alle 6 kort ved 390."""
    pw = pytest.importorskip("playwright.sync_api")
    from signaltool import site as S
    _stub_days(monkeypatch)
    snap = _six_snap()
    f = tmp_path / "ov.html"
    f.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))
    with pw.sync_playwright() as p:
        b = _launch(p)
        pg = b.new_page(viewport={"width": 390, "height": 1600})
        pg.goto(f.as_uri())
        rows = pg.evaluate(OVERLAP_JS)
        pg.close()
        b.close()
    assert len(rows) == 6, [r["tk"] for r in rows]
    for r in rows:
        assert r["hits"] == [], (r["tk"], r["hits"])
    (SHOTS / "overlap-390.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))


@pytest.mark.skipif(not _chrome(), reason="ingen headless Chrome")
def test_mstrip_tooltip_stays_inside_own_card_390(tmp_path):
    """UxBot 19:44: tooltip under ⓘ, inni samme markedskort, dekker ikke tekst i et annet kort."""
    pw = pytest.importorskip("playwright.sync_api")
    from signaltool import site as S
    snap = r4_snap()
    f = tmp_path / "ov.html"
    f.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))
    js = """() => {
      const cards = [...document.querySelectorAll('.ms-f')];
      const box = e => { const b = e.getBoundingClientRect(); return {l:+b.left.toFixed(1), r:+b.right.toFixed(1), t:+b.top.toFixed(1), bot:+b.bottom.toFixed(1)}; };
      const hits = [];
      cards.forEach((c, i) => {
        document.querySelectorAll('.ms-f .ri').forEach(b => b.setAttribute('aria-expanded', 'false'));
        c.querySelector('.ri').click();
        const tip = c.querySelector('.tip');
        const cs = getComputedStyle(tip);
        const tb = box(tip), cb = box(c);
        const inside = tb.l >= cb.l - 0.5 && tb.r <= cb.r + 0.5 && tb.t >= cb.t - 0.5 && tb.bot <= cb.bot + 0.5;
        const others = cards.filter((_, j) => j !== i);
        const cover = [];
        others.forEach(o => {
          const w = document.createTreeWalker(o, NodeFilter.SHOW_TEXT);
          let n;
          while ((n = w.nextNode())) {
            const t = n.textContent.trim(); if (!t) continue;
            const rg = document.createRange(); rg.selectNodeContents(n);
            const b = rg.getBoundingClientRect();
            if (b.width < 0.5 || b.height < 0.5) continue;
            if (!(tb.r <= b.left + 0.5 || b.right <= tb.l + 0.5 || tb.bot <= b.top + 0.5 || b.bottom <= tb.t + 0.5))
              cover.push({card: o.getAttribute('data-sym'), t: t.slice(0, 40)});
          }
        });
        hits.push({sym: c.getAttribute('data-sym'), shown: cs.display !== 'none', inside, cover, tip: tb, card: cb});
      });
      return hits;
    }"""
    with pw.sync_playwright() as p:
        b = _launch(p)
        pg = b.new_page(viewport={"width": 390, "height": 1400})
        pg.goto(f.as_uri())
        res = pg.evaluate(js)
        pg.locator(".mstrip").screenshot(path=str(SHOTS / "mstrip-tips-390.png"))
        pg.close()
        b.close()
    assert len(res) >= 2
    for t in res:
        assert t["shown"] and t["inside"] and t["cover"] == [], t
    (SHOTS / "tips-in-card-390.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
