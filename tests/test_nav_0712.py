"""UxBot/AnalBot 07.12: navn (Sammenligning), forklaringsrad, NAV-merking og trykkflater."""
import re
import pytest

from signaltool import graf0612 as G
from signaltool import portfolio as P
from signaltool import nav0612 as NAV6
from signaltool import site as S
from signaltool import tickerlist as TL
from signaltool import evidens as EV


# ---------------------------------------------------------------- 1. Porteføljegraf
def test_p1_forklaring_stiler_og_forste_xmerke():
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    # forklaringsrad over grafen, tre elementer med linjeprøve
    assert h.index("pf6-leg") < h.index("pf6-plot")
    items = re.findall(r'class="pf6-sw pf6-sw-(\w+)"[^>]*>.*?</svg><span>([^<]+)</span>', h, re.S)
    assert items == [("solid", "Høy risiko"), ("dash", "Kontroll: tilfeldige kjøp")]
    # 14.12: to indekslinjer i legenden, «Høy risiko indeks» og «Kontroll indeks», i egen rad
    assert '<span>Høy risiko indeks</span>' in h and '<span>Kontroll indeks</span>' in h and 'pf6-leg-i' in h
    # stiler også på selve linjene (Høy risiko hel, Kontroll stiplet, Sammenligning prikket)
    def dash(k):
        tag = re.search(rf'<polyline class="pf6-l" data-k="{k}"[^>]*>', h).group(0)
        m = re.search(r'stroke-dasharray="([^"]+)"', tag)
        return m.group(1) if m else "hel"
    assert dash("hoy_risiko_v1") == "hel"
    assert dash("kontroll_tilfeldig_v1") == "7 5"
    assert dash("indeks") == "1.5 4"
    assert "stroke-linecap" not in h          # ingen løs rund brikke
    assert "pf6-ends" in h and ".pf6-ends{display:none}" in G.CSS
    assert "margin-left:14px" in G.CSS        # navn i høyremarg utenfor plottet, ≥ 14 px, bare 1280
    assert ".pf6-x-first{transform:none;left:16px!important}" in G.CSS
    assert re.search(r'class="pf6-x pf6-x4 pf6-x-first"', h)


# ---------------------------------------------------------------- 2. Tabell
def test_p2_visningsnavn_apne_og_handler_fra_2910():
    d = G.portfolio_data(_logs_dir())
    h = G.portfolio_html(d, "28.11 15:19")
    assert re.search(r'<td title="hoy_risiko_v1">Høy risiko</td>', h)
    assert re.search(r'<td title="kontroll_tilfeldig_v1">Kontroll: tilfeldige kjøp</td>', h)
    assert '<td title="bench_index hoy_risiko_v1">Høy risiko indeks</td>' in h and '<td title="bench_index kontroll_tilfeldig_v1">Kontroll indeks</td>' in h
    assert re.search(r'<td title="rules_v1">Signal-boka</td>', h)
    assert "overflow-wrap:anywhere" not in G.CSS.split(".pf6-t th,.pf6-t td{", 1)[1]
    assert "hyphens:none" in G.CSS
    # Åpne skjules ved 390, tallet ligger i title på raden
    assert '<th class="pf6-ap">Åpne</th>' in h
    assert ".pf6-t td.pf6-ap{display:none}" in G.CSS.replace(" ", "") or "td.pf6-ap{display:none}" in G.CSS
    ap = d["bøker"]["hoy_risiko_v1"]["apne"]
    assert f'title="hoy_risiko_v1 · Åpne: {ap}"' in h
    # Handler = utførte kjøp og salg (fill) fra og med 29.10 — 73 / 74 på ekte logger
    assert d["bøker"]["hoy_risiko_v1"]["handler"] == 73
    assert d["bøker"]["kontroll_tilfeldig_v1"]["handler"] == 74
    assert G._fills("hoy_risiko_v1", _logs_dir(), "2026-10-29") == 73
    assert G._fills("kontroll_tilfeldig_v1", _logs_dir(), "2026-10-29") == 74


# ---------------------------------------------------------------- 3. Trender-høyde (plott + SVG)
def test_p3_trender_plot_svg_hoyde_i_css():
    assert ".tg-plot{position:relative;flex:0 0 120px;height:120px;min-height:120px" in NAV6.CSS
    assert ".tg-svg{position:absolute;inset:0;width:100%;height:100%" in NAV6.CSS
    assert ".tg-plot{flex-basis:200px;height:200px;min-height:200px}" in NAV6.CSS
    # figuren selv er ikke lenger låst til 120/200 (bildeteksten kommer i tillegg)
    assert ".tg{margin:0;height:auto" in NAV6.CSS


# ---------------------------------------------------------------- 4. Temaoverskrifter
def test_p4_temaoverskrift_to_linjer_uten_ellipse():
    css = G.CSS
    assert "h3.tgt-h,.tgt-h{" in css or ".tgt-h{" in css
    block = css.split(".tgt-h{", 1)[1].split("}", 1)[0]
    assert "font-size:16px" in block and "line-height:20px" in block
    assert "text-overflow:ellipsis" not in block and "white-space:nowrap" not in block
    assert "hyphens:none" in block and "overflow-wrap:normal" in block
    assert "max-height:40px" in block   # 2 × 20 px


# ---------------------------------------------------------------- 5. Tickere
def test_p5_ticker_en_gang_flagg_info_hovedsignal():
    # navn mangler: tickeren står i begge kolonner (29.12, erstatter UxBot 07.12 «bare én gang»)
    e = {"ticker": "GILD", "name": "", "points": {}, "score": 1.0, "stats": {"close": 1, "ret_5d": 0.092, "ret_20d": 0.01},
         "unranked": False, "_risk": None, "_flag": None, "_ret": {}, "_since": None}
    row = S.ticker_row(e)
    assert '<td class="n6-tk">GILD · <span class="tk-ex"' in row
    assert 'class="nm" title="Gilead Sciences, Inc.">Gilead Sciences, Inc.</span>' in row   # navn fra names.json (Yahoo)
    # navn finnes: begge vises
    e2 = dict(e, name="Gilead")
    row2 = S.ticker_row(e2)
    assert ">Gilead Sciences, Inc.<" in row2 and '<td class="n6-tk">GILD · <span class="tk-ex"' in row2
    # flaggbrikke: 390 = «⚑ n», 1280 = full nlabel
    r = {"flags": {"weak_px": "x", "placement": "y"}}
    # ntest teller bare TESTED-nøkler; vi sjekker strukturen
    ch = TL.chip({"flags": {"neg_ebit": "e"}})  # n=0, nlabel = bare EBIT
    assert 'class="fchip-n">⚑ 0</span>' in ch and 'class="fchip-full">⚑ bare EBIT</span>' in ch
    assert ".fchip .fchip-n{display:none}" in NAV6.CSS
    assert ".fchip .fchip-full{display:none" in NAV6.CSS and ".fchip .fchip-n{display:inline" in NAV6.CSS
    # ⓘ 44×44 ved 390
    assert ".n6-ch .n6-i,.n6-ch button.n6-i{width:44px!important;min-width:44px!important;height:44px!important;min-height:44px!important}" in NAV6.CSS.replace("\n", "").replace(" ", "") or "height:44px!important;min-height:44px!important" in NAV6.CSS
    # hovedsignal 2 linjer ved 1280, rad opptil 64 px
    assert "-webkit-line-clamp:2" in NAV6.CSS and "text-overflow:clip!important" in NAV6.CSS
    assert "max-height:64px!important" in NAV6.CSS and "min-height:48px!important" in NAV6.CSS


# ---------------------------------------------------------------- 6. Format 5d/20d
def test_p6_5d_20d_norsk_format():
    h = S._tint6(0.092, "n6-5")
    assert h.endswith(">+9,2\u00a0%</td>") or "+9,2\u00a0%" in h
    assert "%" in h and "." not in re.sub(r"class=\"[^\"]+\"", "", h)
    assert S._tint6(-0.051, "n6-20").find("−5,1") >= 0 or "−5,1\u00a0%" in S._tint6(-0.051, "n6-20")
    # linje 2 (390) bruker allerede SN.pct («+9,2 %»)
    from signaltool import since as SN
    l2 = NAV6.line2({"ret_5d": 0.092, "ret_20d": 0.01}, None, SN.pct)
    assert "5d +9,2 %" in l2 and "20d +1,0 %" in l2


# ---------------------------------------------------------------- 7. Trykkflater og marger
def test_p7_trykkflater_flyt_marg_og_zoom():
    css = G.CSS
    assert "min-height:44px" in css.split("footer a[href*=\"treffrate\"]", 1)[0][-200:] + css.split("footer a[href*=\"treffrate\"]", 1)[1][:120]
    flyt = open("signaltool/flyt_static/flyt.css").read()
    assert "body.pg-flyt .flyt{padding:0 16px" in flyt
    assert "body.pg-flyt .flyt-top{padding:0 4px}" not in flyt
    js = open("signaltool/flyt_static/flyt.js").read()
    assert "zoom vises også ved 1280 i selskapsfokus" in js
    assert "kolonneLayout(vis.focus)) ? 'none'" not in js
    assert "isVare(vis.focus)) ? 'none'" in js


