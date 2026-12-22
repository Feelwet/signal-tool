"""UxBot-spek 22.12 (Feelwet): samlet indikatormeny, volum i hovedgrafen, underpaneler (høyst 2/3), US Q-merker, snudd X-akse-dra,
faste popovere og måleboks uten overlapp. Beregningene kjøres fra den ekte JS-kilden og sjekkes mot en uavhengig Python-utregning."""
from __future__ import annotations

import json
import math
import pickle
import random
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from signaltool import earn_marks as EQ
from signaltool import portfolio_detail as PD
from signaltool import pricechart as PC
from signaltool import testbooks_page as TB

node = pytest.mark.skipif(not shutil.which("node"), reason="node mangler")


def _days(n, end=date(2026, 12, 21)):
    ds, d = [], end
    while len(ds) < n:
        if d.weekday() < 5:
            ds.append(d.isoformat())
        d -= timedelta(days=1)
    return ds[::-1]


def _data(n=320, seed=3):
    r, px, oh, vol = random.Random(seed), 100.0, [], []
    for d in _days(n):
        o = px
        px = round(max(5.0, px * (1 + r.gauss(0.0005, 0.02))), 2)
        oh.append((d, o, round(max(o, px) * 1.01, 2), round(min(o, px) * 0.99, 2), px))
        vol.append((d, float(r.randint(100_000, 900_000))))
    return [(x[0], x[4]) for x in oh], oh, vol


def _html(tk="AAPL", n=320, **kw):
    ser, oh, vol = _data(n)
    a = dict(ohlc=oh, vol=vol, bench=("S&P 500" if "." not in tk else "OSEBX", [(d, 1000 + i) for i, (d, _) in enumerate(ser)]), currency="USD")
    a.update(kw)
    return PC.html(tk, ser, None, "2026-12-22", None, **a)


def _z(h):
    return json.loads(re.search(r'class="pcdata">(.*?)<\/script>', h, re.S).group(1))


def _run(expr, D, Z):
    js = PC.STYLE_JS
    src = js[js.index("/* INDIKATORER:"):js.index("const QI=")]
    r = subprocess.run(["node", "-e", f"const D={json.dumps(D)},Z={json.dumps(Z)},N=D.v.length;{src};console.log(JSON.stringify({expr}))"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-900:]
    return json.loads(r.stdout)


def _eq(a, b):
    assert len(a) == len(b)
    for i, (x, y) in enumerate(zip(a, b)):
        assert (x is None) == (y is None), (i, x, y)
        if x is not None:
            assert math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-7), (i, x, y)


# ---------------------------------------------------------------- uavhengig fasit
def _sma(v, n):
    return [None if i < n - 1 else sum(v[i - n + 1:i + 1]) / n for i in range(len(v))]


def _ema(v, n):
    o = [None] * len(v)
    if len(v) >= n:
        o[n - 1] = sum(v[:n]) / n
        for i in range(n, len(v)):
            o[i] = v[i] * 2 / (n + 1) + o[i - 1] * (1 - 2 / (n + 1))
    return o


def _wilder(x, n):
    o = [None] * len(x)
    o[n - 1] = sum(x[:n]) / n
    for i in range(n, len(x)):
        o[i] = (o[i - 1] * (n - 1) + x[i]) / n
    return o


@node
def test_price_overlays_match_reference():
    ser, oh, vol = _data()
    c, h, l = [x[4] for x in oh], [x[2] for x in oh], [x[3] for x in oh]
    D, Z = {"v": c}, {"pre": []}
    r = _run("{e:emaK(CC,20),s:smaK(CC,50),t:smaK(CC,200),b:bbK(CC,20,2),d:donK(%s,%s,20),d5:donK(%s,%s,55)}" % ((json.dumps(h), json.dumps(l)) * 2), D, Z)
    _eq(r["e"], _ema(c, 20)); _eq(r["s"], _sma(c, 50)); _eq(r["t"], _sma(c, 200))
    m = _sma(c, 20)
    sd = [None if x is None else math.sqrt(sum((q - x) ** 2 for q in c[i - 19:i + 1]) / 20) for i, x in enumerate(m)]
    _eq(r["b"][0], [None if x is None else x + 2 * s for x, s in zip(m, sd)]); _eq(r["b"][1], m)
    _eq(r["b"][2], [None if x is None else x - 2 * s for x, s in zip(m, sd)])
    for k, n in (("d", 20), ("d5", 55)):
        _eq(r[k][0], [None if i < n - 1 else max(h[i - n + 1:i + 1]) for i in range(len(h))])
        _eq(r[k][1], [None if i < n - 1 else min(l[i - n + 1:i + 1]) for i in range(len(l))])


