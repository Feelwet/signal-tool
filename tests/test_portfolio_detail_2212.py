"""UxBot 22.12 + AnalBots gating 22.12: porteføljesider, exit_reason, dagskart, bidrag, CSV og smal «Siden 1. opptak»-stripe."""
from __future__ import annotations

import csv
import json
import logging
import re
from html import unescape

import pytest

from signaltool import first_entry as FE
from signaltool import graf0612 as G
from signaltool import portfolio as P
from signaltool import portfolio_books as B
from signaltool import portfolio_detail as D
from signaltool import portfolio_pos as PP
from signaltool import posisjon as POS
from signaltool import ticker_detail as TD
from signaltool.config import LOGS


# ---------------------------------------------------------------- exit_reason
@pytest.mark.parametrize("reason,code", [
    ("20 handelsdager", "time_exit"), ("60 handelsdager;illiquid", "time_exit"), ("252 handelsdager", "time_exit"),
    ("stop loss −10 % fra kjøp", "stop_loss"), ("stop loss −12 % fra topp", "stop_loss"), ("rødt flagg", "red_flag"),
    ("under Hold", "score_drop"), ("uten kurs", "data_missing"), ("manuell", "manual_other")])
def test_exit_reason_mapping_is_deterministic(reason, code, caplog):
    with caplog.at_level(logging.WARNING):
        assert B.exit_reason(reason) == code
    assert not caplog.records


def test_exit_reason_unknown_warns_and_is_never_empty(caplog):
    B._exit_warned.clear()
    with caplog.at_level(logging.WARNING):
        assert B.exit_reason("helt ny årsak") == "manual_other"
        assert B.exit_reason("") == B.exit_reason(None) == "manual_other"
    assert "helt ny årsak" in caplog.text
    assert B.exit_reason("rødt flagg", "time_exit") == "time_exit"      # gyldig logget felt vinner
    assert B.exit_reason("rødt flagg", "tull") == "red_flag"
    assert list(B.EXIT_LABELS.values()) == ["Tidsutgang", "Stop-loss", "Rødt flagg", "Score-fall", "Datamangel", "Manuell/Annet"]


def test_every_sell_reason_the_engine_writes_is_mapped():
    """Salgsårsakene i portfolio.step(): en ny tekst der må få egen kode her."""
    import inspect
    src = inspect.getsource(P.step)
    whys = set(re.findall(r'\bwhy = "([^"]+)"', src)) | {P.NO_PRICE, "20 handelsdager"}
    assert len(whys) >= 6 and all(B.exit_reason(w) != "manual_other" for w in whys)


def test_state_keeps_reason_and_adds_exit_reason():
    base = {"rules_version": "x", "ticker": "A.OL", "currency": "NOK", "fx": "1", "shares": "10", "cost_nok": "1", "fx_effect_nok": "0"}
    s = P.state([{**base, "event": "fill", "order_id": "1", "side": "buy", "reason": "Kjøp", "price_date": "2026-11-02", "price": "10", "nok_value": "100", "pnl_nok": ""},
                 {**base, "event": "fill", "order_id": "2", "side": "sell", "reason": "rødt flagg", "price_date": "2026-11-05", "price": "11", "nok_value": "110", "pnl_nok": "8"}])
    assert s["closed"][0]["reason"] == "rødt flagg" and s["closed"][0]["exit_reason"] == "red_flag"


# ---------------------------------------------------------------- syntetisk bok
DAYS = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09"]
TC = P.T_COLS + ["ai_note"]