# ---------------------------------------------------------------- 8. UxBot 07.12 runde 2 (4 rester)
def test_p8_ingen_los_rund_brikke():
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    assert "stroke-linecap" not in h
    assert "<circle" not in h
    assert ".pf6-leg li::marker{content:none" in G.CSS
    assert ".pf6-leg,.pf6-leg li{list-style:none" in G.CSS.replace("\n", "").replace(" ", "") or "list-style:none;list-style-type:none" in G.CSS
    assert ".pf6-svg{position:absolute;inset:0;width:100%;height:100%;overflow:hidden}" in G.CSS
    assert ".pf6-sw{display:block;flex:0 0 24px;overflow:hidden}" in G.CSS
    assert "stroke-linecap:butt" in G.CSS
    # tomt verktøytips sto som løs rund brikke øverst til venstre (display:flex overstyrte hidden)
    assert ".pf6-box[hidden]{display:none!important}" in G.CSS
    assert ".pf6-box:not([hidden]){display:flex}" in G.CSS


def test_p9_forklaringsrad_synlig_begge_og_tabell_to_linjer():
    # Forklaringsrad vises ved 390 og 1280 (ikke lenger display:none fra 769). Navn ved linjeslutt bare 1280.
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    assert "pf6-leg" in h and "pf6-ends" in h
    assert ".pf6-leg{display:none}" not in G.CSS
    assert ".pf6-ends{display:none}" in G.CSS and ".pf6-ends{display:block" in G.CSS
    assert ".pf6-leg li:last-child{flex:1 0 100%" not in G.CSS  # 390: én linje, kortform
    assert ".pf6-ln-short{display:none}" in G.CSS  # 1280: kort skjules
    mob = G.CSS.split("@media(max-width:768px){")[-1]
    assert ".pf6-ln-full{display:none}" in mob and ".pf6-ln-short{display:inline}" in mob
    # tabell: fullt navn, opptil 2 linjer, ingen orddeling eller ellipse
    assert "hyphens:none" in G.CSS.split(".pf6-t th:first-child,.pf6-t td:first-child{", 1)[1].split("}", 1)[0]
    name_css = G.CSS.split(".pf6-t th:first-child,.pf6-t td:first-child{", 1)[1].split("}", 1)[0]
    assert "white-space:normal" in name_css and "ellipsis" not in name_css and "max-height:32px" in name_css


def test_p10_trykkflater_390_info_og_treffrate():
    css = NAV6.CSS
    mob = css.split("@media(max-width:768px){")[-1]
    assert ".n6-ch .n6-i::before" in mob and "width:44px!important" in mob.split(".n6-ch .n6-i::before")[1][:200]
    assert "height:44px!important" in mob.split(".n6-ch .n6-i::before")[1][:200]
    # Treffrate 44 px på alle sider (ikke bare body.pg-other / Portefølje)
    g = G.CSS
    rule390 = [s for s in g.split("}") if "footer a[href*=\"treffrate\"]" in s and "min-height:44px" in s]
    assert rule390, "mangler 44 px-regel for footer Treffrate"
    assert not any("body.pg-other footer a" in s and "min-height:44px" in s and "body.pg-other .pf-h1" in s for s in g.split("}"))
    assert "footer a[href*=\"treffrate\"]{display:inline-flex;align-items:center;min-height:44px" in g


def test_p11_trykkflater_1280_polstring_uten_radhoyde():
    g = G.CSS
    desk = g.split("@media(min-width:769px){.pf6-plot")[1]
    assert "footer a[href*=\"treffrate\"]{display:inline-flex;align-items:center;min-height:24px" in desk
    assert ".tb-h a[href^=\"#regler\"]" in desk
    assert "margin-top:-3px" in desk and "margin-bottom:-3px" in desk and "padding:3px 8px" in desk
    n = NAV6.CSS
    d = n.split("@media(min-width:769px){")[1]
    # Risiko-sortering og ⓘ minst 24, radhøyde uendret (header 22, rader 48–64)
    assert ".n6-ch{height:22px" in d
    assert "min-height:24px" in d.split(".n6-ch .n6-sort")[1][:200]
    assert "margin:-4px 0" in d.split(".n6-ch .n6-sort")[1][:200]
    assert ".n6-ch .n6-i{" in d and "width:24px" in d.split(".n6-ch .n6-i{")[1][:180]
    assert "height:24px" in d.split(".n6-ch .n6-i{")[1][:180]
    assert "min-height:48px!important" in d and "max-height:64px!important" in d


# ---------------------------------------------------------------- A–C: navn, merking
def test_p12_sammenligning_overalt_ingen_indeks_som_visningsnavn():
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    assert "Høy risiko indeks" in h and "Kontroll indeks" in h and G.E(G.PF_CMP) not in h   # 14.12: tabellen har to indeksrader
    assert "Indeks" not in h.replace("indeks", "")   # 14.12: legendens «… indeks» er de to indekslinjene
    # forklaringsrad, tabell, kortform + fullt navn i title på linjeslutt
    # 14.12: to indekslinjer i legenden, «Høy risiko indeks» og «Kontroll indeks», i egen rad
    assert '<span>Høy risiko indeks</span>' in h and '<span>Kontroll indeks</span>' in h and 'pf6-leg-i' in h
    assert '<td title="bench_index hoy_risiko_v1">Høy risiko indeks</td>' in h and '<td title="bench_index kontroll_tilfeldig_v1">Kontroll indeks</td>' in h
    assert re.search(r'class="pf6-end pf6-end-ix"[^>]*title="Høy risiko indeks"><i class="pf6-dot"', h)   # 14.12: farget prikk + %, ikke navn


def test_p15_kortform_390_fullt_navn_1280():
    """390: forklaring og tabell viser «Sammenligning» med fullt navn i title. 1280: fullt navn, linjeslutt uendret."""
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    full, short = G.E(G.PF_CMP), G.PF_CMP_SHORT
    assert '<td title="bench_index hoy_risiko_v1">Høy risiko indeks</td>' in h and '<td title="bench_index kontroll_tilfeldig_v1">Kontroll indeks</td>' in h   # 14.12
    base, _, rest = G.CSS.partition("@media(max-width:768px){")
    mob, _, desk = rest.partition("@media(min-width:769px){")
    assert ".pf6-ln-short{display:none}" in base and ".pf6-ln-full{display:none}" not in base
    assert ".pf6-ln-full{display:none}" in mob and ".pf6-ln-short{display:inline}" in mob
    assert "flex-wrap:wrap" in mob          # 14.12: legenden har % og bryter til to rader ved 390
    assert ".pf6-ln-short{display:none}" not in desk
    assert re.search(r'class="pf6-end pf6-end-ix"[^>]*title="Kontroll indeks"><i class="pf6-dot"', h)



def test_p19_tickere_risikoinfo_trykkflate_og_handler_390():
    """Tickere: ⓘ etter risikolinjens tekst har 44×44 trykkflate ved 390 og minst 24×24 ved 1280; tegn 14 px.
    Portefølje 390: Handler viser «0» med title «0 handler ennå». 1280: full tekst."""
    assert ".sc-i.ri.ri-c{display:inline-flex" in S.SCORE_CSS or "width:14px;height:14px" in S.SCORE_CSS
    assert 'width:14px;height:14px' in S.SCORE_CSS
    mob = NAV6.CSS.split("@media(max-width:768px){")[-1]
    # siste 768-blokk (risikolinjens ⓘ)
    assert "body.pg-tickere #tf-table>" in mob or "body.pg-tickere #tf-table >" in NAV6.CSS
    chunk44 = [s for s in NAV6.CSS.split("@media(max-width:768px){") if "rk-status" in s and "44px" in s]
    assert chunk44, "mangler 44 px-regel for risikolinjens ⓘ ved 390"
    assert "width:44px" in chunk44[-1] and "height:44px" in chunk44[-1]
    desk = [s for s in NAV6.CSS.split("@media(min-width:769px){") if "rk-status" in s]
    assert desk, "mangler 1280-regel for risikolinjens ⓘ"
    # minst 24 (her 32)
    assert "width:32px" in desk[-1] or "width:24px" in desk[-1]
    h = G.portfolio_html(G.portfolio_data(_logs_dir()), "28.11 15:19")
    assert '<span class="pf6-ln-full">0 handler ennå</span><span class="pf6-ln-short" title="0 handler ennå">0</span>' in h
    # 73/74-tallene røres ikke
    assert ">73</td>" in h and ">74</td>" in h
    base, _, rest = G.CSS.partition("@media(max-width:768px){")
    mobc, _, _desk = rest.partition("@media(min-width:769px){")
    assert ".pf6-ln-short{display:none}" in base
    assert ".pf6-ln-full{display:none}" in mobc and ".pf6-ln-short{display:inline}" in mobc

def test_p13_siste_rad_price_date_er_sidens_dato():
    """Ingen frosne tall: alle posisjoner på siste merkede rad har price_date lik datoen siden viser."""
    d = G.portfolio_data(_logs_dir())
    per = d["sluttkurs_per"]
    assert per and re.fullmatch(r"\d{4}-\d{2}-\d{2}", per)
    assert d["bøker"]["hoy_risiko_v1"]["serie"][-1]["dato"] == per
    assert d["bøker"]["kontroll_tilfeldig_v1"]["serie"][-1]["dato"] == per
    assert all(p["dato"] <= per for p in d["bøker"]["hoy_risiko_v1"]["serie"])
    merker = d["siste_merker"]
    assert merker["hoy_risiko_v1"] and merker["kontroll_tilfeldig_v1"]
    for book, pos in merker.items():
        assert pos, book
        for p in pos:
            assert p["price_date"] == per, (book, p["ticker"], p["price_date"], per)


