"""UxBot 29.12 + AnalBot CLEAR: hovedsignal og kortform «for lite data» på Tickere PC. Bare faste testdata."""
import re
import shutil

import pytest

from signaltool import datacov as DC, names as NM, site as S, site_risk as RK


def entry(**kw):
    e = {"ticker": "CDLR.OL", "name": "Cadeler plc", "points": {"ose_contracts": 1.0}, "score": 1.5,
         "stats": {"close": 10, "ret_5d": 0.01, "ret_20d": 0.02}, "decision": {}, "_risk": None,
         "_ret": {"new": False}, "unranked": True}
    e.update(kw)
    return e


def _sg(h):
    return re.search(r'<td class="sg-c">(.*?)</td>', h).group(1)


def test_begge_gir_signal_og_kortform_med_lang_title():
    sg = _sg(S.ticker_row(entry()))
    assert 'class="sg-old sg-keep"' in sg and "Kontrakter (Newsweb)" in sg
    assert '<span class="lowchip low-short" title="Registrert hendelse · for lite data">for lite data</span>' in sg
    assert sg.index("Kontrakter (Newsweb)") < sg.index(">for lite data<")


def test_uten_hovedsignal_beholder_lang_pille():
    sg = _sg(S.ticker_row(entry(points={})))
    assert "low-short" not in sg and "sg-keep" not in sg
    assert "Registrert hendelse · for lite data" in sg


