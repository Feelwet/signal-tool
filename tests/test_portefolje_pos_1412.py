"""GSbot 14.12 (UxBot/AnalBot): portefolje.html – kr-akse, Sammenligning i kr, % fra samme NAV-rad, «Posisjoner og handler» og invarianten
Σ posisjoner + kontanter = NAV (±1 kr). Mot de faktiske loggene (relative krav, nattkjøringen endrer loggene) og negative tester på kopier."""
import csv
import re
import shutil
from pathlib import Path

import pytest

from signaltool import graf0612 as G
from signaltool import portfolio_pos as PP

LOGS = Path(__file__).resolve().parent.parent / "logs"
BOOKS = ("hoy_risiko_v1", "kontroll_tilfeldig_v1")
SIDEN_T = 'title="inkl. kjøpskostnad, før salgskostnad, i NOK med valutaeffekt"'
RES_T = 'title="inkl. kostnader, NOK, fra pnl_nok"' 


def _rows(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def pd_():
    return G.portfolio_data(LOGS)


@pytest.fixture(scope="module")
def data(pd_):
    return PP.build_data(pd_, LOGS)


@pytest.mark.live_logs
def test_invariant_live_posisjoner_pluss_kontanter_lik_nav(data):
    assert set(data["books"]) == set(BOOKS)
    for k, d in data["books"].items():
        assert abs(d["diff"]) <= 1.0, (k, d["diff"])
        assert abs(d["cash"] - d["cash_nav_rad"]) <= 1.0                       # kontanter fra fills = kontanter i NAV-raden


@pytest.mark.live_logs
def test_invariant_negativ_nav_forskjovet_feiler_bygget(tmp_path, pd_):
    logs = tmp_path / "logs"
    shutil.copytree(LOGS, logs, ignore=shutil.ignore_patterns("archive"))
    p = logs / "portfolio_hoy_risiko_v1_nav.csv"
    rows = _rows(p)
    end = pd_["sluttkurs_per"]
    for r in rows:
        if r["date"] == end:
            r["nav"] = str(float(r["nav"]) + 50)
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(PP.PosInvariantError) as e:
        PP.build_data(pd_, logs)
    assert "hoy_risiko_v1" in str(e.value) and "1 kr" in str(e.value)


def test_site_py_lar_invarianten_feile_bygget():
    src = (Path(__file__).resolve().parent.parent / "signaltool" / "site.py").read_text()
    i, j = src.index("except PP_InvariantError:"), src.index('print(f"portfolio.json: {ex}")')
    assert i < j and "raise" in src[i:i + 200]                               # re-reises før den generelle except Exception


def test_kr_akse_fire_merker_og_format():
    assert G.kr_mill(1_040_000) == "1,04 mill." and G.kr_mill(960_000) == "0,96 mill."
    t = G.kr_axis(976_817.91, 1_036_383.04)
    assert len(t) == 4 and t[0] <= 976_817.91 and t[-1] >= 1_036_383.04 and len({G.kr_mill(x) for x in t}) == 4


@pytest.mark.live_logs
def test_graf_kr_venstre_akse_baselinje_og_ingen_hoyreakse(pd_):
    h = G.portfolio_html(pd_, "14.12 18:00")
    assert len(re.findall(r'class="pf6-y"', h)) == 4 and "mill.</span>" in h
    assert 'class="pf6-base"' in h and 'stroke-dasharray="4 4"' in h
    assert ".pf6-y{position:absolute;left:-56px" in G.CSS and "margin:0 0 18px 56px" in G.CSS and "left:-72px;width:66px" in G.CSS and "margin-left:72px" in G.CSS
    assert "right:-44px" not in G.CSS.split("/* UxBot 06.12 (C)")[1]          # høyre indeksakse er fjernet
    assert G.PF_INK == {"solid": "#60a5fa", "dash": "#c084fc", "dot": "#94a3b8"}
    poly = re.findall(r'<polyline class="pf6-l"[^>]*stroke="(#[0-9a-f]+)"', h)
    assert poly and set(poly) <= {"#60a5fa", "#c084fc", "#94a3b8"}            # ingen rød/grønn på linjene


@pytest.mark.live_logs
def test_sammenligning_kr_er_bench_index_ganger_10000_fra_samme_rad(pd_):
    nav = {r["date"]: r for r in _rows(LOGS / "portfolio_hoy_risiko_v1_nav.csv")}
    ser = pd_["indeks"]["serie"]
    assert ser and ser[0]["nav_kr"] == 1_000_000.0
    for p in ser:
        assert p["nav_kr"] == round(float(nav[p["dato"]]["bench_index"]) * 10_000, 2)


@pytest.mark.live_logs
def test_prosent_er_nav_over_en_million_minus_en_fra_samme_rad(pd_):
    for k in BOOKS:
        nav = {r["date"]: r for r in _rows(LOGS / f"portfolio_{k}_nav.csv")}
        for p in pd_["bøker"][k]["serie"]:
            assert p["nav_kr"] == float(nav[p["dato"]]["nav"])
        last = pd_["bøker"][k]["serie"][-1]
        assert G.pct_of_kr(last["nav_kr"]) == pytest.approx(100 * (last["nav_kr"] / 1e6 - 1))
    assert G.pct_signed(1.24) == ("+1,2\u00a0%", "pf6-up") and G.pct_signed(-0.04) == ("0,0\u00a0%", "pf6-z")
    assert G.pct_signed(-2.04) == ("\u22122,0\u00a0%", "pf6-dn") and G.pct_signed(None) == ("–", "pf6-z")


@pytest.mark.live_logs
def test_tom_nav_gir_ingen_punkt_i_serien(pd_):
    for k in BOOKS:
        tom = {r["date"] for r in _rows(LOGS / f"portfolio_{k}_nav.csv") if not r["nav"]}
        assert not tom & {p["dato"] for p in pd_["bøker"][k]["serie"]}
        assert not tom & {p["dato"] for p in pd_["indeks"]["serie"]}


@pytest.mark.live_logs
def test_tabell_siden_start_og_storste_fall_farget_med_fortegn(pd_):
    h = G.portfolio_html(pd_, "14.12 18:00")
    tab = h[h.index("<tbody>"):]
    assert re.search(r'<span class="pf6-(up|dn)">[+\u2212]\d+,\d\u00a0%</span>', tab) and "pf6-dn" in tab
    assert ".pf6-up{color:#4ade80}" in G.CSS and ".pf6-dn{color:#f87171}" in G.CSS


# ---------------------------------------------------------------- posisjoner og handler
@pytest.mark.live_logs
def test_handler_bare_fills_nyeste_forst_og_antall(data):
    for k, d in data["books"].items():
        fills = [r for r in _rows(LOGS / f"portfolio_{k}_trades.csv") if r["event"] == "fill" and r["price_date"] <= d["end"] and r["price_date"] >= G.PF_START]
        assert len(d["trades"]) == len(fills) > 0                                # ikke ufylte ordre
        ds = [t["date"] for t in d["trades"]]
        assert ds == sorted(ds, reverse=True)


@pytest.mark.live_logs
def test_salg_resultat_er_pnl_nok_delt_paa_kjopsbelop_pluss_kostnad(data):
    for k, d in data["books"].items():
        fills = [r for r in _rows(LOGS / f"portfolio_{k}_trades.csv") if r["event"] == "fill" and r["price_date"] <= d["end"]]
        by_oid = {t["order_id"]: t for t in d["trades"]}
        buys: dict = {}
        n = 0
        for r in fills:
            if r["side"] == "buy":
                buys[r["ticker"]] = r
            else:
                b = buys.pop(r["ticker"])
                t = by_oid[r["order_id"]]
                assert t["pnl"] == pytest.approx(float(r["pnl_nok"]), abs=0.01)
                assert t["pct"] == pytest.approx(100 * float(r["pnl_nok"]) / (float(b["nok_value"]) + float(b["cost_nok"])), abs=0.01)
                n += 1
        assert n > 0


@pytest.mark.live_logs
def test_rettede_rader_alle_fx_rettelser_og_forsinkede_fyll(data):
    rett = [r for r in _rows(LOGS / "portfolio_fill_rettelser.csv") if r["file"].endswith("_trades.csv")]
    keys = {(r["book"], r["key"]) for r in rett}
    shown = {(k, t["order_id"]) for k, d in data["books"].items() for t in d["trades"] if t["rett"]}
    assert keys and keys <= shown                                                # alle rettede handelsrader vises med brikke
    assert {(r["book"], r["key"]) for r in rett if r["field"] == "fx"} <= shown
    assert len({(r["book"], r["key"]) for r in rett if r["field"] == "fx"}) >= 21   # alle 21 fx-rettelsene
    for r in rett:
        if r["field"] == "price_date":                                           # KOG.OL / DFENS.OL: forsinkede fyll
            t = next(t for t in data["books"][r["book"]]["trades"] if t["order_id"] == r["key"])
            assert t["ticker"] in ("KOG.OL", "DFENS.OL") and t["date"] == r["new"]


@pytest.mark.live_logs
def test_html_seksjon(data):
    h = PP.section(data, None)
    assert "<h2>Posisjoner og handler</h2>" in h and 'class="pp-tog"' in h
    assert h.count('class="pp-b"') == 2 and "Høy risiko</button>" in h and "Kontroll</button>" in h
    assert ".pp-b{flex:1 1 50%;height:44px" in PP.CSS
    assert h.count(">Resultat %</th>") == 2 and h.count(">Siden kjøp %</th>") == 2 and RES_T in h and SIDEN_T in h   # kolonnene viser %, overskriftene sier %
    assert "Vis alle (" in h and h.count('pp-tr pp-more') > 0
    assert 'class="pp-chip pp-rett"' in h and "rettet 14.12" in h and "→" in h
    # Kjøp/Salg aldri rød/grønn
    assert 'class="pp-chip pp-side">Kjøp<' in h and 'class="pp-chip pp-side">Salg<' in h and not re.search(r'pf6-(up|dn)[^>]*>(Kjøp|Salg)<', h)
    # kontanter som siste rad i hver posisjonstabell, grå
    for body in re.findall(r'<table class="pp-t pp-pos">.*?</tbody>', h, re.S):
        rows = re.findall(r'<tr class="pp-row[^"]*"', body)
        assert rows[-1] == '<tr class="pp-row pp-cash"' and rows.count('<tr class="pp-row pp-cash"') == 1


@pytest.mark.live_logs
def test_posisjoner_sortert_paa_verdi_og_rad_lenker(data):
    for d in data["books"].values():
        v = [p["value"] for p in d["positions"]]
        assert v == sorted(v, reverse=True)
        assert len(d["positions"]) == int(next(r for r in _rows(LOGS / f"portfolio_{d['key']}_nav.csv") if r["date"] == d["end"])["n_open"])
    h = PP.section(data, {"AFG_OL"})
    assert 'href="ticker/AFG_OL.html"' in h and 'href="ticker/DLTR.html"' not in h               # lenker bare til sider som finnes


@pytest.mark.live_logs
def test_grunn_bare_loggfelt(data):
    for d in data["books"].values():
        for t in d["trades"]:
            if t["side"] == "sell":
                assert t["chips"] in (["20 handelsdager"], ["rødt flagg"]) or len(t["chips"]) <= 1


# ---------------------------------------------------------------- rettelser 14.12 (AnalBot/UxBot)
@pytest.mark.live_logs
def test_grunn_brikker_skilt_og_type_ikke_logget(data):
    h = PP.section(data, None)
    assert "ose_contractwatch" not in h and "peadhold" not in h
    assert '<span class="pp-chip">ose_contract</span><span class="pp-sep"> · </span><span class="pp-chip">watch</span>' in h
    assert 'title="type ikke logget">–</span>' in h
    for d in data["books"].values():
        for t in d["trades"]:
            if t["side"] == "buy":
                assert all(isinstance(c, tuple) for c in t["chips"])


@pytest.mark.live_logs
def test_to_indekslinjer_fra_egen_bench_index(pd_):
    h = G.portfolio_html(pd_, "14.12 18:00")
    lines = re.findall(r'<polyline class="pf6-l" data-k="([^"]+)"[^>]*stroke="(#[0-9a-f]+)" stroke-width="([\d.]+)"([^>]*)>', h)
    by = {}
    for k, c, w, rest in lines:
        by.setdefault(k, []).append((c, w, rest))
    assert set(by) == {"hoy_risiko_v1", "kontroll_tilfeldig_v1", "indeks", "indeks_kontroll"}
    assert by["hoy_risiko_v1"][0][:2] == ("#60a5fa", "2.5") and by["kontroll_tilfeldig_v1"][0][:2] == ("#c084fc", "2.5")
    for k, col in (("indeks", "#60a5fa"), ("indeks_kontroll", "#c084fc")):
        c, w, rest = by[k][0]
        assert (c, w) == (col, "1.5") and 'stroke-opacity="0.6"' in rest and 'stroke-dasharray="1.5 4"' in rest
    assert "#94a3b8" not in {c for _, c, _, _ in lines}
    nav = {b: {r["date"]: r for r in _rows(LOGS / f"portfolio_{b}_nav.csv")} for b in BOOKS}
    for p in pd_["indeks"]["serie"]:
        assert p["nav_kr"] == round(float(nav["hoy_risiko_v1"][p["dato"]]["bench_index"]) * 10_000, 2)
    for p in pd_["indeks"]["kontroll_bench_index"]:
        assert p["nav_kr"] == round(float(nav["kontroll_tilfeldig_v1"][p["dato"]]["bench_index"]) * 10_000, 2)


def test_indeks_etikett_12px_normal_og_legend_to_rader():
    assert ".pf6-end.pf6-end-ix b{font-size:12px;font-weight:400}" in G.CSS
    assert ".pf6-legw{display:block}" in G.CSS and "height:20px" in G.CSS


@pytest.mark.live_logs
def test_trykkflate_og_overleggslenke(data):
    assert ".pp-a{height:48px;display:flex;flex-direction:column;align-items:flex-end;justify-content:center" in PP.CSS and ".pp-tk .pp-a{align-items:flex-start}" in PP.CSS   # 48 px celle, kolonne så «åpen» står under tallet
    assert ".pp-ov::after{content:'';position:absolute;inset:0}" in PP.CSS
    assert "span.pp-a:hover" not in PP.CSS
    h = PP.section(data, None)
    assert h.count('class="pp-ov"') > 0
    h2 = PP.section(data, set())                                   # ingen tickersider: ingen lenker
    assert 'class="pp-ov"' not in h2 and 'href="ticker/' not in h2


# ---------------------------------------------------------------- rettelser v4 (14.12): to indeksrader i tabellen og 16 px kant ved 390
@pytest.mark.live_logs
def test_tabell_to_indeksrader_fra_egen_bench_index(pd_):
    h = G.portfolio_html(pd_, "14.12 19:00")
    tab = h[h.index('<table class="pf6-t">'):]
    rows = re.findall(r'<tr class="pf6-ix"[^>]*>(.*?)</tr>', tab, re.S)
    assert len(rows) == 2
    names = [re.sub("<[^>]+>", "", r).split("|")[0] for r in rows]
    assert "<td title=\"bench_index hoy_risiko_v1\">Høy risiko indeks</td>" in rows[0]
    assert "<td title=\"bench_index kontroll_tilfeldig_v1\">Kontroll indeks</td>" in rows[1]
    assert "Sammenligning" not in tab
    nav = {b: {r["date"]: r for r in _rows(LOGS / f"portfolio_{b}_nav.csv")} for b in BOOKS}
    end = pd_["sluttkurs_per"]
    for row, b in zip(rows, BOOKS):
        pct = 100 * (float(nav[b][end]["bench_index"]) * 10_000 / 1_000_000 - 1)
        t, _ = G.pct_signed(pct)
        assert t in re.sub("<[^>]+>", "", row)
    assert pd_["indeks"]["kontroll"]["siden_start_pct"] == pytest.approx(
        100 * (pd_["indeks"]["kontroll_bench_index"][-1]["nav_kr"] / 1_000_000 - 1), abs=0.01)


def test_tabell_16px_kant_ved_390():
    mob = G.CSS.split("@media(max-width:768px){", 1)[1]
    assert ".pf6-t th:first-child,.pf6-t td:first-child{padding-left:16px}" in mob
    assert ".pf6-t th:last-child,.pf6-t td:last-child{padding-right:16px}" in mob