def _mk(tmp, n_closed=2, skip=(), last=None, days=DAYS):
    """n_closed handler à 10 000 kr som kjøpes dag 2 og selges dag 4 (annenhver +10 % / −5 %), pluss én åpen posisjon (OPEN.OL)."""
    tr, px, k = [], {}, 0
    def fill(side, t, d, price, reason, pnl=""):
        nonlocal k
        k += 1
        tr.append({"rules_version": "hoy_risiko_v1", "event": "fill", "order_id": str(k), "run_date": d, "signal_date": d, "ticker": t, "side": side,
                   "reason": reason, "price_date": d, "price": price, "currency": "NOK", "fx": 1, "shares": 100, "nok_value": 100 * price,
                   "cost_nok": 0.2 * price, "fx_effect_nok": 0, "pnl_nok": pnl, "ai_note": "Solgt for tidlig" if side == "sell" and t == "T00.OL" else ""})
    fill("buy", "OPEN.OL", DAYS[1], 100, "topp10 20d>0")
    for i in range(n_closed):
        fill("buy", f"T{i:02d}.OL", DAYS[1], 100, "topp10 20d>0")
    for i in range(n_closed):
        p = 110 if i % 2 == 0 else 95
        fill("sell", f"T{i:02d}.OL", DAYS[3], p, "20 handelsdager" if i % 2 == 0 else "rødt flagg", round(100 * p - 0.2 * p - 10020, 2))
    tr.sort(key=lambda r: r["price_date"])
    px = {"OPEN.OL": dict(zip(DAYS, (100, 100, 101, 102, 99, 104))), **{f"T{i:02d}.OL": {d: 100 for d in DAYS} for i in range(n_closed)}}
    navs = []
    for d in days:
        if d in skip or (last and d > last):
            continue
        st = P.state([r for r in tr if r["price_date"] <= d])
        nav = st["cash"] + sum(p["shares"] * px[t][d] for t, p in st["open"].items())
        navs.append({"rules_version": "hoy_risiko_v1", "date": d, "nav": round(nav, 2), "cash": st["cash"], "n_open": len(st["open"]), "usdnok": 10,
                     "osebx": 1, "spx": 1, "w_ose": 0, "w_us": 0, "bench_index": 100 + DAYS.index(d), "usdnok_v0": "", "kilde": "", "fx_kilde": "norges_bank"})
    for name, cols, rows in ((f"portfolio_hoy_risiko_v1_trades.csv", TC, tr), (f"portfolio_hoy_risiko_v1_nav.csv", P.N_COLS, navs),
                             ("portfolio_closes.csv", P.C_COLS, [{"date": d, "ticker": t, "close": v, "price_date": d, "source": "t"} for t, m in px.items() for d, v in m.items()])):
        with (tmp / name).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    return D.model("hoy_risiko_v1", tmp, navs[-1]["date"])


def _cards(h):
    return [unescape(re.sub("<[^>]+>", "|", x)) for x in re.findall(r'<div class="pd-kpi">.*?</div></div>', h)]


# ---------------------------------------------------------------- nøkkeltall
def test_kpi_gating_under_10_closed(tmp_path):
    c = _cards(D.kpis_html(_mk(tmp_path, 9)["periods"]["alle"]))
    assert len(c) == 5
    assert "|–|" in c[1] and "5 vunnet · 4 tapt (n < 10)" in c[1]
    assert "|–|" in c[2] and "n < 10" in c[2]
    assert "< 20 handelsdager" in c[3] and "%" in c[3]
    assert "2 handelsdager" in c[4].replace("|", "") and "Beste T0" in c[4] and "Verste T0" in c[4]


def test_kpi_from_10_closed(tmp_path):
    m = _mk(tmp_path, 10)
    c = _cards(D.kpis_html(m["periods"]["alle"]))
    assert "50\u00a0%" in c[1] and "5 vunnet · 5 tapt" in c[1] and "n <" not in c[1]
    assert re.search(r"\+9,6\u00a0%.*\u22125,4\u00a0%", c[2])
    nav = float(list(csv.DictReader((tmp_path / "portfolio_hoy_risiko_v1_nav.csv").open()))[-1]["nav"])
    assert m["periods"]["alle"]["ret"] == pytest.approx(100 * (nav / 1e6 - 1))
    assert "vs. OSEBX/S&P 500 +5,0\u00a0%" in c[0]
    assert "GS-indeksen" not in c[0]                       # først fra 60 loggede dager


def test_holding_time_one_closed_has_no_best_worst(tmp_path):
    c = _cards(D.kpis_html(_mk(tmp_path, 1)["periods"]["alle"]))
    assert "handelsdager" in c[4] and "Beste" not in c[4]
    c = _cards(D.kpis_html(_mk(tmp_path, 0)["periods"]["alle"]))
    assert "|–|" in c[4] and "Ingen lukkede handler" in c[4]


def test_start_day_and_empty_book_show_dash(tmp_path):
    p = {"ret": None, "bench": None, "gs": None, "fall": None, "gaps": [], "n_days": 0, "closed": D.closed_stats([])}
    c = _cards(D.kpis_html(p))
    assert "|–|" in c[0] and "Oppstartsdag" in c[0] and "|–|" in c[3]
    h = D.page_html(D.model("hypotese1_v1", tmp_path))
    assert h.count('<div class="pd-kv">–</div>') == 5 and "ingen gjennomførte handler ennå" in h and "disabled" in h


def test_drawdown_is_dash_when_a_trading_day_is_missing(tmp_path):
    p = _mk(tmp_path, 2, skip=(DAYS[2],))["periods"]["alle"]
    assert p["fall"] is None and "Mangler sluttkurs 04.11" in D.kpis_html(p)
    assert D.kpis_html(_mk(tmp_path, 2)["periods"]["alle"]).count("Mangler") == 0


def test_gs_index_only_from_60_days():
    rs = [{"date": f"d{i:02d}", "gs_index": str(100 + i)} for i in range(60)]
    assert D._gs_pct(rs[:59], "d00", "d58") is None
    assert D._gs_pct(rs, "d00", "d59") == pytest.approx(59.0) and D._gs_pct(rs, "d00", "x") is None


