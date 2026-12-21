"""Tester for sammenligning av tickergraf mot hjemmebørsens hovedindeks."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest

from signaltool import bors as BORS
from signaltool import pricechart as PC
from signaltool import site as SITE


def _series(start: date, closes: list[float | None]) -> list[tuple[str, float | None]]:
    out = []
    d = start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), c))
        d += timedelta(days=1)
    return out


@pytest.mark.parametrize("ticker,expected", [
    ("DFENS.OL", ("OSEBX.OL", "OSEBX")),
    ("EQNR.OL", ("OSEBX.OL", "OSEBX")),
    ("NVDA", ("^GSPC", "S&P 500")),
    ("BRK.B", ("^GSPC", "S&P 500")),
    ("MOG.A", ("^GSPC", "S&P 500")),
    ("SAAB-B.ST", ("^OMX", "OMXS30")),
    ("MAERSK-B.CO", ("^OMXC25", "OMXC25")),
    ("NOKIA.HE", ("^OMXH25", "OMXH25")),
    ("BA.L", ("^FTSE", "FTSE 100")),
    ("RHM.DE", ("^GDAXI", "DAX")),
    ("HO.PA", ("^FCHI", "CAC 40")),
    ("ASML.AS", ("^AEX", "AEX")),
    ("LDO.MI", ("FTSEMIB.MI", "FTSE MIB")),
    ("SHOP.TO", ("^GSPTSE", "S&P/TSX")),
    ("BHP.AX", ("^AXJO", "ASX 200")),
    ("005930.KS", ("^KS11", "KOSPI")),
    ("7011.T", ("^N225", "Nikkei 225")),
    ("2330.TW", ("^TWII", "TAIEX")),
    ("3293.TWO", ("^TWII", "TAIEX")),
    ("FOO.XYZ", None),
    ("", None),
])
def test_benchmark_of_mapping(ticker, expected):
    assert BORS.benchmark_of(ticker) == expected


def test_rebase_compare_per_window_and_gaps():
    # 30 handelsdager med kjent vekst
    tk_vals = [100.0 + i * 2.0 for i in range(30)]
    bm_vals = [500.0 + i * 5.0 for i in range(30)]
    tk = _series(date(2026, 9, 1), tk_vals)
    bm = _series(date(2026, 9, 1), bm_vals)
    # Fjern én dag i indeksen -> skal bli hull (None), ikke interpolert
    bm_gap = [p for i, p in enumerate(bm) if i != 20]

    # 1M = siste 22 dager (indeks 8..29)
    c_1m = PC.rebase_compare(tk, bm_gap, 22)
    assert c_1m is not None
    assert c_1m["i0"] == 0
    assert c_1m["tk"][0] == 0.0
    assert c_1m["bm"][0] == 0.0
    # Indeks 20 i 30-dagersserien er posisjon 12 i de siste 22 dagene -> skal være None
    assert c_1m["bm"][12] is None
    assert c_1m["tk"][12] is not None

    # Verifiser siste verdi i 1M-vinduet
    exp_tk = round((tk_vals[-1] / tk_vals[8] - 1.0) * 100.0, 2)
    exp_bm = round((bm_vals[-1] / bm_vals[8] - 1.0) * 100.0, 2)
    assert c_1m["last_tk"] == pytest.approx(exp_tk)
    assert c_1m["last_bm"] == pytest.approx(exp_bm)
    assert c_1m["last_diff"] == pytest.approx(round(exp_tk - exp_bm, 2))

    # 6M = hele 30-dagersserien -> annen base enn 1M
    c_6m = PC.rebase_compare(tk, bm_gap, 126)
    assert c_6m is not None
    assert c_6m["base_date"] == tk[0][0]
    assert c_6m["base_date"] != c_1m["base_date"]
    assert c_6m["last_tk"] == pytest.approx(round((tk_vals[-1] / tk_vals[0] - 1.0) * 100.0, 2))


def test_rebase_compare_returns_none_when_missing_or_insufficient():
    tk = _series(date(2026, 10, 1), [10.0, 11.0, 12.0, 13.0])
    assert PC.rebase_compare(tk, None, 22) is None
    assert PC.rebase_compare(tk, [], 22) is None
    # Ingen felles datoer
    other_dates = _series(date(2025, 1, 2), [100.0, 101.0, 102.0])
    assert PC.rebase_compare(tk, other_dates, 22) is None
    # Kun 1 felles dato
    assert PC.rebase_compare(tk, [tk[0]], 22) is None


def test_negative_percentages_use_true_minus():
    assert PC._fmt_pct(-4.2) == "−4,2\u00a0%"
    assert "-" not in PC._fmt_pct(-4.2)
    assert PC._fmt_pp(-3.1) == "−3,1\u00a0pp"
    assert "-" not in PC._fmt_pp(-3.1)
    assert PC._fmt_pct(0.0) == "0,0\u00a0%"
    assert PC._fmt_pct(4.2) == "+4,2\u00a0%"


def test_html_includes_toggle_and_compare_svg_off_by_default():
    tk = _series(date(2026, 9, 1), [100.0 - i * 0.5 for i in range(40)])  # negativ utvikling
    bm = _series(date(2026, 9, 1), [1000.0 + i * 2.0 for i in range(40)])  # positiv utvikling
    periods = [{"inn": tk[10][0], "ut": None, "tip": "På lista nå", "lead": "Inn på lista", "why": ""}]

    h = PC.html(
        "DFENS.OL", tk, tk[10][0], "2026-12-21", periods,
        first_entry_date=tk[5][0],
        bench=("OSEBX", bm),
    )
    assert 'class="pccmp" aria-pressed="false"' in h
    assert "Sammenlign med OSEBX" in h
    assert "</script>" in h and "<\\/script>" not in h
    assert 'class="pcv pcv-px"' in h
    assert 'class="pcv pcv-cmp" hidden' in h
    assert 'class="pcbm"' in h
    assert 'class="pctk"' in h
    assert 'class="pczero"' in h
    assert "−" in h  # ekte minustegn i negativ prosent/pp
    # Markører beholdt i sammenligningsmodus
    cmp_panes = re.findall(r'<div class="pcv pcv-cmp" hidden>(.*?)</div></div></div>', h, re.S)
    assert cmp_panes
    assert any("pcmk-first" in p and "pcdot" in p for p in cmp_panes)

    # Sjekk data-cmp payload er gyldig JSON med rebaserte tall
    m = re.search(r'data-cmp="([^"]+)"', h)
    assert m
    import html as _html
    payload = json.loads(_html.unescape(m.group(1)))
    assert payload["n"] == "OSEBX"
    assert payload["t"] == "DFENS.OL"
    assert payload["a"][0] == 0.0 and payload["b"][0] == 0.0


def test_html_hides_toggle_when_bench_missing():
    tk = _series(date(2026, 9, 1), [100.0 + i for i in range(30)])
    h_none = PC.html("DFENS.OL", tk, None, "2026-12-21", None, bench=None)
    assert "pccmp" not in h_none
    assert "pcbm" not in h_none
    assert "Sammenlign med" not in h_none

    # Også når indeksserien ikke overlapper i dato
    old_bm = _series(date(2020, 1, 2), [500.0 + i for i in range(10)])
    h_no_overlap = PC.html("DFENS.OL", tk, None, "2026-12-21", None, bench=("OSEBX", old_bm))
    assert "pccmp" not in h_no_overlap
    assert "pcbm" not in h_no_overlap


def test_css_mobile_touch_target_and_font_size():
    assert ".pccmp{min-height:44px;height:44px;" in PC.CSS
    assert "font-size:13px" in PC.CSS


def test_site_bench_for_uses_pxs_and_falls_back_to_idx_cl():
    pxs = {"OSEBX.OL": [("2026-12-18", 1400.0), ("2026-12-21", 1410.0)]}
    idx_cl = {"^GSPC": {"2026-12-18": 5900.0, "2026-12-21": 5950.0}}

    b_no = SITE._bench_for("DFENS.OL", pxs, idx_cl)
    assert b_no is not None and b_no[0] == "OSEBX" and len(b_no[1]) == 2

    b_us = SITE._bench_for("NVDA", pxs, idx_cl)
    assert b_us is not None and b_us[0] == "S&P 500" and len(b_us[1]) == 2

    assert SITE._bench_for("FOO.XYZ", pxs, idx_cl) is None
    assert SITE._bench_for("RHM.DE", pxs, idx_cl) is None


def test_download_fetches_missing_symbols_when_cache_populated(monkeypatch):
    import pandas as pd
    old_cache = dict(PC._CACHE)
    calls = []
    def fake_dl(syms, **kw):
        calls.append(list(syms))
        idx = pd.to_datetime(["2026-12-18", "2026-12-21"])
        cols = {s: [100.0, 102.0] for s in syms}
        return {"Close": pd.DataFrame(cols, index=idx)}
    try:
        PC._CACHE.clear()
        import yfinance as yf
        monkeypatch.setattr(yf, "download", fake_dl)
        out1 = PC.download(["DFENS.OL"])
        assert "DFENS.OL" in out1 and "OSEBX.OL" not in out1
        out2 = PC.download(["DFENS.OL", "OSEBX.OL"])
        assert "OSEBX.OL" in out2
        assert calls == [["DFENS.OL"], ["OSEBX.OL"]]
        # Tredje kall med samme symboler skal bruke cache
        PC.download(["DFENS.OL", "OSEBX.OL"])
        assert len(calls) == 2
    finally:
        PC._CACHE.clear()
        PC._CACHE.update(old_cache)
