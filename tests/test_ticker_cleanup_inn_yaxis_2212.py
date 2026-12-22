"""UxBot 22.12 (Feelwet-godkjent, AnalBot + UxBot CLEAR på dag-1-tekst): tickerside-rydding, Inn-markør og Y-akse-fiks.
1. Kurs + statuspille + «Hvorfor inn» i grafheaderen; «Posisjon»-boksen under grafen er borte; ett kompakt nøkkelkort ved 1 runde;
   dag-1 («– (opptaksdag)») når inngangens kursdato == siste kursdato.
2. «Inn»-markør langs X-aksen (plotBottom - 8 px) + tynn stiplet strek, likt på linje og lysestaker; «På lista»-bryter (localStorage).
3. Siste-kurs-pillen clampes til [plotTop + 10, plotBottom - 10] og Y-ticks innen ±14 px skjules.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from signaltool import first_entry as FE
from signaltool import posisjon as POS
from signaltool import pricechart as PC
from signaltool import ticker_detail as TD


def _series(n=80, start=100.0, step=0.5):
    d = date(2026, 8, 3)
    out = []
    for i in range(n):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), round(start + i * step, 2)))
        d += timedelta(days=1)
    return out


def _fake_pos(inn_pd, end_d, ret=None, why=(("Hold", "k"), ("sterk kvartalsrapport", "t"))):
    def f(ticker, series, periods, cur="", c=None, now=None):
        p = periods[-1] if periods else None
        return {"ticker": ticker, "cur": cur, "now": (311.46, end_d), "move": None, "period": p,
                "inn": {"date": p["inn"], "px_date": inn_pd, "price": 300.0, "src": "yahoo", "first": False} if p else None,
                "ut": None, "end": {"price": 311.46, "date": end_d},
                "ret": {"value": ret, "why": None if ret is not None else "venter på første sluttkurs etter inn", "open": True},
                "why_in": {"chips": list(why), "none": None}, "why_out": None, "bench": None}
    return f


FE1 = {"ticker": "AAPL", "first_date": "2026-12-21", "first_price_date": "2026-12-21", "first_category": "Hold",
       "rounds": 1, "days_on_list": 1, "on_list": True, "status": "På lista nå", "entry_price": 311.46,
       "last_price": 311.46, "last_price_date": "2026-12-21", "ret": 0.0}


# ---------------------------------------------------------------- 1. header, Posisjon-boks, 1 kort, dag 1
def test_header_has_price_status_and_why_in_and_single_tile_for_one_round(monkeypatch):
    monkeypatch.setattr(POS, "compute", _fake_pos("2026-12-21", "2026-12-21"))
    per = [{"inn": "2026-12-21", "ut": None}]
    h = TD.chart_header_html("AAPL", FE1, _series(), per, "USD")
    assert 'class="td-hd"' in h
    assert "311,46" in h and "USD" in h and "sluttkurs 21.12" in h
    assert "På lista nå" in h and "Hvorfor inn" in h and "Hold" in h and "sterk kvartalsrapport" in h
    assert 'class="td-since"' in h and h.count('class="td-si"') == 1
    assert "Siden siste inn" not in h
    # statuspillen står én gang (i headeren, ikke i kortet)
    assert h.count("På lista nå") == 1


def test_two_rounds_show_both_tiles(monkeypatch):
    monkeypatch.setattr(POS, "compute", _fake_pos("2026-12-01", "2026-12-21", ret=0.05))
    fe = dict(FE1, rounds=2, first_date="2026-11-02", first_price_date="2026-11-02", ret=0.1)
    per = [{"inn": "2026-11-02", "ut": "2026-11-20"}, {"inn": "2026-12-01", "ut": None}]
    h = TD.chart_header_html("AAPL", fe, _series(), per, "USD")
    assert 'class="td-since two"' in h and h.count('class="td-si"') == 2 and "Siden 1. opptak" in h and "Siden siste inn" in h
    assert "+5,0" in h and "opptaksdag" not in h


def test_out_ticker_status_pill_says_ute_av_lista(monkeypatch):
    monkeypatch.setattr(POS, "compute", _fake_pos("2026-11-02", "2026-12-21"))
    fe = dict(FE1, on_list=False, status="Ute nå")
    h = TD.chart_header_html("AAPL", fe, _series(), [{"inn": "2026-11-02", "ut": "2026-11-20"}], "USD")
    assert "Ute av lista" in h and "På lista nå" not in h


def test_day1_text_on_both_tiles(monkeypatch):
    assert FE.DAY1_TXT == "\u2013 (opptaksdag)"
    t1 = FE.kpi_tile_html(FE1, "USD")
    assert FE.DAY1_TXT in t1 and "0,0" not in t1.split("td-si-v")[1].split("</strong>")[0]
    # siste inn: inngangens kursdato == siste kursdato (0 handelsdager målt)
    monkeypatch.setattr(POS, "compute", _fake_pos("2026-12-21", "2026-12-21"))
    t2 = TD._since_last_in_tile("AAPL", _series(), [{"inn": "2026-12-21", "ut": None}], "USD", None, None)
    assert FE.DAY1_TXT in t2
    # ikke dag 1 når datoene er ulike
    fe2 = dict(FE1, last_price_date="2026-12-22", last_price=320.0, ret=0.0274)
    assert FE.DAY1_TXT not in FE.kpi_tile_html(fe2, "USD")
    # manglende innkurs gir fortsatt «–», ikke opptaksdag
    assert FE.DAY1_TXT not in FE.kpi_tile_html(dict(FE1, entry_price=None, ret=None), "USD")
    assert FE.is_day1("2026-12-21", "2026-12-21") and not FE.is_day1(None, None) and not FE.is_day1("2026-12-20", "2026-12-21")


def test_posisjon_box_removed_from_ticker_pages():
    import inspect
    from signaltool import site as S
    src = inspect.getsource(S)
    assert "POS.row_html(" not in src and src.count("POS.next_row_html(") == 3
    # next_row_html rendrer aldri Posisjon-kortet
    h = POS.next_row_html("AAPL", _series(), [{"inn": "2026-12-21", "ut": None}], "USD")
    assert 'id="posisjon"' not in h and "pos-h" not in h


# ---------------------------------------------------------------- 2. Inn-markør + bryter
def _P(inn, ut=None, first=False):
    return {"inn": inn, "ut": ut, "first": first, "lead": "Inn", "why": "", "title": "Inn", "gap": "", "gap_ranges": [], "tip": "Inn", "text": "Inn"}


def _inn_bits(h):
    return re.findall(r'<span class="pcent[^"]*"[^>]*style="left:([\d.]+)%;top:([\d.]+)%"', h), re.findall(r'<line class="pcentl"[^>]*/>', h)


def test_inn_marker_line_and_candles_identical():
    ser = _series(80)
    inn = ser[-1][0]
    per = [_P(inn)]
    oh = [(d, v - 1, v + 2, v - 2, v) for d, v in ser]
    h_line = PC.html("TST", ser, None, inn, per, ohlc=[], vol=[], currency="USD")
    h_cdl = PC.html("TST", ser, None, inn, per, ohlc=oh, vol=[], currency="USD")
    for h in (h_line, h_cdl):
        mk, ln = _inn_bits(h)
        assert mk and ln
        top = float(mk[0][1])
        assert abs(top - (240 - PC.PAD_BOT - 8) / 240 * 100) < 0.01      # plotBottom - 8 px
        assert 'stroke-dasharray="3 3"' in ln[0] and 'rgba(148,163,184,0.35)' in ln[0] and 'stroke-width="1"' in ln[0]
        assert "Tatt inn " + inn[8:10] + "." + inn[5:7] + "." + inn[0:4] in h
        assert PC._fmt_price(ser[-1][1], pill=True) + " USD" in h
    assert _inn_bits(h_line)[0] == _inn_bits(h_cdl)[0]
    assert 'class="pccdl' in h_cdl or "has-cdl" in h_cdl


def test_no_artificial_min_width_and_no_marker_for_loggstart():
    ser = _series(80)
    inn = ser[-1][0]
    h = PC.html("TST", ser, None, inn, [_P(inn)], ohlc=[], vol=[])
    widths = [float(w) for w in re.findall(r'<rect class="pcband"[^>]*width="([\d.]+)"', h)]
    assert widths and max(widths) < 6
    h2 = PC.html("TST", ser, None, None, [_P(ser[0][0], first=True)], ohlc=[], vol=[])
    assert 'class="pcent"' not in h2


def test_paa_lista_toggle_persisted():
    ser = _series(80)
    h = PC.html("TST", ser, None, ser[-1][0], [_P(ser[-10][0])], ohlc=[], vol=[])
    assert 'class="pctog pctog-onl" aria-pressed="true"' in h and ">På lista</button>" in h
    assert "st_chart_onlist_v1" in h
    for sel in (".onl-off .pcband", ".onl-off .pcbd", ".onl-off .pcent", ".onl-off .pcentl"):
        assert sel in PC.CSS
    # uten perioder: ingen bryter
    assert 'class="pctog pctog-onl"' not in PC.html("TST", ser, None, None, None, ohlc=[], vol=[])


# ---------------------------------------------------------------- 3. Y-akse
def _axes(last_val, lo=100.0, hi=200.0, H=240):
    fy = lambda v: PC.PAD_TOP + (hi - v) * (H - PC.PAD_TOP - PC.PAD_BOT) / (hi - lo)
    fx = lambda i: i
    dates = [d for d, _ in _series(30)]
    _, y, _ = PC._grid_and_axes(lo, hi, fy, fx, dates, 600, H, last_val=last_val, currency="USD", is_pct=False, lab="6M")
    pill = float(re.search(r'class="pcy-last" style="top:([\d.]+)%"', y).group(1)) / 100 * H
    ticks = [float(t) / 100 * H for t in re.findall(r'class="pcy-tk[^"]*" style="top:([\d.]+)%"', y)]
    return pill, ticks


def test_last_pill_clamped_to_plot():
    top, _ = _axes(200.0)                    # ATH: helt i toppen
    assert abs(top - (PC.PAD_TOP + 10)) < 0.05
    bot, _ = _axes(100.0)                    # ATL: helt i bunnen
    assert abs(bot - (240 - PC.PAD_BOT - 10)) < 0.05


def test_ticks_near_pill_hidden():
    for lv in (100.0, 131.0, 150.2, 175.0, 200.0):
        pill, ticks = _axes(lv)
        assert ticks and all(abs(t - pill) >= 14 for t in ticks)


def test_js_hides_ticks_near_hline_pills():
    assert ".pcd-pill" in PC.ONL_JS and "<14" in PC.ONL_JS and ".pcy-hid" in PC.CSS

# ---------------------------------------------------------------- tillegg: verktøymodus slår av overlegg
def test_tool_mode_disables_overlays_and_closes_popovers():
    css = PC.CSS
    assert ".pcd-active .pcent" in css and ".pcd-active .pcpb" in css and ".pcd-active .pcgap-i" in css
    m = re.search(r"\.pcd-active \.pcpb,[^{]*\{pointer-events:none\}", css)
    assert m and ".pcent" in m.group(0) and ".pcgap-i" in m.group(0)
    assert 'if(act)c.querySelectorAll(".pcpb.is-open,.pcgap-i.is-open,.pcent.is-open")' in PC.DRAW_JS