# ---------------------------------------------------------------- dagskart
def test_daily_map_returns_gaps_and_cutoff(tmp_path):
    p = _mk(tmp_path, 2, skip=(DAYS[2],), last=DAYS[4])["periods"]["alle"]
    by = {x["d"]: x for x in p["daily"]}
    assert list(by) == DAYS[1:5]                            # startdag uten tall, ingenting etter siste komplette sluttkurs
    assert by[DAYS[2]]["r"] is None and by[DAYS[3]]["r"] is None     # manglende dag og dagen etter (ingen flerdagersendring)
    assert by[DAYS[4]]["r"] == pytest.approx(100 * (by[DAYS[4]]["nav"] / by[DAYS[3]]["nav"] - 1))
    h = D.heat_html(p)
    assert all(x in h for x in (">Man<", ">Fre<", ">nov<", "mangler sluttkurs", "\u22123\u00a0%", "+3\u00a0%"))
    assert h.count("data-t=") == 4


def test_heat_scale_is_symmetric_and_clipped():
    assert [D.shade(x) for x in (0.5, 1.5, 2.5, 9)] == ["p1", "p2", "p3", "p3"]
    assert [D.shade(x) for x in (-0.5, -1.5, -2.5, -9)] == ["n1", "n2", "n3", "n3"]
    assert D.shade(0.04) == D.shade(-0.04) == "z" and D.shade(None) == "m"
    assert "--c:14px" in D.CSS and "--c:12px" in D.CSS and ".pd-pop{position:fixed" in D.CSS


# ---------------------------------------------------------------- bidrag
def test_top5_bottom5_strict_split():
    con = [{"ticker": f"P{i}", "pp": 7.0 - i, "open": False} for i in range(7)] + [{"ticker": "Z", "pp": 0.0, "open": True}, {"ticker": "N", "pp": -1.0, "open": True}]
    top, bot = D.top_bottom(con)
    assert [c["ticker"] for c in top] == ["P0", "P1", "P2", "P3", "P4"] and [c["ticker"] for c in bot] == ["N"]
    h = D.contrib_html({"contrib": con}, {"N"})
    assert h.count('class="pd-bb"') == 6 and 'href="../ticker/N.html"' in h and h.count("<em>åpen</em>") == 1 and "\u22121,00\u00a0pp" in h
    assert 'href="../ticker/P0.html"' not in h              # lenker bare til sider som finnes


def test_contributions_sum_to_nav_change(tmp_path):
    p = _mk(tmp_path, 4)["periods"]["alle"]
    assert sum(c["pp"] for c in p["contrib"]) == pytest.approx(p["ret"], abs=1e-3)
    assert [c["ticker"] for c in p["contrib"] if c["open"]] == ["OPEN.OL"]
    assert D.contributions([], "", "2026-11-09", {}, {"A": 100.0}, 1e6, 500.0) is None      # avvik > 1 kr: vises ikke


# ---------------------------------------------------------------- side, tabell og CSV
def test_page_table_drawer_and_csv(tmp_path):
    m = _mk(tmp_path, 2)
    h = D.page_html(m, None, {k: 1 for k, *_ in D.BOOKS})
    assert 'href="../portefolje.html">← Signal-boka</a>' in h and h.count('<div class="pd-pan"') == 4
    nav = re.search(r'<nav class="pd-pick".*?</nav>', h).group(0)
    assert nav.count("<a ") == 5 and nav.count("aria-current") == 1
    assert h.count('<tbody class="pd-t"') == 3
    for x in ("Dato/Status", "Ticker", "Inn-kurs", "Ut-/siste kurs", "Avkastning (%)", "Holdetid", "Utgangsårsak", "Grunn"):
        assert f">{x}</th>" in h
    assert '<span class="pd-pill">Tidsutgang</span>' in h and '<span class="pd-pill">Rødt flagg</span>' in h
    assert "Solgt for tidlig" in h and h.count("Ingen etteranalyse logget ennå") == 2
    assert h.count("<b>KJØP</b>") == 3 and h.count("<b>SALG</b>") == 2 and h.count("Åpne graf →") == 3
    assert "0 av 30" not in h and "2 av 30 lukkede handler" in h
    rows = [json.loads(unescape(x)) for x in re.findall(r'data-c="([^"]*)"', h)]
    assert all(len(r) == len(D.CSV_HEAD) for r in rows) and {r[0] for r in rows} == {"Åpen", "Lukket"}
    assert "'\\uFEFF'+" in D.JS and "filter(t=>!t.hidden)" in D.JS and "__HEAD__" not in D.JS and D.JS.endswith("</script>")
    for bad in ("rules_v1", "rules_v2", "theme_attention", "CLEAR", "FLAG", "pcin", "seed="):
        assert bad not in h
    vis = re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", h, flags=re.S)
    assert not re.search(r"(?:^|\s)-\d", vis)
    assert not [x for x in re.findall(r"font-size:(\d+(?:\.\d+)?)px", D.CSS) if float(x) < 12]


