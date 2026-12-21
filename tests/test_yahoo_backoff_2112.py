"""Tester for Yahoo-fundamentaldata backoff-tak ved <= 2 enkeltfeil (AnalBot CLEAR 21.12.2026)."""
from __future__ import annotations
import logging
import pandas as pd
from signaltool import decision as D


class _FakeTicker:
    def __init__(self, symbol: str, fail_set: set[str], calls: dict[str, int], err_msg: str):
        self._sym = symbol
        self._fail_set = fail_set
        self._calls = calls
        self._err_msg = err_msg

    @property
    def info(self):
        self._calls[self._sym] = self._calls.get(self._sym, 0) + 1
        if self._sym in self._fail_set:
            raise RuntimeError(self._err_msg)
        return {"sector": "Industrials", "marketCap": 1_000_000_000, "trailingPE": 15.0, "quoteType": "EQUITY"}


def _patch_env(monkeypatch, fail_set: set[str], err_msg: str = "HTTP Error 401: Unauthorized"):
    calls: dict[str, int] = {}
    sleeps: list[float] = []
    clock = [1000.0]

    def fake_monotonic():
        return clock[0]

    def fake_sleep(s: float):
        sleeps.append(s)
        clock[0] += s

    monkeypatch.setattr(D, "_RUN", {"fail": False})
    monkeypatch.setattr(D, "RETRY_BASE_S", 60.0)
    monkeypatch.setattr(D, "RETRY_WINDOW_S", 45 * 60.0)
    monkeypatch.setattr(D, "_pace", lambda: None)
    monkeypatch.setattr(D.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(D.time, "sleep", fake_sleep)
    monkeypatch.setattr(D.random, "uniform", lambda a, b: 1.0)
    monkeypatch.setattr(D.yf, "Ticker", lambda sym: _FakeTicker(sym, fail_set, calls, err_msg))
    monkeypatch.setattr(D, "quarterly", lambda tk: {})
    monkeypatch.setattr(D, "_next_earnings", lambda tk: None)
    monkeypatch.setattr(D, "revisions", lambda tk: {})
    monkeypatch.setattr(D, "sp500_median_vol", lambda: None)
    monkeypatch.setattr(D._http, "yf_download", lambda *a, **kw: pd.DataFrame())
    return calls, sleeps


def test_single_401_ticker_caps_at_2_retries_and_logs_ticker_and_error(monkeypatch, caplog):
    tickers = [f"T{i:02d}" for i in range(60)]
    bad = {"T59"}
    calls, sleeps = _patch_env(monkeypatch, bad, "HTTP Error 401: User is unable to access this feature")
    snap = {"tickers": [{"ticker": t, "themes": []} for t in tickers]}

    with caplog.at_level(logging.WARNING, logger="signaltool.decision"):
        D.compute(snap)

    # Opprinnelig forsøk + maks 2 retry-forsøk = 3 forsøk totalt, 2 sleeps (60 s + 120 s << 45 min)
    assert calls["T59"] == 3
    assert calls["T00"] == 1
    assert len(sleeps) == 2
    assert sum(sleeps) < 300
    drop_msgs = [r.getMessage() for r in caplog.records if "dropper" in r.getMessage()]
    assert any("T59" in m and "401" in m for m in drop_msgs), drop_msgs


def test_three_or_more_failures_keep_full_45min_backoff_window(monkeypatch):
    tickers = [f"T{i:02d}" for i in range(60)]
    bad = {"T57", "T58", "T59"}
    calls, sleeps = _patch_env(monkeypatch, bad, "HTTP Error 429: Too Many Requests")
    snap = {"tickers": [{"ticker": t, "themes": []} for t in tickers]}

    D.compute(snap)

    # 3 feil -> ikke avbrutt etter 2 retries; kjører hele 45-min-vinduet (60+120+240+480+960+840 = 2700 s)
    assert len(sleeps) > 2
    assert sum(sleeps) >= 45 * 60.0 - 1.0
    assert calls["T59"] == len(sleeps) + 1


def test_under_50_pct_fetched_keeps_full_45min_backoff_window(monkeypatch):
    tickers = ["T00", "T01", "T02"]
    bad = {"T01", "T02"}  # <= 2 feil, men bare 1/3 (< 50 %) hentet -> skal beholde 45-min-vindu
    calls, sleeps = _patch_env(monkeypatch, bad, "HTTP Error 401: Unauthorized")
    snap = {"tickers": [{"ticker": t, "themes": []} for t in tickers]}

    D.compute(snap)

    assert len(sleeps) > 2
    assert sum(sleeps) >= 45 * 60.0 - 1.0
    assert calls["T01"] == len(sleeps) + 1
