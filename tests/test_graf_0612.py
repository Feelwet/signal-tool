"""UxBot/AnalBot 06.12 (B–D): temagrafer, papirporteføljer (portefolje.html), ut-brikker og «Gått ut siste 30 d»."""
import re

import pytest
from datetime import date

import pandas as pd

from signaltool import graf0612 as G
from signaltool import ov_changes as C


# ---------------------------------------------------------------- B: temagrafer
def _ser(vals, start="2026-09-01"):
    return pd.Series(vals, index=pd.bdate_range(start, periods=len(vals)), dtype=float)


def _members(n, key="t1"):
    return [(key, "Tema 1", [f"T{i}" for i in range(n)])]


def test_tema_likevektet_start_100_og_60_punkter():
    closes = {f"T{i}": _ser([10.0 * (i + 1) * (1 + 0.001 * d) for d in range(70)]) for i in range(5)}
    r = G.tema_series(closes, _members(5))[0]
    assert r["status"] == "ok" and r["n"] == 5 and len(r["indeks"]) == 60 and r["indeks"][0] == 100.0
    assert r["dag0"] == r["datoer"][0] and r["per"] == r["datoer"][-1]
    assert abs(r["indeks"][-1] - 100 * (1.069 / 1.01)) < 0.01        # likevektet: alle +x % → indeks +x %


def test_tema_mangler_en_dag_tas_ut_og_n_under_5_ingen_graf():
    closes = {f"T{i}": _ser([10.0 + d for d in range(70)]) for i in range(5)}
    closes["T4"] = closes["T4"].drop(closes["T4"].index[-3])          # én manglende dag i vinduet
    r = G.tema_series(closes, _members(5))[0]
    assert "T4" in r["uten_kurs"] and r["n"] == 4 and r["status"] == "n_under_5" and r["indeks"] == []
    h = G.tema_html([r])
    assert "<svg" not in h and "Ingen graf" in h


def test_tema_40_prosent_uten_bekreftelse_gir_flag():
    vals = [10.0] * 65 + [14.5] * 5                                    # +45 % én dag
    closes = {f"T{i}": _ser([10.0] * 70) for i in range(5)}
    closes["T2"] = _ser(vals)
    r = G.tema_series(closes, _members(5))[0]
    assert r["status"] == "FLAG" and r["flagg"][0]["ticker"] == "T2" and r["indeks"] == []
    assert "<svg" not in G.tema_html([r]) and "FLAG" in G.tema_html([r])
    d = r["flagg"][0]["dato"]
    assert G.tema_series(closes, _members(5), confirmed={("T2", d)})[0]["status"] == "ok"   # bekreftet av annen kilde


def test_tema_aksen_bruker_datoer_med_flertall():
    closes = {f"T{i}": _ser([10.0 + d for d in range(70)]) for i in range(6)}
    hol = closes["T5"].index[-5]
    closes["T5"] = closes["T5"].drop(hol)                             # én børs stengt: datoen har 5/6 → med i aksen
    r = G.tema_series(closes, [("k", "K", [f"T{i}" for i in range(6)])])[0]
    assert str(hol.date()) in r["datoer"] and r["n"] == 5 and r["uten_kurs"] == ["T5"]


def test_tema_fast_rekkefolge_og_tekst_og_css():
    from signaltool.themes import THEMES
    assert [k for k, _, _ in G.tema_members()] == [t.key for t in THEMES]   # fast rekkefølge, ikke sortert etter avkastning
    closes = {f"T{i}": _ser([10.0 + d for d in range(70)]) for i in range(5)}
    r = G.tema_series(closes, _members(5))[0]
    h = G.tema_html([r])
    assert f"Likevektet sluttkurs, 60 d, n=5 · per {G._dm(r['per'])} · ikke et signal" in h
    assert 'stroke="#8b98a5"' in h and "#22c55e" not in h and "#ef4444" not in h
    assert ".tgt-plot{position:relative;height:64px" in G.CSS and ".tgt-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.tgt-plot{height:96px}" in G.CSS
    assert ".tgt-note,.tgt-miss{margin:4px 0 0;font-size:12px" in G.CSS