def test_period_filter_window():
    assert D.months_back("2026-12-21", 1) == "2026-11-21" and D.months_back("2026-03-31", 1) == "2026-02-28" and D.months_back("2026-01-15", 3) == "2025-10-15"
    assert D.hold_days("AAPL", "2026-11-25", "2026-11-27") == 1 and D.hold_days("KOG.OL", "2026-11-25", "2026-11-27") == 2     # Thanksgiving


@pytest.mark.live_logs
def test_live_books_match_portefolje_html():
    pfd = G.portfolio_data()
    pos = PP.build_data(pfd)["books"]
    for k in D.SHARED_END:
        m = D.model(k, LOGS, pfd["sluttkurs_per"])
        p = m["periods"]["alle"]
        assert round(p["ret"], 2) == pytest.approx(pfd["bøker"][k]["siden_start_pct"], abs=0.011)
        assert p["fall"] == pfd["bøker"][k]["storste_fall_pct"] and p["gaps"] == pfd["bøker"][k]["hull"]
        assert {t["ticker"]: round(t["pct"], 6) for t in m["trips"] if not t["sell"]} == {x["ticker"]: round(x["pct"], 6) for x in pos[k]["positions"]}
        assert sorted(round(t["pct"], 6) for t in m["trips"] if t["sell"]) == sorted(round(t["pct"], 6) for t in pos[k]["trades"] if t["side"] == "sell")
        assert all(t["exit_reason"] in B.EXIT_LABELS for t in m["trips"] if t["sell"])
        for q in m["periods"].values():
            assert q["contrib"] is None or sum(c["pp"] for c in q["contrib"]) == pytest.approx(q["ret"], abs=1e-3)


def test_links_only_to_written_pages(tmp_path):
    from signaltool import testbooks_page as TB
    d = {"book": "hoy_risiko_v1", "dates": ["2026-11-02"], "start": "2026-11-02", "universe_n": 1, "universe_date": None, "closed": 0, "open": 0, "fills": 0, "no_price": []}
    assert "tb-open" not in TB.book_card(d, []) and 'href="portefoljer/hoy-risiko.html"' in TB.book_card(d, [], href="portefoljer/hoy-risiko.html")
    out = D.write(tmp_path, lambda t, b, depth, snap: b, {}, {"sluttkurs_per": None}, set(), tmp_path)
    assert set(out) == {k for k, *_ in D.BOOKS} and all((tmp_path / v).exists() for v in out.values())


# ---------------------------------------------------------------- smal «Siden 1. opptak»-stripe
F1 = {"ticker": "X.OL", "first_date": "2026-11-02", "first_price_date": "2026-11-02", "first_category": "Følg", "rounds": 1, "days_on_list": 9, "on_list": True,
      "entry_price": 10.0, "last_price": 11.42, "last_price_date": "2026-12-21", "ret": 0.142}


def _txt(h):
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", h)).strip()


def test_strip_one_round(monkeypatch):
    monkeypatch.setattr(POS, "compute", lambda *a, **k: {})
    h = TD.chart_header_html("X.OL", F1, [], [{"inn": "2026-11-02", "ut": None}], "NOK")
    s = h[h.index('<div class="td-since"'):]
    assert _txt(s) == "Siden 1. opptak +14,2 % Inn 02.11.2026 (Følg) · 10,00 → 11,42 NOK · 1 runde"
    assert "– (opptaksdag)" in _txt(FE.kpi_tile_html(dict(F1, last_price_date="2026-11-02", ret=0.0), "NOK"))
    assert "\u22123,0\u00a0%" in FE.kpi_tile_html(dict(F1, ret=-0.03), "NOK")
    for x in ("padding:8px 12px", "min-height:36px", "display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px"):
        assert x in re.search(r"\.td-since\{[^}]*\}", TD.CSS).group(0)


def test_strip_two_rounds_side_by_side(monkeypatch):
    monkeypatch.setattr(POS, "compute", lambda *a, **k: {"inn": {"price": 11.0, "px_date": "2026-12-01"}, "end": {"price": 11.42, "date": "2026-12-21"}, "ret": {"value": 0.0382}})
    h = TD.chart_header_html("X.OL", dict(F1, rounds=2), [], [{"inn": "2026-11-02", "ut": "2026-11-20"}, {"inn": "2026-12-01", "ut": None}], "NOK")
    assert 'class="td-since two"' in h and h.count('class="td-si"') == 2 and "td-kpi" not in h
    assert "Siden siste inn +3,8 % Inn 01.12.2026 · 11,00 → 11,42 NOK" in _txt(h) and "2 runder" in h
