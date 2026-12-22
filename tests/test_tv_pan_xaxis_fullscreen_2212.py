"""UxBot-spek 22.12 (Feelwet): panorering uten forutgående zoom, X-akse-dra, adaptiv X-akse i fire nivåer,
dobbelttrykk på aksene på mobil og utvidet graf som overlegg i siden."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, timedelta

import pytest

from signaltool import pricechart as PC

node = pytest.mark.skipif(not shutil.which("node"), reason="node mangler")
END = date(2026, 12, 21)


def _days(n, end=END):
    ds, d = [], end
    while len(ds) < n:
        if d.weekday() < 5:
            ds.append(d.isoformat())
        d -= timedelta(days=1)
    return ds[::-1]


def _html(n=1300, **kw):
    ds = _days(n)
    px = [round(100 + (i % 17) - (i % 5) * 0.5 + i * 0.01, 2) for i in range(n)]
    ser = list(zip(ds, px))
    a = dict(ohlc=[(d, c - 0.5, c + 1, c - 1.5, c) for d, c in ser], vol=[(d, 1000.0 + i) for i, d in enumerate(ds)],
             bench=("OSEBX", ser), currency="NOK")
    a.update(kw)
    return PC.html("TST.OL", ser, None, "2026-12-22", None, **a), ser


PCW, MOB, FS = (888, 90, 6, 9), (290, 64, 4, 5), (1134, 95, 8, 12)


def _t(n, spec, ds=None):
    ds = ds or _days(n)
    return PC.x_ticks(ds, lambda i: spec[0] * (6 + i * 588 / (len(ds) - 1)) / 600, *spec)


# ---------------------------------------------------------------- adaptiv X-akse
def test_level_years():
    o = _t(1310, PCW)
    yrs = [t for t in o if t[2]]
    assert [t[1] for t in yrs] == ["2022", "2023", "2024", "2025", "2026"]
    assert {t[1] for t in o if not t[2]} == {"Jul"} and 6 <= len(o) <= 9
    assert [t[1] for t in _t(1310, MOB)] == ["2022", "2023", "2024", "2025", "2026"]


def test_level_months_with_year_at_january():
    assert [t[1] for t in _t(126, PCW)] == ["Jul", "Aug", "Sep", "Okt", "Nov", "Des"]
    o = _t(255, FS)
    assert [t[1] for t in o] == ["2026", "Feb", "Mar", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Des"]
    assert [t[2] for t in o] == [True] + [False] * 11
    assert [t[1] for t in _t(255, MOB)] == ["2026", "Apr", "Jul", "Okt"]


def test_level_months_and_days():
    ds = _days(70)
    o = _t(70, PCW)
    assert [t[1] for t in o if t[2]] == ["Okt", "Nov", "Des"]
    days = [t for t in o if not t[2]]
    assert days and all(t[1] == str(int(ds[t[0]][8:])) for t in days)      # faktisk handelsdag, aldri en dato uten kurs
    ov = _t(0, PCW, _days(60, date(2026, 2, 6)))
    assert "2026" in [t[1] for t in ov if t[2]] and "Jan" not in [t[1] for t in ov]


def test_level_dates():
    ds = _days(22)
    for spec in (PCW, MOB, FS):
        o = _t(22, spec)
        assert all(t[1] == f"{ds[t[0]][8:]}.{ds[t[0]][5:7]}" and not t[2] for t in o) and o[-1][1] == "21.12"
        assert spec[2] <= len(o) <= spec[3]


@pytest.mark.parametrize("spec", [PCW, MOB, FS])
def test_ticks_never_collide_or_leave_axis(spec):
    for n in list(range(11, 260, 3)) + list(range(260, 1261, 50)):
        for off in (0, 40, 300):
            o = _t(0, spec, _days(n, END - timedelta(days=off)))
            assert 2 <= len(o) <= spec[3]
            for a, b in zip(o, o[1:]):
                assert b[0] > a[0] and b[3] - a[3] >= spec[1] * 0.7 - 1e-6
            assert all(0 <= t[3] <= spec[0] for t in o)


@node
def test_js_ticks_equal_python():
    js = PC.STYLE_JS
    src = js[js.index("const MND="):js.index("const mob=", js.index("const MND="))]
    ds = _days(1260)
    cases = [(a, b, *s) for s in (PCW, MOB, FS) for a, b in ((0, 1259), (1008, 1259), (886, 1137), (1134, 1259), (1190, 1259), (1238, 1259), (1249, 1259), (300, 900))]
    p = (f"const ds={json.dumps(ds)},C={json.dumps(cases)};" + src
         + ";console.log(JSON.stringify(C.map(([a,b,w,g,n,m])=>XT(ds,a,b,i=>w*(6+(i-a)*588/(b-a))/600,w,g,n,m).map(t=>[t[0]-a,t[1],t[2]]))))")
    r = subprocess.run(["node", "-e", p], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-800:]
    for (a, b, *s), got in zip(cases, json.loads(r.stdout)):
        assert got == [list(t[:3]) for t in _t(0, tuple(s), ds[a:b + 1])], (a, b, s)


# ---------------------------------------------------------------- invarianter
def test_markup_and_css_invariants():
    h, _ = _html()
    head = h[:h.index("<script>")]
    assert head.count('class="pcfs-b" title="Utvid graf" aria-label="Utvid graf"') == 1
    assert head.index('class="pccmp"') < head.index('class="pcfs-b"') < head.index('class="pcbody"')
    assert "Lukk (Esc)" in head and 'class="pcin' not in h
    assert "requestFullscreen" not in h                     # overlegg i siden, ikke nettleserens fullskjerm
    css = PC.CSS
    assert "inset:12px;z-index:9500" in css and "rgba(4,7,15,0.88)" in css and "blur(4px)" in css and "height:100dvh" in css
    assert min(float(x) for x in re.findall(r"font-size:([\d.]+)px", css)) >= 12
    js = PC.STYLE_JS
    assert "ev.button||!xr" not in js and "lastTapMs<320" in js


# ---------------------------------------------------------------- oppførsel i nettleser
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
    p.mob, p.errs, p.cdp = m, [], ctx.new_cdp_session(p)
    p.on("pageerror", lambda e: p.errs.append(str(e)))
    p.set_content('<!doctype html><meta name="viewport" content="width=device-width"><style>*{box-sizing:border-box}body{margin:0}.tip{display:none}'
                  + PC.CSS + "</style><main>" + _html()[0] + '<div style="height:1500px"></div></main>')
    yield p
    assert p.errs == []
    ctx.close()


VIS = "[...document.querySelectorAll('.pcp')].find(x=>!x.hidden)"
AREA, XAX, YAX = ".pcarea", ".pcgrid:not(.pcplot)>.pcx", ".pcgrid:not(.pcplot)>.pcy"


def _v(p):
    return p.evaluate("()=>{const V=document.getElementById('kursgraf').pcV;return [V.a,V.b,V.lo,V.hi]}")


def _at(p, sel, fx, fy):
    r = p.evaluate(f"s=>{{const r={VIS}.querySelector(s).getBoundingClientRect();return [r.left,r.top,r.width,r.height]}}", sel)
    return r[0] + r[2] * fx, r[1] + r[3] * fy


def _drag(p, sel, fx, fy, dx, dy=0):
    x, y = _at(p, sel, fx, fy)
    if p.mob:
        t = lambda k, *q: p.cdp.send("Input.dispatchTouchEvent", {"type": k, "touchPoints": list(q)})
        t("touchStart", {"x": x, "y": y})
        for i in range(1, 9):
            t("touchMove", {"x": x + dx * i / 8, "y": y + dy * i / 8})
        t("touchEnd")
    else:
        p.mouse.move(x, y); p.mouse.down(); p.mouse.move(x + dx, y + dy, steps=8); p.mouse.up()
    p.wait_for_timeout(120)


def _click(p, sel):
    p.locator(sel).first.click()
    p.wait_for_timeout(60)


@pytest.mark.parametrize("per", ["1M", "6M", "1Å"])
def test_pan_without_zoom(pg, per):
    _click(pg, f'.pcb[data-p="{per}"]')
    a = _v(pg)
    _drag(pg, AREA, 0.3, 0.5, 100)                          # høyre = bakover i tid
    b = _v(pg)
    assert b[0] < a[0] and b[1] < a[1] and abs((b[1] - b[0]) - (a[1] - a[0])) < 1e-6
    for _ in range(4):
        _drag(pg, AREA, 0.95, 0.5, -250)                    # venstre = nyere, høyst 8 % luft
    c = _v(pg)
    assert b[1] < c[1] <= 1259 + max(2, 0.08 * (c[1] - c[0])) + 1e-6


def test_x_axis_drag_anchored_right_and_double_tap(pg):
    a = _v(pg)
    _drag(pg, XAX, 0.4, 0.5, 90)                            # høyre = zoom ut (Feelwet 22.12)
    b = _v(pg)
    assert b[0] < a[0] - 20 and abs(b[1] - a[1]) < 1
    for _ in range(4):
        _drag(pg, XAX, 0.95, 0.5, -250)                     # venstre = zoom inn til 10 barer
    c = _v(pg)
    assert abs(c[1] - b[1]) < 1e-6 and abs((c[1] - c[0]) - 10) < 1e-6
    x, y = _at(pg, XAX, 0.5, 0.5)
    for _ in range(2):
        pg.touchscreen.tap(x, y) if pg.mob else pg.mouse.click(x, y)
    pg.wait_for_timeout(80)
    assert _v(pg)[:2] == a[:2]


def test_y_axis_double_tap_resets(pg):
    a = _v(pg)
    _drag(pg, YAX, 0.5, 0.7, 0, -50)
    assert _v(pg)[2:] != a[2:]
    x, y = _at(pg, YAX, 0.5, 0.6)
    for _ in range(2):
        pg.touchscreen.tap(x, y) if pg.mob else pg.mouse.click(x, y)
    pg.wait_for_timeout(80)
    assert _v(pg) == a


def test_touch_action_follows_tool(pg):
    ta = lambda: pg.evaluate(f"()=>getComputedStyle({VIS}.querySelector('.pcarea')).touchAction")
    assert ta() == "pan-y"
    _click(pg, '[data-tool="trend"]')
    assert ta() == "none"
    a = _v(pg)
    _drag(pg, AREA, 0.3, 0.5, 80)
    assert _v(pg)[:2] == a[:2]                              # ingen panorering mens et verktøy er aktivt


def test_vertical_swipe_scrolls_page(pg):
    if not pg.mob:
        pytest.skip("bare mobil")
    a = _v(pg)
    _drag(pg, AREA, 0.5, 0.9, 0, -150)
    pg.wait_for_timeout(200)
    assert pg.evaluate("scrollY") > 40 and _v(pg) == a


def test_fullscreen_shares_state_and_esc_order(pg):
    fs = lambda: pg.evaluate("()=>document.getElementById('kursgraf').classList.contains('pc-fs')")
    _drag(pg, AREA, 0.3, 0.5, 60)
    a = _v(pg)
    h0 = pg.evaluate(f"()=>{VIS}.querySelector('.pcarea').clientHeight")
    _click(pg, ".pcfs-b")
    assert fs() and _v(pg) == a
    last = PC._fmt_price(_html()[1][-1][1], pill=True)
    assert pg.locator(".pcfs-t").inner_text().replace("\u00a0", " ") == f"TST.OL · {last} NOK"
    assert pg.evaluate("()=>getComputedStyle(document.body).overflow") == "hidden"
    h1 = pg.evaluate(f"()=>{VIS}.querySelector('.pcarea').clientHeight")
    assert h1 > 1.7 * h0 and (pg.mob or abs(h1 - 640) <= 12)
    _click(pg, ".pctog-ind"); _click(pg, '.pcim-b[data-k="obv"]'); pg.keyboard.press("Escape")   # Esc lukker først menyen
    assert fs() and pg.locator(".pcim").count() == 0
    p, o = pg.evaluate(f"()=>[{VIS}.querySelector('.pcarea').clientHeight,{VIS}.querySelector('.pcobv').offsetHeight-{VIS}.querySelector('.pcobv-x').offsetHeight]")
    assert o >= 120 and abs(o / (p + o) - 0.25) < 0.02
    assert pg.evaluate("()=>document.documentElement.scrollWidth<=innerWidth")
    # 1. Esc avbryter tegningen, 2. Esc lukker
    _click(pg, '[data-tool="trend"]')
    x, y = _at(pg, AREA, 0.4, 0.5)
    pg.mouse.click(x, y)
    pg.keyboard.press("Escape")
    assert fs() and pg.locator('[data-tool="cursor"]').get_attribute("aria-pressed") == "true"
    pg.keyboard.press("Escape")
    assert not fs() and _v(pg)[:2] == a[:2]
    assert pg.evaluate("()=>document.querySelectorAll('[inert],.pcfs-bd').length") == 0
    assert pg.evaluate("()=>document.getElementById('kursgraf').classList.contains('obv-on')")
    _click(pg, ".pcfs-b"); _click(pg, ".pcfs-x")
    assert not fs()
    if not pg.mob:
        _click(pg, ".pcfs-b"); pg.mouse.click(4, 400)
        assert not fs()