# ---------------------------------------------------------------- C: papirporteføljer
NAVH = "rules_version,date,nav,cash,n_open,usdnok,osebx,spx,w_ose,w_us,bench_index\n"


def _logs(tmp_path):
    (tmp_path / "portfolio_hoy_risiko_v1_nav.csv").write_text(NAVH + "".join(
        f"hoy_risiko_v1,{d},{n},0,{o},0,0,0,0,0,{b}\n" for d, n, o, b in
        [("2026-10-28", 999, 0, 99), ("2026-10-29", 1000000, 0, 100), ("2026-10-30", 1100000, 5, 102), ("2026-11-02", 990000, 6, 101), ("2026-11-03", 1050000, 7, 103)]))
    (tmp_path / "portfolio_kontroll_tilfeldig_v1_nav.csv").write_text(NAVH + "".join(
        f"kontroll_tilfeldig_v1,{d},{n},0,{o},0,0,0,0,0,{b}\n" for d, n, o, b in
        [("2026-10-29", 1000000, 0, 100), ("2026-11-02", 1010000, 3, 100.5), ("2026-11-03", 1020000, 4, 100.7)]))
    (tmp_path / "portfolio_nav.csv").write_text(NAVH + "rules_v1,2026-10-25,1000000,1000000,0,0,0,0,0,0,100\nrules_v1,2026-11-03,1000000,1000000,0,0,0,0,0,0,100\n")
    (tmp_path / "portfolio_hoy_risiko_v1_trades.csv").write_text(
        "rules_version,event,price_date\nhoy_risiko_v1,order,2026-10-30\nhoy_risiko_v1,fill,2026-10-20\nhoy_risiko_v1,fill,2026-10-30\nhoy_risiko_v1,fill,2026-11-02\n")  # fill før 29.10 telles ikke
    (tmp_path / "portfolio_kontroll_tilfeldig_v1_trades.csv").write_text("rules_version,event,price_date\nk,fill,2026-11-02\nk,cancel,2026-11-02\n")
    (tmp_path / "portfolio_closes.csv").write_text("date,ticker,close,price_date,source\n2026-11-03,A,1,2026-11-03,yahoo\n2026-11-04,A,1,2026-11-02,yahoo\n")
    return tmp_path


def test_portefolje_normalisert_fra_2910_og_storste_fall(tmp_path):
    d = G.portfolio_data(_logs(tmp_path))
    h = d["bøker"]["hoy_risiko_v1"]
    assert h["serie"][0] == {"dato": "2026-10-29", "norm": 100.0, "nav_kr": 1000000.0}   # 28.10 er før start
    assert h["slutt_norm"] == 105.0 and h["siden_start_pct"] == 5.0 and h["handler"] == 2 and h["apne"] == 7
    assert h["storste_fall_pct"] == round(100 * (99 / 110 - 1), 2)                        # fra topp 110 til 99
    assert d["bøker"]["kontroll_tilfeldig_v1"]["handler"] == 1
    assert d["indeks"]["slutt_norm"] == 103.0 and d["indeks"]["storste_fall_pct"] == pytest.approx(100 * (101 / 102 - 1), abs=1e-12)
    assert d["rules_v1"]["handler"] == 0 and d["sluttkurs_per"] == "2026-11-03"
    assert d["handelsdager"] == G.bdays_between(date(2026, 10, 29), date(2026, 11, 3)) == 3
    assert G.max_fall([100, 90, 120, 60, 130]) == -50.0