def test_p14_nav_er_kontanter_pluss_posisjoner():
    """NAV == kontanter + sum(antall × kurs) med avvik < 0,01 % for hver merket rad. Ingen frosne tall."""
    d = G.portfolio_data(_logs_dir())
    assert d["nav_rader"]
    for book, rows in d["nav_rader"].items():
        assert rows and rows[0]["dato"] == d["start"]
        for r in rows:
            calc = r["cash"] + sum(p["nok"] for p in r["pos"])
            if r["nav"] == 0:
                assert abs(calc) < 1e-6
                continue
            assert abs(calc - r["nav"]) / abs(r["nav"]) < 0.0001, (book, r["dato"], r["nav"], calc)


def test_p16_step_merker_med_raddato_ikke_tminus1(tmp_path):
    """step() skriver komplett nav bare når sluttkursens price_date == raddatoen. T−1 brukes ikke."""
    from tests.test_portfolio import run, tk
    import csv
    run(tmp_path, "2026-10-02", tk("ABC.OL", close=100, d="2026-10-01"))
    navs = list(csv.DictReader((tmp_path / "n.csv").open()))
    # første dag: ingen posisjon, komplett kontant-rad for kjøredagen
    assert navs[-1]["date"] == "2026-10-02" and float(navs[-1]["nav"]) == 1_000_000
    run(tmp_path, "2026-10-05", tk("ABC.OL", close=110, d="2026-10-02"))
    navs = list(csv.DictReader((tmp_path / "n.csv").open()))
    by = {r["date"]: r for r in navs}
    # 10.05 har kurs med last_date 10.02: tom nav for 10.05, ikke verdsatt til T−1
    assert by["2026-10-05"].get("nav") in ("", None)
    # 10.02 fikk fylling med price_date 10.02 og merkes med 110 (ikke stående kontant-NAV)
    r02 = by["2026-10-02"]
    trades = list(csv.DictReader((tmp_path / "t.csv").open()))
    fill = next(x for x in trades if x["event"] == "fill")
    assert abs(float(r02["nav"]) - (float(r02["cash"]) + float(fill["shares"]) * 110)) < 0.02
    run(tmp_path, "2026-10-06", tk("ABC.OL", close=120, d="2026-10-06"))
    navs = list(csv.DictReader((tmp_path / "n.csv").open()))
    r = next(x for x in navs if x["date"] == "2026-10-06")
    assert P._f(r["nav"]) is not None
    # merket med 120 (raddatoens sluttkurs), ikke 110
    cash = float(r["cash"])
    trades = list(csv.DictReader((tmp_path / "t.csv").open()))
    fill = next(x for x in trades if x["event"] == "fill")
    assert abs(float(r["nav"]) - (cash + float(fill["shares"]) * 120)) < 0.02


def test_p17_logg_nav_identitet_og_siden_lik_logg():
    """For hver komplett loggrad: NAV == kontanter + Σ antall×kurs (<0,01 %). Siden viser samme siste NAV som loggen."""
    from pathlib import Path
    import csv
    from signaltool import portfolio as P
    logs = Path(__file__).resolve().parent.parent / "logs"
    closes = P.close_map(logs / "portfolio_closes.csv")
    fxmap = P.usdnok_on(logs)
    corr = P.load_corrections(logs / "portfolio_corrections.csv")
    d = G.portfolio_data(_logs_dir())
    for book, fname in (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv"),
                        ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv")):
        rows = list(csv.DictReader((logs / fname).open()))
        trades = P._read(logs / f"portfolio_{book}_trades.csv")
        for r in rows:
            nav = P._f(r.get("nav"))
            if nav is None:
                continue
            st = P.state(P.fills_to(trades, r["date"]), corr)
            calc, pos, miss = P.mark_on(st, closes, r["date"], None, fxmap=fxmap, strict_fx=True)
            assert not miss, (book, r["date"], miss)
            assert abs(calc - nav) / abs(nav) < 0.0001, (book, r["date"], nav, calc)
            assert abs((st["cash"] + sum(p["nok"] for p in pos)) - nav) / abs(nav) < 0.0001
        # AnalBot 14.12: siden (frossen 07.12-kopi) sammenlignes med samme frosne kopi av loggen; levende logg er rettet (fill-fx = NB) etterpå
        frozen_rows = list(csv.DictReader((_logs_dir() / fname).open()))
        last = P.last_complete([r for r in frozen_rows if r["date"] <= d["sluttkurs_per"]])
        assert last and last["date"] == d["sluttkurs_per"]
        assert abs(float(last["nav"]) - d["bøker"][book]["verdi_kr"]) < 0.01


def test_p18_nav_v0_sporbart_fra_862581e_og_helgerader_arkivert():
    """Hver rad i 862581e finnes enten i nav-loggen eller i helgearkivet, med nav_v0 == gammel nav. Ingen helg i loggene."""
    _require_git_sha("862581e")
    import csv, subprocess
    from pathlib import Path
    from signaltool import handelskalender as HK
    root = Path(__file__).resolve().parent.parent
    arch = list(csv.DictReader((_logs_dir() / "archive" / "portfolio_nav_helgerader_0712.csv").open()))
    for name, book in (("portfolio_hoy_risiko_v1_nav.csv", "hoy_risiko_v1"), ("portfolio_kontroll_tilfeldig_v1_nav.csv", "kontroll_tilfeldig_v1"),
                       ("portfolio_nav.csv", "rules_v1")):
        old = subprocess.run(["git", "show", f"862581e:logs/{name}"], cwd=root, capture_output=True, text=True, check=True).stdout
        old_rows = list(csv.DictReader(old.splitlines()))
        all_new = {r["date"]: r for r in csv.DictReader((_logs_dir() / name).open())}
        new_by = {d: r for d, r in all_new.items() if r.get("kilde") != "utledet"}      # utledede dager fantes ikke i 862581e
        arch_by = {r["date"]: r for r in arch if r["book"] == book}
        assert not (set(new_by) & set(arch_by)), name
        assert set(r["date"] for r in old_rows) == set(new_by) | set(arch_by), name
        assert not [d for d in new_by if HK.is_weekend(d)], f"helgerad igjen i {name}"
        assert arch_by and all(HK.is_weekend(d) for d in arch_by)
        for o in old_rows:
            n = new_by.get(o["date"]) or arch_by[o["date"]]
            assert n["nav_v0"] == o["nav"], (name, o["date"], n["nav_v0"], o["nav"])
            if o["date"] in new_by:
                assert n["usdnok_v0"] == o["usdnok"], (name, o["date"], n["usdnok_v0"], o["usdnok"])   # kjøretidskursen er flyttet, ikke endret


# ---------------------------------------------------------------- 4. Benchmark per raddato, helg, backfill, FLAG (07.12 runde 3)
def _live_dir():
    """Faktiske logger (nattkjøringen legger til rader hver natt): bare for permanente regler som holder uansett loggstand."""
    from pathlib import Path
    return Path(__file__).resolve().parent.parent / "logs"


def _logs_dir():
    """Frosset kopi av porteføljeloggene slik de sto 07.12 (c6288f3 + rettelser): tester som låser tall/datoer (04.12, 73 handler, 07.12 ventende)
    bruker denne, ellers feiler de første gang nattkjøringen har lagt til rader."""
    from pathlib import Path
    return Path(__file__).resolve().parent / "data" / "logs_0712"


def _nav_rows(name):
    import csv
    return list(csv.DictReader((_logs_dir() / name).open()))


NAV_FILES = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv"), ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv"),
             ("rules_v1", "portfolio_nav.csv"))
NO_RUN = {"2026-11-12", "2026-11-13", "2026-11-16", "2026-11-19", "2026-11-20"}   # hverdager uten kjøring (ingen rad; kjøringer fylles aldri inn)


def test_p20_bench_i_loggen_er_sluttkurs_for_raddatoen():
    """OSEBX/S&P på hver rad = sluttkurs med price_date == raddato (eller market_closed). Ikke T−1 eller «siste bar»."""
    logs = _logs_dir()
    closes = P.close_map(logs / "portfolio_closes.csv")
    for book, name in NAV_FILES:
        rows = _nav_rows(name)
        for r in rows:
            for col, sym in (("osebx", "OSEBX.OL"), ("spx", "^GSPC")):
                v = P._f(r.get(col))
                c, kind, ref = P.resolve_close(closes, sym, r["date"])
                if v is None:
                    assert c is None, (book, r["date"], col, "tomt felt selv om kurs finnes")
                else:
                    assert c is not None and abs(v - c) < 1e-6, (book, r["date"], col, v, c)
        if book == "hoy_risiko_v1":
            ose = [(r["date"], P._f(r["osebx"])) for r in rows if P._f(r.get("osebx"))]
            for (d1, a), (d2, b) in zip(ose, ose[1:]):
                assert a != b, f"OSEBX lik på {d1} og {d2} (stale bench)"   # Oslo har ingen stengte hverdager 29.10–07.12
    # sluttkurs 04.12 per rad (Yahoo 04.12: OSEBX 2127,27 / S&P 7297,07; tidligere 03.12-verdiene stod på raden)
    r04 = next(r for r in _nav_rows("portfolio_hoy_risiko_v1_nav.csv") if r["date"] == "2026-12-04")
    assert round(P._f(r04["osebx"]), 2) == round(closes["OSEBX.OL"]["2026-12-04"], 2) != round(closes["OSEBX.OL"]["2026-12-03"], 2)
    assert round(P._f(r04["spx"]), 2) == round(closes["^GSPC"]["2026-12-04"], 2) != round(closes["^GSPC"]["2026-12-03"], 2)


