"""UxBot 21.12 (godkjent av Feelwet) + AnalBot 21.12 bindende krav:
- 3-gruppers gjennomsiktig sidemeny (212 px) + 5-faners bunnmeny (60 px) + 4-punkts Mer-ark
- Ny forside (index.html) med toppbar, 4 KPI-kort, 1-linjes markedspuls og Toppkandidater
- AnalBots bindende krav #1 (KPI-kort 4: 'Høy risiko · papirbok', '{d} d · under måling', 30-lukkede-lås)
- AnalBots bindende krav #2 (Markedspuls-badge: 'Papirbok-regime: halv størrelse', aldri 'Halver nye')
- AnalBots bonus (KPI-kort 2: '· {N} uten' dynamisk når tickere mangler risikoklasse)
- Opprydding på Signal-boka (portefolje.html): H1 'Signal-boka', 0 synlig 'rules_v1' utenfor lukket Regler
"""
from __future__ import annotations

import re
import shutil

import pytest

from signaltool import graf0612 as G6
from signaltool import overview as OV
from signaltool import portfolio_page as PP
from signaltool import site as S
from signaltool import site_layout as L
from signaltool import tabbar as TB
from signaltool import testbooks_page as TB_PAGE


def _snap(risk_off: bool = True):
    return {
        "date": "2026-12-21",
        "generated": "2026-12-21 15:07",
        "tickers": [
            {"ticker": "DFENS.OL", "name": "Fjord Defence Group ASA", "score": 6.19, "points": {"ose_contracts": 3.0},
             "stats": {"ret_5d": 0.141, "ret_20d": 0.407, "last_date": "2026-12-18"}, "_risk": {"level": "Høy", "in_universe": 1}},
            {"ticker": "PFE", "name": "Pfizer Inc.", "score": 4.80, "points": {"unusual_volume": 2.0},
             "stats": {"ret_5d": -0.073, "ret_20d": -0.063, "last_date": "2026-12-18"}, "_risk": {"level": "Lav", "in_universe": 1}},
            {"ticker": "INSTA.OL", "name": "Instabank ASA", "score": 4.79, "points": {"unusual_volume": 2.0},
             "stats": {"ret_5d": -0.112, "ret_20d": -0.116, "last_date": "2026-12-18"}, "_risk": {"level": "Middels", "in_universe": 1}},
            {"ticker": "NORISK", "name": "Uten Risiko AS", "score": 3.10, "points": {"unusual_volume": 1.0},
             "stats": {"ret_5d": 0.0, "ret_20d": None, "last_date": "2026-12-18"}},
        ],
        "oslo_universe_flags": [
            {"ticker": "DFENS.OL", "flags": {"neg_ebit": "x"}},
            {"ticker": "INSTA.OL", "flags": {}},
        ],
        "oslo_flags_meta": {"asof": "2026-12-18"},
        "regime": {"OSEBX.OL": {"below": False, "risk_off": False}, "^GSPC": {"below": risk_off, "risk_off": risk_off}},
        "mstrip": {
            "BZ=F": {"dates": ["2026-12-17", "2026-12-18"], "close": [89.66, 90.02]},
            "BTC-USD": {"dates": ["2026-12-17", "2026-12-18"], "close": [47065.0, 46406.0]},
        },
        "macro": {"inflation": {"rates": {"NO": {"rate": 4.50}}}},
        "nok_fx": {"USDNOK": [10.00]},
        "calendar": [{"date": "2026-12-22", "time": "07:00", "title": "UK BNP Q3 2026 (ONS)"}],
        "gdelt_latest": "2026-12-20",
        "themes": [],
    }


def test_sidebar_3_groups_and_no_fold_buttons():
    h = S.page("Oversikt", S.overview_html(_snap()), 0, _snap())
    assert 'I dag' in h and 'Marked &amp; analyse' in h and 'Verktøy' in h
    assert 'Kandidater</span><span class="nav-badge">4</span>' in h
    assert 'Åpne alle områder' not in h and 'Lukk alle områder' not in h
    assert 'id="folds-open"' not in h and 'id="folds-close"' not in h
    assert '.side{position:sticky;top:0;align-self:flex-start;width:212px;flex:0 0 212px' in S.CSS
    assert 'aside.side#side{background:transparent!important' in S.CSS
    assert 'left-scroll-track' in h