def test_portefolje_html_graf_tekst_og_tabell(tmp_path):
    d = G.portfolio_data(_logs(tmp_path))
    h = G.portfolio_html(d, "03.11 21:00")
    # Kontroll mangler 30.10 (åpen handelsdag): linjen avbrytes, to løp. Ingen rett linje over hullet. rules_v1 er ikke en linje.
    assert re.findall(r'<polyline class="pf6-l" data-k="([^"]+)"', h) == ["hoy_risiko_v1", "kontroll_tilfeldig_v1", "kontroll_tilfeldig_v1", "indeks", "indeks_kontroll", "indeks_kontroll"]   # 14.12: to indekslinjer, én per bok
    assert d["bøker"]["kontroll_tilfeldig_v1"]["storste_fall_pct"] is None and d["bøker"]["kontroll_tilfeldig_v1"]["fall_mangler"] == "30.10"
    assert '<td title="Mangler sluttkurs 30.10">–</td>' in h
    assert 'stroke-dasharray="1.5 4"' in h and 'stroke-dasharray="7 5"' in h
    assert "#22c55e" not in h and "#ef4444" not in h and "stroke-linecap" not in h
    assert "pf6-leg" in h and h.index("pf6-leg") < h.index("pf6-plot")
    ends = re.findall(r'class="pf6-end[^"]*"[^>]*><i class="pf6-dot" style="background:(#[0-9a-f]{6})"></i><b class="(pf6-\w+)">([^<]+)</b>', h)
    assert {e[0] for e in ends} == {"#60a5fa", "#c084fc"} and len(ends) == 4   # indekslinjene i bokas farge, ingen grå linje
    assert all(re.fullmatch(r"[+\u2212]\d+,\d\u00a0%|0,0\u00a0%", e[2]) for e in ends)   # farget prikk + fortegn-% (vises bare ved 1280)
    # aksemerker bare på datoer som er komplette for alle linjer: 30.10 mangler for Kontroll, så 3 merker (ikke 4)
    assert len(re.findall(r'class="pf6-x pf6-x4', h)) == 3 and len(re.findall(r'class="pf6-y"', h)) == 4
    assert "30.10" not in re.findall(r'class="pf6-x[^>]*>(\d\d\.\d\d)<', h)
    assert ("Papirporteføljer, ikke ekte penger. 3 handelsdager, ingen test av om reglene treffer. Kontroll = tilfeldige kjøp. "
            "Etter kurtasje/spread 0,2 % per vei (0,5 % illikvide). Sluttkurs per 03.11 · kjørt 03.11 21:00") in re.sub(r"<[^>]+>", "", h)
    assert "Signal-boka: 0 handler siden 29.10" in h and "0 handler ennå" in h
    assert h.index("pf6-fig") < h.index("pf6-note") < h.index("pf6-t")                     # rett under grafen, ikke bak ⓘ
    assert "<th>Portefølje</th><th>Verdi</th><th>Siden start</th><th>Største fall</th><th class=\"pf6-ap\">Åpne</th><th>Handler</th>" in h
    assert "Høy risiko" in h and "Kontroll: tilfeldige kjøp" in h and '<td title="bench_index hoy_risiko_v1">Høy risiko indeks</td>' in h and '<td title="bench_index kontroll_tilfeldig_v1">Kontroll indeks</td>' in h
    assert ".pf6-plot{position:relative;height:200px" in G.CSS and ".pf6-plot{height:320px;margin-left:72px}" in G.CSS and ".pf6{max-width:840px}" in G.CSS
    assert "height:44px" in G.CSS.split(".pf6-t th,.pf6-t td{", 1)[1].split("}", 1)[0]
    assert ".pf6-note{margin:4px 0 0;font-size:13px" in G.CSS
    assert "pointermove" in G.PF_JS and "click" in G.PF_JS and "kr(l.kr[i])" in G.PF_JS and "pc(l.p[i])" in G.PF_JS


