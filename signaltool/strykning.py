"""Strykinger med Newsweb-kilde (AnalBot 02.12).

Datadrevet: site_config/strykning.csv (ticker, siste_handelsdag, delistet, kilde_url, lagt_inn).
Ingen ticker står hardkodet som strøket her. En rad uten http-kilde eller uten gyldig siste_handelsdag gjelder ikke.
delistet=1 bare når kolonnen er 1 (bekreftet strøket). CADLR.OL står i fila med tom delistet til vedtak 10.12.2026
(formell strykning er foreslått, ikke vedtatt). Yahoo-barer etter siste_handelsdag brukes ikke.
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "site_config" / "strykning.csv"


def load(path: Path | None = None) -> dict[str, dict]:
    p = Path(path or PATH)
    if not p.exists():
        return {}
    with p.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out: dict[str, dict] = {}
    for r in rows:
        t = (r.get("ticker") or "").strip()
        urls = (r.get("kilde_url") or "").strip()
        if not t or not any(u.startswith("http") for u in urls.split()):
            continue
        try:
            d = date.fromisoformat((r.get("siste_handelsdag") or "").strip()[:10])
        except ValueError:
            continue
        out[t] = {"ticker": t, "siste_handelsdag": d, "delistet": (r.get("delistet") or "").strip() == "1",
                  "kilde_url": urls, "lagt_inn": (r.get("lagt_inn") or "").strip()}
    return out


def last_trading_day(ticker: str, path: Path | None = None) -> date | None:
    r = load(path).get(ticker)
    return r["siste_handelsdag"] if r else None


def delisted(ticker: str, path: Path | None = None) -> bool:
    r = load(path).get(ticker)
    return bool(r and r["delistet"])


def delisted_set(path: Path | None = None) -> frozenset:
    return frozenset(t for t, r in load(path).items() if r["delistet"])
