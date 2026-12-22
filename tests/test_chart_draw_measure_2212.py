"""UxBot 22.12 — tegne- og måleverktøy på kursgrafen (trendlinje, horisontal linje, mål, lås, slett)."""
from __future__ import annotations

import re
from datetime import date, timedelta

from signaltool import pricechart as PC


def _series(n=300, start=12.0, step=0.05):
    d = date(2025, 8, 4)
    out = []
    for i in range(n):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), round(start + i * step, 2)))
        d += timedelta(days=1)
    return out


def _html(bench=True):
    ser = _series()
    return PC.html("DFENS.OL", ser, None, ser[-1][0], None, bench=("OSEBX", _series(300, 1400, 2)) if bench else None, currency="NOK")


def test_six_tool_buttons_with_labels():
    h = _html()
    tools = re.findall(r'class="pctool pctool-(\w+)" data-tool="(\w+)"', h)
    assert [t for t, _ in tools] == ["cursor", "trend", "hline", "measure", "lock", "delete"]
    for lab in ("Trendlinje (2 punkter)", "Horisontal linje (1 punkt)", "Mål endring og handelsdager", "Lås tegninger"):
        assert f'title="{lab}"' in h and f'aria-label="{lab}"' in h
    assert h.count('<svg class="pcti" width="16" height="16"') == 6
    assert 'stroke-width="1.75"' in h
    assert re.search(r'data-tool="delete"[^>]*disabled', h)


def test_toolbar_order_periods_sep_tools_then_toggles():
    h = _html()
    # TradingView-layout 22.12: oppløsning | stil | brytere øverst, verktøysøyle ved grafen, periode i bunnlinja
    i_r, i_s, i_g, i_t, i_p = (h.index(x) for x in ('class="pcres"', 'class="pcsep"', 'class="pctogs"', 'class="pctools"', 'class="pcbs"'))
    assert i_r < i_s < i_g < i_t < i_p
    assert '<div class="pchint" hidden></div>' in h


def test_overlay_per_pane_and_storage_key_and_clip():
    h = _html()
    assert h.count('<svg class="pcdraw"') == len(PC.PERIODS)
    assert "st_chart_drawings_v1_" in PC.DRAW_JS and 'data-tk="DFENS.OL"' in h
    assert "clipPath" in PC.DRAW_JS and "clip-path" in PC.DRAW_JS
    assert "locked" in PC.DRAW_JS and "items" in PC.DRAW_JS
    assert "localStorage.setItem" in PC.DRAW_JS


def test_no_window_confirm_inline_popover_and_real_minus():
    h = _html()
    assert "confirm(" not in h
    assert 'class="pcdelpop"' in h and "Tøm alle (" in h and ">Tøm</button>" in h and ">Avbryt</button>" in h
    assert "\\u2212" in PC.DRAW_JS or "\u2212" in PC.DRAW_JS
    assert "handelsdager" in PC.DRAW_JS
    for t in ("Klikk start- og sluttpunkt", "Trykk start- og sluttpunkt", "Klikk kursnivå i grafen", "Dra eller klikk 2 punkter for å måle"):
        assert t in PC.DRAW_JS


def test_css_desktop_and_mobile_rules():
    css = PC.CSS
    assert ".pctool{" in css and "height:32px;width:32px;min-width:32px" in css and "border-radius:6px" in css
    assert "background:rgba(59,130,246,0.22);border-color:#3b82f6;color:#93c5fd" in css
    assert "background:rgba(245,158,11,0.18);border-color:#f59e0b;color:#fcd34d" in css
    assert ".pctool:disabled{opacity:.35" in css
    mob = css[css.rindex("@media(max-width:767px)"):]
    assert "min-width:44px;min-height:44px" in mob and "width:18px;height:18px" in mob
    assert "gap:6px;overflow-x:auto;padding:4px 0" in mob
    assert "#16a34a" in css and "#dc2626" in css and "0 4px 12px rgba(0,0,0,0.45)" in css
    assert "#0284c7" in css


def test_colors_in_js_and_touch_action_only_when_active():
    js = PC.DRAW_JS
    for col in ("#f59e0b", "#38bdf8", "rgba(34,197,94,0.16)", "rgba(239,68,68,0.16)", '"4 4"', '"5 3"'):
        assert col in js
    assert 'touchAction=act?"none":""' in js


def test_without_bench_still_renders_tools():
    h = _html(bench=False)
    assert h.count('<svg class="pcdraw"') == len(PC.PERIODS) and 'class="pctools"' in h


def test_touch_fixes_uxbot_2212():
    css, js = PC.CSS, PC.DRAW_JS
    assert ".pcd-mpill{" in css and css.split(".pcd-mpill{")[1].split("}")[0].endswith("pointer-events:none")
    assert "pointer-events:auto}" in css.split(".pcd-mx{")[1].split("\n")[0]
    assert ".pcd-active .pcpb" in css and "pointer-events:none}" in css.split(".pcd-active .pcpb")[1].split("\n")[0]
    assert "Trykk 2 punkter for å måle" in js and "Dra eller klikk 2 punkter for å måle" in js
    assert "Date.now()-mT>450" in js and "if(Date.now()-mT<450)return;meas=null" in js
