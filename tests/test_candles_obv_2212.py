"""Lysestaker (OHLC) og valgfritt OBV-underpanel på kursgrafen (UxBot-spek + AnalBot CLEAR 22.12)."""
import json, re
from datetime import date, timedelta

import signaltool.pricechart as PC


def _days(start, n):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _data(n=1300, vol_every=1):
    ds = _days(date(2021, 11, 1), n)
    ser, oh, vol = [], [], []
    for i, d in enumerate(ds):
        c = 100.0 + (i % 17) - (i % 5) * 0.5
        o = c - 1.0 if i % 3 == 0 else (c + 1.0 if i % 3 == 1 else c)
        ser.append((d, round(c, 2)))
        oh.append((d, o, max(o, c) + 1.0, min(o, c) - 1.0, c))
        if i % vol_every == 0:
            vol.append((d, 1000.0 + i))
    return ser, oh, vol


def test_compute_obv_formula_and_nan():
    o = PC.compute_obv([10, 11, 11, 9, None, 12, float("nan"), 12], [5, 7, 3, 2, 100, 4, 9, None])
    assert o == [0.0, 7.0, 7.0, 5.0, None, 9.0, None, 9.0]


def test_obv_window_rebased_to_zero():
    ser, _, vol = _data(300)
    w = PC.obv_window(ser, vol, 126)
    assert w["status"] == "ok" and len(w["vals"]) == 126
    assert w["vals"][0] == 0.0
    full = PC.compute_obv([v for _, v in ser], [v for _, v in vol])
    assert w["vals"][-1] == full[-1] - full[-126]


def test_obv_quality_thresholds_exact_text():
    ser, _, vol = _data(60)
    # 40 % volum -> skjult
    v40 = [(d, (1000.0 if i % 5 < 2 else 0.0)) for i, (d, _) in enumerate(ser)]
    assert PC.obv_window(ser, v40, 22)["status"] == "hidden"
    assert PC.obv_window(ser, v40, 22)["msg"] == "For lite volumdata for OBV i valgt periode."
    # < 10 gyldige dager -> skjult selv ved 100 %
    assert PC.obv_window(ser[:8], vol[:8], 22)["status"] == "hidden"
    # 50 % -> ufullstendig (inklusiv)
    v50 = [(d, (1000.0 if i % 2 == 0 else 0.0)) for i, (d, _) in enumerate(ser)]
    w = PC.obv_window(ser, v50, 20)
    assert w["status"] == "partial"
    assert w["msg"] == "Ufullstendig volumdata (10 av 20 handelsdager mangler volum)."
    # 80 % -> ok (eksklusiv)
    v80 = [(d, (1000.0 if i % 5 != 0 else 0.0)) for i, (d, _) in enumerate(ser)]
    assert PC.obv_window(ser, v80, 20)["status"] == "ok"


def test_fmt_obv_compact_true_minus_never_pct():
    assert PC.fmt_obv(1_234_000) == "+1,2M"
    assert PC.fmt_obv(-450_000) == "−450k"
    assert PC.fmt_obv(2_100_000_000) == "+2,1B"
    assert PC.fmt_obv(0) == "0"
    assert "%" not in PC.fmt_obv(-5)
    assert PC.fmt_obv(-1500).startswith("\u2212")


def test_weekly_aggregation():
    rows = [("2026-12-14", 10, 12, 9, 11, 100), ("2026-12-15", 11, 15, 10, 14, 50), ("2026-12-18", 14, 14, 8, 9, 25),
            ("2026-12-21", 9, 10, 8, 10, 10)]
    w = PC.aggregate_weekly_ohlc(rows)
    assert len(w) == 2
    assert (w[0]["o"], w[0]["h"], w[0]["l"], w[0]["c"], w[0]["v"]) == (10, 15, 8, 9, 175)
    assert (w[0]["i0"], w[0]["i1"], w[1]["i0"]) == (0, 2, 3)


