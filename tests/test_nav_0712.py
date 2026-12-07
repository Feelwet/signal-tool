"""UxBot/AnalBot 07.12: navn (Sammenligning), forklaringsrad, NAV-merking og trykkflater."""
import re

from signaltool import graf0612 as G
from signaltool import portfolio as P
from signaltool import nav0612 as NAV6
from signaltool import site as S
from signaltool import tickerlist as TL
from signaltool import evidens as EV


# ---------------------------------------------------------------- 1. Porteføljegraf
def test_p1_forklaring_stiler_og_forste_xmerke():
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
    # forklaringsrad over grafen, tre elementer med linjeprøve
    assert h.index("pf6-leg") < h.index("pf6-plot")
    items = re.findall(r'class="pf6-sw pf6-sw-(\w+)"[^>]*>.*?</svg><span>([^<]+)</span>', h, re.S)
    assert items == [("solid", "Høy risiko"), ("dash", "Kontroll (tilfeldig)")]
    assert re.search(
        r'class="pf6-sw pf6-sw-dot".*?</svg><span class="pf6-ln-full">' + re.escape(G.E(G.PF_CMP))
        + r'</span><span class="pf6-ln-short" title="' + re.escape(G.E(G.PF_CMP)) + r'">'
        + re.escape(G.PF_CMP_SHORT) + r'</span>', h, re.S)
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
    d = G.portfolio_data()
    h = G.portfolio_html(d, "28.11 15:19")
    assert re.search(r'<td title="hoy_risiko_v1">Høy risiko</td>', h)
    assert re.search(r'<td title="kontroll_tilfeldig_v1">Kontroll \(tilfeldig\)</td>', h)
    assert (f'<td title="bench_index"><span class="pf6-ln-full">{G.E(G.PF_CMP)}</span>'
            f'<span class="pf6-ln-short" title="{G.E(G.PF_CMP)}">{G.PF_CMP_SHORT}</span></td>') in h
    assert re.search(r'<td title="rules_v1">rules_v1</td>', h)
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
    assert G._fills("hoy_risiko_v1", G.LOGS, "2026-10-29") == 73
    assert G._fills("kontroll_tilfeldig_v1", G.LOGS, "2026-10-29") == 74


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
    # navn mangler: ticker bare i navnekolonnen
    e = {"ticker": "GILD", "name": "", "points": {}, "score": 1.0, "stats": {"close": 1, "ret_5d": 0.092, "ret_20d": 0.01},
         "unranked": False, "_risk": None, "_flag": None, "_ret": {}, "_since": None}
    row = S.ticker_row(e)
    assert '<td class="n6-tk"></td>' in row
    assert 'class="nm" title="GILD">GILD</span>' in row
    assert re.search(r'<td class="n6-nm">.*GILD.*</td>', row) and "GILD" not in re.search(r'<td class="n6-tk">.*?</td>', row).group(0)
    # navn finnes: begge vises
    e2 = dict(e, name="Gilead")
    row2 = S.ticker_row(e2)
    assert ">Gilead<" in row2 and '<td class="n6-tk">GILD</td>' in row2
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
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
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
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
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
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
    assert G.E(G.PF_CMP) in h and G.PF_CMP_SHORT in h
    assert "Indeks" not in h
    # forklaringsrad, tabell, kortform + fullt navn i title på linjeslutt
    assert re.search(
        r'class="pf6-sw pf6-sw-dot".*?</svg><span class="pf6-ln-full">' + re.escape(G.E(G.PF_CMP))
        + r'</span><span class="pf6-ln-short" title="' + re.escape(G.E(G.PF_CMP)) + r'">'
        + re.escape(G.PF_CMP_SHORT) + r'</span>', h, re.S)
    assert (f'<td title="bench_index"><span class="pf6-ln-full">{G.E(G.PF_CMP)}</span>'
            f'<span class="pf6-ln-short" title="{G.E(G.PF_CMP)}">{G.PF_CMP_SHORT}</span></td>') in h
    assert re.search(r'class="pf6-end"[^>]*title="' + re.escape(G.E(G.PF_CMP)) + r'">' + re.escape(G.PF_CMP_SHORT) + r' ', h)


