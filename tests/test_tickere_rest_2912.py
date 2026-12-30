"""UxBot 29.12: landskoder, kursvarsel og lavdatamerke på Tickere PC. Bare faste testdata."""
import shutil
import pytest

from signaltool import bors as B, datacov as DC, names as NM, rowfresh as RF, site as S, site_risk as RK

CODES = [
    ("BA.L", "UK", "Storbritannia"), ("AAA.ST", "SE", "Sverige"), ("AAA.CO", "DK", "Danmark"),
    ("AAA.DE", "DE", "Tyskland"), ("AAA.HE", "FI", "Finland"), ("AAA.PA", "FR", "Frankrike"),
    ("AAA.MI", "IT", "Italia"), ("AAA.AS", "NL", "Nederland"), ("AAA.TO", "CA", "Canada"),
    ("AAA.AX", "AU", "Australia"), ("AAA.KS", "KR", "Sør-Korea"), ("AAA.T", "JP", "Japan"),
    ("AAA.TW", "TW", "Taiwan"), ("AAA.TWO", "TW", "Taiwan"), ("RBGLY", "USA", "USA"),
]


def entry(t="AAA", **kw):
    e = {"ticker": t, "name": "Fast testnavn ASA", "points": {"theme": 1.2}, "score": 1.5,
         "stats": {"close": 10, "ret_5d": 0.01, "ret_20d": 0.02, "last_date": "2026-12-24"},
         "decision": {}, "_risk": None, "_ret": {"new": False}}
    e.update(kw)
    return e


def test_alle_kjente_land_har_kode():
    assert set(B.EXCHANGE.values()) - {"Oslo"} <= set(B.CODES)


