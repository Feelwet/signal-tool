"""Regresjonstester for risikokategori på «Ute nå»-rader, deduplisering og batching i PC.download (22.12.2026)."""
from __future__ import annotations

import pandas as pd

from signaltool import exited_data as EXD
from signaltool import pricechart as PC
from signaltool import site as S
from signaltool import site_risk as RK


def test_exited_ticker_row_shows_risk_chip_when_in_universe():
    fe = {"first_date": "2026-09-27", "first_category": "Følg", "rounds": 4, "on_list": False, "ret": 1.432}
    rk = {"date": "2026-12-18", "ticker": "2020.OL", "market": "Oslo", "comp": 0.7253, "level": "Høy", "in_universe": True}
    html = S.exited_ticker_row("2020.OL", fe, has_page=True, risk=rk)
    assert 'data-cat="Høy"' in html
    assert 'data-risk="1"' in html
    assert 'data-v="3"' in html
    assert "rk-hoy" in html
    assert ">Høy<" in html
    assert "+143,2" in html


def test_exited_ticker_row_falls_back_to_ute_when_not_in_universe_or_missing():
    fe = {"first_date": "2026-09-27", "first_category": "Følg", "rounds": 1, "on_list": False, "ret": 0.05}
    # AnalBot CLEAR 29.12 (erstatter tidligere regel): in_universe=False på USA/Oslo viser nivået
    rk_out = {"date": "2026-12-18", "ticker": "KMX", "market": "US", "comp": 0.9, "level": "Høy", "in_universe": False}
    html_out = S.exited_ticker_row("KMX", fe, has_page=True, risk=rk_out)
    assert 'data-cat="Høy"' in html_out
    assert 'data-risk="1"' in html_out
    assert ">Ute<" not in html_out

    # risk=None (bakoverkompatibelt)
    html_none = S.exited_ticker_row("2020.OL", fe, has_page=True)
    assert 'data-cat=""' in html_none
    assert 'data-risk="0"' in html_none
    assert ">Ute<" in html_none


def test_exited_ticker_row_non_ranked_exchange_hides_risk():
    fe = {"first_date": "2026-09-27", "first_category": "Følg", "rounds": 1, "on_list": False, "ret": 0.03}
    rk = {"date": "2026-11-13", "ticker": "BA.L", "market": "US", "comp": 0.27, "level": "Lav", "in_universe": True}
    html = S.exited_ticker_row("BA.L", fe, has_page=True, risk=rk)
    assert 'data-cat=""' in html
    assert 'data-risk="0"' in html
    assert ">Ute<" in html


def test_load_latest_risk_covers_real_exited_tickers():
    risk_map = EXD.load_latest_risk()
    assert RK.shown_level(risk_map.get("2020.OL"), "2020.OL") in RK.ORDER
    assert RK.shown_level(risk_map.get("AAPL"), "AAPL") in RK.ORDER
    shown = sum(1 for t, r in risk_map.items() if RK.shown_level(r, t) in RK.ORDER)
    assert shown >= 200


def test_pricechart_download_chunks_large_ticker_list(monkeypatch):
    calls: list[list[str]] = []

    def fake_dl(tickers, **kwargs):
        calls.append(list(tickers))
        idx = pd.to_datetime(["2026-12-17", "2026-12-18"])
        cols = pd.MultiIndex.from_product([["Close", "Volume"], tickers])
        data = [[100.0] * len(tickers) + [1000.0] * len(tickers)] * 2
        return pd.DataFrame(data, index=idx, columns=cols)

    import yfinance as yf
    monkeypatch.setattr(yf, "download", fake_dl)
    monkeypatch.setattr(PC, "_CACHE", {})
    tks = [f"T{i:03d}.OL" for i in range(175)]
    out = PC.download(tks)
    assert len(calls) == 3  # 80 + 80 + 15
    assert [len(c) for c in calls] == [80, 80, 15]
    assert len(out) == 175
    assert PC.volume("T000.OL") is not None


def test_pricechart_download_falls_back_to_disk_cache_on_rate_limit(tmp_path, monkeypatch):
    import yfinance as yf

    cfile = tmp_path / "pricechart_5y.json.gz"
    PC._save_disk_cache(cfile, {
        "px": {"2020.OL": [["2026-12-17", 15.0], ["2026-12-18", 15.2]]},
        "vol": {"2020.OL": [["2026-12-18", 250000.0]]},
        "dates": {"2020.OL": "2026-12-20"},
    })

    def fail_dl(*args, **kwargs):
        raise RuntimeError("YFRateLimitError: Too Many Requests")

    monkeypatch.setattr(yf, "download", fail_dl)
    monkeypatch.setattr(PC, "_CACHE", {})
    out = PC.download(["2020.OL"], disk_cache=cfile)
    assert out["2020.OL"] == [("2026-12-17", 15.0), ("2026-12-18", 15.2)]
    assert PC.volume("2020.OL") == [("2026-12-18", 250000.0)]


def test_site_build_active_risk_falls_back_to_csv_when_refresh_empty():
    src = (S.Path(S.__file__).resolve()).read_text(encoding="utf-8")
    assert 'rk.get(e["ticker"]) or _risk_csv.get(e["ticker"])' in src
