"""Markedsbredde (Leveranse 1) og 52-ukersposisjon (Leveranse 3), 29.12.2026. Kun faste testdata."""
from __future__ import annotations

import numpy as np
from pathlib import Path
import pandas as pd
import pytest

from signaltool import bredde as B
from signaltool import site_layout as L
from signaltool import tabbar as TB


def _frames(n_days=520, n_stocks=8, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-06-30", periods=n_days)
    out = {}
    base = 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, n_days))
    out["OSEBX.OL"] = pd.DataFrame({"Close": base, "Volume": 1e6}, index=idx)
    for i in range(n_stocks):
        c = 50 * np.cumprod(1 + rng.normal(0.0002 * (i - 3), 0.015, n_days))
        vol = np.full(n_days, 200_000.0 if i < n_stocks - 1 else 10.0)  # siste aksje er illikvid
        out[f"S{i}.OL"] = pd.DataFrame({"Close": c, "Volume": vol}, index=idx)
    return out


TICK = [f"S{i}.OL" for i in range(8)]


def test_liquidity_floor_excludes_illiquid():
    d = B.compute(_frames(), TICK)
    assert d is not None
    assert d["periods"]["mnd"]["N"] == 7
    assert d["asof"] == "2026-06-30"


def test_periods_and_counts():
    d = B.compute(_frames(), TICK)
    for k in ("uke", "mnd", "3m", "hia"):
        p = d["periods"][k]
        assert p["N"] == 7
        assert 0 <= p["plus"] <= 7
        assert p["n50"] == 7 and p["n200"] == 7
        assert p["index"] is not None and p["median"] is not None
    assert d["periods"]["hia"]["start"][:4] == "2025"
    assert len(d["months"]) == 12
    assert len(d["line200"]) >= 12
    assert all(p["share"] is None or 0 <= p["share"] <= 1 for p in d["line200"])


def test_sectors_small_go_to_andre(monkeypatch):
    from signaltool import sectors as SEC
    monkeypatch.setattr(B, "_sector_of", lambda t: {"S0.OL": "Stor", "S1.OL": "Stor", "S2.OL": "Stor", "S3.OL": "Liten"}.get(t))
    rows = B._sectors({f"S{i}.OL": 0.01 * i for i in range(7)})
    names = {r["name"]: r["n"] for r in rows}
    assert names["Stor"] == 3
    assert "Liten" not in names
    assert names["Andre"] == 4
    assert rows[-1]["name"] == "Andre"


def test_format_minus_and_dash():
    assert B.pct(-0.031) == "−3,1 %"
    assert B.pct(0.013) == "+1,3 %"
    assert B.pct(None) == "–"
    assert B.pct(0.0) == "0,0 %"
    assert "-" not in B.pct(-0.2)


def test_missing_data_gives_dash_page():
    h = B.page_body({})  if False else B.page_body(None if False else {})
    assert "Markedsbredde" in h
    d = B.compute({}, TICK)
    assert d is None


def test_page_body_fixed_data():
    d = B.compute(_frames(), TICK)
    h = B.page_body(d)
    for s in ("Markedsbredde · Oslo Børs", "Ren statistikk, ikke signal.", "OSEBX vs. medianaksje", "Aksjer i pluss",
              "Over 50d snitt", "Over 200d snitt", "Indeks mot median, per måned", "Andel over 200d snitt",
              "Ikke kjøpsråd. Ingen signaltekst.", "7 likvide aksjer", "sluttkurs 30.06"):
        assert s in h, s
    assert "pcin" not in h
    assert "Ukesliste" not in h


def test_index_card_fixed_data():
    d = B.compute(_frames(), TICK)
    h = B.index_card_html(d)
    assert 'href="bredde.html"' in h and "Bredde Oslo" in h and "i pluss" in h
    assert B.index_card_html({}).count("–") >= 1


def test_nav_has_markedsbredde_between_sektorer_and_makro():
    h = L.nav_html("bredde.html", "")
    assert h.index("sektorer.html") < h.index('href="bredde.html"') < h.index('href="makro.html"')
    assert 'class="nav-link active on" href="bredde.html"' in h
    # Mer-arket er uendret (låst av eksisterende tester)
    assert [l for _, l in TB.MORE] == ["Sektorer", "Nyheter & temaer", "Peter Brown", "Metode & kilder"]


