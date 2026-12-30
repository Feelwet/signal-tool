"""Faste data for H010-fremoverloggen. Ingen nettverk."""
from datetime import date
from pathlib import Path

from signaltool.logmerge import merge
from signaltool.utvanning_fwd import (
    COLS,
    append_rows,
    is_first_trading_day_after_month_change,
    last_completed_month_end,
    outcome_for,
    pit_obs,
)


def _row(radtype, D, ticker, **kw):
    r = {c: "" for c in COLS}
    r.update(radtype=radtype, D=D, ticker=ticker)
    r.update(kw)
    return r


def test_append_only_ny_kjoring_endrer_aldri_skrevne_rader(tmp_path: Path):
    p = tmp_path / "utvanning_fwd.csv"
    first = [_row("signal", "2026-12-31", "AAA", cik="1", iss12="0.1", kvintil="5")]
    assert append_rows(p, first) == 1
    before = p.read_bytes()
    again = [
        _row("signal", "2026-12-31", "AAA", cik="1", iss12="9.9", kvintil="1"),
        _row("signal", "2027-01-29", "BBB", cik="2", iss12="0.2", kvintil="4"),
    ]
    assert append_rows(p, again) == 1
    after = p.read_bytes()
    assert after.startswith(before)
    assert b"9.9" not in after
    assert b"BBB" in after


def test_filed_etter_D_brukes_ikke():
    D = date(2026, 11, 30)
    rows = [
        ("2026-11-01", "2026-09-30", 100.0, 0),
        ("2026-12-01", "2026-09-30", 999.0, 1),  # filed etter D
        ("2026-10-15", "2025-09-30", 80.0, 2),
    ]
    obs = pit_obs(rows, D)
    assert obs["2026-09-30"] == 100.0
    assert 999.0 not in obs.values()


def test_utfall_fylles_ikke_inn_i_ettertid(tmp_path: Path):
    p = tmp_path / "utvanning_fwd.csv"
    append_rows(p, [
        _row("signal", "2026-12-31", "AAA", cik="1"),
        _row("utfall", "2026-12-31", "AAA", cik="1", status="mangler"),
    ])
    before = p.read_bytes()
    append_rows(p, [
        _row("utfall", "2026-12-31", "AAA", cik="1", status="ok", net20="0.12", close_20="10"),
    ])
    assert p.read_bytes() == before
    assert b"mangler" in before
    assert b"0.12" not in p.read_bytes()


def test_forste_handelsdag_etter_manedsskifte():
    assert is_first_trading_day_after_month_change(date(2027, 1, 4))
    assert not is_first_trading_day_after_month_change(date(2027, 1, 5))
    assert not is_first_trading_day_after_month_change(date(2027, 1, 1))  # helligdag
    assert not is_first_trading_day_after_month_change(date(2027, 1, 2))  # lørdag
    assert is_first_trading_day_after_month_change(date(2026, 12, 1))
    assert not is_first_trading_day_after_month_change(date(2026, 12, 2))
    assert last_completed_month_end(date(2026, 12, 30)) == date(2026, 11, 30)
    assert last_completed_month_end(date(2027, 1, 4)) == date(2026, 12, 31)


def test_logmerge_beholder_origin_rader():
    origin = "radtype,D,ticker,cik\nsignal,2026-12-31,AAA,1\n"
    ours = "radtype,D,ticker,cik\nsignal,2026-12-31,AAA,9\nsignal,2027-01-29,BBB,2\n"
    out = merge(ours, origin, "logs/utvanning_fwd.csv")
    assert "signal,2026-12-31,AAA,1" in out
    assert "AAA,9" not in out
    assert "signal,2027-01-29,BBB,2" in out


def test_utfall_venter_til_20_handelsdager():
    sig = {"D": "2026-11-30", "ticker": "AAA", "cik": "1"}
    prices = {"AAA": {"dato": [], "close": [], "volume": []}, "SPY": {"dato": [], "close": [], "volume": []}}
    # utgang er inngang + 20 handelsdager; før den dagen skrives ingenting
    assert outcome_for(sig, prices, {}, date(2026, 12, 15)) is None