def test_tickerside_beholder_lang_tekst(monkeypatch):
    monkeypatch.setattr(DC, "coverage", lambda e: {"etf": False, "have": 1, "of": 7, "missing": []})
    assert "Registrert hendelse · for lite data (1/7)" in DC.low_chip(entry())


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="ingen headless Chrome")
def test_pc_viser_signal_og_kortform_synlig(monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(NM, "_load", lambda: {})
    monkeypatch.setattr(RK, "_PX", {})
    monkeypatch.setattr(DC, "coverage", lambda e: {"etf": False, "have": 1, "of": 7, "missing": []})
    rows = S.ticker_row(entry()) + S.ticker_row(entry(ticker="NOSIG.OL", points={}))
    html = ('<!doctype html><html><head><style>' + S.full_css() + '</style></head><body class="pg-tickere">'
            '<div id="tf-table"><div style="width:986px;max-width:100%"><table class="n6t ur-tab"><tbody>'
            + rows + '</tbody></table></div></div></body></html>')
    js = """() => {
      const vis=e=>!!e&&e.getClientRects().length>0;
      const text=e=>{if(!vis(e))return '';const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);let n,a='';
        while(n=w.nextNode()){if(!n.parentElement.closest('a.row-a')&&vis(n.parentElement))a+=n.textContent;}return a.replace(/\\s+/g,' ').trim();};
      const o={sw:document.documentElement.scrollWidth};
      for(const r of document.querySelectorAll('tr.rowlink')){
        const sg=r.querySelector('td.sg-c');
        const l1=sg.querySelector('.sg-l1');
        const pills=[...sg.querySelectorAll('.lowchip')].filter(vis).map(x=>{
          const c=getComputedStyle(x), q=x.getBoundingClientRect(), cell=sg.getBoundingClientRect();
          return {text:x.textContent, title:x.getAttribute('title'), fs:c.fontSize, ws:c.whiteSpace, to:c.textOverflow,
                  full:x.scrollWidth<=x.clientWidth+1 && q.right<=cell.right+0.5,
                  below: !l1 || !vis(l1) || q.top>=l1.getBoundingClientRect().bottom-1};
        });
        o[r.dataset.t]={h:r.getBoundingClientRect().height, sg:text(sg),
          l1:l1&&vis(l1)?{text:text(l1),ws:getComputedStyle(l1).whiteSpace,to:getComputedStyle(l1).textOverflow,h:l1.getBoundingClientRect().height}:null,
          pills};
      }
      return o;
    }"""
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        try:
            out = {}
            for w in (1280, 1366, 390):
                pg = b.new_page(viewport={"width": w, "height": 900})
                pg.set_content(html)
                pg.evaluate("()=>document.querySelectorAll('tr[hidden]').forEach(r=>r.hidden=false)")
                out[w] = pg.evaluate(js)
                pg.close()
        finally:
            b.close()
    for w in (1280, 1366):
        d = out[w]
        both = d["CDLR.OL"]
        assert both["h"] <= 48.5, both
        assert both["l1"] and "Kontrakter (Newsweb)" in both["l1"]["text"]
        assert both["l1"]["ws"] == "nowrap" and both["l1"]["to"] == "ellipsis" and both["l1"]["h"] <= 19
        assert len(both["pills"]) == 1
        pill = both["pills"][0]
        assert pill["text"] == "for lite data" and pill["title"] == "Registrert hendelse · for lite data"
        assert pill["fs"] == "12px" and pill["ws"] == "nowrap" and pill["to"] != "ellipsis"
        assert pill["full"] and pill["below"], pill
        assert "for lite data" in both["sg"]
        none = d["NOSIG.OL"]
        assert len(none["pills"]) == 1 and none["pills"][0]["text"].startswith("Registrert hendelse · for lite data")
        assert d["sw"] == w


MOB_JS = """() => {
  const vis=e=>!!e&&e.getClientRects().length>0;
  const o={sw:document.documentElement.scrollWidth, rows:{}, small:[]};
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    if(![...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())) continue;
    const fs=parseFloat(getComputedStyle(el).fontSize);
    if(fs<12 && fs>0) o.small.push([el.className, el.textContent.trim().slice(0,40), fs]);
  }
  for(const r of document.querySelectorAll('tr.rowlink')){
    const sg=r.querySelector('td.sg-c'), l1=sg.querySelector('.sg-l1'), pt=r.querySelector('td.pt-c');
    const pills=[...r.querySelectorAll('.lowchip')].filter(vis).map(x=>{
      const c=getComputedStyle(x), q=x.getBoundingClientRect();
      return {text:x.textContent, title:x.getAttribute('title'), parent:x.parentElement.className, fs:c.fontSize, ws:c.whiteSpace,
              to:c.textOverflow, pos:c.position, full:x.scrollWidth<=x.clientWidth+1,
              below: !l1 || !vis(l1) || q.top>=l1.getBoundingClientRect().bottom-1};
    });
    const star=r.querySelector('.mstar'), sq=star&&vis(star)?star.getBoundingClientRect():null;
    o.rows[r.dataset.t]={h:r.getBoundingClientRect().height, sgW:sg.getBoundingClientRect().width,
      l2W:(r.querySelector('td.n6-l2')||sg).getBoundingClientRect().width,
      l1:l1&&vis(l1)?{ws:getComputedStyle(l1).whiteSpace,to:getComputedStyle(l1).textOverflow,h:l1.getBoundingClientRect().height}:null,
      ptVis:vis(pt), pills, star:sq?[sq.width,sq.height]:null};
  }
  return o;
}"""


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="ingen headless Chrome")
def test_mobil_390_signal_full_bredde_og_kortform_paa_linje_2(monkeypatch):
    """UxBot 29.12: Tickere mobil 390 px – hovedsignal linje 1 full bredde, «for lite data» linje 2. Bare faste testdata."""
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(NM, "_load", lambda: {})
    monkeypatch.setattr(RK, "_PX", {})
    monkeypatch.setattr(DC, "coverage", lambda e: {"etf": False, "have": 1, "of": 7, "missing": []})
    rows = (S.ticker_row(entry()) + S.ticker_row(entry(ticker="NOSIG.OL", points={}))
            + S.ticker_row(entry(ticker="AAA.OL", unranked=False, score=3.0)))
    html = ('<!doctype html><html><head><meta name="viewport" content="width=device-width"><style>' + S.full_css()
            + '</style></head><body class="pg-tickere"><div id="tf-table"><div><table class="n6t ur-tab"><tbody>'
            + rows + '</tbody></table></div></div></body></html>')
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        try:
            pg = b.new_page(viewport={"width": 390, "height": 900})
            pg.set_content(html)
            pg.evaluate("()=>document.querySelectorAll('tr[hidden]').forEach(r=>r.hidden=false)")
            m = pg.evaluate(MOB_JS)
        finally:
            b.close()
    assert m["sw"] == 390
    assert m["small"] == [], m["small"]
    both = m["rows"]["CDLR.OL"]
    assert len(both["pills"]) == 1, both
    pill = both["pills"][0]
    assert pill["text"] == "for lite data" and pill["title"] == "Registrert hendelse · for lite data"
    assert pill["parent"] == "sg-c" and pill["fs"] == "12px" and pill["ws"] == "nowrap"
    assert pill["to"] != "ellipsis" and pill["pos"] == "static" and pill["full"] and pill["below"], pill
    assert both["l1"]["ws"] == "nowrap" and both["l1"]["to"] == "ellipsis" and both["l1"]["h"] <= 20
    assert both["sgW"] >= both["l2W"] - 1, both          # full bredde
    assert not both["ptVis"]
    assert both["h"] > m["rows"]["AAA.OL"]["h"], (both["h"], m["rows"]["AAA.OL"]["h"])   # raden vokser
    for t, x in m["rows"].items():
        for p_ in x["pills"]:
            assert float(p_["fs"][:-2]) >= 12, (t, p_)
        if x["star"]:
            assert x["star"][0] >= 44 and x["star"][1] >= 44, (t, x["star"])