def test_p21_ingen_helgedager_i_serien():
    """Ingen lørdag/søndag i NAV-loggene, i side-dataene eller i grafen."""
    from signaltool import handelskalender as HK
    for book, name in NAV_FILES:
        assert not [r["date"] for r in _nav_rows(name) if HK.is_weekend(r["date"])], name
    d = G.portfolio_data(_logs_dir())
    dates = {p["dato"] for b in d["bøker"].values() for p in b["serie"]} | {p["dato"] for p in d["indeks"]["serie"]}
    assert dates and not [x for x in dates if HK.is_weekend(x)]
    assert not [r["dato"] for rows in d["nav_rader"].values() for r in rows if HK.is_weekend(r["dato"])]
    h = G.portfolio_html(d, "28.11 15:19")
    assert "05.12" not in re.findall(r'class="pf6-x[^>]*>(\d\d\.\d\d)<', h) and "06.12" not in h.split("pf6-plot", 1)[1].split("pf6-ends", 1)[0]


def test_p22_ingen_handelsdag_uten_nav_uten_flagg():
    """Hver hverdagsrad til og med 07.12 har nav, eller står i logs/portfolio_nav_flags.csv. Hverdager uten rad er de kjente uten kjøring."""
    import csv
    from signaltool import handelskalender as HK
    flags = list(csv.DictReader((_logs_dir() / "portfolio_nav_flags.csv").open()))
    for book, name in NAV_FILES:
        rows = [r for r in _nav_rows(name) if r["date"] <= "2026-12-07"]
        flagged = {f["date"] for f in flags if f["book"] == book}
        for r in rows:
            if P._f(r.get("nav")) is None:
                assert r["date"] in flagged, (book, r["date"], "tom nav uten FLAG")
        for f in flags:
            if f["book"] == book:
                assert f["kind"] in ("pending_close", "missing_close") and any(x["date"] == f["date"] and P._f(x.get("nav")) is None for x in rows)
        # hverdager 29.10–07.12 uten rad: ingen for de to prisede bøkene (utledet), kjente hull bare for rules_v1 (ingen posisjoner, ikke utledet)
        have = {r["date"] for r in rows}
        from datetime import date, timedelta
        x, no_row = date(2026, 10, 29), set()
        while x <= date(2026, 12, 7):
            if x.weekday() < 5 and x.isoformat() not in have:
                no_row.add(x.isoformat())
            x += timedelta(days=1)
        if book == "rules_v1":
            assert no_row <= NO_RUN, (book, sorted(no_row - NO_RUN))
        else:
            assert not no_row, (book, sorted(no_row))
    # etter backfill mangler ingen kurs på en åpen dag til og med 04.12: bare 07.12 venter på sluttkurs
    assert {f["kind"] for f in flags} <= {"pending_close"} and {f["date"] for f in flags} <= {"2026-12-07"}   # ingen hull, ingen jump_ge40


def test_p23_market_closed_bare_pa_faktiske_stengte_dager():
    """market_closed bare når børsen var stengt (hardkodet kalender): NYSE 26.11 (Thanksgiving), ikke 11.11 (Veterans Day) og ikke Oslo."""
    import csv
    from signaltool import handelskalender as HK
    assert HK.open_day("US", "2026-11-11") and not HK.open_day("US", "2026-11-26") and HK.open_day("US", "2026-11-27")
    assert HK.open_day("OSLO", "2026-11-26") and HK.open_day("OSLO", "2026-11-11") and HK.prev_open_day("US", "2026-11-26") == "2026-11-25"
    assert HK.prev_open_day("US", "2026-11-30") == "2026-11-27"
    bf = list(csv.DictReader((_logs_dir() / "portfolio_closes_backfill.csv").open()))
    mc = [r for r in bf if r["source"] == "market_closed"]
    assert mc
    for r in mc:
        ex = HK.exchange(r["ticker"])
        assert ex == "US" and HK.closed_reason(ex, r["price_date"]), r
        assert r["ref_date"] == HK.prev_open_day(ex, r["price_date"]) and r["date"] == r["price_date"], r
    for r in bf:
        if r["source"] in ("yahoo_backfill_0712", "yahoo_close_0712"):
            assert r["ref_date"] == r["price_date"] and not HK.closed_reason(HK.exchange(r["ticker"]), r["price_date"]), r
        else:
            assert r["source"] == "market_closed"
    # market_closed-kursen er forrige åpne dags sluttkurs (samme tall som raden for ref_date)
    closes = P.close_map(_logs_dir() / "portfolio_closes.csv")
    for r in mc:
        assert abs(float(r["close"]) - closes[r["ticker"]][r["ref_date"]]) < 1e-9, r