def test_mobile_tabbar_5_tabs_and_4_more_items():
    h = TB.html("index.html", "")
    assert [l for _, l, _ in TB.TABS] == ["Oversikt", "Kandidater", "Signal-boka", "Marked"]
    assert [l for _, l in TB.MORE] == ["Sektorer", "Nyheter & temaer", "Peter Brown", "Metode & kilder"]
    assert "60px + env(safe-area-inset-bottom" in TB.CSS


def test_analbot_binding_requirements_and_kpi2_bonus(monkeypatch):
    h = S.overview_html(_snap(risk_off=True))
    # AnalBot #2 + UxBot låst ordlyd: aldri "Halver nye"
    assert "Papirbok-regime: halv størrelse" in h
    assert "Halver nye" not in h
    # AnalBot bonus + UxBot låst ordlyd på KPI-kort 2
    assert "3 vurdert · 1 uten" in h
    # AnalBot #1 + UxBot låst ordlyd på KPI-kort 4 (når >= 30 lukkede)
    assert "Høy risiko · papirbok" in h
    assert "Signal-boka (Høy risiko)" not in h
    assert "under måling" in h
    # Fotnote med AnalBots forbehold
    assert "Poeng = sum av signalpoeng (rangering, ikke testet mot avkastning). Risiko testet for kurssvingninger." in h
    # Ekte minustegn U+2212
    assert "−7,3 %" in h

    # Test 30-lukkede-låsen på KPI-kort 4 når boken har < 30 lukkede handler
    monkeypatch.setattr(TB_PAGE, "book_data", lambda book, logs=None: {"closed": 12})
    monkeypatch.setattr(G6, "portfolio_data", lambda logs=None: {"handelsdager": 18, "bøker": {}})
    k4 = OV._kpi_paperbook_html()
    assert "Høy risiko · papirbok" in k4
    assert "12 av 30 lukkede" in k4
    assert "18 d · under måling" in k4
    assert "Kontroll" not in k4


def test_signal_boka_h1_and_no_visible_rules_v1():
    snap = _snap()
    pfd = G6.portfolio_data()
    pf_html = G6.portfolio_html(pfd, "21.12 15:07") + PP.html(snap)
    full = S.page("Signal-boka", pf_html, 0, snap)
    h1s = re.findall(r"<h1[^>]*>(.*?)</h1>", full)
    assert h1s == ["Signal-boka"]
    # Fjern innholdet inne i <details class="fold"...>...</details> (lukkede regelbokser) og <td title="...">
    without_folds = re.sub(r'<details class="fold"[^>]*>.*?</details>', "", full, flags=re.S)
    without_attrs = re.sub(r"<[^>]+>", " ", without_folds)
    assert "rules_v1" not in without_attrs


def test_browser_layout_1280_and_390(tmp_path):
    exe = shutil.which("google-chrome") or shutil.which("chromium")
    if not exe:
        pytest.skip("ingen Chrome")
    pw = pytest.importorskip("playwright.sync_api")
    snap = _snap()
    (tmp_path / "style.css").write_text(S.full_css())
    (tmp_path / "index.html").write_text(S.page("Oversikt", S.overview_html(snap), 0, snap))
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe)
        for vp, max_y in [({"width": 1280, "height": 800}, 280), ({"width": 390, "height": 844}, 360)]:
            pg = b.new_page(viewport=vp)
            pg.goto((tmp_path / "index.html").as_uri(), wait_until="load")
            pg.evaluate("const sl = document.getElementById('stale-line'); if (sl) sl.hidden = true;")
            m = pg.evaluate("""() => {
                const tr = document.querySelector('table.cand tbody tr:not([hidden])');
                const mb = document.querySelector('.mob-list .mob-row:not([hidden])');
                const el = (tr && getComputedStyle(tr).display !== 'none' && tr.getBoundingClientRect().height > 0) ? tr : mb;
                return {
                    y: Math.round(el.getBoundingClientRect().top),
                    ovX: document.documentElement.scrollWidth > window.innerWidth,
                };
            }""")
            assert m["ovX"] is False, (vp, m)
            assert m["y"] <= max_y, (vp, m, max_y)
            pg.close()
        b.close()