def test_ekte_logger_ingen_oppdiktede_tall():
    d = G.portfolio_data(__import__('pathlib').Path(__file__).resolve().parent / "data" / "logs_0712")      # frosset loggstand 07.12 (nattkjøringen endrer de ekte loggene)
    for k in ("hoy_risiko_v1", "kontroll_tilfeldig_v1"):
        b = d["bøker"][k]
        assert b["serie"] and b["serie"][0]["dato"] == "2026-10-29" and b["serie"][0]["norm"] == 100.0
        assert abs(b["serie"][-1]["nav_kr"] - b["verdi_kr"]) < 0.01
    assert d["bøker"]["hoy_risiko_v1"]["handler"] == 73 and d["bøker"]["kontroll_tilfeldig_v1"]["handler"] == 74


# ---------------------------------------------------------------- D: ut-brikker og Gått ut-lista
def test_chip_text_etter_kode():
    assert G.chip_text({"code": "out_of_top60", "old_score": "1.0", "new_score": "1.2"}) == "skjøvet ut av andre"
    assert G.chip_text({"code": "out_of_top60", "old_score": "1.0", "new_score": "1.0"}) == "skjøvet ut av andre"
    assert G.chip_text({"code": "out_of_top60", "old_score": "2.0", "new_score": "1.0"}) == "lavere poeng"
    assert G.chip_text({"code": "below_threshold", "old_score": "2", "new_score": "-1"}) == "signal borte"
    assert G.chip_text({"code": "moved_to_theme"}) == "Flyttet til temakartet"
    assert G.chip_text({"code": "no_price"}) == "Mangler kurs"
    assert G.chip_text({"code": "out_of_top60", "old_score": "", "new_score": "0.5"}) == C.reason_text({"code": "out_of_top60", "new_score": "0.5"})
    assert ".ov-chg .chg-why{font-size:12px!important" in G.CSS


def test_gatt_ut_30d_og_venter_til(tmp_path):
    p = tmp_path / "list_exits.csv"
    p.write_text("date,ticker,code,old_score,new_score\n2026-10-01,OLD.OL,out_of_top60,2,1\n"
                 "2026-11-11,A.OL,out_of_top60,2,1\n2026-12-04,B,below_threshold,1,-1\n2026-12-10,FREM,out_of_top60,1,2\n")
    rows = G.exits_30d("2026-12-06", p)
    assert [r["ticker"] for r in rows] == ["B", "A.OL"]
    a = rows[1]
    assert a["arsak"] == "lavere poeng" and a["horisont_lukket"] == "2026-12-09" and a["venter"]
    assert rows[0]["horisont_lukket"] == "2027-01-05"                      # US: 25.12 og 1.1 stengt
    assert G.add_bdays(date(2026, 12, 4), 20, "X.OL") == date(2027, 1, 7)  # Oslo: 24., 25., 31.12 og 1.1 stengt
    h = G.exits_html(rows, "2026-12-06", {"A.OL"})
    assert "venter til 09.12" in h and '<a href="ticker/A_OL.html">A.OL</a>' in h and ">B<" in h
    assert '<th>Ticker</th><th>Årsak</th><th>Dato</th><th class="num">Siden 1. opptak</th><th>Kurs</th>' in h
    assert not [r for r in G.exits_30d("2026-12-10", p) if r["ticker"] == "A.OL" and r["venter"]]   # horisont lukket → ingen «venter»


def test_siden_kortet_har_lenke_og_forsiden_lenkelinje(tmp_path):
    m = tmp_path / "m.csv"
    m.write_text("date,ticker\n2026-11-09,A\n2026-11-09,B\n2026-11-10,A\n")
    h = C.strip_html(None, path=m, exits_path=tmp_path / "none.csv", members_path=m)
    assert h.endswith(G.EXITS_LINK) and 'href="gatt-ut.html">Gått ut siste 30 d ›' in h
    assert "min-height:44px" in G.CSS.split("a.pf6-link,a.chg-out{", 1)[1].split("}", 1)[0]
    from signaltool import site
    assert 'portefolje.html' in site.overview_html({"date": "2026-12-21", "generated": "2026-12-21 15:00", "tickers": [], "themes": [], "calendar": []})
    assert G.PF_LINK == '<a class="pf6-link" href="portefolje.html">Papirporteføljer ›</a>'