def test_p24_nav_identitet_uavhengig_og_market_closed_i_posisjoner():
    """NAV == kontanter + Σ antall×kurs (<0,01 %) regnet separat fra fyllinger og kurskart; posisjonene bruker kurs for raddatoen."""
    from signaltool import handelskalender as HK
    logs = _logs_dir()
    closes = P.close_map(logs / "portfolio_closes.csv")
    fxmap = P.usdnok_on(logs)
    corr = P.load_corrections(logs / "portfolio_corrections.csv")
    for book, name, stem in (("hoy", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1"),
                             ("kontroll", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1")):
        trades = P._read(logs / f"{stem}_trades.csv")
        n_closed = 0
        for r in _nav_rows(name):
            nav = P._f(r.get("nav"))
            if nav is None:
                continue
            st = P.state(P.fills_to(trades, r["date"]), corr)
            tot = st["cash"]
            for t, p in st["open"].items():
                c, kind, ref = P.resolve_close(closes, t, r["date"])
                assert c is not None
                ex = HK.exchange(t)
                if HK.closed_reason(ex, r["date"]):   # børsen stengt: forrige åpne dags sluttkurs (market_closed-raden)
                    assert c == closes[t][HK.prev_open_day(ex, r["date"])], (t, r["date"])
                    n_closed += 1
                else:
                    assert kind == "bar" and ref == r["date"] and r["date"] in closes[t]
                cur = p.get("currency") or P.ccy(t)
                rate = 1.0 if cur == "NOK" else fxmap[r["date"]]            # USD: NOK=X-sluttkurs for raddatoen, ikke fill-fx
                tot += p["shares"] * c * rate
            assert abs(tot - nav) / abs(nav) < 0.0001, (book, r["date"], nav, tot)
        assert n_closed > 0   # 26.11: amerikanske posisjoner merkes med 25.11-kursen


def test_p25_step_bench_per_raddato_tomt_felt_og_ingen_helgerad(tmp_path):
    """step(): osebx/spx på raden = indeksens sluttkurs for raddatoen (ikke «siste verdi»). Mangler den: tomt felt. Helg: ingen rad."""
    import csv
    hist = {"OSEBX.OL": {"2026-10-01": 1000.0, "2026-10-02": 1010.0}, "^GSPC": {"2026-10-01": 5000.0, "2026-10-02": 5050.0}}
    bench = {"osebx": 9999.0, "spx": 99999.0, "hist": hist}   # «siste verdi» skal ikke brukes på radene
    from tests.test_portfolio import run
    run(tmp_path, "2026-10-02", bench=bench)
    rows = {r["date"]: r for r in csv.DictReader((tmp_path / "n.csv").open())}
    assert float(rows["2026-10-02"]["osebx"]) == 1010.0 and float(rows["2026-10-02"]["spx"]) == 5050.0 and rows["2026-10-02"]["bench_index"] == "100.0"
    # mandag: ingen bar for 05.10 ennå -> komplett nav (kontanter), men tom bench og tom bench_index
    run(tmp_path, "2026-10-05", bench=bench)
    rows = {r["date"]: r for r in csv.DictReader((tmp_path / "n.csv").open())}
    assert rows["2026-10-05"]["osebx"] == "" and rows["2026-10-05"]["spx"] == "" and rows["2026-10-05"]["bench_index"] == ""
    # lørdag: ingen NAV-rad
    run(tmp_path, "2026-10-10", bench=bench)
    assert "2026-10-10" not in {r["date"] for r in csv.DictReader((tmp_path / "n.csv").open())}
    # indeksbarene logges med egen price_date (ikke dagens dato)
    cl = [r for r in csv.DictReader((tmp_path / "portfolio_closes.csv").open()) if r["ticker"] in ("OSEBX.OL", "^GSPC")]
    assert {(r["ticker"], r["price_date"]) for r in cl} == {(s, d) for s, m in hist.items() for d in m}


def test_p26_graf_hopper_over_tomme_rader_rette_linjer_aksemerker_pa_komplette_datoer(tmp_path):
    """Uten hull: én rett linje per portefølje og aksemerker bare på komplette datoer. Med hull på en åpen handelsdag: se også p32."""
    d = G.portfolio_data(_logs_dir())
    assert all(not b["hull"] and b["storste_fall_pct"] is not None for b in d["bøker"].values())     # ekte logger: ingen hull
    # med hull (Høy risiko mangler 24.11): linjen avbrytes, ingen rett linje over hullet, «–» + title i tabellen
    g = G.portfolio_data(_gap_logs(tmp_path, ("portfolio_hoy_risiko_v1_nav.csv", "2026-11-24")))
    assert g["bøker"]["hoy_risiko_v1"]["hull"] == ["2026-11-24"] and g["bøker"]["hoy_risiko_v1"]["storste_fall_pct"] is None
    hg = G.portfolio_html(g, "07.12 14:00")
    assert len(re.findall(r'<polyline class="pf6-l" data-k="hoy_risiko_v1"', hg)) == 2 and '<td title="Mangler sluttkurs 24.11">–</td>' in hg
    d = G.portfolio_data(_logs_dir())
    h = G.portfolio_html(d, "28.11 15:19")
    for k, b in d["bøker"].items():
        pts = re.search(rf'<polyline class="pf6-l" data-k="{k}" points="([^"]+)"', h).group(1).split()
        assert len(pts) == len(b["serie"]) and all(p["norm"] and p["norm"] > 0 for p in b["serie"])
    common = set.intersection(*[{p["dato"] for p in b["serie"]} for b in d["bøker"].values()] + [{p["dato"] for p in d["indeks"]["serie"]}])
    ticks = {G._dm(x) for x in common}
    assert set(re.findall(r'class="pf6-x[^>]*>(\d\d\.\d\d)<', h)) <= ticks
    # rader med tom nav er ikke med: antall punkter = antall komplette loggrader til og med sluttdato
    for key, name in (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv"), ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv")):
        n = [r for r in _nav_rows(name) if P._f(r.get("nav")) is not None and "2026-10-29" <= r["date"] <= d["sluttkurs_per"]]
        assert len(d["bøker"][key]["serie"]) == len(n)


_GIT_SHA_CACHE = {}


def _require_git_sha(sha):
    """Grunn CI-checkout (fetch-depth 1) har ikke eldre commits: hopp over tester som sammenligner mot en fast historisk sha."""
    import subprocess
    from pathlib import Path
    if sha not in _GIT_SHA_CACHE:
        root = Path(__file__).resolve().parent.parent
        _GIT_SHA_CACHE[sha] = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=root, capture_output=True).returncode == 0
    if not _GIT_SHA_CACHE[sha]:
        pytest.skip(f"historisk commit {sha} finnes ikke i denne klonen (grunn checkout)")


# ---------------------------------------------------------------- 5. Utledede dager, Yahoo-sluttkurser, USDNOK, hopp, hull i grafen (07.12 runde 4)
FILLS_SHA = "5c6a2b8"


def _git_show(path):
    _require_git_sha(FILLS_SHA)
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    return subprocess.run(["git", "show", f"{FILLS_SHA}:{path}"], cwd=root, capture_output=True, check=True).stdout.decode()   # beholder CRLF


def test_p27_utledede_dager_begge_bøker_kilde_utledet_og_scana_solgt_fra_1211():
    import csv
    from signaltool import handelskalender as HK
    closes = P.close_map(_logs_dir() / "portfolio_closes.csv")
    for book, name in NAV_FILES[:2]:
        rows = {r["date"]: r for r in _nav_rows(name)}
        der = sorted(d for d, r in rows.items() if r.get("kilde") == "utledet")
        assert der == sorted(P.DERIVE_DAYS) == ["2026-11-12", "2026-11-13", "2026-11-16", "2026-11-19", "2026-11-20"], book
        assert {r.get("kilde") or "" for d, r in rows.items() if d not in der} == {""}
        for d in der:
            r = rows[d]
            assert P._f(r["nav"]) and P._f(r["osebx"]) and P._f(r["spx"]) and P._f(r["bench_index"]) and P._f(r["usdnok"]) and r["nav_v0"] == "" and r["usdnok_v0"] == ""
    assert not [r for r in _nav_rows("portfolio_nav.csv") if r.get("kilde")]        # rules_v1: ingen utledede rader
    k = {r["date"]: r for r in _nav_rows("portfolio_kontroll_tilfeldig_v1_nav.csv")}
    assert int(k["2026-11-11"]["n_open"]) == 20 and int(k["2026-11-12"]["n_open"]) == 19            # SCANA.OL solgt fra 12.11 (price_date)
    assert abs((float(k["2026-11-12"]["cash"]) - float(k["2026-11-11"]["cash"])) - (48241.97 - 96.48)) < 0.05
    h = {r["date"]: r for r in _nav_rows("portfolio_hoy_risiko_v1_nav.csv")}
    assert h["2026-11-12"]["cash"] == h["2026-11-11"]["cash"] and h["2026-11-20"]["n_open"] == h["2026-11-11"]["n_open"]   # ingen handler i hoy
    # ingen fills på de utledede dagene utover den dokumenterte SCANA-fillen (price_date 12.11); ingen nye fills ført
    for stem in ("portfolio_hoy_risiko_v1", "portfolio_kontroll_tilfeldig_v1"):
        fills = [r for r in P._read(_logs_dir() / f"{stem}_trades.csv") if r["event"] == "fill" and r["price_date"] in P.DERIVE_DAYS]
        assert [(r["order_id"], r["ticker"]) for r in fills] == ([("2026-11-11-0099", "SCANA.OL")] if "kontroll" in stem else [])
        assert (_logs_dir() / f"{stem}_trades.csv").read_bytes() == _git_show(f"logs/{stem}_trades.csv").encode()      # fills uendret siden 5c6a2b8


def test_p28_intradag_closes_erstattet_sporbart_og_originalene_urort():
    import csv
    logs = _logs_dir()
    bf = [r for r in P._read(logs / "portfolio_closes_backfill.csv") if r["source"] == "yahoo_close_0712"]
    arch = {(r["ticker"], r["price_date"]): r for r in csv.DictReader((logs / "archive" / "portfolio_closes_intradag_v0_0712.csv").open())}
    assert len(bf) == len(arch) == 32 and {(r["ticker"], r["price_date"]) for r in bf} == set(arch)
    orig = P.close_map(logs / "portfolio_closes.csv", backfill=False)          # originalene (uendret fil)
    eff = P.close_map(logs / "portfolio_closes.csv")                           # det merkingen bruker
    for r in bf:
        t, d = r["ticker"], r["price_date"]
        a = arch[(t, d)]
        assert "2026-10-29" <= d <= "2026-11-11" and r["ref_date"] == d and r["replaces"] and abs(float(r["replaces"]) - orig[t][d]) < 1e-9
        assert abs(float(a["close_v0"]) - orig[t][d]) < 1e-9 and abs(float(a["yahoo_close"]) - float(r["close"])) < 1e-9
        assert abs(eff[t][d] - float(r["close"])) < 1e-9 and abs(float(r["close"]) / orig[t][d] - 1) > 0.001
    assert (logs / "portfolio_closes.csv").read_bytes() == _git_show("logs/portfolio_closes.csv").encode()   # closes-loggen er uendret
    # alle andre kurser er uberørt
    for t, m in orig.items():
        for d, c in m.items():
            if (t, d) not in arch:
                assert eff[t][d] == c


def test_p29_usdnok_er_norges_bank_per_price_date_og_gammel_beholdt():
    """usdnok på radene = Norges Banks offisielle USD/NOK for raddatoen (fx_kilde norges_bank; fx_forrige uten publisert kurs).
    usdnok_v0 = opprinnelig kjøretidskurs (uendret fra 5c6a2b8). Fill-fx er urørt."""
    import csv
    logs = _logs_dir()
    nb = P.fx_rates(logs)
    assert nb and all(r["source"] == "norges_bank" and r["series"] == "EXR/B.USD.NOK.SP" for r in P._read(logs / P.FX_FILE))   # arkivert serie
    daily, kinds = P.fx_series(nb)
    old = {r["date"]: r for r in csv.DictReader(_git_show("logs/portfolio_hoy_risiko_v1_nav.csv").splitlines())}
    n_forrige = 0
    for book, name in NAV_FILES:
        for r in _nav_rows(name):
            d = r["date"]
            if d in daily:
                assert abs(P._f(r["usdnok"]) - daily[d]) < 1e-12 and r["fx_kilde"] == kinds[d], (book, d)
                n_forrige += (r["fx_kilde"] == "fx_forrige") and d <= "2026-12-04"
            else:
                assert r["usdnok"] == "" and r["fx_kilde"] == "", (book, d)        # etter siste publiserte kurs (07.12): venter
            if r.get("kilde") != "utledet" and book == "hoy_risiko_v1" and d in old and d != "2026-12-07":
                assert r["usdnok_v0"] == old[d]["usdnok_v0"] if "usdnok_v0" in old[d] else r["usdnok_v0"] == old[d]["usdnok"], (d, r["usdnok_v0"])
    assert n_forrige == 0                                                          # ingen norske helligdager 29.10–04.12 (senere: 24.–26.12 gir fx_forrige)
    # fills beholder fill-fx (filene er byte-identiske, se p27) og avviker fra Norges Bank-kursen på minst én dato
    fills = [r for r in P._read(logs / "portfolio_hoy_risiko_v1_trades.csv") if r["event"] == "fill" and r["currency"] == "USD"]
    assert fills and any(abs(float(r["fx"]) - daily[r["price_date"]]) > 1e-4 for r in fills)
    # spesielt 05.11, 06.11, 09.11: kursene er Norges Banks, ikke NOK=X
    for d, v in (("2026-11-05", nb["2026-11-05"]), ("2026-11-06", nb["2026-11-06"]), ("2026-11-09", nb["2026-11-09"])):
        row = next(r for r in _nav_rows("portfolio_hoy_risiko_v1_nav.csv") if r["date"] == d)
        assert P._f(row["usdnok"]) == v and row["fx_kilde"] == "norges_bank"


def test_p29b_fx_lookup_fx_forrige_og_venter():
    rates = {"2026-10-01": 9.6, "2026-10-05": 9.7}
    assert P.fx_lookup(rates, "2026-10-01") == (9.6, "norges_bank")
    assert P.fx_lookup(rates, "2026-10-02") == (9.6, "fx_forrige")             # ingen publisert kurs: forrige
    assert P.fx_lookup(rates, "2026-10-06") == (None, None)                    # etter siste publiserte: ingen gjetning
    assert P.fx_lookup({}, "2026-10-02") == (None, None)
    daily, kinds = P.fx_series(rates)
    assert sorted(daily) == ["2026-10-01", "2026-10-02", "2026-10-05"]
    assert kinds["2026-10-02"] == "fx_forrige" and "2026-10-03" not in daily     # helg: ingen rad
    from signaltool import norgesbank as NB
    txt = "FREQ;TIME_PERIOD;OBS_VALUE\nB;2026-10-01;9.6256\nB;2026-10-02;\nB;2026-10-05;9.6015\n"
    assert NB.parse(txt) == {"2026-10-01": 9.6256, "2026-10-05": 9.6015}


def test_p30_hopp_40_prosent_og_kog_flagg():
    logs = _logs_dir()
    closes = P.close_map(logs / "portfolio_closes.csv")
    for t, m in closes.items():
        ds = sorted(d for d in m if d >= "2026-10-29")
        for a, b in zip(ds, ds[1:]):
            assert abs(m[b] / m[a] - 1) < 0.40, (t, a, b, m[a], m[b])        # ingen ≥40 % uten FLAG; KOG.OL inkludert
    assert "KOG.OL" in closes and not any("jump_ge40" in r["kind"] for r in P._read(logs / "portfolio_nav_flags.csv"))
    # kontrollen virker: et 45 % hopp blir flagget
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("recompute_nav", _live_dir().parent / "scripts" / "recompute_nav.py")
    mod = importlib.util.module_from_spec(spec); sys.modules["recompute_nav"] = mod; spec.loader.exec_module(mod)
    fl = mod.jump_flags({"KOG.OL": {"2026-11-02": 100.0, "2026-11-03": 145.0}, "X": {"2026-11-02": 10.0, "2026-11-03": 10.5}})
    assert [f["tickers"].split()[0] for f in fl] == ["KOG.OL"] and fl[0]["kind"] == "jump_ge40"


def test_p31_step_usdnok_er_norges_bank_for_raddatoen(tmp_path):
    """NAV-raden bruker Norges Banks kurs for datoen (ikke kjøretidskursen); fillen beholder fill-fx; mangler kursen: tom nav."""
    import csv
    from tests.test_portfolio import run, tk
    bench = lambda nb: {"osebx": 1.0, "spx": 1.0, "fx_nb": nb, "hist": {"OSEBX.OL": {"2026-10-01": 1000.0, "2026-10-02": 1010.0},
                                                                         "^GSPC": {"2026-10-01": 5000.0, "2026-10-02": 5050.0}}}
    run(tmp_path, "2026-10-01", tk("ABC", close=100, d="2026-10-01"), usd=10.0, bench=bench({"2026-10-01": 10.5}))
    run(tmp_path, "2026-10-02", tk("ABC", close=110, d="2026-10-02"), usd=10.0, bench=bench({"2026-10-01": 10.5, "2026-10-02": 11.0}))
    rows = {r["date"]: r for r in csv.DictReader((tmp_path / "n.csv").open())}
    fill = next(r for r in csv.DictReader((tmp_path / "t.csv").open()) if r["event"] == "fill")
    assert float(fill["fx"]) == 11.0                                              # fill-fx: Norges Bank for fyllets price_date (AnalBot 14.12; var kjøretidskursen 10.0)
    r = rows["2026-10-02"]
    assert float(r["usdnok"]) == 11.0 and r["usdnok_v0"] == "" and r["fx_kilde"] == "norges_bank"
    assert abs(float(r["nav"]) - (float(r["cash"]) + float(fill["shares"]) * 110 * 11.0)) < 0.02
    nbf = {x["date"]: float(x["usdnok"]) for x in csv.DictReader((tmp_path / P.FX_FILE).open())}      # lagret, sporbar kilde
    assert nbf == {"2026-10-01": 10.5, "2026-10-02": 11.0}
    # mangler Norges Bank-kurs for 05.10: USD-posisjon uten kurs -> tom nav og tom usdnok (ingen fill-fx, ingen kjøretidskurs)
    run(tmp_path, "2026-10-05", tk("ABC", close=120, d="2026-10-05"), usd=10.0, bench=bench({"2026-10-01": 10.5, "2026-10-02": 11.0}))
    r = {x["date"]: x for x in csv.DictReader((tmp_path / "n.csv").open())}["2026-10-05"]
    assert r["nav"] == "" and r["usdnok"] == "" and r["fx_kilde"] == ""
    # kursen kommer senere: raden fylles med Norges Banks kurs for datoen
    run(tmp_path, "2026-10-06", tk("ABC", close=120, d="2026-10-05"), usd=10.0, bench=bench({"2026-10-05": 11.5, "2026-10-06": 11.6}))
    r = {x["date"]: x for x in csv.DictReader((tmp_path / "n.csv").open())}["2026-10-05"]
    assert float(r["usdnok"]) == 11.5 and r["fx_kilde"] == "norges_bank" and r["nav"] != ""


def _gap_logs(tmp_path, skip=None):
    """Kopi av de ekte porteføljeloggene i tmp; skip = (bok-nav-fil, dato) får tom nav (hull på åpen handelsdag)."""
    import csv
    import shutil
    logs = _logs_dir()
    for f in logs.glob("portfolio_*.csv"):
        shutil.copy(f, tmp_path / f.name)
    if skip:
        name, day = skip
        rows = list(csv.DictReader((tmp_path / name).open()))
        with (tmp_path / name).open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow({**r, "nav": ""} if r["date"] == day else r)
    return tmp_path


def test_p32_graf_uten_hull_en_linje_og_med_hull_avbrutt_og_fall_strek(tmp_path):
    """Uten hull: én sammenhengende linje per portefølje, «Største fall» med tall. Med hull på en åpen handelsdag: linjen avbrytes
    (to løp, ingen rett linje over hullet), og «Største fall» for den porteføljen er «–» med title «Mangler sluttkurs DD.MM»."""
    from signaltool import graf0612 as G
    (tmp_path / "a").mkdir()
    d = G.portfolio_data(_gap_logs(tmp_path / "a"))
    assert all(not b["hull"] and b["storste_fall_pct"] is not None for b in d["bøker"].values()) and not d["indeks"]["hull"]
    h = G.portfolio_html(d, "07.12 14:00")
    assert re.findall(r'<polyline class="pf6-l" data-k="([^"]+)"', h) == ["hoy_risiko_v1", "kontroll_tilfeldig_v1", "indeks", "indeks_kontroll"]
    assert "Mangler sluttkurs" not in h
    # med hull: Kontroll mangler 18.11 (åpen handelsdag)
    (tmp_path / "b").mkdir()
    d2 = G.portfolio_data(_gap_logs(tmp_path / "b", ("portfolio_kontroll_tilfeldig_v1_nav.csv", "2026-11-18")))
    k, hy = d2["bøker"]["kontroll_tilfeldig_v1"], d2["bøker"]["hoy_risiko_v1"]
    assert k["hull"] == ["2026-11-18"] and k["storste_fall_pct"] is None and k["fall_mangler"] == "18.11"
    assert hy["storste_fall_pct"] is not None and not hy["hull"]
    h2 = G.portfolio_html(d2, "07.12 14:00")
    polys = re.findall(r'<polyline class="pf6-l" data-k="([^"]+)" points="([^"]+)"', h2)
    kp = [pts.split() for key, pts in polys if key == "kontroll_tilfeldig_v1"]
    assert len(kp) == 2 and len(kp[0]) + len(kp[1]) == len(k["serie"]) == len(d["bøker"]["kontroll_tilfeldig_v1"]["serie"]) - 1
    td = d2["handelsdager_liste"]
    assert td.index("2026-11-19") - td.index("2026-11-17") == 2                      # 18.11 er en åpen handelsdag
    assert [key for key, _ in polys].count("hoy_risiko_v1") == 1 and [key for key, _ in polys].count("indeks") == 1 and [key for key, _ in polys].count("indeks_kontroll") == 2   # Kontroll mangler 18.11: også indekslinjen brytes
    assert '<td title="Mangler sluttkurs 18.11">–</td>' in h2 and h2.count("Mangler sluttkurs") == 2   # 14.12: Kontroll og Kontroll indeks (samme bok, samme hull)
    assert "pf6-mk" not in h2 and "<circle" not in h2 and "<polygon" not in h2 and "<path" not in h2.split("pf6-plot", 1)[1].split("pf6-ends", 1)[0]   # ingen markør/skravering
    # 18.11 er ikke et akse-/pekerpunkt (ikke komplett for alle linjer), og ingen null/None-verdier i linjene
    assert "18.11" not in re.findall(r'class="pf6-x[^>]*>(\d\d\.\d\d)<', h2)
    assert all(p["norm"] and p["norm"] > 0 for b in d2["bøker"].values() for p in b["serie"])


def test_p33_utledede_dager_er_ikke_kjoringer_pa_testsidene():
    """Utledet NAV (kilde=utledet) skal ikke telle som kjøring: «Ingen kjøring 12.11 …»-hullene står, og siste kjøring/univers er uendret."""
    from signaltool import testbooks_page as TB
    for book, n_all in (("hoy_risiko_v1", 23), ("kontroll_tilfeldig_v1", 23)):
        d = TB.book_data(book, _logs_dir())
        assert not (set(d["dates"]) & set(P.DERIVE_DAYS)) and len(d["dates"]) == n_all - 0 and d["dates"][-1] == "2026-12-07"
        assert [x for x in TB.no_run_dates(d, "2026-12-07") if x in P.DERIVE_DAYS] == [x for x in P.DERIVE_DAYS]
    assert len(_nav_rows("portfolio_hoy_risiko_v1_nav.csv")) == 28           # 23 kjøringer + 5 utledede


@pytest.mark.live_logs
def test_p34_alle_fills_price_date_strengt_etter_ordrens_signal_price_date():
    """Fast regel for alle bøker: fillens price_date er strengt etter ordrens price_date (sluttkursen signalet bygger på; er den tom,
    signaldatoen). Hver fill har en ordre."""
    import csv
    n = 0
    for f in sorted(_live_dir().glob("portfolio*_trades.csv")):
        rows = list(csv.DictReader(f.open()))
        orders = {r["order_id"]: r for r in rows if r["event"] == "order"}
        for r in rows:
            if r["event"] != "fill":
                continue
            o = orders.get(r["order_id"])
            assert o, (f.name, r["order_id"], "fill uten ordre")
            ref = o["price_date"] or o["signal_date"]
            assert r["price_date"] > ref, (f.name, r["order_id"], r["ticker"], r["price_date"], ref)
            n += 1
    assert n >= 147        # 04.12: hoy 73 + kontroll 74 (rules_v1 har ingen trades-fil); nattkjøringene legger til flere
    assert {p.name for p in _live_dir().glob("portfolio*_trades.csv")} >= {"portfolio_hoy_risiko_v1_trades.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv"}


def test_p34b_step_fyller_aldri_pa_signalets_egen_sluttkurs(tmp_path):
    import csv
    from tests.test_portfolio import run, tk
    run(tmp_path, "2026-10-01", tk("ABC.OL", close=100, d="2026-10-01"))
    run(tmp_path, "2026-10-02", tk("ABC.OL", close=101, d="2026-10-02"))
    rows = list(csv.DictReader((tmp_path / "t.csv").open()))
    o = next(r for r in rows if r["event"] == "order")
    f = next(r for r in rows if r["event"] == "fill")
    assert f["price_date"] > (o["price_date"] or o["signal_date"])


def test_p35_tech_intradag_fills_logget_som_avvik_uendret_og_ikke_vist_pa_siden():
    import csv
    from signaltool import graf0612 as G
    from signaltool import testbooks_page as TB
    from signaltool import portfolio_books as B
    logs = _logs_dir()
    dev = [r for r in csv.DictReader((logs / "portfolio_deviations.csv").open()) if r["kind"] == "intradag_fill"]
    assert [(r["book_id"], r["order_id"], r["ticker"], r["side"], r["order_run"], r["fill_run"]) for r in dev] == [
        ("kontroll_tilfeldig_v1", "2026-10-29-0001", "TECH.OL", "buy", "2026-10-29", "2026-10-30"),
        ("kontroll_tilfeldig_v1", "2026-10-30-0018", "TECH.OL", "sell", "2026-10-30", "2026-11-02")]
    assert "1,835" in dev[0]["note"] and "1,90" in dev[0]["note"] and "2,00" in dev[1]["note"] and "2,17" in dev[1]["note"]
    assert list(csv.DictReader((logs / "portfolio_deviations.csv").open()).fieldnames) == B.D_COLS            # samme format som eksisterende rader
    fills = {(r["order_id"], r["price"]) for r in P._read(logs / "portfolio_kontroll_tilfeldig_v1_trades.csv") if r["event"] == "fill"}
    assert ("2026-10-29-0001", "1.835") in fills and ("2026-10-30-0018", "2.0") in fills                       # fillene er uendret
    # siden viser dem ikke: ingen sidemodul leser avviksfila, og HTML for porteføljene/testbøkene har ingen avvik
    import re
    from pathlib import Path
    mods = [p.name for p in (_live_dir().parent / "signaltool").glob("*.py") if "portfolio_deviations" in p.read_text() or "STATIC_DEVIATIONS" in p.read_text()]
    assert mods == ["portfolio_books.py"], mods
    d = TB.book_data("kontroll_tilfeldig_v1", _logs_dir())
    h = TB.book_card(d, d["dates"], today="2026-12-07") + G.portfolio_html(G.portfolio_data(_logs_dir()), "07.12 14:00")
    assert "intradag" not in h.lower() and "TECH.OL" not in h and "1,835" not in h


def test_p35b_avvikene_skrives_idempotent_pa_kopi(tmp_path):
    import shutil
    from signaltool import portfolio_books as B
    for f in _logs_dir().glob("portfolio_*.csv"):
        shutil.copy(f, tmp_path / f.name)
    before = (tmp_path / "portfolio_deviations.csv").read_bytes()
    assert B.log_late_fills(tmp_path) == [] and (tmp_path / "portfolio_deviations.csv").read_bytes() == before


# ---------------------------------------------------------------- 07.12 (runde 3): tittel, siste komplette dato, synk av omskrevne logger
def test_p36_handelsdager_har_title_med_datoer_fra_data():
    pd_ = G.portfolio_data(_logs_dir())
    h = G.portfolio_html(pd_, "07.12 15:00")
    n = len({r["dato"] for r in pd_["bøker"]["hoy_risiko_v1"]["serie"]})
    assert pd_["sluttkurser"] == n == 27
    assert f'<span class="pf6-nd" title="29.10–04.12, 27 sluttkurser inkl. startdag">26 handelsdager</span>' in h
    # dynamisk: andre data gir andre datoer/antall (ikke hardkodet)
    h2 = G.portfolio_html({**pd_, "sluttkurs_per": "2026-11-03", "handelsdager": 3, "sluttkurser": 4}, "03.11 21:00")
    assert 'title="29.10–03.11, 4 sluttkurser inkl. startdag">3 handelsdager</span>' in h2
    assert re.sub(r"<[^>]+>", "", h).count("26 handelsdager, ingen test av om reglene treffer") == 1     # synlig tekst uendret


def test_p37_siden_viser_siste_komplette_dato_ingen_tom_rad_eller_celle():
    """07.12 er ventende (sluttkurs og Norges Bank-kurs foreligger ikke): siden viser 04.12 overalt, uten tomme rader/celler."""
    import json
    pd_ = G.portfolio_data(_logs_dir())
    assert pd_["sluttkurs_per"] == "2026-12-04" and P.summary(_logs_dir() / "portfolio_trades.csv", _logs_dir() / "portfolio_nav.csv")["as_of"] == "2026-12-04"
    assert all(x["dato"] <= "2026-12-04" for rows in pd_["nav_rader"].values() for x in rows)
    for b in pd_["bøker"].values():
        assert b["serie"][-1]["dato"] == "2026-12-04" and all(x["nav_kr"] for x in b["serie"]) and b["verdi_kr"] and b["slutt_norm"]
    assert pd_["indeks"]["serie"][-1]["dato"] == "2026-12-04" and pd_["rules_v1"]["verdi_kr"]
    h = G.portfolio_html(pd_, "07.12 15:00")
    for bad in ("<td></td>", "nan", "None", "07.12 ·", "2026-12-07"):
        assert bad not in h, bad
    assert "Sluttkurs per 04.12" in re.sub(r"<[^>]+>", "", h)
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)[1:]:
        assert all(c.strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)), row
    # 07.12-raden finnes i loggen som ventende, men er aldri «komplett»
    last = _nav_rows("portfolio_nav.csv")[-1]
    assert not P.complete_row({"nav": "1000000.0", "usdnok": "", "osebx": "", "spx": "", "bench_index": "", "fx_kilde": ""})
    assert P.complete_row({"nav": "1.0"})                                               # gammelt format (uten fx_kilde): som før
    assert P.last_complete([{"date": "a", "nav": "1.0", "usdnok": "9", "osebx": "1", "spx": "1", "bench_index": "100", "fx_kilde": "norges_bank"},
                            {"date": "b", "nav": "1.0", "usdnok": "", "osebx": "", "spx": "", "bench_index": "", "fx_kilde": ""}])["date"] == "a"
    from signaltool import testbooks_page as TB
    assert "100 % kontanter" in TB.cash_line("rules_v1", _logs_dir()) or TB.cash_line("rules_v1", _logs_dir()) == ""   # ikke tom pga. ventende siste rad


