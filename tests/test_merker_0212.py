"""AnalBot 02.12: merkelogg (Likviditet, Emisjon, Short, Penny) etter forhåndsregistrering v1.
Én rad per ticker per kjøring, bare tillegg, kolonner = fila, terskelgrenser, manglende kilde = tom (aldri 0),
og merkene finnes ikke på siden (site-output byte-identisk med og uten loggen)."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from signaltool import logmerge
from signaltool import merker as MK
from signaltool import site
from signaltool.config import ROOT

PREREG = ROOT / "reports" / "forhandsregistrering_merker_2026-12-02.md"
NOW = datetime(2026, 12, 2, 11, 0, tzinfo=timezone.utc)      # 12:00 Oslo: dagens bar (02.12) er ikke lukket, siste lukkede = 01.12
DAY = "2026-12-02"
DAYS = pd.bdate_range("2026-10-01", "2026-12-02")             # inkl. dagens (ikke lukkede) bar
SNAP = {"date": DAY, "tickers": []}


def df(close=10.0, vol=300_000.0, last_close=None, n=None, days=DAYS):
    idx = days if n is None else days[-n:]
    c = np.full(len(idx), float(close))
    if last_close is not None:
        c[-2] = last_close                                    # siste LUKKEDE bar (01.12); [-1] er 02.12
    return pd.DataFrame({"Close": c, "Volume": np.full(len(idx), float(vol)), "High": c}, index=idx)


def nw_frame(rows, old=True):
    base = [{"published": "2026-08-03T08:00:00Z", "issuer": "OLD", "issuer_name": "Old ASA", "title": "Annual report", "category": "X", "url": "u"}] if old else []
    return pd.DataFrame(base + rows)


def msg(issuer, title, pub, name=None):
    return {"published": pub, "issuer": issuer, "issuer_name": name or f"{issuer} ASA", "title": title, "category": "X", "url": "u"}


def sh_frame(rows):
    return pd.DataFrame([{"isin": "x", "issuer": i, "norm": "", "short_pct": p, "chg_7d": 0, "chg_30d": 0, "last_change": "2026-11-20",
                          "top_holders": "", "ticker": t} for i, t, p in rows])


def build(prices, tickers, nw=None, sh=None, delisted=None, types=None):
    return MK.build_rows(SNAP, prices, nw, sh, now=NOW, tickers=tickers,
                         delisted=None if delisted is None else set(delisted),
                         types=types, fetch=False)


# ------------------------------------------------------------------------------------------------ fila
def test_prereg_file_is_committed_byte_identical():
    assert PREREG == ROOT / "reports" / "forhandsregistrering_merker_2026-12-02.md"
    assert hashlib.sha256(PREREG.read_bytes()).hexdigest() == "52d0fb29785b8e0560ed6e0fc35033ceee0e93b0f1509f7b69140f9452ed974f"
    assert not (ROOT / "prereg").exists()


def test_nightly_and_report_write_do_not_touch_prereg_file():
    """Nattjobben skriver bare reports/report_{dato}.md og reports/latest.md; forhåndsregistreringen stages ikke og slettes ikke."""
    src = (ROOT / "signaltool" / "report.py").read_text()
    assert "report_{snap[" in src and "latest.md" in src
    assert "forhandsregistrering" not in src
    assert src.count("write_text") == 2
    wf = (ROOT / ".github" / "workflows" / "nightly.yml").read_text()
    assert "git add reports" not in wf
    files = re.search(r'FILES="([^"]+)"', wf).group(1)
    assert "reports/" not in files and "forhandsregistrering" not in files
    # sletting av reports/ inngår ikke i nattjobben
    assert "rm " not in wf or "reports/forhands" not in wf


def test_columns_equal_prereg_file():
    txt = PREREG.read_text(encoding="utf-8")
    m = re.search(r"én rad per ticker i universet: ([a-z0-9_, ]+)\.", txt)
    cols = [c.strip() for c in m.group(1).split(",")]
    assert cols == MK.COLUMNS == ["date", "ticker", "price_date", "close", "adv20_nok", "likv", "emisjon", "short_pct", "short", "penny", "delistet"]
    assert "logs/merker_logg.csv" in txt and "append-only" in txt


def test_thresholds_equal_prereg_file():
    txt = PREREG.read_text(encoding="utf-8")
    assert "< 2 000 000" in txt and "≥ 2,0 %" in txt and "< 5,00 NOK" in txt and "siste 60 handelsdager" in txt
    assert (MK.ADV_MAX, MK.SHORT_MIN, MK.PENNY_MAX, MK.ADV_DAYS, MK.EMISJON_TDAYS) == (2_000_000, 2.0, 5.0, 20, 60)


# ------------------------------------------------------------------------------------------------ univers
def test_universe_drops_benchmark_funds_tvangsinnlosning_and_non_oslo():
    types = {"AAA.OL": "EQUITY", "FND.OL": "ETF", "ETN.OL": "ETN", "MF.OL": "MUTUALFUND", "UNK.OL": None, "BBB.OL": "EQUITY", "TVG.OL": "EQUITY"}
    snap = {"tickers": [{"ticker": "FND.OL", "decision": {"quoteType": "ETF"}}, {"ticker": "AAA.OL", "decision": {"quoteType": "EQUITY"}}]}
    tick = ["AAA.OL", "FND.OL", "ETN.OL", "MF.OL", "UNK.OL", "TVG.OL", "OSEBX.OL", "SPY", "BBB.OL", "AAA.OL"]
    u = MK.universe(snap, excluded=frozenset({"TVG.OL"}), tickers=tick, types=types, fetch=False)
    assert u == ["AAA.OL", "BBB.OL", "UNK.OL"]   # ukjent beholdes, diktes ikke ut som fond


def test_universe_uses_quote_type_for_all_tickers_not_just_snapshot():
    """Fond utenfor snapshot-kandidatene skal også ut når Yahoo quoteType er kjent for hele universet."""
    types = {"AAA.OL": "EQUITY", "WIDE.OL": "ETF"}
    snap = {"tickers": [{"ticker": "AAA.OL", "decision": {"quoteType": "EQUITY"}}]}  # WIDE.OL står ikke i snapshotet
    u = MK.universe(snap, excluded=frozenset(), tickers=["AAA.OL", "WIDE.OL"], types=types, fetch=False)
    assert u == ["AAA.OL"] and "WIDE.OL" not in u


def test_live_universe_has_no_etf_benchmark_or_tvangsinnlosning():
    from signaltool.ikke_rangert import excluded
    u = MK.universe({"tickers": []}, fetch=False)   # CI uten Yahoo; fond filtreres når cachen/snapshotet har quoteType
    assert len(u) == len(set(u)) > 200
    assert "OSEBX.OL" not in u and not (set(u) & set(excluded())) and all(t.endswith(".OL") for t in u)
    qt, info = MK.quote_types(u, snap={"tickers": []}, fetch=False)
    assert not any((qt.get(t) or "") in MK.FUND_TYPES for t in u)
    assert info["mutualfund"] == []


# ------------------------------------------------------------------------------------------------ én rad per ticker
def test_one_row_per_ticker_per_run_including_tickers_without_data():
    tick = ["AAA.OL", "BBB.OL", "NODATA.OL", "STALE.OL"]
    prices = {"AAA.OL": df(), "BBB.OL": df(), "STALE.OL": df(days=pd.bdate_range("2026-09-01", "2026-11-05"))}
    rows, info = build(prices, tick, nw_frame([]), sh_frame([("AAA ASA", "AAA.OL", 0.0)]))
    assert [r["ticker"] for r in rows] == tick and len({r["ticker"] for r in rows}) == len(tick)
    assert all(r["date"] == DAY for r in rows) and info["n"] == 4
    nd = rows[2]
    assert (nd["close"], nd["price_date"], nd["adv20_nok"], nd["likv"], nd["penny"], nd["delistet"]) == ("", "", "", "", "", "")
    st = rows[3]       # bar mer enn 5 handelsdager gammel: close, adv20, likv og penny tomme; price_date beholdes
    assert st["price_date"] == "2026-11-05" and st["close"] == "" and st["adv20_nok"] == "" and st["likv"] == "" and st["penny"] == "" and st["delistet"] == ""
    assert info["mangler_kurs"] == 2 and info["mangler_adv20"] == 2 and info["mangler_penny"] == 2


def test_only_closed_bars_are_used():
    prices = {"AAA.OL": df(last_close=12.0)}
    prices["AAA.OL"].iloc[-1, 0] = 1.0       # intradagsbar 02.12 (ikke lukket) skal ikke brukes
    rows, _ = build(prices, ["AAA.OL"], nw_frame([]), None)
    assert rows[0]["price_date"] == "2026-12-01" and rows[0]["close"] == "12.0" and rows[0]["penny"] == 0


def test_delisted_is_kept_with_flag():
    prices = {"DEL.OL": df()}
    rows, _ = build(prices, ["DEL.OL"], nw_frame([]), None, delisted={"DEL.OL"})
    assert rows[0]["delistet"] == 1 and rows[0]["close"] == "10.0"
    # delistet=1: de fire merkene tomme selv med kurs, Newsweb og short-register
    rows, _ = build(prices, ["DEL.OL"], nw_frame([msg("DEL", "DEL ASA: Private placement", "2026-11-25T09:00:00Z")]),
                    sh_frame([("DEL ASA", "DEL.OL", 4.0)]), delisted={"DEL.OL"})
    r = rows[0]
    assert r["delistet"] == 1 and r["close"] == "10.0"
    assert (r["likv"], r["emisjon"], r["short"], r["penny"], r["short_pct"]) == ("", "", "", "", "")


def _ending(last: str, close=10.0, vol=300_000.0):
    """Serie som slutter på last (siste lukkede bar), med nok historikk til adv20."""
    days = pd.bdate_range(end=last, periods=25)
    return pd.DataFrame({"Close": close, "Volume": vol, "High": close}, index=days)


def test_stale_bar_empty_at_six_trading_days_filled_at_five():
    """Grense mot forventet Oslo-sesjon 01.12 (now 02.12 12:00 Oslo, før stengetid): 5 handelsdager ok, 6 tom."""
    d5, d6 = "2026-11-24", "2026-11-23"
    from signaltool.freshness import expected_session, tdays_old
    exp = expected_session("OSEBX.OL", NOW)
    assert str(exp) == "2026-12-01"
    assert tdays_old(d5, exp) == 5 and tdays_old(d6, exp) == 6
    prices = {"OK.OL": _ending(d5), "OLD.OL": _ending(d6)}
    rows, info = build(prices, ["OK.OL", "OLD.OL"], nw_frame([]), None)
    ok, old = rows[0], rows[1]
    assert ok["price_date"] == d5 and ok["close"] == "10.0" and ok["adv20_nok"] != "" and ok["likv"] == 0 and ok["penny"] == 0
    assert old["price_date"] == d6 and old["close"] == "" and old["adv20_nok"] == "" and old["likv"] == "" and old["penny"] == ""
    assert info["mangler_kurs"] == 1 and info["mangler_adv20"] == 1 and info["mangler_penny"] == 1


def test_no_bar_leaves_close_adv_likv_penny_empty():
    rows, _ = build({}, ["NODATA.OL"], nw_frame([]), None)
    r = rows[0]
    assert r["ticker"] == "NODATA.OL" and r["price_date"] == ""
    assert (r["close"], r["adv20_nok"], r["likv"], r["penny"]) == ("", "", "", "")


def test_four_marks_empty_when_close_missing_even_with_newsweb_and_short():
    """Tom close: likv, emisjon, short og penny tomme (ikke 0), også når kildene ellers ville gitt merke."""
    rows, info = build({}, ["NODATA.OL"], nw_frame([msg("NODATA", "NODATA ASA: Private placement", "2026-11-25T09:00:00Z")]),
                       sh_frame([("NODATA ASA", "NODATA.OL", 4.0)]))
    r = rows[0]
    assert r["close"] == "" and (r["likv"], r["emisjon"], r["short"], r["penny"], r["short_pct"]) == ("", "", "", "", "")
    assert info["mangler_emisjon"] == 1 and info["mangler_short"] == 1 and r["delistet"] == ""


def test_strykning_file_sets_delistet_for_seven_and_not_cadlr():
    from signaltool import strykning as SY
    seven = {"AKBM.OL", "EXTX.OL", "ASA.OL", "NEXT.OL", "HYN.OL", "ELMRA.OL", "ZAL.OL"}
    assert set(SY.delisted_set()) == seven
    assert SY.last_trading_day("ZAL.OL").isoformat() == "2026-11-10"
    assert SY.last_trading_day("CADLR.OL").isoformat() == "2026-11-05"
    assert SY.delisted("CADLR.OL") is False and SY.delisted("CDLR.OL") is False
    for t, msg_id in (("AKBM.OL", "683377"), ("ASA.OL", "684592"), ("EXTX.OL", "677370"), ("HYN.OL", "684784"),
                      ("NEXT.OL", "684594"), ("ELMRA.OL", "685720"), ("ZAL.OL", "682158")):
        assert f"newsweb.oslobors.no/message/{msg_id}" in SY.load()[t]["kilde_url"]
    tick = sorted(seven | {"CADLR.OL", "CDLR.OL", "AAA.OL"})
    prices = {t: df() for t in tick}
    rows, _ = build(prices, tick, nw_frame([]), None)   # delisted=None: leser strykning.csv
    by = {r["ticker"]: r for r in rows}
    for t in seven:
        assert by[t]["delistet"] == 1
        assert (by[t]["likv"], by[t]["emisjon"], by[t]["short"], by[t]["penny"]) == ("", "", "", "")
    assert by["CADLR.OL"]["delistet"] != 1 and by["CADLR.OL"]["delistet"] == ""
    assert by["CDLR.OL"]["delistet"] == 0 and by["AAA.OL"]["delistet"] == 0


def test_cadlr_not_delisted_even_when_price_is_fresh():
    """Formell strykning av Cadeler A/S er foreslått, EF 10.12: CADLR får ikke delistet=1 før vedtak."""
    now = datetime(2026, 11, 6, 11, 0, tzinfo=timezone.utc)   # 12:00 Oslo 06.11: 05.11 er lukket og fersk
    prices = {"CADLR.OL": _ending("2026-11-05")}
    rows, _ = MK.build_rows(SNAP, prices, nw_frame([]), None, now=now, tickers=["CADLR.OL"], fetch=False)
    r = rows[0]
    assert r["price_date"] == "2026-11-05" and r["close"] == "10.0"
    assert r["delistet"] != 1 and r["delistet"] == 0
    assert r["likv"] in (0, 1) and r["penny"] == 0   # ikke strøket: merker settes


def test_yahoo_bars_after_last_trading_day_are_dropped():
    """ZAL siste handelsdag 10.11 (msg 682158): bar 12.11 brukes ikke."""
    now = datetime(2026, 11, 13, 11, 0, tzinfo=timezone.utc)  # 12:00 Oslo 13.11, forventet sesjon 12.11; 10.11 er 2 handelsdager gammel
    days = pd.bdate_range("2026-10-01", "2026-11-12")
    close = [100.0] * len(days)
    close[-1] = 200.0   # 12.11
    assert str(days[-1].date()) == "2026-11-12" and str(days[-3].date()) == "2026-11-10"
    prices = {"ZAL.OL": pd.DataFrame({"Close": close, "Volume": 300_000.0, "High": close}, index=days)}
    rows, _ = MK.build_rows(SNAP, prices, nw_frame([]), None, now=now, tickers=["ZAL.OL"], fetch=False)
    r = rows[0]
    assert r["price_date"] == "2026-11-10" and r["close"] == "100.0"
    assert r["delistet"] == 1
    assert (r["likv"], r["emisjon"], r["short"], r["penny"]) == ("", "", "", "")


def test_log_rows_never_include_etf_quote_type():
    types = {"AAA.OL": "EQUITY", "FND.OL": "ETF", "ETN.OL": "ETN", "MF.OL": "MUTUALFUND", "UNK.OL": None}
    prices = {t: df() for t in types}
    rows, info = build(prices, list(types), nw_frame([]), None, types=types)
    logged = [r["ticker"] for r in rows]
    assert logged == ["AAA.OL", "UNK.OL"]
    assert not any(types[r["ticker"]] in MK.FUND_TYPES for r in rows)
    assert "FND.OL" not in logged and "ETN.OL" not in logged and "MF.OL" not in logged


# ------------------------------------------------------------------------------------------------ terskelgrenser
@pytest.mark.parametrize("vol,likv", [(199_999.0, 1), (200_000.0, 0), (200_001.0, 0)])
def test_likviditet_threshold_strictly_below_2_mnok(vol, likv):
    rows, _ = build({"AAA.OL": df(close=10.0, vol=vol)}, ["AAA.OL"], nw_frame([]), None)
    assert rows[0]["likv"] == likv and float(rows[0]["adv20_nok"]) == pytest.approx(10.0 * vol)


def test_likviditet_uses_median_of_last_20_closed_days():
    d = df(close=10.0, vol=300_000.0)
    d.iloc[-21:-1, d.columns.get_loc("Volume")] = [100_000.0] * 9 + [300_000.0] * 11    # 20 lukkede dager: median 300 000 -> 3 MNOK
    rows, _ = build({"AAA.OL": d}, ["AAA.OL"], nw_frame([]), None)
    assert float(rows[0]["adv20_nok"]) == 3_000_000.0 and rows[0]["likv"] == 0
    d.iloc[-21:-1, d.columns.get_loc("Volume")] = [100_000.0] * 11 + [300_000.0] * 9    # median 100 000 -> 1 MNOK
    rows, _ = build({"AAA.OL": d}, ["AAA.OL"], nw_frame([]), None)
    assert float(rows[0]["adv20_nok"]) == 1_000_000.0 and rows[0]["likv"] == 1


def test_likviditet_missing_volume_on_existing_bar_is_empty():
    """Manglende Volume på en eksisterende bar (Close til stede) gir fortsatt tom adv20/likv."""
    v = df(); v.iloc[-5, v.columns.get_loc("Volume")] = np.nan
    rows, _ = build({"AAA.OL": v, "BBB.OL": df()}, ["AAA.OL", "BBB.OL"], nw_frame([]), None)
    assert rows[0]["adv20_nok"] == "" and rows[0]["likv"] == "" and rows[1]["likv"] == 0


def test_likviditet_filled_when_three_of_twenty_calendar_days_lack_a_bar():
    """Ticker med manglende bar (ingen rad) i 3 av 20 felles kalenderdager får likv fylt, ikke tom."""
    full = df(close=10.0, vol=100_000.0)          # omsetning 1 MNOK
    thin = full.copy()
    # 3 lukkede dager i den felles 20-dagerskalenderen (slutter 01.12; [-1] er 02.12, ikke lukket)
    drop = thin.index[-5:-2]   # 26.11, 27.11, 30.11
    assert list(drop.strftime("%Y-%m-%d")) == ["2026-11-26", "2026-11-27", "2026-11-30"]
    thin = thin.drop(drop)
    rows, _ = build({"THIN.OL": thin, "FULL.OL": full}, ["THIN.OL", "FULL.OL"], nw_frame([]), None)
    by = {r["ticker"]: r for r in rows}
    assert by["THIN.OL"]["close"] != "" and by["THIN.OL"]["likv"] != "" and by["THIN.OL"]["adv20_nok"] != ""
    # 17 dager à 1 MNOK + 3 dager à 0 → median 1 MNOK, likv=1
    assert float(by["THIN.OL"]["adv20_nok"]) == 1_000_000.0 and by["THIN.OL"]["likv"] == 1
    assert float(by["FULL.OL"]["adv20_nok"]) == 1_000_000.0 and by["FULL.OL"]["likv"] == 1


def test_empty_likv_equals_empty_close_on_synthetic_universe():
    """Antall tomme likv-rader == antall tomme close-rader: manglende bar i vinduet gir ikke lenger tom likv."""
    full = df(close=10.0, vol=100_000.0)
    prices = {
        "OK1.OL": full,
        "OK2.OL": full.copy(),
        "GAP.OL": full.drop(full.index[-5:-2]),          # 3 manglende lukkede dager, men fersk close
        "STALE.OL": _ending("2026-11-23"),               # > 5 handelsdager: tom close
        "NONE.OL": pd.DataFrame(columns=["Close", "Volume", "High"]),
    }
    tick = list(prices)
    rows, info = build(prices, tick, nw_frame([]), None)
    n_close = sum(1 for r in rows if r["close"] == "")
    n_likv = sum(1 for r in rows if r["likv"] == "")
    assert n_close == n_likv == 2
    by = {r["ticker"]: r for r in rows}
    assert by["GAP.OL"]["likv"] == 1 and by["GAP.OL"]["close"] != ""
    assert by["STALE.OL"]["close"] == "" and by["STALE.OL"]["likv"] == ""
    assert by["NONE.OL"]["close"] == "" and by["NONE.OL"]["likv"] == ""
    assert info["mangler_kurs"] == 2 and info["mangler_adv20"] == 2


@pytest.mark.live_logs
def test_empty_likv_equals_empty_close_in_committed_log():
    """Verifiser på den faktiske loggen: per dato er tom likv == tom close (3.12: 8, ikke 22)."""
    p = ROOT / "logs" / "merker_logg.csv"
    rows = list(csv.DictReader(p.open()))
    dates = sorted({r["date"] for r in rows})
    assert "2026-12-02" in dates and "2026-12-03" in dates
    for d in dates:
        day = [r for r in rows if r["date"] == d]
        n_close = sum(1 for r in day if r["close"] == "")
        n_likv = sum(1 for r in day if r["likv"] == "")
        assert n_likv == n_close, f"{d}: tom likv={n_likv} tom close={n_close}"
        if d == "2026-12-03":
            assert n_close == 8 and n_likv == 8


@pytest.mark.parametrize("c,penny", [(4.99, 1), (5.0, 0), (5.01, 0), (0.5, 1)])
def test_penny_threshold_strictly_below_5_nok(c, penny):
    rows, _ = build({"AAA.OL": df(last_close=c)}, ["AAA.OL"], nw_frame([]), None)
    assert rows[0]["penny"] == penny and rows[0]["close"] == repr(c)


@pytest.mark.parametrize("p,short", [(1.99, 0), (2.0, 1), (2.01, 1), (0.0, 0)])
def test_short_threshold_at_least_2_0(p, short):
    rows, _ = build({"AAA.OL": df()}, ["AAA.OL"], nw_frame([]), sh_frame([("AAA ASA", "AAA.OL", p)]))
    assert rows[0]["short"] == short and rows[0]["short_pct"] == f"{p:.2f}"


def test_emisjon_window_60_trading_days_and_excluded_titles():
    today = date(2026, 12, 2)
    d60 = str(np.busday_offset(today, -60, roll="backward"))      # nøyaktig 60 handelsdager: med
    d61 = str(np.busday_offset(today, -61, roll="backward"))      # 61: ute
    nw = nw_frame([msg("IN", "IN ASA: Private placement successfully placed", d60 + "T09:00:00Z"),
                   msg("OUT", "OUT ASA: Private placement successfully placed", d61 + "T09:00:00Z"),
                   msg("RK", "RK ASA: Rettet emisjon gjennomført", "2026-11-25T09:00:00Z"),
                   msg("INS", "INS ASA: Mandatory notification of trade, primary insider - private placement", "2026-11-25T09:00:00Z"),
                   msg("ANN", "ANN ASA: Annual report", "2026-11-25T09:00:00Z")])
    tick = ["IN.OL", "OUT.OL", "RK.OL", "INS.OL", "ANN.OL", "NOMSG.OL"]
    rows, info = build({t: df() for t in tick}, tick, nw, None)
    assert {r["ticker"]: r["emisjon"] for r in rows} == {"IN.OL": 1, "OUT.OL": 0, "RK.OL": 1, "INS.OL": 0, "ANN.OL": 0, "NOMSG.OL": 0}
    assert info["emisjon_status"] == "ok"


# ------------------------------------------------------------------------------------------------ manglende kilde = tom
def test_missing_newsweb_gives_empty_emisjon_not_zero():
    for nw in (None, pd.DataFrame(), nw_frame([msg("A", "A ASA: Private placement", "2026-11-25T09:00:00Z")], old=False)):
        rows, info = build({"AAA.OL": df()}, ["AAA.OL"], nw, None)
        assert rows[0]["emisjon"] == "" and info["mangler_emisjon"] == 1 and info["emisjon_status"] != "ok"


def test_missing_short_register_gives_empty_short_not_zero():
    for sh in (None, pd.DataFrame()):
        rows, info = build({"AAA.OL": df()}, ["AAA.OL"], nw_frame([]), sh)
        assert rows[0]["short"] == "" and rows[0]["short_pct"] == "" and info["mangler_short"] == 1 and info["short_register"] is False


def test_absent_from_register_is_below_threshold_only_when_all_issuers_over_2_are_mapped():
    sh = sh_frame([("AAA ASA", "AAA.OL", 3.0)])
    rows, _ = build({"AAA.OL": df(), "BBB.OL": df()}, ["AAA.OL", "BBB.OL"], nw_frame([]), sh)
    assert (rows[0]["short"], rows[1]["short"], rows[1]["short_pct"]) == (1, 0, "")
    sh = sh_frame([("AAA ASA", "AAA.OL", 3.0), ("MYSTERY ASA", None, 2.5)])        # uløst utsteder ≥ 2,0 %: fravær kan ikke tolkes
    rows, info = build({"AAA.OL": df(), "BBB.OL": df()}, ["AAA.OL", "BBB.OL"], nw_frame([]), sh)
    assert (rows[0]["short"], rows[1]["short"]) == (1, "") and info["short_info"]["unresolved_ge2"] == 1
    sh = sh_frame([("AAA ASA", "AAA.OL", 3.0), ("CLOSED ASA", None, 0.0)])          # uløst, men 0 %: påvirker ikke noen ticker
    rows, _ = build({"AAA.OL": df(), "BBB.OL": df()}, ["AAA.OL", "BBB.OL"], nw_frame([]), sh)
    assert rows[1]["short"] == 0


def test_short_second_pass_maps_exact_normalised_names_only():
    nw = nw_frame([msg("BAKKA", "x", "2026-11-25T09:00:00Z", name="Bakkafrost P/f"), msg("OET", "x", "2026-11-25T09:00:00Z", name="Okeanis Eco Tankers Corp."),
                   msg("HAUTO", "x", "2026-11-25T09:00:00Z", name="Höegh Autoliners ASA")])
    sh = sh_frame([("BAKKAFROST", None, 3.18), ("OKEANIS ECO TANKERS", None, 0.67), ("HOEGH AUTOLINERS ASA", None, 0.0), ("BAKKA SOMETHING", None, 9.0)])
    m, unres, info = MK.short_lookup(sh, nw)
    assert m == {"BAKKA.OL": 3.18, "OET.OL": 0.67, "HAUTO.OL": 0.0} and unres is True and info["unmapped"] == 1


# ------------------------------------------------------------------------------------------------ bare tillegg
def _rows(day, tick, **kw):
    snap = {"date": day, "tickers": []}
    prices = {t: df() for t in tick}
    return MK.build_rows(snap, prices, nw_frame([]), None, now=NOW, tickers=tick, delisted=set())[0]


def test_append_only_and_idempotent(tmp_path):
    p = tmp_path / "merker_logg.csv"
    tick = ["AAA.OL", "BBB.OL", "CCC.OL"]
    assert MK.append_rows(_rows("2026-12-01", tick), p) == 3
    b1 = p.read_bytes()
    assert b1.startswith(",".join(MK.COLUMNS).encode() + b"\n") and b1.count(b"\n") == 4
    # samme dato igjen (også med andre verdier): ingen duplikater, ingen omskriving
    again = _rows("2026-12-01", tick)
    for r in again:
        r["close"] = "999"
    assert MK.append_rows(again, p) == 0 and p.read_bytes() == b1
    # ny dato: eksisterende bytes er prefiks
    assert MK.append_rows(_rows("2026-12-02", tick), p) == 3
    b2 = p.read_bytes()
    assert b2.startswith(b1) and b2.count(b"\n") == 7
    # delvis dato: bare manglende tickere legges til
    assert MK.append_rows(_rows("2026-12-02", tick + ["DDD.OL"]), p) == 1
    b3 = p.read_bytes()
    assert b3.startswith(b2) and b3.count(b"\n") == 8
    rd = list(csv.DictReader(p.open(encoding="utf-8")))
    assert len({(r["date"], r["ticker"]) for r in rd}) == len(rd) == 7


def test_append_refuses_wrong_header_and_never_touches_file(tmp_path):
    p = tmp_path / "merker_logg.csv"
    p.write_text("date,ticker,x\n2026-12-01,AAA.OL,1\n")
    b = p.read_bytes()
    with pytest.raises(ValueError):
        MK.append_rows(_rows("2026-12-02", ["AAA.OL"]), p)
    assert p.read_bytes() == b


def test_append_adds_missing_final_newline_without_touching_rows(tmp_path):
    p = tmp_path / "merker_logg.csv"
    MK.append_rows(_rows("2026-12-01", ["AAA.OL"]), p)
    b = p.read_bytes().rstrip(b"\n")
    p.write_bytes(b)
    MK.append_rows(_rows("2026-12-02", ["AAA.OL"]), p)
    assert p.read_bytes().startswith(b + b"\n") and p.read_bytes().count(b"\n") == 3


def test_empty_values_are_written_as_empty_fields_not_zero(tmp_path):
    p = tmp_path / "m.csv"
    rows, _ = build({"AAA.OL": df()}, ["AAA.OL", "NODATA.OL"], None, None)
    MK.append_rows(rows, p)
    line = p.read_text().splitlines()[2]
    assert line == f"{DAY},NODATA.OL,,,,,,,,,"


def test_log_run_uses_given_prices_and_writes_once(tmp_path, monkeypatch):
    monkeypatch.setattr(MK, "universe", lambda snap=None, **k: ["AAA.OL", "BBB.OL"])
    p = tmp_path / "m.csv"
    i1 = MK.log_run(SNAP, nw=nw_frame([]), sh=None, now=NOW, path=p, prices={"AAA.OL": df(), "BBB.OL": df()})
    i2 = MK.log_run(SNAP, nw=nw_frame([]), sh=None, now=NOW, path=p, prices={"AAA.OL": df(), "BBB.OL": df()})
    assert (i1["nye_rader"], i2["nye_rader"]) == (2, 0) and p.read_text().count("\n") == 3


# ------------------------------------------------------------------------------------------------ logmerge / workflow
def test_logmerge_keeps_origin_rows_even_for_same_key():
    head = ",".join(MK.COLUMNS)
    origin = f"{head}\n2026-12-01,AAA.OL,2026-11-30,10.0,1,0,0,,0,0,0\n2026-12-01,BBB.OL,2026-11-30,10.0,1,0,0,,0,0,0\n"
    ours = f"{head}\n2026-12-01,AAA.OL,2026-11-30,99.0,1,0,0,,0,0,0\n2026-12-01,BBB.OL,2026-11-30,10.0,1,0,0,,0,0,0\n2026-12-02,AAA.OL,2026-12-01,11.0,1,0,0,,0,0,0\n"
    out = logmerge.merge(ours, origin, "logs/merker_logg.csv")
    assert out.startswith(origin) and out == origin + "2026-12-02,AAA.OL,2026-12-01,11.0,1,0,0,,0,0,0\n"
    assert logmerge.merge(ours, origin, "logs/merker_logg.csv") == out                       # idempotent
    assert logmerge.merge(origin, origin, "logs/merker_logg.csv") == origin


def test_nightly_workflow_commits_merker_logg_like_other_logs():
    wf = (ROOT / ".github" / "workflows" / "nightly.yml").read_text()
    files = re.search(r'FILES="([^"]+)"', wf).group(1).split()
    assert "logs/merker_logg.csv" in files and "logs/risk_levels.csv" in files
    assert "git add logs/analyst_recs.csv" not in wf and "logs/analyst_recs.csv" not in files and "reports/" not in files


def test_pipeline_hook_is_isolated_and_does_not_write_status():
    src = (ROOT / "signaltool" / "pipeline.py").read_text()
    i = src.index("merkelogg")
    blk = src[src.rindex("    try:", 0, i):src.index("    try:   # AnalBot 11.11: når hver kurs ble logget", i)]
    assert "MK.log_run(snap, nw=nw, sh=sh)" in blk and "status[" not in blk and "snap[" not in blk and "except Exception" in blk


# ------------------------------------------------------------------------------------------------ ikke på siden
FIELD_TOKENS = ("merker_logg", "adv20", "delistet", "emisjon,short", "likv,emisjon", "price_date,close,adv20")   # «price_date» alene står i kategorier.csv (historikk)


def test_only_pipeline_and_merker_module_know_the_log():
    hits = {p.name for p in (ROOT / "signaltool").rglob("*.py") if "merker_logg" in p.read_text(encoding="utf-8") or re.search(r"import merker|from \.merker|from signaltool\.merker|from \. import merker", p.read_text(encoding="utf-8"))}
    assert hits <= {"merker.py", "pipeline.py", "logmerge.py"}, hits


def _tree(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


SNAP_FIX = Path(__file__).resolve().parent / "fixtures" / "snap_2809.json"
BUILD = """
import json, os, sys
from pathlib import Path
import yfinance as yf
from signaltool import config, http, merker, site
if os.environ.get("SIGNAL_LOGS") and len(sys.argv) > 3:
    assert config.LOGS / "merker_logg.csv" == merker.log_path() == Path(sys.argv[3])
    assert merker.log_path().exists() == (sys.argv[4] == "1")
