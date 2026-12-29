"""Posisjon-kortet, Neste rapport (Oslo), risikofarger og periodeliste på tickersiden (UxBot/AnalBot 14.12)."""
import csv
from datetime import datetime, timezone

import pytest

from signaltool import ov_changes as CHG
from signaltool import posisjon as P
from signaltool import site_risk as RK

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)   # 14.12 kl. 19.00 Oslo: Oslo-dagen er lukket (+30 min), USA-dagen 14.12 er ikke det


def _w(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


CAT_H = ["date", "ticker", "category", "price", "price_date", "benchmark", "score", "n_types", "types", "flags", "rangert"]


@pytest.fixture
def ctx(tmp_path):
    cat = tmp_path / "categories.csv"
    _w(cat, CAT_H, [
        ["2026-09-27", "AAA", "watch", "10", "2026-09-25", "SPY", "1", "1", "", "", ""],      # før types ble logget
        ["2026-09-28", "AAA", "watch", "10", "2026-09-28", "SPY", "1", "1", "pead", "", ""],
        ["2026-09-28", "BBB", "hold", "50", "2026-09-28", "SPY", "1", "2", "gov_contract|pead", "", ""],
        ["2026-10-05", "AAA", "kjop", "12", "2026-10-02", "SPY", "1", "0", "", "", ""],
        ["2026-10-05", "BBB", "hold", "55", "2026-10-02", "SPY", "1", "0", "", "", ""],
        ["2026-10-05", "CCC.OL", "watch", "100", "2026-10-02", "OSEBX.OL", "1", "1", "ose_contract", "", ""],
        ["2026-10-12", "AAA", "kjop", "13", "2026-10-09", "SPY", "1", "0", "", "", ""],
        ["2026-10-12", "CCC.OL", "watch", "100", "2026-10-12", "OSEBX.OL", "1", "1", "ose_contract", "", ""],
        ["2026-10-12", "DDD.OL", "watch", "100", "2026-10-12", "OSEBX.OL", "1", "1", "ose_contract", "", ""],
    ])
    ex = tmp_path / "list_exits.csv"
    _w(ex, ["date", "ticker", "code", "old_score", "new_score"], [["2026-10-12", "BBB", "out_of_top60", "2.0", "0.5"], ["2026-10-12", "CCC.OL", "", "2.0", ""]])
    return P.load_ctx(cat, ex, tmp_path / "none.csv")


def test_why_in_chips_and_no_backfill(ctx):
    w = P.why_in("BBB", "2026-09-28", ctx)
    assert [t for t, _ in w["chips"]] == ["Hold", "offentlig kontrakt", "sterk kvartalsrapport"] and w["none"] is None
    old = P.why_in("AAA", "2026-09-27", ctx)       # før første dato med types: «–», aldri etterfylt
    assert old["chips"] == [] and old["none"] == "grunn ikke logget før 28.09"
    z = P.why_in("AAA", "2026-10-05", ctx)         # n_types = 0 er et faktisk loggfelt
    assert [t for t, _ in z["chips"]] == ["Kjøp", "ingen signaltype"]
    assert P.why_in("AAA", "2026-11-01", ctx)["none"] == "ingen loggrad for 01.11"


def test_why_out_from_exits_only(ctx):
    assert P.why_out("BBB", "2026-10-12", ctx)["chips"][0][0] == "Ikke lenger blant de 60 høyeste (score 0,5)"
    assert P.why_out("CCC.OL", "2026-10-12", ctx)["none"] == "utgangskode mangler i loggen for 12.10"
    assert P.why_out("AAA", "2026-10-01", ctx)["none"] == "grunn ikke logget før 12.10"
    assert P.why_out("AAA", "2026-10-20", ctx)["none"] == "ingen utgangsrad i loggen for 20.10"


def _ser(d):
    return sorted(d.items())


def test_open_period_return_and_bench(ctx, monkeypatch):
    series = _ser({"2026-10-09": 13.0, "2026-10-12": 13.5, "2026-12-11": 12.9, "2026-12-14": 99.0})   # 14.12 USA ikke lukket (intradag) -> aldri brukt
    P.register_sources({}, {"SPY": {"2026-10-02": 100.0, "2026-12-11": 110.0}})
    per = [{"inn": "2026-10-05", "ut": None, "first": False}]
    d = P.compute("AAA", [("2026-10-02", 10.0)] + series, per, "USD", ctx, NOW)
    assert d["now"] == (12.9, "2026-12-11")                       # siste LUKKEDE sluttkurs, ikke intradag
    assert d["inn"]["price"] == 10.0 and d["inn"]["px_date"] == "2026-10-02" and d["inn"]["src"] == "yahoo"
    assert d["ret"]["value"] == pytest.approx(0.29) and d["bench"]["sym"] == "SPY"
    assert d["bench"]["ex"] == pytest.approx(0.29 - 0.10)
    h = P.card_html(d)
    assert "12,90 USD" in h and "sluttkurs 11.12" in h and "siden inn" in h and "åpen, ikke endelig" in h and "på lista nå" in h
    assert 'class="pos-r pos-up">+29,0 %' in h and "Hvorfor ut" not in h and "mot indeks (SPY) +19,0 pp" in h
    P.reset()


def test_bench_omitted_without_series(ctx):
    P.reset(); P.register_sources({}, {})
    d = P.compute("AAA", [("2026-10-02", 10.0), ("2026-12-11", 11.0)], [{"inn": "2026-10-05", "ut": None, "first": False}], "USD", ctx, NOW)
    assert d["bench"] is None and "mot indeks" not in P.card_html(d)


def test_closed_period_uses_run_price_date_and_yahoo_wins(ctx):
    # Ut 12.10: kjøringen brukte price_date 2026-10-09 for USA-tickere (modus av categories.csv samme dag)
    assert P.out_price_date("BBB", "2026-10-12", ctx) == "2026-10-09"
    assert P.out_price_date("CCC.OL", "2026-10-12", ctx) == "2026-10-12"       # Oslo-gruppe har egen modus
    series = [("2026-09-28", 52.0), ("2026-10-09", 49.4)]                     # Yahoo 52,0 mot logg 50 -> Yahoo vinner
    d = P.compute("BBB", series, [{"inn": "2026-09-28", "ut": "2026-10-12", "first": True}], "USD", ctx, NOW)
    assert d["inn"]["price"] == 52.0 and d["ut"]["price"] == 49.4 and d["ret"]["value"] == pytest.approx(49.4 / 52 - 1)
    h = P.card_html(d)
    assert "Avkastning inn–ut" in h and "pos-dn" in h and "−5,0 %" in h and "Hvorfor ut:" in h and "På lista fra før 28.09" in h
    assert "åpen" not in h


def test_missing_values_are_dash_with_title(ctx):
    d = P.compute("BBB", [("2026-09-28", 52.0)], [{"inn": "2026-09-28", "ut": "2026-10-12", "first": False}], "USD", ctx, NOW)
    assert d["ut"]["price"] is None and d["ret"]["value"] is None and "sluttkurs ut mangler" in d["ret"]["why"]
    h = P.card_html(d)
    assert 'title="sluttkurs mangler i Yahoo og loggen">til –' in h and 'title="sluttkurs ut mangler">–' in h


def test_jump_40_needs_second_source(ctx):
    per = [{"inn": "2026-10-05", "ut": None, "first": False}]
    # innkurs 10 (Yahoo) -> 15 = +50 %; loggkurs for siste rad (12.10, price_date 09.10, 13) bekrefter ikke -> «–»
    d = P.compute("AAA", [("2026-10-02", 10.0), ("2026-12-11", 15.0)], per, "USD", ctx, NOW)
    assert d["ret"]["value"] is None and "uten bekreftelse" in d["ret"]["why"]
    # med loggkurs for siste lukkede dato som stemmer med Yahoo i begge ender: tallet vises
    ctx["rows"]["AAA"]["2026-12-11"] = {"date": "2026-12-11", "ticker": "AAA", "price": "15.0", "price_date": "2026-12-11", "_src": "categories", "category": "kjop"}
    ctx["rows"]["AAA"]["2026-10-05"]["price"] = "10.0"
    d2 = P.compute("AAA", [("2026-10-02", 10.0), ("2026-12-11", 15.0)], per, "USD", ctx, NOW)
    assert d2["ret"]["value"] == pytest.approx(0.5)


def test_zero_is_grey_without_sign():
    assert P._pct(0.0004) == ("0,0 %", "pos-0") and P._pct(0.042) == ("+4,2 %", "pos-up") and P._pct(-0.042) == ("−4,2 %", "pos-dn")


def test_never_on_list(ctx):
    h = P.card_html(P.compute("ZZZ", [("2026-12-11", 5.0)], [], "", ctx, NOW))
    assert "5,00" in h and "ikke på kandidatlista" in h and "Hvorfor" not in h


def test_risk_badge_and_return_in_separate_elements(ctx):
    d = P.compute("BBB", [("2026-09-28", 52.0), ("2026-10-09", 49.4)], [{"inn": "2026-09-28", "ut": "2026-10-12", "first": True}], "USD", ctx, NOW)
    assert 'class="rk' not in P.card_html(d)


# --- risikofarger / dato -------------------------------------------------------------------------------------------------------
def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def test_colours_and_contrast():
    for sel, col in ((".rk-lav{color:#4ade80;border-color:#4ade80}", "#4ade80"), (".rk-middels{color:#fbbf24;border-color:#fbbf24}", "#fbbf24"),
                     (".rk-hoy{color:#f87171;border-color:#f87171}", "#f87171")):
        assert sel in RK.CSS
        assert (_lum(col) + .05) / (_lum("#1c2430") + .05) >= 4.5
    assert (_lum("#94a3b8") + .05) / (_lum("#1c2430") + .05) >= 4.5
    assert ".rk-na{color:#94a3b8" in RK.CSS and "main .pos-up" in P.CSS and "#4ade80" in P.CSS and "#f87171" in P.CSS


def test_risk_date_only_with_shown_level():
    r = {"level": "Høy", "in_universe": 1, "date": "2026-12-11"}
    assert RK.date_after(r, "AAPL").count("uke 11.12") == 1 and 'class="rk-d"' in RK.date_after(r, "AAPL")
    # AnalBot CLEAR 29.12: in_universe=0 viser nivået, og dermed også ukedatoen
    assert RK.date_after({"level": "Høy", "in_universe": 0, "date": "2026-12-11"}, "AAPL").count("uke 11.12") == 1
    assert RK.date_after({"level": "Høy", "in_universe": 0, "date": "2026-12-11"}, "BA.L") == ""   # annen børs: fortsatt skjult
    assert RK.date_after(None, "AAPL") == ""
    assert RK.NA_LABEL in RK.chip(None, ticker="AAPL") and "rk-na" in RK.chip(None, ticker="AAPL")


# --- Neste rapport (bare Oslo) ------------------------------------------------------------------------------------------------
def test_next_report_oslo_only(tmp_path):
    f = tmp_path / "n.csv"
    _w(f, ["ticker", "report_date", "report_type", "url", "published"],
       [["EQNR.OL", "2027-02-03", "kvartalsrapport", "https://newsweb.oslobors.no/message/1", "2026-11-28"],
        ["OLD.OL", "2026-11-01", "årsrapport", "https://newsweb.oslobors.no/message/2", "2026-10-01"]])
    d = P.load_next(f, "2026-12-14")
    assert set(d) == {"EQNR.OL"}                                     # dato før i dag droppes
    h = P.next_report_html("EQNR.OL", d["EQNR.OL"])
    assert "Planlagt kvartalsrapport 03.02" in h and 'href="https://newsweb.oslobors.no/message/1"' in h and "fra finanskalender publisert 28.11.2026 ↗" in h
    assert "EPS" not in h and "forventet" not in h.lower()
    assert P.next_report_html("NVDA", d["EQNR.OL"]) == ""             # USA skjult
    assert ">–<" in P.next_report_html("OLD.OL", d.get("OLD.OL"))      # ingen dato -> «–»
    assert "javascript:" not in P.next_report_html("X.OL", {"date": "2027-01-01", "url": "javascript:alert(1)"})


def test_next_report_file_has_only_public_columns():
    with open(P.NEXT_FILE, newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == ["ticker", "report_date", "report_type", "url", "published"]
        rows = list(rd)
    assert rows and all(r["ticker"].endswith(".OL") and r["url"].startswith("https://newsweb.oslobors.no/message/") for r in rows)
    assert {r["report_type"] for r in rows} <= {"kvartalsrapport", "halvårsrapport", "årsrapport", "rapport"}


# --- periodelista ---------------------------------------------------------------------------------------------------------------
def _ps(n):
    return [{"lead": f"Inn {i:02d}.10 · Ut {i + 1:02d}.10:", "why": "x", "gap": ""} for i in range(1, n + 1)]


def test_periods_three_latest_and_expander():
    h3 = CHG.periods_html(_ps(3))
    assert "Alle perioder" not in h3 and h3.count("<li>") == 3
    h = CHG.periods_html(_ps(6))
    vis, rest = h.split('<details class="lp-all">')
    assert vis.count("<li>") == 3 and "Inn 06.10" in vis and "Inn 01.10" not in vis
    assert "Alle perioder (6)" in rest and rest.count("<li>") == 6


# --- v2 (AnalBot/UxBot 14.12) --------------------------------------------------------------------------------------------------
def test_one_day_move_marker_generic_and_source(tmp_path):
    f = tmp_path / "k.csv"
    _w(f, ["ticker", "date", "url"], [["2020.OL", "2026-12-11", "https://newsweb.oslobors.no/message/683566"], ["BAD", "2026-12-11", "javascript:x"]])
    up = P.one_day_move("2020.OL", [("2026-12-10", 8.07), ("2026-12-11", 16.33)], 16.33, "2026-12-11", f)
    assert up and up["url"].endswith("/683566")
    assert P.one_day_move("X", [("2026-12-10", 10.0), ("2026-12-11", 6.0)], 6.0, "2026-12-11", f)["url"] is None      # fall, alle tickere
    assert P.one_day_move("X", [("2026-12-10", 10.0), ("2026-12-11", 13.9)], 13.9, "2026-12-11", f) is None          # 39 %
    assert P.one_day_move("X", [("2026-12-10", 10.0), ("2026-12-11", 14.0)], 14.0, "2026-12-11", f) is not None      # 40 %
    assert P.one_day_move("BAD", [("2026-12-10", 10.0), ("2026-12-11", 20.0)], 20.0, "2026-12-11", f)["url"] is None  # bare https
    d = P.compute("2020.OL", [("2026-12-10", 8.07), ("2026-12-11", 16.33)], [], "NOK", P.load_ctx(tmp_path / "n.csv", tmp_path / "n.csv", tmp_path / "n.csv"), NOW)
    d["move"] = up
    h = P.card_html(d)
    assert "≥40 % på én dag, ikke kryssjekket" in h and 'href="https://newsweb.oslobors.no/message/683566"' in h and "16,33 NOK" in h


def test_public_move_source_file():
    assert P.load_move_sources() == {("2020.OL", "2026-12-11"): "https://newsweb.oslobors.no/message/683566"}


def test_ambiguous_price_date_on_exit_day_gives_dash(ctx):
    ctx["pd_by"][("2026-10-12", "")] = __import__("collections").Counter({"2026-10-09": 5, "2026-10-08": 2})
    assert P.out_price_date("BBB", "2026-10-12", ctx) is None and P.out_ambiguous("BBB", "2026-10-12", ctx)
    d = P.compute("BBB", [("2026-09-28", 52.0), ("2026-10-09", 49.4), ("2026-10-08", 50.0)], [{"inn": "2026-09-28", "ut": "2026-10-12", "first": True}], "USD", ctx, NOW)
    assert d["ut"]["price"] is None and d["ret"]["value"] is None and "flere ulike kursdatoer" in d["ret"]["why"]
    h = P.card_html(d)
    assert 'title="flere ulike kursdatoer i børsgruppen på Ut-dagen: utkurs ikke valgt">til –' in h


def test_currency_derived_from_exchange_group():
    assert P.currency_for("ELK.OL", "") == "NOK" and P.currency_for("NKT.CO", "") == "DKK" and P.currency_for("NVDA", "") == "USD"
    assert P.currency_for("ELK.OL", "EUR") == "EUR" and P.currency_for("XYZ.ZZ", "") == ""
    h = P.card_html(P.compute("ELK.OL", [("2026-12-11", 33.02)], [], "", P.load_ctx(), NOW))
    assert "33,02 NOK" in h


def test_next_report_published_has_year(tmp_path):
    f = tmp_path / "n.csv"
    _w(f, ["ticker", "report_date", "report_type", "url", "published"], [["EQNR.OL", "2027-02-03", "kvartalsrapport", "https://newsweb.oslobors.no/message/1", "2025-11-28"]])
    h = P.next_report_html("EQNR.OL", P.load_next(f, "2026-12-14")["EQNR.OL"])
    assert "fra finanskalender publisert 28.11.2025 ↗" in h


def test_missing_risk_label_is_ikke_vurdert():
    assert RK.NA_LABEL == "ikke vurdert" and "ikke vurdert" in RK.chip(None, ticker="AAPL") and "Ingen risikonivå" not in RK.chip(None)
    from signaltool import tickerlist as TL
    assert ("ingen", "ikke vurdert") in TL.RISIKO_NAV


def test_bench_nowrap_and_link_min_height():
    assert ".pos-bench{display:block;white-space:nowrap}" in P.CSS and "min-height:24px" in P.CSS


def test_no_user_facing_ingen_risikonivaa_left():
    """AnalBot 14.12: manglende risikonivå heter «ikke vurdert» overalt, også på Flyt-siden."""
    from signaltool.config import ROOT
    bad = []
    for sub in ("signaltool", "site"):
        for p in (ROOT / sub).rglob("*"):
            if p.is_file() and p.suffix in (".py", ".js", ".html", ".css") and "Ingen risikonivå" in p.read_text(errors="ignore"):
                bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad
    for f in ("signaltool/flyt_static/flyt.js", "site/flyt.js"):
        assert "'Risiko: ikke vurdert'" in (ROOT / f).read_text()


def test_no_leading_separators_inn_ut_bench_own_blocks(ctx):
    P.reset(); P.register_sources({}, {"SPY": {"2026-09-28": 100.0, "2026-10-09": 101.0}})
    d = P.compute("BBB", [("2026-09-28", 52.0), ("2026-10-09", 49.4)], [{"inn": "2026-09-28", "ut": "2026-10-12", "first": True}], "USD", ctx, NOW)
    h = P.card_html(d)
    assert "pos-sep" not in h and "· Ut" not in h and "· mot indeks" not in h and "· på lista" not in h
    assert '<span class="pos-out">Ut 12.10' in h and '<span class="pos-d pos-bench">mot indeks' in h
    assert ".pos-in,.pos-out{display:block}" in P.CSS


def test_move_marker_below_price_line_label_on_price_line(tmp_path):
    d = P.compute("2020.OL", [("2026-12-10", 8.07), ("2026-12-11", 16.33)], [], "NOK", P.load_ctx(tmp_path / "n.csv", tmp_path / "n.csv", tmp_path / "n.csv"), NOW)
    h = P.card_html(d)
    l1 = h.split("</p>")[0]
    assert "Posisjon" in l1 and "pos-mv" not in l1
    assert '<p class="pos-mv"' in h and h.index('class="pos-h"') < h.index('class="pos-mv"')
