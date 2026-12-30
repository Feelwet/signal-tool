"""30.12.2026: årsskifte 2027 i børskalenderen, helligdager i expected_session, og isolasjon av delte filer under pytest.
Alle tester bruker faste datoer og tmp_path (regel 3b)."""
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from signaltool import freshness as F
from signaltool import handelskalender as HK
from signaltool import merker as MK
from signaltool import portfolio as P
from signaltool import portfolio_detail as PD
from signaltool import pricechart as PC
from signaltool import risk
from signaltool import sector_index as SI

ROOT = Path(__file__).resolve().parent.parent
OSLO = ZoneInfo("Europe/Oslo")
NY = ZoneInfo("America/New_York")


# ------------------------------------------------------------------ 1. 2027-kalender
def test_kalender_dekker_2027_og_foelger_pricechart_reglene():
    assert HK.COVER_TO == "2027-12-31"
    for ex, closed in (("OSLO", HK.OSLO_CLOSED), ("US", HK.US_CLOSED)):
        for y in (2026, 2027):
            regel = {d.isoformat() for d in PC._exchange_holidays(ex, y) if d.weekday() < 5 and HK.COVER_FROM <= d.isoformat() <= HK.COVER_TO}
            liste = {d for d in closed if d.startswith(str(y))}
            assert liste == regel, (ex, y, sorted(liste ^ regel))


def test_2027_helligdager_faller_paa_riktig_ukedag():
    assert date(2027, 3, 28).weekday() == 6                       # påskedag søndag
    assert HK.closed_reason("OSLO", "2027-03-25") and HK.closed_reason("OSLO", "2027-03-29")
    assert HK.closed_reason("OSLO", "2027-05-17")                  # 17. mai = 2. pinsedag i 2027
    assert HK.is_weekend("2027-05-01") and HK.is_weekend("2027-12-25") and HK.is_weekend("2027-12-26")
    assert HK.closed_reason("US", "2027-06-18") and HK.open_day("US", "2027-06-17")
    assert not HK.open_day("US", "2027-07-05") and HK.open_day("US", "2027-07-02")
    assert not HK.open_day("US", "2027-12-24") and HK.open_day("OSLO", "2027-12-23")


def test_01_01_2027_stengt_for_oslo_og_usa():
    assert not HK.open_day("OSLO", "2027-01-01") and not HK.open_day("US", "2027-01-01")
    assert HK.closed_reason("OSLO", "2027-01-01") and HK.closed_reason("US", "2027-01-01")


def test_fylldato_over_nyttaar():
    assert P.order_fill_date({"ticker": "KOG.OL", "price_date": "2026-12-30"}) == "2027-01-04"   # 31.12 og 01.01 stengt
    assert P.order_fill_date({"ticker": "LLY", "price_date": "2026-12-31"}) == "2027-01-04"      # 01.01 stengt
    assert P.order_fill_date({"ticker": "LLY", "price_date": "2026-12-30"}) == "2026-12-31"      # US åpen 31.12
    # 2026-oppførsel uendret
    assert P.order_fill_date({"ticker": "LLY", "price_date": "2026-12-04"}) == "2026-12-07"
    assert P.order_fill_date({"ticker": "KOG.OL", "price_date": "2026-12-23"}) == "2026-12-28"


def test_oslo_hold_over_nyttaar_er_en_handelsdag():
    assert PD.hold_days("KOG.OL", "2026-12-30", "2027-01-04") == 1


# ------------------------------------------------------------------ 2. expected_session og helligdager
def test_expected_session_hopper_over_oslo_nyttaarsaften():
    assert F.expected_session("DNB.OL", datetime(2026, 12, 31, 18, 0, tzinfo=OSLO)) == date(2026, 12, 30)
    assert F.expected_session("OSEBX.OL", datetime(2026, 12, 31, 12, 0, tzinfo=OSLO)) == date(2026, 12, 30)
    assert F.expected_session("LMT", datetime(2026, 12, 31, 18, 0, tzinfo=NY)) == date(2026, 12, 31)   # US åpen 31.12


def test_expected_session_hopper_over_01_01_2027():
    assert F.expected_session("DNB.OL", datetime(2027, 1, 1, 18, 0, tzinfo=OSLO)) == date(2026, 12, 30)
    assert F.expected_session("LMT", datetime(2027, 1, 1, 18, 0, tzinfo=NY)) == date(2026, 12, 31)
    assert F.expected_session("DNB.OL", datetime(2027, 1, 4, 7, 0, tzinfo=OSLO)) == date(2026, 12, 30)
    assert F.expected_session("LMT", datetime(2027, 1, 4, 7, 0, tzinfo=OSLO)) == date(2026, 12, 31)
    assert F.expected_session("DNB.OL", datetime(2027, 1, 4, 18, 0, tzinfo=OSLO)) == date(2027, 1, 4)
    assert F.expected_session("LMT", datetime(2027, 1, 4, 18, 0, tzinfo=NY)) == date(2027, 1, 4)