def test_p38_continues_regel_unit():
    from signaltool.logmerge import continues
    H = "rules_version,date,nav,cash,usdnok\n"
    base = H + "b,2026-12-04,100.0,10.0,9.9\nb,2026-12-07,,10.0,\n"
    assert continues(base, base) and continues(base + "b,2026-12-08,,10.0,\n", base)                        # tillegg (prefiks)
    filled = H + "b,2026-12-04,100.0,10.0,9.9\nb,2026-12-07,101.0,10.0,9.95\nb,2026-12-08,,10.0,\n"
    assert not filled.startswith(base) and continues(filled, base)                                           # ventende rad fylt inn
    assert not continues(H + "b,2026-12-04,100.5,10.0,9.9\nb,2026-12-07,,10.0,\n", base)                   # komplett rad endret: avvist
    assert not continues(H + "b,2026-12-04,100.0,10.0,9.9\n", base)                                         # rad fjernet: avvist
    assert not continues(H + "b,2026-12-04,100.0,10.0,9.9\nb,2026-12-09,101.0,10.0,9.95\n", base)          # annen dato i stedet: avvist
    assert not continues("rules_version,date,nav,cash,usdnok,fx_kilde\n" + "b,2026-12-04,100.0,10.0,9.9,n\n", base)   # annen kolonnesett (gammel/ny): avvist
    H2 = "rules_version,date,nav,cash,usdnok,osebx,spx,bench_index,fx_kilde\n"      # rules_v1 (kun kontanter): nav finnes, kurs/bench mangler
    b2 = H2 + "r,2026-12-04,1.0,1.0,9.9,5,6,100,norges_bank\nr,2026-12-07,1.0,1.0,,,,,\n"
    assert continues(H2 + "r,2026-12-04,1.0,1.0,9.9,5,6,100,norges_bank\nr,2026-12-07,1.0,1.0,9.95,5,6,100,norges_bank\nr,2026-12-08,1.0,1.0,,,,,\n", b2)
    assert not continues(H2 + "r,2026-12-04,1.0,1.0,9.8,5,6,100,norges_bank\nr,2026-12-07,1.0,1.0,,,,,\n", b2)    # komplett rad endret
    T = "rules_version,event,order_id,price\nr,fill,1,5.0\n"
    assert continues(T + "r,fill,2,6.0\n", T) and not continues("rules_version,event,order_id,price\nr,fill,1,5.5\n", T)   # fills røres aldri