@pytest.mark.parametrize("t,code,full", CODES)
def test_landskode_i_begge_radtyper(t, code, full):
    tit = "Storbritannia" if code == "UK" else full
    for h in (S.ticker_row(entry(t)), S.exited_ticker_row(t, {"rounds": 1})):
        cell = h.split('<td class="n6-tk">')[1].split("</td>")[0]
        if code == "USA":
            assert 'class="tk-ex"' in cell and ">USA</span>" in cell
        else:
            assert f'class="tk-ex ex-desktop" title="{tit}">{code}</span>' in cell
            assert f'class="tk1-country">{full}</span>' in NM.header(t, "Fast testnavn ASA")


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="ingen headless Chrome")
def test_poeng_kursvarsel_og_landskoder_i_nettleser(monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(NM, "_load", lambda: {})
    monkeypatch.setattr(RK, "_PX", {})
    monkeypatch.setattr(DC, "coverage", lambda e: {"etf": False, "have": 1, "of": 7, "missing": []})
    monkeypatch.setattr(RF, "lag", lambda e, now=None: ("2026-12-24", "2026-12-28") if e["ticker"] == "BA.L" else None)
    rows = [
        S.ticker_row(entry("BA.L")),
        S.ticker_row(entry("KOG.OL")),
        S.ticker_row(entry("RBGLY", score=0.0)),
        S.ticker_row(entry("CDLR.OL", unranked=True)),
        S.ticker_row(entry("NONE.OL", score=None)),
        S.ticker_row(entry("NAN.OL", score=float("nan"))),
        S.ticker_row(entry("INF.OL", score=float("inf"))),
        S.exited_ticker_row("RHM.DE", {"rounds": 1}),
    ]
    html = ('<!doctype html><html><head><style>' + S.full_css() + '</style></head><body class="pg-tickere">'
            '<div id="tf-table"><div style="width:986px;max-width:100%"><table class="n6t ur-tab"><tbody>'
            + "".join(rows) + '</tbody></table></div></div></body></html>')
    js = """() => {
      const vis=e=>!!e&&e.getClientRects().length>0;
      const text=e=>{if(!vis(e))return '';const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);let n,a='';
        while(n=w.nextNode()){if(!n.parentElement.closest('a.row-a')&&vis(n.parentElement))a+=n.textContent;}return a.trim();};
      const o={};
      for(const r of document.querySelectorAll('tr.rowlink')){
        const tk=r.querySelector('td.n6-tk'),pt=r.querySelector('td.pt-c'),nm=r.querySelector('td.n6-nm');
        const f=[...r.querySelectorAll('.frs')].filter(vis);
        const low=[...r.querySelectorAll('.lowchip')].filter(vis);
        o[r.dataset.t]={tk:text(tk),tkW:tk.getBoundingClientRect().width,tkSW:tk.scrollWidth,tkCW:tk.clientWidth,
          title:[...tk.querySelectorAll('.tk-ex')].filter(vis).map(x=>x.title),ws:getComputedStyle(tk).whiteSpace,
          pt:text(pt),sg:text(r.querySelector('td.sg-c')),flag:text(r.querySelector('td.n6-fl')),h:r.getBoundingClientRect().height,
          dash:[...pt.querySelectorAll('.pt-none')].filter(vis).map(x=>[getComputedStyle(x).color,getComputedStyle(x).textAlign]),
          frs:f.map(x=>{const c=getComputedStyle(x);return {parent:x.parentElement.className,text:x.textContent,pos:c.position,bg:c.backgroundColor,fs:c.fontSize,color:c.color,
             below:x.getBoundingClientRect().top>=nm.querySelector('.nm').getBoundingClientRect().bottom-1};}),
          low:low.map(x=>{const c=getComputedStyle(x);return {parent:x.parentElement.className,text:x.textContent,fs:c.fontSize,h:x.getBoundingClientRect().height,clamp:c.webkitLineClamp,sh:x.scrollHeight,ch:x.clientHeight};})};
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
    import re
    for w in (1280, 1366):
        d = out[w]
        for t, x in d.items():
            assert re.fullmatch(r"[+−-]?[0-9]+(?:[.,][0-9]+)?|–", x["pt"]), (t, x)
            assert x["h"] <= 56, (t, x)
        assert d["BA.L"]["tk"] == "BA.L · UK"
        assert d["BA.L"]["title"] == ["Storbritannia"]
        assert d["BA.L"]["tkW"] == 84 and d["BA.L"]["ws"] == "nowrap"
        assert d["BA.L"]["tkSW"] <= d["BA.L"]["tkCW"]
        assert d["RHM.DE"]["tk"] == "DE"   # UxBot 30.12 r2: RHM.DE uten navn -> tickeren bare i navnekolonnen
        assert d["KOG.OL"]["tk"] == "KOG.OL"
        assert d["RBGLY"]["tk"] == "RBGLY · USA" and d["RBGLY"]["pt"].startswith("0.00")
        for t in ("CDLR.OL", "NONE.OL", "NAN.OL", "INF.OL"):
            assert d[t]["pt"] == "–"
            assert d[t]["dash"] == [["rgb(148, 163, 184)", "right"]]
        f = d["BA.L"]["frs"]
        assert len(f) == 1 and f[0]["parent"] == "n6-nm" and f[0]["text"] == "⚠ Kurs 24.12"
        assert f[0]["pos"] == "static" and f[0]["bg"] == "rgba(0, 0, 0, 0)"
        assert f[0]["fs"] == "12px" and f[0]["color"] == "rgb(245, 158, 11)" and f[0]["below"]
        assert d["BA.L"]["flag"] == ""
        low = d["CDLR.OL"]["low"]
        assert len(low) == 1 and low[0]["parent"] == "sg-c"
        # UxBot 29.12 + AnalBot CLEAR: har raden hovedsignal, vises kortformen «for lite data» på linje 2.
        assert low[0]["text"] == "for lite data"
        assert low[0]["fs"] == "12px" and low[0]["h"] <= 24
        assert low[0]["sh"] <= low[0]["ch"] + 1
    m = out[390]
    assert m["BA.L"]["tk"] == "BA.L · Storbritannia"
    assert [x["parent"] for x in m["BA.L"]["frs"]] == ["n6-fl"]
    assert not m["CDLR.OL"]["dash"]
