"""Markedsbredde (Leveranse 1) og 52-ukersposisjon (Leveranse 3), 29.12.2026. Kun faste testdata."""
from __future__ import annotations

import numpy as np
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


def test_line_history_fills_only_missing_months():
    d = {"line200": [
        {"date": "2026-01-30", "share": None, "n": 0},
        {"date": "2026-02-27", "share": 0.4, "n": 10},
        {"date": "2026-03-31", "share": None, "n": 0},
    ]}
    seed = {"2026-01": {"date": "2026-01-30", "share": 0.6, "n": 8},
            "2026-02": {"date": "2026-02-27", "share": 0.9, "n": 8}}
    B.fill_line_history(d, seed, {})
    assert d["line200"][0] == {"date": "2026-01-30", "share": 0.6, "n": 8}
    assert d["line200"][1]["share"] == 0.4
    assert d["line200"][2]["share"] is None


def test_chart_axis_labels_are_fixed_size_html():
    h = B.page_body(B.compute(_frames(), TICK))
    assert h.count('class="br-plot"') == 2
    assert 'class="br-ylab"' in h and "br-xlab" in h
    assert "<text" not in h