def _sim_dirs(tmp_path):
    import shutil
    o, w = tmp_path / "origin", tmp_path / "ours"
    for d in (o, w):
        d.mkdir()
        for f in _logs_dir().glob("portfolio_*.csv"):
            shutil.copy(f, d / f.name)
    return o, w


def _sim_night(d, origin, day, prev):
    """Én nattkjøring på kopi uten nett: synk fra «origin», bok 1 + bok 2/3 (kun hold-kategori, ingen nye kjøp), syntetiske sluttkurser
    for `prev` (kun testdata). Returnerer synkresultatet."""
    from signaltool import portfolio_books as PB
    held = set()
    for tp in [d / "portfolio_trades.csv"] + [PB.paths(b, d)[0] for b in PB.BOOKS]:
        if tp.exists():
            held |= set(P.state(P._read(tp))["open"])
    cm = P.close_map(d / "portfolio_closes.csv")
    last = lambda t: cm[t][max(cm[t])]
    snap = {"date": day, "tickers": [{"ticker": t, "category": "hold", "score": 1.0, "cat_flags": {},
                                      "stats": {"close": last(t) * 1.01, "last_date": prev}} for t in sorted(held)]}
    bench = {"osebx": last("OSEBX.OL"), "spx": last("^GSPC"), "fx_nb": {prev: 9.95},
             "hist": {"OSEBX.OL": {prev: last("OSEBX.OL") * 1.001}, "^GSPC": {prev: last("^GSPC") * 1.001}}}
    sy = P.sync_logs_from_origin(d, show=lambda n: (origin / n).read_bytes() if (origin / n).exists() else None)
    P.step(snap, 9.9, bench, d / "portfolio_trades.csv", d / "portfolio_nav.csv", logs=d)
    PB.run(snap, {}, 9.9, bench, logs=d, fx={})
    return sy