@node
def test_oscillators_match_reference():
    ser, oh, _ = _data()
    c, h, l = [x[4] for x in oh], [x[2] for x in oh], [x[3] for x in oh]
    r = _run("{r:rsiK(CC,14),m:macdK(CC),a:atrK(%s,%s,D.v,14)}" % (json.dumps(h), json.dumps(l)), {"v": c}, {"pre": []})
    ch = [b - a for a, b in zip(c, c[1:])]
    g, w = _wilder([max(x, 0) for x in ch], 14), _wilder([max(-x, 0) for x in ch], 14)
    _eq(r["r"], [None] + [None if a is None else 100 - 100 / (1 + a / b) for a, b in zip(g, w)])
    assert all(0 <= x <= 100 for x in r["r"] if x is not None)
    a, b = _ema(c, 12), _ema(c, 26)
    m = [None if y is None else x - y for x, y in zip(a, b)]
    s = [None] * 25 + _ema(m[25:], 9)
    _eq(r["m"][0], m); _eq(r["m"][1], s); _eq(r["m"][2], [None if y is None else x - y for x, y in zip(m, s)])
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    _eq(r["a"], _wilder(tr, 14))
    # konstant kurs: ingen deling på null
    assert _run("rsiK(CC,14)", {"v": [5] * 30}, {"pre": []})[-1] == 50


@node
def test_volume_vwap_and_relative_strength():
    ser, oh, vol = _data(60)
    c, v = [x[4] for x in oh], [x[1] for x in vol]
    v[40] = None; v[41] = 0
    tp = [(x[2] + x[3] + x[4]) / 3 for x in oh]
    b = [1000 + i for i in range(60)]; b[31] = None
    r = _run("{m:vmK(%s,20),w:vwK(%s,%s,25),s:rsK(D.v,%s,30,59)}" % tuple(json.dumps(x) for x in (v, tp, v, b)), {"v": c}, {"pre": []})
    ex = [None if i < 19 else (lambda q: sum(q) / len(q))([x for x in v[i - 19:i + 1] if x]) for i in range(60)]
    _eq(r["m"], ex)
    assert _run("vmK(%s,20)" % json.dumps([None] * 5 + [1] * 15), {"v": [1]}, {"pre": []})[-1] is None      # under 16 av 20: ingen linje
    assert r["w"][24] is None and math.isclose(r["w"][25], tp[25])
    ok = [i for i in range(25, 60) if v[i]]
    assert math.isclose(r["w"][59], sum(tp[i] * v[i] for i in ok) / sum(v[i] for i in ok))
    assert r["s"][30] == 100 and r["s"][31] is None and r["s"][29] is None
    assert math.isclose(r["s"][59], c[59] / b[59] / (c[30] / b[30]) * 100)
    js = PC.STYLE_JS
    assert 'v>0&&m[i]?v/m[i]:null' in js and "if(v>=2)" in js and "240-v/mx*43.2" in js and 'opacity="0.28"' in js   # RVOL, 18 % volumfelt


@node
def test_missing_days_are_skipped_not_filled_and_warmup_used():
    v = [float(i) for i in range(30)]; v[10] = None
    o = _run("bk(smaK(CC,5),CI,PR.length)", {"v": v}, {"pre": [-4.0, -3.0, -2.0, -1.0]})
    assert o[0] == -2.0 and o[10] is None and o[11] == (6 + 7 + 8 + 9 + 11) / 5


@node
def test_fifo_two_and_three_panels():
    sp = '["rvol","obv","rsi","macd","atr","rs"]'
    f = lambda on, mx: _run(f"fifo({json.dumps(on)},{sp},{mx})", {"v": [1]}, {"pre": []})
    assert f(["vol", "obv", "sma50", "rsi", "atr"], 2) == ["vol", "sma50", "rsi", "atr"]
    assert f(["obv", "rsi", "atr"], 3) == ["obv", "rsi", "atr"]
    assert f(["obv", "rsi", "atr", "rs"], 3) == ["rsi", "atr", "rs"]
    assert f(["vol", "sma50", "q"], 2) == ["vol", "sma50", "q"]
    assert "spMax=()=>fsOn()?3:2" in PC.STYLE_JS


