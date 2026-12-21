"""Driftsrevisjon 21.12.2026: enhetstester for A3 (fast-snapshot-vern) og A4 (portfolio fetch_market-feil)."""
from __future__ import annotations

import json
from pathlib import Path

from signaltool import pipeline as PL
from signaltool import portfolio as PF


def test_fast_run_does_not_overwrite_full_snapshot_same_day(tmp_path):
    full = {"date": "2026-12-21", "fast": False, "tickers": [{"ticker": "EQNR.OL"}]}
    assert PL._save_snapshots(full, tmp_path) is True
    assert json.loads((tmp_path / "latest.json").read_text())["fast"] is False

    fast = {"date": "2026-12-21", "fast": True, "tickers": []}
    assert PL._save_snapshots(fast, tmp_path) is False
    assert json.loads((tmp_path / "2026-12-21.json").read_text())["fast"] is False
    assert json.loads((tmp_path / "latest.json").read_text())["fast"] is False

    # Ny dag med fast=True er lov når ingen full kjøring finnes for den dagen ennå
    next_day = {"date": "2026-12-22", "fast": True, "tickers": []}
    assert PL._save_snapshots(next_day, tmp_path) is True
    assert json.loads((tmp_path / "latest.json").read_text())["date"] == "2026-12-22"


def test_portfolio_run_fetch_market_failure_does_not_raise_unbound_local(monkeypatch):
    import signaltool.portfolio_books as PB

    seen = {}
    monkeypatch.setattr(PF, "sync_logs_from_origin", lambda: {"same": [], "updated": [], "conflict": []})
    monkeypatch.setattr(PF, "held_off_list", lambda snap, paths: [])
    monkeypatch.setattr(PF, "fetch_closes", lambda syms: {})
    monkeypatch.setattr(PF, "closed_view", lambda snap: {})

    def _boom():
        raise RuntimeError("Yahoo nedetid")

    def _books_run(snap, status, usd, bench, **kw):
        seen["usd"] = usd
        seen["bench"] = bench
        status["Papirbøker 2/3"] = "ok"

    monkeypatch.setattr(PF, "fetch_market", _boom)
    monkeypatch.setattr(PB, "run", _books_run)

    status = {}
    PF.run({"date": "2026-12-21", "tickers": []}, status)
    assert status["Signal-boka (papirkonto)"].startswith("FAILED:")
    assert status["Papirbøker 2/3"] == "ok"
    assert seen == {"usd": None, "bench": {}}