def _series(n, lo=100.0, hi=200.0):
    vals = list(np.linspace(lo, hi, n))
    return [(f"d{i}", v) for i, v in enumerate(vals)]


def test_52w_requires_200_days():
    assert B.pos_52w(_series(199)) is None
    h = B.pos_52w_html(_series(199))
    assert "–" in h and "w52-track" not in h
    assert B.pos_52w_html(None).count("–") == 1


def test_52w_position_and_no_colour():
    s = _series(260)
    d = B.pos_52w(s)
    assert d is not None and round(d["pct"]) == 100
    s2 = _series(260)
    s2[-1] = (s2[-1][0], 150.0)
    d2 = B.pos_52w(s2)
    assert abs(d2["pct"] - 50) < 2
    h = B.pos_52w_html(s2)
    assert "av 52u-spennet" in h and "bunn" in h and "topp" in h and "w52-track" in h
    assert 'class="up"' not in h and 'class="down"' not in h and " up" not in h and " down" not in h


def test_52w_ignores_older_than_252_days():
    s = [("x", 1000.0)] + _series(252, 100.0, 200.0)
    d = B.pos_52w(s)
    assert d["hi"] == 200.0


def test_line200_n_equals_stocks_in_each_point():
    """AnalBot 29.12: n for hvert punkt = antall aksjer som faktisk inngår (likvide og med 200d snitt den dagen)."""
    fr = _frames(n_days=520, n_stocks=8)
    # S5 har bare 260 dager historikk: mangler 200d snitt på de første månedspunktene
    fr["S5.OL"] = fr["S5.OL"].iloc[-260:]
    d = B.compute(fr, TICK)
    P = B._panel(fr, TICK)
    cal = P["cal"]
    pos = {str(x.date()): i for i, x in enumerate(cal)}
    assert len(d["line200"]) == 13
    short_seen = False
    for pt in d["line200"]:
        i = pos[pt["date"]]
        el = [t for t in TICK if bool(P["liq"][t].iloc[i]) and np.isfinite(P["sma200"][t].iloc[i])]
        assert pt["n"] == len(el), pt
        over = sum(1 for t in el if P["c"][t].iloc[i] > P["sma200"][t].iloc[i])
        if el:
            assert abs(pt["share"] - over / len(el)) < 1e-12
        else:
            assert pt["share"] is None
        if "S5.OL" not in el and bool(P["liq"]["S5.OL"].iloc[i]):
            short_seen = True
    assert short_seen  # testdataene dekker tilfellet med for kort historikk
    assert d["line200"][0]["n"] < d["line200"][-1]["n"]


def test_no_stored_history_merge():
    assert not hasattr(B, "fill_line_history") and not hasattr(B, "_with_line_history")
    assert not (Path(__file__).resolve().parents[1] / "signaltool" / "bredde_historikk_200d.json").exists()


def test_load_frames_uses_single_long_source(tmp_path, monkeypatch):
    """Bare oslo_bredde_5y.pkl leses; gammel oslo.pkl og oslo_recent.pkl blandes ikke inn."""
    fr = _frames(n_days=520)
    old = {t: df * 3 for t, df in fr.items()}
    pd.to_pickle(fr, tmp_path / "oslo_bredde_5y.pkl")
    pd.to_pickle(old, tmp_path / "oslo.pkl")
    pd.to_pickle(old, tmp_path / "oslo_recent.pkl")
    monkeypatch.setattr(B, "_cache_dir", lambda: tmp_path)
    monkeypatch.setattr(B, "_long_ok", lambda d: True)
    B._MEMO.pop("frames", None)
    try:
        got = B.load_frames()
        assert set(got) == set(fr)
        assert abs(float(got["S0.OL"]["Close"].iloc[-1]) - float(fr["S0.OL"]["Close"].iloc[-1])) < 1e-9
    finally:
        B._MEMO.pop("frames", None)


def test_chart_axis_labels_are_fixed_size_html():
    h = B.page_body(B.compute(_frames(), TICK))
    assert h.count('class="br-plot"') == 2
    assert 'class="br-ylab"' in h and "br-xlab" in h
    assert "<text" not in h