def test_candles_render_up_down_doji_and_weekly_note():
    ser, oh, vol = _data()
    h = PC.html("TST.OL", ser, None, "2026-12-22", None, ohlc=oh, vol=vol, currency="NOK")
    assert 'class="pccdl"' in h and 'has-cdl' in h
    assert PC.CDL_UP in h and PC.CDL_DN in h and 'class="pcdoji"' in h
    assert "Ukentlige lysestaker" in PC.STYLE_JS and "Månedlige lysestaker" in PC.STYLE_JS and 'class="pcil pcil-wk"' in h
    panes = re.findall(r'<div class="pcp" data-p="([^"]+)"', h)
    assert panes == ["1M", "6M", "1Å", "5Å"]
    p5 = h[h.index('<div class="pcp" data-p="5Å"'):]
    c5 = json.loads(re.search(r'data-c="([^"]+)"', p5).group(1).replace("&quot;", '"'))
    assert 250 <= len(c5) <= 270 and c5[0][2].startswith("Uke ")
    assert "Åpning" in PC.STYLE_JS and "Høy" in PC.STYLE_JS and "Lav" in PC.STYLE_JS and "Slutt" in PC.STYLE_JS
    assert "Dagsendring" in h


def test_no_fake_candle_on_closed_days():
    ser, oh, vol = _data(40)
    ser = list(ser)
    ser[10] = (ser[10][0], None)
    cds = PC._candles(ser[-22:], PC._ohlc_map(oh), "1M")
    dates = {k["start"] for k in cds}
    assert ser[10][0] not in dates
    # Helligdag (dato mangler i serien) gir heller ingen lys
    assert all(d in {x for x, _ in ser} for d in dates)


def test_fallback_without_ohlc_and_vol():
    ser, _, _ = _data(200)
    h = PC.html("TST.OL", ser, None, None, None, ohlc=[], vol=[])
    assert "pccdl" not in h.split("<script>")[0]
    assert 'data-s="candle" aria-pressed="false" aria-label="Lysestaker (OHLC)" title="Lysestaker mangler OHLC-data" disabled' in h
    assert "pcobv" not in h.split("<script>")[0] and "Mangler volumdata" in PC.STYLE_JS


def test_obv_panel_texts_and_controls():
    ser, oh, vol = _data()
    h = PC.html("TST.OL", ser, None, None, None, ohlc=oh, vol=vol, bench=("OSEBX", ser))
    assert h.count('class="pcobv pcsp"') == 4
    assert PC.OBV_EXPL == ("OBV (kumulativt volum, nullstilt ved periodestart): legger til volum på dager med oppgang og "
                           "trekker fra på dager med nedgang. Kun visuell indikator – ikke testet som signal.")
    assert PC.OBV_EXPL in h and "OBV (TST.OL)" not in h  # tk-span skjules/vises via CSS
    assert '<span class="pcobv-tk"> (TST.OL)</span>' in h
    head = h[:h.index("<script>")]
    assert "Kjøp-signal" not in head and "treffrate" not in head.lower()
    # Kontrollrad-rekkefølge
    # TradingView-layout 22.12: D/U/M + Linje/Lys øverst, verktøysøyle, periode under X-aksen
    i5 = head.index('data-p="5Å">5Å</button>')
    ires = head.index('class="pcres"')
    isty = head.index('class="pcsty"')
    itools = head.index('class="pctools"')
    assert ires < isty < itools < i5
    togs = head[head.index('class="pctogs"'):]
    assert "pctog-sma" not in head and "pctog-obv" not in head
    assert isty < head.index("pctog-ind") < head.index('class="pctogs"') and "pccmp" in togs
    assert ">vs OSEBX</button>" in head and 'aria-label="Sammenlign med OSEBX"' in head
    assert 'data-off="obv" aria-label="Skru av OBV (Volumflyt)"' in head
    assert 'aria-label="Linjegraf"' in head and 'aria-label="Lysestaker (OHLC)"' in head
    assert '"st_chart_style_v1"' in PC.STYLE_JS and '"st_chart_ind_v1"' in PC.STYLE_JS and "st_chart_obv_v1" not in PC.STYLE_JS
    assert "Lysestaker er av i sammenligningsmodus" in PC.STYLE_JS
    # OBV-verdier aldri i %
    for m in re.findall(r'data-v="([^"]+)"', h):
        assert "%" not in m


def test_css_specs():
    css = PC.CSS
    assert "font-size:11px" not in css
    assert ".pcsty-b{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px" in css
    assert ".pcsty-b{width:44px;height:44px}" in css
    assert "grid-template-rows:var(--sh) var(--xh)" in css
    assert "border-top:1px solid rgba(255,255,255,0.10)" in css
    assert "#a855f7" in PC._obv_html(*_data(60)[::2], 22, "1M", "X", 0)