def test_expected_session_utenfor_dekning_og_london_som_foer():
    assert F.expected_session("BA.L", datetime(2026, 12, 31, 18, 0, tzinfo=OSLO)) == date(2026, 12, 31)
    assert F.expected_session("DNB.OL", datetime(2026, 10, 28, 7, 0, tzinfo=OSLO)) == date(2026, 10, 27)


# ------------------------------------------------------------------ 3. merkelogg-sti
def test_merker_log_path_kan_overstyres(tmp_path, monkeypatch):
    monkeypatch.delenv("MERKER_LOGG", raising=False)
    assert MK.log_path() == Path(MK.config.LOGS) / "merker_logg.csv"
    monkeypatch.setenv("MERKER_LOGG", str(tmp_path / "m.csv"))
    assert MK.log_path() == tmp_path / "m.csv"
    MK.append_rows([], None)
    assert (tmp_path / "m.csv").exists()


# ------------------------------------------------------------------ 4. sector_index
def test_sector_index_stiprioritet(tmp_path, monkeypatch):
    monkeypatch.delenv("SECTOR_INDEX_CACHE", raising=False)
    assert SI._cache_path() == SI.CACHE
    monkeypatch.setenv("SECTOR_INDEX_CACHE", str(tmp_path / "env.json"))
    assert SI._cache_path() == tmp_path / "env.json"
    assert SI._cache_path(tmp_path / "explicit.json") == tmp_path / "explicit.json"


def test_sector_index_skriver_atomisk_og_lar_repo_cache_vaere_under_pytest(tmp_path, monkeypatch):
    repo = SI.CACHE.read_bytes() if SI.CACHE.exists() else None
    new = {"source": "test", "field": "Close", "auto_adjust": False, "fetched": "2026-12-30T10:00:00+00:00",
           "closes": {"XLE": [["2026-12-29", 1.0]]}}
    monkeypatch.setattr(SI, "fetch", lambda now=None: new)
    monkeypatch.delenv("SECTOR_INDEX_FETCH", raising=False)
    # standardsti under pytest: ingen netthenting, ingen skriving
    from datetime import timezone
    assert SI.refresh(now=datetime(2026, 12, 30, 12, tzinfo=timezone.utc)) is not None
    assert (SI.CACHE.read_bytes() if SI.CACHE.exists() else None) == repo
    # eksplisitt sti: skrives atomisk, ingen tmp-fil blir liggende
    p = tmp_path / "si.json"
    assert SI.refresh(p) == new
    assert json.loads(p.read_text()) == new
    assert [x.name for x in tmp_path.iterdir()] == ["si.json"]
    SI._write_cache(p, {**new, "source": "test2"})
    assert json.loads(p.read_text())["source"] == "test2"
    assert [x.name for x in tmp_path.iterdir()] == ["si.json"]


# ------------------------------------------------------------------ 5. risk_levels.csv
def test_risk_log_skriver_ikke_repo_loggen_under_pytest(tmp_path, monkeypatch):
    real = ROOT / "logs" / "risk_levels.csv"
    before = real.read_bytes() if real.exists() else None
    lvl = {"FOO.OL": {"date": "2026-12-30", "market": "Oslo", "comp": 0.5, "level": "Middels", "in_universe": 1}}
    monkeypatch.setattr(risk, "LPATH", real)
    risk._log(lvl)
    assert (real.read_bytes() if real.exists() else None) == before
    p = tmp_path / "risk_levels.csv"
    monkeypatch.setattr(risk, "LPATH", p)
    risk._log(lvl)
    assert p.exists() and "FOO.OL" in p.read_text()


# ------------------------------------------------------------------ Peter Brown-cache under pytest
def test_peter_brown_henter_ikke_til_repo_cache_under_pytest(tmp_path, monkeypatch):
    from signaltool import peter_brown_page as PBP
    real = ROOT / "signaltool" / "peter_brown_data.json"
    before = real.read_bytes() if real.exists() else None
    # Simuler repoets standardcache med en fast fil i tmp_path.
    cache = tmp_path / "pb.json"
    cache.write_text(json.dumps({"fetched": "2026-12-01T00:00:00+00:00", "yahoo": {}, "nb": {}}))
    fixed = cache.read_bytes()
    monkeypatch.delenv("PETER_BROWN_CACHE", raising=False)
    monkeypatch.delenv("PETER_BROWN_FETCH", raising=False)
    monkeypatch.setattr(PBP, "CACHE", cache)
    monkeypatch.setattr(PBP, "_REPO_CACHE", cache)
    calls = []
    new = {"fetched": "2026-12-30T00:00:00+00:00", "yahoo": {}, "nb": {}}
    monkeypatch.setattr(PBP, "fetch_market", lambda now=None: calls.append(1) or new)
    assert PBP.refresh_market() == json.loads(fixed)
    assert calls == [] and cache.read_bytes() == fixed
    assert PBP.refresh_market(tmp_path / "explicit.json") == new
    monkeypatch.setenv("PETER_BROWN_CACHE", str(tmp_path / "env.json"))
    assert PBP.refresh_market() == new
    assert len(calls) == 2
    assert (real.read_bytes() if real.exists() else None) == before