def test_boersfri_2027_paaske_og_resten_av_aaret(tmp_path):
    from signaltool import handelskalender as HK

    # Påske 2027: Oslo stengt 25., 26. og 29.03; USA og øvrige Europa-tilnærmingen er åpne 25.03.
    assert G.add_bdays(date(2027, 3, 24), 1, "X.OL") == date(2027, 3, 30)
    assert G.add_bdays(date(2027, 3, 24), 1, "X") == date(2027, 3, 25)
    assert G.add_bdays(date(2027, 3, 24), 1, "X.DE") == date(2027, 3, 25)
    assert G.add_bdays(date(2027, 3, 25), 1, "X.ST") == date(2027, 3, 30)
    assert G.add_bdays(date(2027, 3, 23), 20, "X.OL") == date(2027, 4, 23)
    assert G.add_bdays(date(2027, 3, 23), 20, "X") == date(2027, 4, 21)
    assert G.add_bdays(date(2027, 3, 23), 20, "X.DE") == date(2027, 4, 22)
    assert G.bdays_between(date(2027, 3, 22), date(2027, 4, 2)) == 6

    # Mai og jul 2027 i Oslo. 17.05 er både 17. mai og 2. pinsedag.
    assert G.add_bdays(date(2027, 5, 5), 1, "X.OL") == date(2027, 5, 7)
    assert G.add_bdays(date(2027, 5, 14), 1, "X.OL") == date(2027, 5, 18)
    assert G.add_bdays(date(2027, 5, 5), 20, "X.OL") == date(2027, 6, 4)
    assert G.add_bdays(date(2027, 12, 23), 1, "X.OL") == date(2027, 12, 27)
    assert G.add_bdays(date(2027, 12, 30), 1, "X.OL") == date(2028, 1, 3)
    assert G.add_bdays(date(2027, 12, 22), 20, "X.OL") == date(2028, 1, 21)
    assert G.add_bdays(date(2027, 12, 22), 20, "X.DE") == date(2028, 1, 21)

    # USA: observerte helligdager.
    assert G.add_bdays(date(2027, 6, 17), 1, "X") == date(2027, 6, 21)
    assert G.add_bdays(date(2027, 7, 2), 1, "X") == date(2027, 7, 6)
    assert G.add_bdays(date(2027, 12, 23), 1, "X") == date(2027, 12, 27)

    oslo = {"2027-01-01", "2027-03-25", "2027-03-26", "2027-03-29", "2027-05-06",
            "2027-05-17", "2027-12-24", "2027-12-31"}
    us = {"2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
          "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}
    assert {d for d in G.HOLIDAYS["OL"] if d.startswith("2027-")} == oslo
    assert {d for d in G.HOLIDAYS["US"] if d.startswith("2027-")} == us
    assert {d for d in HK.OSLO_CLOSED if d.startswith("2027-")} == oslo
    assert {d for d in HK.US_CLOSED if d.startswith("2027-")} == us
    assert G.bdays_between(date(2026, 12, 31), date(2027, 12, 31)) == 253

    p = tmp_path / "list_exits.csv"
    p.write_text("\n".join([
        "date,ticker,code,old_score,new_score",
        "2027-03-23,A.OL,out_of_top60,2,1",
        "2027-03-23,B,below_threshold,1,-1",
        "",
    ]))
    rows = {r["ticker"]: r for r in G.exits_30d("2027-04-21", p)}
    assert rows["A.OL"]["horisont_lukket"] == "2027-04-23" and rows["A.OL"]["venter"]
    assert rows["B"]["horisont_lukket"] == "2027-04-21" and not rows["B"]["venter"]
    h = G.exits_html(list(rows.values()), "2027-04-21", set(), fe_map={})
    assert "venter til 23.04" in h