# ---------------------------------------------------------------- data, standardvalg og ordlyd
def test_defaults_menu_and_neutral_wording():
    js = PC.STYLE_JS
    assert 'DEF=["vol","sma50","q"]' in js and '"st_chart_ind_v1"' in js and "Maks 2 underpaneler" in js and "Nullstill til standard" in js
    for n in ("EMA 20", "SMA 50", "SMA 200", "Bollinger (20, 2\\u03c3)", "Donchian", "Ankret VWAP", "Volum + 20d snitt", "Relativt volum (RVOL)", "OBV (Volumflyt)",
              "RSI (14)", "MACD (12, 26, 9)", "ATR (14)", "Relativ styrke (vs indeks)", "Kvartalsrapporter (Q)", "Ingen opptaksdato"):
        assert n in js, n
    ind = js[js.index("const KI="):js.index("/* antall X-merker")].lower()
    for w in ("overkjøpt", "oversolgt", "kjøpssignal", "salgssignal", "short", "bullish", "bearish"):
        assert w not in ind
    css = PC.CSS
    for k in ("--ph:360px", "--ph:320px", "--ph:290px", "--ph:260px", "--ph:230px", "--ph:210px", "--fp:75;--sf:25", "--fp:60;--sf:20", "--fp:52;--sf:16", "min-height:80px"):
        assert k in css, k
    assert min(float(x) for x in re.findall(r"font-size:([\d.]+)px", css) if float(x)) >= 12
    h = _html()
    assert 'class="pcin' not in h and "pcin-" not in h


def test_view_json_new_fields():
    ser, oh, vol = _data()
    z = _z(_html(first_entry_date=ser[100][0]))
    assert z["anc"] == 100 and len(z["vo"]) == len(z["bm"]) == 320 and z["vo"][-1] == vol[-1][1] and z["bn"] == "S&P 500"
    assert _z(_html(first_entry_date="2010-01-04"))["anc"] is None and _z(_html())["anc"] is None      # aldri flyttet anker
    z0 = _z(_html(vol=[], bench=None))
    assert z0["vo"] is None and z0["bm"] is None


# ---------------------------------------------------------------- Q-merker
def _earn(tmp_path, tk):
    ix = pd.DatetimeIndex(["2027-01-28 16:00", "2026-10-29 16:00", "2026-07-30 08:00"]).tz_localize("America/New_York")
    df = pd.DataFrame({"EPS Estimate": [2.0, 1.7, 1.4], "Reported EPS": [None, 1.8, 1.5], "Surprise(%)": [None, 5.0, 4.0]}, index=ix)
    (tmp_path / f"{tk}.pkl").write_bytes(pickle.dumps((df, datetime(2026, 12, 1))))


def test_q_marks_us_only(tmp_path):
    for t in ("AAPL", "DFENS.OL"):
        _earn(tmp_path, t)
    no = tmp_path / "x.pkl"
    ev = EQ.load("AAPL", earn=tmp_path, events=no)
    assert ev == [("2026-07-30", "Kvartalsrapport 30.07.2026 · før børsåpning · Kilde: Yahoo Finance"),
                  ("2026-10-29", "Kvartalsrapport 29.10.2026 · etter børsslutt · Kilde: Yahoo Finance")]       # planlagt rapport er ikke med
    assert EQ.load("DFENS.OL", earn=tmp_path, events=no) == [] and EQ.load("MISSING", earn=tmp_path, events=no) == []
    z = _z(_html(q_events=ev + [("2027-01-28", "fremtid")]))
    ds = _days(320)
    assert z["us"] is True and [q[0] for q in z["q"]] == [ds.index("2026-07-30"), ds.index("2026-10-29")]
    zo = _z(_html("DFENS.OL", q_events=ev))                    # .OL får ingen Q selv om kalleren sender data
    assert zo["us"] is False and zo["q"] == []
    js = PC.STYLE_JS
    assert 'if(ac("q")&&b-a<=275)' in js and ".pcd-active .pcq" in PC.CSS and "Kun amerikanske aksjer" in js


def test_site_passes_q_events_for_all_three_page_types():
    import inspect
    from signaltool import site as S
    assert inspect.getsource(S).count("q_events=EQ.load(") == 3


