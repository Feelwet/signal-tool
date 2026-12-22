"""UxBot-spek 22.12 (Feelwet-godkjent, AnalBot-krav): TradingView-layout, D/U/M-oppløsning, OBV-tegning, akse-zoom,
graf kuttet til siste bekreftede sluttkurs og «– (samme dag)» på lukkede 0-dagersrunder."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone

import pytest

from signaltool import closedbars as CB
from signaltool import posisjon as POS
from signaltool import pricechart as PC
from signaltool import ticker_detail as TD

node = pytest.mark.skipif(not shutil.which("node"), reason="node mangler")


def _data(n=1300, end=date(2026, 12, 21)):
    ds, d = [], end
    while len(ds) < n:
        if d.weekday() < 5:
            ds.append(d.isoformat())
        d -= timedelta(days=1)
    ds.reverse()
    ser, oh, vol = [], [], []
    for i, x in enumerate(ds):
        c = round(100.0 + (i % 17) - (i % 5) * 0.5, 2)
        ser.append((x, c)); oh.append((x, c - 0.5, c + 1.0, c - 1.5, c)); vol.append((x, 1000.0 + i))
    return ser, oh, vol


def _html(**kw):
    ser, oh, vol = _data()
    a = dict(ohlc=oh, vol=vol, bench=("OSEBX", ser), currency="NOK"); a.update(kw)
    return PC.html("TST.OL", ser, None, "2026-12-22", None, **a)


def _head(h):
    return h[:h.index("<script>")]


# ---------------------------------------------------------------- 1. lysestaker som standard
def test_candle_default_with_line_fallback():
    assert PC.DEFAULT_STYLE == "candle" and PC.DEFAULT == "6M"
    h = _head(_html())
    assert 'class="card pc nofold cdl-on"' in h
    assert re.search(r'data-s="candle" aria-pressed="true"', h) and re.search(r'data-s="line" aria-pressed="false"', h)
    h0 = _head(_html(ohlc=[]))
    assert "cdl-on" not in h0 and re.search(r'data-s="line" aria-pressed="true"', h0)
    assert 'g(KS)==="line"||!hasC)?"line":"candle"' in PC.STYLE_JS
    assert "Lysestaker er av i sammenligningsmodus" in PC.STYLE_JS


# ---------------------------------------------------------------- 2. layout
def test_layout_order_and_css():
    h = _head(_html())
    ix = [h.index(x) for x in ('class="pcres"', 'class="pcsty"', "pctog-ind", 'class="pctogs"', 'class="pccmp"', 'class="pcbody"',
                               'class="pctools"', 'class="pcmain"', 'class="pcbot"', 'class="pcbs"', 'class="pcauto"', 'class="mut pcs"')]
    assert ix == sorted(ix)
    assert re.findall(r'class="pcres-b" data-r="(\w)" aria-pressed="\w+" aria-label="([^"]+)"', h) == [
        ("D", "Daglige barer"), ("U", "Ukentlige barer"), ("M", "Månedlige barer")]
    assert re.findall(r'class="pcb" aria-pressed="\w+" data-p="([^"]+)"', h) == ["1M", "6M", "1Å", "5Å"]
    assert ">1H<" not in h and ">1T<" not in h
    css = PC.CSS
    assert "width:40px;flex:0 0 40px;border-right:1px solid rgba(255,255,255,0.08);padding:6px 4px;gap:4px" in css
    assert ".pcdelpop{position:absolute;left:46px" in css
    assert ".pcres-b{width:28px;height:30px" in css and ".pcres-b{width:44px;height:44px}" in css
    assert "max-width:599px" not in css and "max-width:767px" in css
    mob = css[css.rindex("@media(max-width:767px)"):]
    assert "flex-direction:row" in mob and "overflow-x:auto" in mob and "min-width:44px;min-height:44px" in mob
    assert min(float(x) for x in re.findall(r"font-size:([\d.]+)px", css)) >= 12


def test_paper_toggle_before_onlist_toggle():
    ser, oh, vol = _data()
    per = [{"inn": ser[-20][0], "ut": None, "tip": "x", "lead": "Inn", "why": "", "title": "Inn", "gap": "", "gap_ranges": [], "text": "Inn"}]
    h = _head(PC.html("TST.OL", ser, None, None, per, ohlc=oh, vol=vol,
                      paper_markers=[{"kind": "Kjøp", "date": ser[-5][0], "book": "A", "reason": "A: Kjøpt"}]))
    assert h.index("pctog-ind") < h.index("pctog-pb") < h.index("pctog-onl")


# ---------------------------------------------------------------- 3. OBV-tegning
def test_obv_has_own_drawing_layer_and_panel_field():
    h = _head(_html())
    assert h.count('<svg class="pcdraw pcdraw-o" data-k="obv"') == 4 and h.count('<svg class="pcdraw" data-k="price"') == 4
    js = PC.DRAW_JS
    assert 'it.panel==="obv"?"obv":"price"' in js            # eldre tegninger uten panel -> price
    assert 'it.panel="obv"' in js and 'it.panel="price"' in js
    assert 'G.ob?V.fO(dv)+" aksjer"' in js                   # AnalBot: OBV-måling i antall aksjer, aldri %
    assert '"pcclip-"+K+"-"' in js                           # eget klippområde per panel
    assert ".pcgrid,.pcobv-g" in PC.ONL_JS and "<14" in PC.ONL_JS


# ---------------------------------------------------------------- 4. aggregering
def test_aggregate_monthly():
    rows = [("2026-10-30", 10, 12, 9, 11, 100), ("2026-11-02", 11, 15, 10, 14, 50), ("2026-11-30", 14, 14, 8, 9, 25),
            ("2026-12-01", 9, 10, 8, 10, None)]
    m = PC.aggregate_monthly_ohlc(rows)
    assert [x["wk"] for x in m] == ["2026-10", "2026-11", "2026-12"]
    assert (m[1]["o"], m[1]["h"], m[1]["l"], m[1]["c"], m[1]["v"]) == (11, 15, 8, 9, 75)
    assert (m[1]["start"], m[1]["end"], m[1]["i0"], m[1]["i1"], m[2]["v"]) == ("2026-11-02", "2026-11-30", 1, 2, None)


def test_auto_widen_rules_and_notes():
    js = PC.STYLE_JS
    assert 'WIDE={U:{"1M":"1Å"},M:{"1M":"5Å","6M":"5Å"}}' in js and 'RD={"5Å":"U"}' in js
    assert "Ukentlige lysestaker" in js and "Månedlige lysestaker" in js


def _js_fn(expr: str, ser, oh):
    """Kjører de ekte JS-hjelperne fra STYLE_JS i node (samme kildetekst, ikke en kopi)."""
    js = PC.STYLE_JS
    cut = lambda a, b: js[js.index(a):js.index(b, js.index(a))]
    src = cut("/* K:", "const nice=") + cut("const key=", "const V={}")
    D = {"d": [d for d, _ in ser], "v": [v for _, v in ser]}
    Z = {"o": [r[1] for r in oh], "h": [r[2] for r in oh], "l": [r[3] for r in oh]}
    p = f"const D={json.dumps(D)},Z={json.dumps(Z)},N=D.d.length;"
    r = subprocess.run(["node", "-e", p + src + f";console.log(JSON.stringify({expr}))"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


@node
@pytest.mark.parametrize("res,agg", [("U", PC.aggregate_weekly_ohlc), ("M", PC.aggregate_monthly_ohlc)])
def test_js_aggregation_equals_python(res, agg):
    ser, oh, _ = _data(700)
    js = _js_fn(f'bars("{res}",true)', ser, oh)
    py = agg(oh)
    assert len(js) == len(py) > 20
    for a, b in zip(js, py):
        assert (a["o"], a["h"], a["l"], a["c"], a["i0"], a["i1"]) == (b["o"], b["h"], b["l"], b["c"], b["i0"], b["i1"])


@node
def test_js_obv_format_equals_python_and_never_pct():
    ser, oh, _ = _data(30)
    vals = [2_400_000, -450_000, 0, 1_234, -5, 2_100_000_000, 15_400]
    out = _js_fn(f"{vals}.map(v=>fO(v))", ser, oh)
    assert out == [PC.fmt_obv(v) for v in vals]
    assert out[:2] == ["+2,4M", "\u2212450k"] and not any("%" in x for x in out)


# ---------------------------------------------------------------- 5. akse-zoom
def test_axis_zoom_controls():
    css, js = PC.CSS, PC.STYLE_JS
    assert re.search(r"\.pcy,\.pcobv-y\.pcy\{cursor:ns-resize;touch-action:none\}", css)
    assert re.search(r"\.pcx,\.pcsp-x\{cursor:ew-resize;touch-action:none\}", css)
    # touch-action:none på aksestripene, og på selve grafen bare mens et verktøy er aktivt; ellers virker vertikal scrolling
    for sel in re.findall(r"([^{}]+)\{[^{}]*touch-action:none", css):
        assert all(".pcd-active" in q for q in sel.split(",") if "pcarea" in q or ".pcobv-a" in q)
    assert "touch-action:pan-y" in css and "rgba(255,255,255,0.04)" in css and "rgba(59,130,246,0.5)" in css
    assert ".pcauto{min-height:44px" in css
    assert 'class="pcauto" title="Nullstill zoom" aria-label="Auto: nullstill zoom" hidden' in _html()
    assert "ev.ctrlKey||ev.metaKey" in js and "pcd-active" in js


def test_view_json_is_real_data_only():
    ser, oh, vol = _data()
    ser = list(ser); ser[-3] = (ser[-3][0], None)
    h = PC.html("TST.OL", ser, None, None, None, ohlc=oh, vol=vol, currency="NOK")
    z = json.loads(re.search(r'class="pcdata">(.*?)</script>', h, re.S).group(1))
    assert len(z["o"]) == len(z["ob"]) == 1260 and z["o"][-3] is None and z["ob"][-3] is None
    assert z["o"][-1] == oh[-1][1] and len(z["pre"]) == 40


# ---------------------------------------------------------------- 6. siste bekreftede sluttkurs
def test_chart_cut_to_confirmed_close_matches_header(monkeypatch):
    ser = _data(60)[0] + [("2026-12-22", 17.5)]
    monkeypatch.setattr(PC, "_CACHE", {"vol": {"DFENS.OL": [(d, 1.0) for d, _ in ser]},
                                       "ohlc": {"DFENS.OL": [(d, v, v, v, v) for d, v in ser]}})
    mid = datetime(2026, 12, 22, 12, 45, tzinfo=timezone.utc)      # 13:45 Oslo: 22.12 er uferdig
    cut = PC.cut_closed({"DFENS.OL": ser}, mid, is_closed=CB.chart_ok)["DFENS.OL"]
    assert cut[-1][0] == "2026-12-21"
    assert PC.volume("DFENS.OL")[-1][0] == PC.ohlc("DFENS.OL")[-1][0] == "2026-12-21"
    c = {"rows": {}, "pd_by": {}, "exits": {}}
    try:
        now = POS.compute("DFENS.OL", cut, [], "NOK", c=c)["now"]
    except Exception as ex:   # pragma: no cover
        pytest.fail(str(ex))
    h = PC.html("DFENS.OL", cut, None, None, None, currency="NOK")
    pill = re.search(r'class="pcy-last"[^>]*>([^<]+)<', h).group(1)
    assert now[1] == "2026-12-21" and pill == PC._fmt_price(now[0], pill=True)
    # etter stengetid + 30 min er 22.12 bekreftet
    late = datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc)
    assert PC.cut_closed({"DFENS.OL": ser}, late, is_closed=CB.chart_ok)["DFENS.OL"][-1] == ("2026-12-22", 17.5)
    # ukjent børs: bare dagens bar droppes
    assert PC.cut_closed({"ABC.XX": ser}, late, is_closed=CB.chart_ok)["ABC.XX"][-1][0] == "2026-12-21"


def test_site_cuts_before_all_consumers():
    import inspect
    from signaltool import site as S
    src = inspect.getsource(S)
    i = src.index("pxs = PC.cut_closed(PC.download(_all_tks + _bench_syms")
    assert i < src.index("POS.register_sources(pxs", i) < src.index("FE.compute_all(pxs=pxs", i)


def test_disk_cache_refetched_after_close():
    open_, late = datetime(2026, 12, 22, 12, 45, tzinfo=timezone.utc), datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc)
    assert CB.refetch("DFENS.OL", None, late)
    assert CB.refetch("DFENS.OL", open_.isoformat(), late)            # hentet i åpningstiden, børsen har stengt siden
    assert not CB.refetch("DFENS.OL", open_.isoformat(), open_)
    assert not CB.refetch("DFENS.OL", late.isoformat(), late)
    assert not CB.refetch("ABC.XX", None, late)


# ---------------------------------------------------------------- 7. lukket 0-dagersrunde
def _tile(monkeypatch, per, val, inn_pd="2026-12-11", ut_pd="2026-12-14"):
    monkeypatch.setattr(POS, "compute", lambda *a, **k: {
        "inn": {"price": 10.0, "px_date": inn_pd}, "ut": {"price": 10.0, "px_date": ut_pd} if per["ut"] else None,
        "end": {"price": 10.0, "date": ut_pd}, "ret": {"value": val}})
    return TD._since_last_in_tile("AAPL", [], [per], "USD", None, None)


def test_same_day_round_shows_dash(monkeypatch):
    assert TD.SAME_DAY_TXT == "\u2013 (samme dag)"
    h = _tile(monkeypatch, {"inn": "2026-12-14", "ut": "2026-12-14"}, 0.0)
    assert '<strong class="td-si-v">\u2013 (samme dag)</strong>' in h and "0,0" not in h
    assert TD.SAME_DAY_TXT in _tile(monkeypatch, {"inn": "2026-12-12", "ut": "2026-12-14"}, 0.0, "2026-12-11", "2026-12-11")
    # ekte 0,0 % over flere dager og vanlige runder er uendret
    assert "samme dag" not in _tile(monkeypatch, {"inn": "2026-12-10", "ut": "2026-12-14"}, 0.0)
    assert "samme dag" not in _tile(monkeypatch, {"inn": "2026-12-14", "ut": None}, 0.05)