def test_p15_kortform_390_fullt_navn_1280():
    """390: forklaring og tabell viser «Sammenligning» med fullt navn i title. 1280: fullt navn, linjeslutt uendret."""
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
    full, short = G.E(G.PF_CMP), G.PF_CMP_SHORT
    assert f'<span class="pf6-ln-full">{full}</span><span class="pf6-ln-short" title="{full}">{short}</span>' in h
    base, _, rest = G.CSS.partition("@media(max-width:768px){")
    mob, _, desk = rest.partition("@media(min-width:769px){")
    assert ".pf6-ln-short{display:none}" in base and ".pf6-ln-full{display:none}" not in base
    assert ".pf6-ln-full{display:none}" in mob and ".pf6-ln-short{display:inline}" in mob
    assert "flex-wrap:nowrap" in mob
    assert ".pf6-ln-short{display:none}" not in desk
    assert re.search(r'class="pf6-end"[^>]*title="' + re.escape(full) + r'">' + re.escape(short) + r' ', h)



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
    h = G.portfolio_html(G.portfolio_data(), "28.11 15:19")
    assert '<span class="pf6-ln-full">0 handler ennå</span><span class="pf6-ln-short" title="0 handler ennå">0</span>' in h
    # 73/74-tallene røres ikke
    assert ">73</td>" in h and ">74</td>" in h
    base, _, rest = G.CSS.partition("@media(max-width:768px){")
    mobc, _, _desk = rest.partition("@media(min-width:769px){")
    assert ".pf6-ln-short{display:none}" in base
    assert ".pf6-ln-full{display:none}" in mobc and ".pf6-ln-short{display:inline}" in mobc

def test_p13_siste_rad_price_date_er_sidens_dato():
    """Ingen frosne tall: alle posisjoner på siste merkede rad har price_date lik datoen siden viser."""
    d = G.portfolio_data()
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
    d = G.portfolio_data()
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
    run(tmp_path, "2026-10-03", tk("ABC.OL", close=110, d="2026-10-02"))
    navs = list(csv.DictReader((tmp_path / "n.csv").open()))
    by = {r["date"]: r for r in navs}
    # 10.03 har kurs med last_date 10.02: tom nav for 10.03, ikke verdsatt til T−1
    assert by["2026-10-03"].get("nav") in ("", None)
    # 10.02 fikk fylling med price_date 10.02 og merkes med 110 (ikke stående kontant-NAV)
    r02 = by["2026-10-02"]
    trades = list(csv.DictReader((tmp_path / "t.csv").open()))
    fill = next(x for x in trades if x["event"] == "fill")
    assert abs(float(r02["nav"]) - (float(r02["cash"]) + float(fill["shares"]) * 110)) < 0.02
    run(tmp_path, "2026-10-04", tk("ABC.OL", close=120, d="2026-10-04"))
    navs = list(csv.DictReader((tmp_path / "n.csv").open()))
    r = next(x for x in navs if x["date"] == "2026-10-04")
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
    d = G.portfolio_data()
    for book, fname in (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv"),
                        ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv")):
        rows = list(csv.DictReader((logs / fname).open()))
        trades = P._read(logs / f"portfolio_{book}_trades.csv")
        for r in rows:
            nav = P._f(r.get("nav"))
            if nav is None:
                continue
            st = P.state(P.fills_to(trades, r["date"]), corr)
            calc, pos, miss = P.mark_on(st, closes, r["date"], P._f(r.get("usdnok")), fxmap=fxmap)
            assert not miss, (book, r["date"], miss)
            assert abs(calc - nav) / abs(nav) < 0.0001, (book, r["date"], nav, calc)
            assert abs((st["cash"] + sum(p["nok"] for p in pos)) - nav) / abs(nav) < 0.0001
        last = P.last_complete([r for r in rows if r["date"] <= d["sluttkurs_per"]])
        assert last and last["date"] == d["sluttkurs_per"]
        assert abs(float(last["nav"]) - d["bøker"][book]["verdi_kr"]) < 0.01


def test_p18_nav_v0_uforandret_fra_862581e():
    """nav_v0 finnes og er lik nav-kolonnen i 862581e. Ingen frosne sluttverdier – sammenlign rad for rad."""
    import csv, subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for name in ("portfolio_hoy_risiko_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"):
        old = subprocess.run(["git", "show", f"862581e:logs/{name}"], cwd=root, capture_output=True, text=True, check=True).stdout
        old_rows = list(csv.DictReader(old.splitlines()))
        new_rows = list(csv.DictReader((root / "logs" / name).open()))
        assert [r["date"] for r in old_rows] == [r["date"] for r in new_rows], name
        assert "nav_v0" in new_rows[0]
        for o, n in zip(old_rows, new_rows):
            assert n["nav_v0"] == o["nav"], (name, n["date"], n["nav_v0"], o["nav"])