# ---------------------------------------------------------------- backlog-fikser
def test_backlog_fixes_in_source():
    assert "zx(v,Math.exp(dx/200))" in PC.STYLE_JS                                    # dra høyre = zoom ut
    assert "Tp=up&&y0>=48?y0-ph-6:y0+bh+6" in PC.DRAW_JS and 'toggle("pcd-meas",!!meas)' in PC.DRAW_JS
    assert ".pcd-meas .pcctip{display:none!important}" in PC.CSS
    assert ".pcpopf{position:fixed" in PC.CSS and ".pcim{position:fixed;z-index:9600" in PC.CSS and "document.body.appendChild(pB)" in PC.STYLE_JS


def test_result_rules_match_detail_pages():
    t = " ".join(TB.result_rules())
    assert f"under {PD.MIN_DAYS_FALL} handelsdager" in t and f"fra {PD.MIN_CLOSED_KPI} lukkede handler" in t and f"minst {TB.MIN_CLOSED} lukkede handler" in t
    from signaltool import portfolio_page as PP
    assert all(x in PP.RULES_TEXT for x in TB.result_rules()) and not any("vises først" in x for x in PP.RULES_TEXT)
    for b in ("signal_stoploss_v1", "hoy_risiko_v1", "kontroll_tilfeldig_v1", "hypotese1_v1"):
        it = TB.rules_items(b, "2026-10-01")
        assert all(x in it for x in TB.result_rules()) and not any("vises først fra 30" in x or "Resultat vises fra 30" in x for x in it)


# ---------------------------------------------------------------- nettleser
@pytest.fixture(scope="module")
def browser():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as ex:
            pytest.skip(f"chromium mangler: {ex}")
        yield b
        b.close()


@pytest.fixture(params=[False, True], ids=["pc1280", "mobil390"])
def pg(browser, request):
    m = request.param
    ctx = browser.new_context(viewport={"width": 390, "height": 844} if m else {"width": 1280, "height": 800}, is_mobile=m, has_touch=m)
    p = ctx.new_page()
    p.mob, p.errs = m, []
    p.on("pageerror", lambda e: p.errs.append(str(e)))
    ds = _days(320)
    h = _html(q_events=[(ds[-30], "Kvartalsrapport test")], first_entry_date=ds[200], vol=[(d, 9e7 + i * 1e6) for i, d in enumerate(ds)])
    p.set_default_timeout(5000)
    p.route("http://t.local/", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body='<!doctype html><meta name="viewport" content="width=device-width"><style>*{box-sizing:border-box}body{margin:0}.tip{display:none}'
            + PC.CSS + "</style><main>" + h + '<div style="height:1500px"></div></main>'))
    p.goto("http://t.local/")
    yield p
    assert p.errs == []
    ctx.close()


VIS = "[...document.querySelectorAll('.pcp')].find(x=>!x.hidden)"


def _hs(p):
    return p.evaluate(f"()=>{{const P={VIS};return [P.querySelector('.pcarea').clientHeight,...[...P.querySelectorAll('.pcsp.on')].map(e=>16+e.querySelector('.pcsp-a').clientHeight)]}}")


def _on(p, *ks):
    p.locator(".pctog-ind").click()
    for k in ks:
        p.locator(f'.pcim-b[data-k="{k}"]').click()
    if p.mob:
        p.locator(".pcim-ok").click()
    else:
        p.keyboard.press("Escape")
    assert p.locator(".pcim").count() == 0


def _panels(p):
    return p.evaluate(f"()=>[...{VIS}.querySelectorAll('.pcsp.on')].map(e=>e.dataset.k)")


def test_defaults_heights_fifo_and_persistence(pg):
    n = lambda: pg.locator(".pcib-n").inner_text()
    assert n() == "3" and _panels(pg) == [] and _hs(pg) == ([260] if pg.mob else [360])
    assert pg.locator(".pcis-i").evaluate_all("e=>e.map(x=>x.dataset.k)")[:2] == ["sma50", "vol"]
    assert pg.locator(".pcq").first.count() == 1
    _on(pg, "rsi")
    assert _hs(pg) == ([230, 84] if pg.mob else [320, 100])
    _on(pg, "obv")
    assert _panels(pg) == ["obv", "rsi"] and _hs(pg) == ([210, 76, 76] if pg.mob else [290, 90, 90])
    _on(pg, "atr")                                                    # eldste (RSI) ut
    assert _panels(pg) == ["obv", "atr"] and n() == "5"
    x = pg.evaluate(f"()=>[...{VIS}.querySelectorAll('.pcsp.on .pcsp-x,.pcgrid>.pcx')].map(e=>getComputedStyle(e).visibility)")
    assert x.count("visible") == 1 and x[-1] == "visible"             # bare nederste panel viser datoer
    pg.reload()
    assert _panels(pg) == ["obv", "atr"]
    pg.locator('.pcsp.on .pcoff[data-off="atr"]').first.click()
    assert _panels(pg) == ["obv"]
    pg.locator(".pctog-ind").click(); pg.locator(".pcim-rs").click()
    assert n() == "3" and _panels(pg) == []


