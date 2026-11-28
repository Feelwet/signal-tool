"""AnalBot 28.11 (4b): selskaper med kunngjort tvangsinnløsning rangeres ikke i kandidatlista på Oversikt.

Datadrevet: site_config/tvangsinnlosning.csv (ticker, kunngjort, kilde_url, ordrett sitat fra kilden, lagt_inn). Ingen ticker
står i koden. En rad uten kilde_url eller sitat gjelder ikke. Fremoverloggen, list_members og poengene endres ikke."""
from __future__ import annotations

import csv
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "site_config" / "tvangsinnlosning.csv"


def load(path: Path | None = None) -> dict[str, dict]:
    p = Path(path or PATH)
    if not p.exists():
        return {}
    with p.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {r["ticker"].strip(): r for r in rows
            if (r.get("ticker") or "").strip() and (r.get("kilde_url") or "").strip().startswith("http") and (r.get("sitat") or "").strip()}


def excluded(path: Path | None = None) -> frozenset:
    return frozenset(load(path))