def _off(*a, **k): raise ConnectionError("offline (test)")
http.yf_download = _off; http.get = _off; http.get_json = _off
yf.download = _off; yf.Ticker = _off; yf.Tickers = _off
site.SITE = Path(sys.argv[1]); site.build(json.loads(Path(sys.argv[2]).read_text()))
"""


def _build_site(out: Path, data: Path, merker_log: Path | None = None) -> dict:
    """Bygger siden i en fersk, offline prosess med fast hash-frø (to bygg av samme data er da byte-like; modultilstand som
    tooltip-id-er teller opp i samme prosess, og settrekkefølge og nettdata ville ellers gi støy)."""
    import os
    import shutil
    # Én isolert kopi per test (data ligger i tmp_path), felles for begge byggene.
    pb_cache = data.parent / "peter_brown_cache.json"
    if not pb_cache.exists():
        shutil.copyfile(ROOT / "signaltool" / "peter_brown_data.json", pb_cache)
    env = {**os.environ, "SIGNAL_DATA": str(data), "TZ": "Europe/Oslo", "PYTHONHASHSEED": "0",
           "PETER_BROWN_FETCH": "0", "PETER_BROWN_CACHE": str(pb_cache), "SECTOR_INDEX_FETCH": "0"}
    if merker_log is not None:   # isolert loggmappe i tmp_path; repoets logs/merker_logg.csv røres aldri
        env["SIGNAL_LOGS"] = str(merker_log.parent)
        env.pop("MERKER_LOGG", None)   # merker.log_path() skal peke til <config.LOGS>/merker_logg.csv
    args = [str(merker_log), "1" if merker_log.exists() else "0"] if merker_log is not None else []
    r = subprocess.run([sys.executable, "-c", BUILD, str(out), str(SNAP_FIX), *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    return _tree(out)


@pytest.mark.skipif(not SNAP_FIX.exists(), reason="no snapshot fixture")
def test_site_output_is_byte_identical_with_and_without_merker_log_and_has_no_field_names(tmp_path):
    log = tmp_path / "merkelogg" / "merker_logg.csv"   # isolert kopi i tmp_path (parallell pytest deler ikke repoets logg)
    import shutil
    # Kopier alle andre logger, men ikke merkeloggen: uten har ingen merker_logg.csv, med har den.
    shutil.copytree(ROOT / "logs", log.parent, dirs_exist_ok=True,
                    ignore=lambda d, names: ["merker_logg.csv"] if Path(d) == ROOT / "logs" else [])
    data = tmp_path / "data"
    data.mkdir()
    uten = _build_site(tmp_path / "uten", data, log)          # loggen finnes ikke
    assert not log.exists()
    rows, _ = build({"AAA.OL": df(last_close=3.0, vol=1000.0)}, ["AAA.OL"], nw_frame([msg("AAA", "AAA ASA: Private placement", "2026-11-25T09:00:00Z")]),
                    sh_frame([("AAA ASA", "AAA.OL", 4.0)]))
    MK.append_rows(rows, log)
    assert b"AAA.OL" in log.read_bytes()
    med = _build_site(tmp_path / "med", data, log)            # loggen finnes
    assert uten == med and len(med) > 10
    for f in (tmp_path / "med").rglob("*"):
        if f.is_file() and f.suffix in (".html", ".js", ".json", ".css", ".csv", ".xml", ".txt", ".md", ".webmanifest"):
            txt = f.read_text(encoding="utf-8", errors="ignore")
            for tok in FIELD_TOKENS:
                assert tok not in txt, (f.name, tok)