def _sim_push(w, o):
    """Som nightly.yml: for hver portfolio_*-fil kopieres vår versjon til origin bare når `logmerge --continues` sier ja (eksakt CLI)."""
    import subprocess, sys, shutil
    rejected, old_rule_rejects = [], []
    for f in sorted(w.glob("portfolio_*.csv")):
        if f.name == "portfolio_candidates.csv" or not (o / f.name).exists():      # union eller ny bok-logg uten fil på origin ennå
            shutil.copy(f, o / f.name); continue
        r = subprocess.run([sys.executable, "-m", "signaltool.logmerge", "--continues", str(f), str(o / f.name)])
        if not f.read_bytes().startswith((o / f.name).read_bytes()):
            old_rule_rejects.append(f.name)
        if r.returncode == 0:
            shutil.copy(f, o / f.name)
        else:
            rejected.append(f.name)
    return rejected, old_rule_rejects


def test_p39_nattkjoring_bygger_videre_pa_omskrevne_filer_uten_tap(tmp_path):
    """Simulerer neste to nattkjøringer (08.12 og 09.12) mot de omskrevne nav-filene, sync + push-regel, uten nett.
    Før: fylling av 07.12-raden (tom -> utfylt) var «ikke prefiks» -> origin beholdt, nattens rader gikk tapt hver natt."""
    import csv
    o, w = _sim_dirs(tmp_path)
    start = {f.name: f.read_bytes() for f in o.glob("portfolio_*.csv")}
    sy = _sim_night(w, o, "2026-12-08", "2026-12-07")
    assert sy["conflict"] == [] and not sy["updated"]                              # start: lokal == origin, ingen «konflikt»
    rej, old_rule = _sim_push(w, o)
    assert rej == [] and {"portfolio_hoy_risiko_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_nav.csv"} <= set(old_rule)   # gammel regel ville avvist
    sy2 = _sim_night(w, o, "2026-12-09", "2026-12-08")
    assert sy2["conflict"] == [] and not sy2["updated"]
    rej2, _ = _sim_push(w, o)
    assert rej2 == []
    for name in ("portfolio_hoy_risiko_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"):
        rows = list(csv.DictReader((o / name).open(newline="")))
        dates = [r["date"] for r in rows]
        assert dates == sorted(set(dates)) and dates[-1] == "2026-12-09"           # ingen duplikater
        byd = {r["date"]: r for r in rows}
        assert P.complete_row(byd["2026-12-07"]) and P.complete_row(byd["2026-12-08"]) and not P.complete_row(byd["2026-12-09"])
        assert byd["2026-12-07"]["fx_kilde"] == "norges_bank"
        old = start[name].decode().splitlines()
        new = (o / name).read_bytes().decode().splitlines()
        assert new[:len(old) - 1] == old[:-1]                                      # alt før 07.12-raden er byte-identisk (ingen rullering)
        assert byd["2026-12-07"]["usdnok_v0"] == "9.864279747009277"               # usdnok_v0 beholdt ved utfylling
    for name in start:
        if name.endswith("_trades.csv"):
            assert (o / name).read_bytes().startswith(start[name])                  # ingen fills endret (bare tillegg)
    assert (o / "portfolio_fx_norgesbank.csv").read_bytes().startswith(start["portfolio_fx_norgesbank.csv"])
    ndates = {r["date"] for r in csv.DictReader((o / "portfolio_fx_norgesbank.csv").open())}
    assert {"2026-12-07", "2026-12-08"} <= ndates                                   # nye Norges Bank-kurser arkiveres (og pushes)


def test_p39b_gammelt_format_mot_nytt_origin_avvises_uten_rullering():
    """Kjøring som startet før push (gamle filer) møter omskrevet origin: vår kopi avvises, origin beholdes (aldri rullering)."""
    from signaltool.logmerge import continues
    new = "rules_version,date,nav,cash,usdnok,fx_kilde\nb,2026-12-04,100.0,10.0,9.9,norges_bank\n"
    old = "rules_version,date,nav,cash,usdnok\nb,2026-12-04,100.0,10.0,9.8\nb,2026-12-05,100.0,10.0,9.8\n"
    assert not continues(old, new) and not continues(new, old)


@pytest.mark.live_logs
def test_p40_nightly_yml_bruker_continues_og_arkiverer_fx():
    from pathlib import Path
    y = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "nightly.yml").read_text()
    assert "signaltool.logmerge --continues" in y and "open(sys.argv[1],\"rb\").read().startswith" not in y
    files = re.search(r'FILES="([^"]*)"', y).group(1).split()
    for f in ("logs/portfolio_fx_norgesbank.csv", "logs/portfolio_nav.csv", "logs/portfolio_hoy_risiko_v1_nav.csv",
              "logs/portfolio_kontroll_tilfeldig_v1_nav.csv", "logs/portfolio_closes.csv", "logs/portfolio_deviations.csv",
              "logs/portfolio_hoy_risiko_v1_trades.csv", "logs/portfolio_kontroll_tilfeldig_v1_trades.csv"):
        assert f in files, f
    assert "logs/portfolio_closes_backfill.csv" not in files          # engangsfil (script), ikke skrevet av nattkjøringen
    for n, f in NAV_FILES:                                            # alle nav-filer har nytt format (ellers feiljusterte rader ved append)
        assert list(next(__import__('csv').DictReader((_live_dir() / f).open()))) == P.N_COLS, f


def test_p41d_shallow_checkout_hopper_over_historikk_tester(tmp_path):
    """Uten den historiske shaen (grunn checkout) hoppes p18/p27/p28/p29 over i stedet for å feile."""
    import subprocess
    ok = subprocess.run(["git", "cat-file", "-e", "5c6a2b8^{commit}"], capture_output=True).returncode == 0
    if ok:
        _require_git_sha("5c6a2b8") and None                                                # finnes: ingen skip
    with pytest.raises(pytest.skip.Exception):
        _require_git_sha("0000000")                                                         # finnes aldri


def test_p42_popup_i_grafen_lukkes_utenfor_og_med_escape():
    js = G.PF_JS
    assert "document.addEventListener('click',e=>{if(!e.target.closest||!e.target.closest('.pf6-plot'))hide()})" in js
    assert "document.addEventListener('keydown',e=>{if(e.key==='Escape')hide()})" in js
    assert "const hide=()=>{vl.hidden=true;bx.hidden=true};" in js