def test_menu_geometry_and_fullscreen_three_panels(pg):
    _on(pg, "rsi", "macd")
    pg.locator(".pcfs-b").click()
    _on(pg, "obv")
    assert _panels(pg) == ["obv", "rsi", "macd"]
    a, *s = _hs(pg)
    assert all(q >= 80 for q in s) and abs(a / (a + sum(s)) - 0.52) < 0.02
    pg.locator(".pctog-ind").click()
    r = pg.evaluate("()=>{const e=document.querySelector('.pcim'),r=e.getBoundingClientRect(),s=getComputedStyle(e);return [r.left,r.right,r.bottom,r.width,r.height,s.position,s.zIndex,e.parentNode===document.body,Math.min(...[...e.querySelectorAll('.pcim-b')].map(b=>b.offsetHeight))]}")
    assert r[5:8] == ["fixed", "9600", True]
    if pg.mob:
        assert r[0] == 0 and r[3] == 390 and abs(r[2] - 844) < 1 and r[4] <= 844 * 0.72 + 1 and r[8] >= 44
    else:
        assert r[0] >= 12 and r[1] <= 1268 and r[2] <= 788 and r[3] == 300 and r[4] <= 440
    pg.keyboard.press("Escape")
    assert pg.evaluate("()=>document.getElementById('kursgraf').classList.contains('pc-fs')")
    pg.keyboard.press("Escape")
    assert _panels(pg) == ["obv", "macd"]                             # tilbake til to: RSI var eldst


def test_popovers_fixed_and_clamped(pg):
    _on(pg, "obv", "rs")
    for sel in (".pcobv .pcsp-i", '.pcsp[data-k="rs"] .pcsp-i', ".pcq"):
        e = pg.locator(f".pcp:not([hidden]) {sel}").first
        e.scroll_into_view_if_needed(); pg.wait_for_timeout(120)
        e.tap() if pg.mob else e.click()
        r = pg.evaluate("()=>{const e=document.querySelector('.pcpopf'),r=e.getBoundingClientRect();return [getComputedStyle(e).position,e.parentNode===document.body,r.left,r.right,r.top,r.bottom,innerWidth,innerHeight]}")
        assert r[0] == "fixed" and r[1] and r[2] >= 12 and r[3] <= r[6] - 12 and r[4] >= 12 and r[5] <= r[7] - 12, (sel, r)
        pg.keyboard.press("Escape")
        assert pg.locator(".pcpopf").count() == 0


def test_obv_draw_works_and_axis_labels_not_clipped(pg):
    _on(pg, "obv")
    pg.locator('[data-tool="hline"]').click()
    b = pg.locator(".pcp:not([hidden]) .pcobv-a").bounding_box()
    pg.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    assert pg.locator(".pcp:not([hidden]) .pcdraw-o .pcd-hl").count() == 1
    bad = pg.evaluate(f"()=>[...{VIS}.querySelectorAll('.pcsp.on .pcsp-y .pcy-tk')].filter(e=>e.getBoundingClientRect().left<e.parentNode.getBoundingClientRect().left).map(e=>e.textContent)")
    assert bad == []


def test_measure_hides_ohlc_and_pill_flips_below(pg):
    pg.locator('[data-tool="measure"]').click()
    b = pg.locator(".pcp:not([hidden]) .pcarea").first.bounding_box()
    x, y = b["x"], b["y"]
    pg.mouse.click(x + 60, y + 110); pg.wait_for_timeout(80); pg.mouse.click(x + 200, y + 14); pg.wait_for_timeout(80)
    r = pg.evaluate(f"()=>{{const P={VIS},q=s=>P.querySelector(s).getBoundingClientRect(),t=P.querySelector('.pcctip');return [q('.pcd-mbox').bottom,q('.pcd-mpill').top,t.offsetWidth]}}")
    assert r[1] >= r[0] and r[2] == 0
