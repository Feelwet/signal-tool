"""AnalBot 28.11 runde 2 (2): tese med vilkår allerede brutt ved generering vises ikke."""
from signaltool import plan as P, site_extra as X


def _e(t, close, sma20, rel):
    return {"ticker": t, "points": {"unusual_volume": 1.0}, "cat_types": {}, "themes": [],
            "decision": {"close": close, "sma20": sma20, "rel_bench_20d": rel, "atr14": 1.0, "sma50": None, "hi20": None, "hi52": None}}


def test_envip_brutt():   # live 28.11: sluttkurs 25,20 mot 20-d snitt 36,99, rel −28 %
    e = _e("ENVIP.OL", 25.20, 36.99, -0.28)
    th = P.thesis(e, stop=False)
    assert th["brutt"] and "sluttkurs under 20-dagers snitt" in th["brudd"]
    h = X.thesis_html(e, {})
    assert "Ingen gyldig tese i dag" in h and 'class="tese-none"' in h
    assert "card" not in h and "✔" not in h and "✘" not in h and "Bekreftes" not in h
    assert "font-size:13px;line-height:18px;color:var(--mut)" in h
    assert P.one_liner(e) == "Ingen gyldig tese i dag"


def test_nvda_brutt_relativt():   # live 28.11: rel −24,2 % mot S&P 500
    e = _e("NVDA", 180.0, 169.32, -0.242)
    assert P.thesis(e, stop=False)["brutt"]
    assert "Ingen gyldig tese i dag" in X.thesis_html(e, {})


def test_gyldig_tese_vises():
    e = _e("DOFG.OL", 130.0, 125.18, 0.10)
    th = P.thesis(e, stop=False)
    assert not th["brutt"]
    h = X.thesis_html(e, {})
    assert "Testbar tese" in h and "Bekreftes hvis" in h and "Ingen gyldig tese" not in h


def test_tema_under_terskel_brutt():
    e = {"ticker": "X", "points": {}, "cat_types": {"theme_market": ""}, "themes": ["ai"], "decision": {"close": 10, "sma20": 9}}
    assert P.thesis(e, {"ai": {"name": "AI", "score": 1.2}}, stop=False)["brutt"]
    assert not P.thesis(e, {"ai": {"name": "AI", "score": 2.0}}, stop=False)["brutt"]
