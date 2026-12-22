"""Datoer for faktisk leverte kvartalsrapporter (US) til Q-merkene i kursgrafen. AnalBot 22.12: bare amerikanske tickere, .OL aldri.
Kilde: Yahoo-cachen som pead_scan allerede vedlikeholder (data/cache/earn), ev. data/cache/universe/earnings_events.pkl. 0 nettverkskall.
En rad teller bare når «Reported EPS» finnes; planlagte rapporter tas aldri med."""
from __future__ import annotations

import pickle
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .config import CACHE

EARN = CACHE / "earn"
EVENTS = CACHE / "universe" / "earnings_events.pkl"


def is_us(ticker: str) -> bool:
    s = str(ticker or "").strip()
    return bool(s) and "." not in s and "=" not in s and not s.startswith("^")


@lru_cache(maxsize=2)
def _events(path: str, mtime: float) -> dict:
    df = pd.read_pickle(path)
    df = df[df["Reported EPS"].notna()]
    return {t: list(g["ts"]) for t, g in df.groupby("ticker")}


def text(ts) -> tuple[str, str]:
    """(dato i New York, faktatekst)."""
    ts = pd.Timestamp(ts)
    loc = ts.tz_convert("America/New_York") if ts.tzinfo else ts
    h = loc.hour + loc.minute / 60
    when = " · før børsåpning" if 4 <= h < 9.5 else (" · etter børsslutt" if h >= 16 else "")
    return str(loc.date()), f"Kvartalsrapport {loc.day:02d}.{loc.month:02d}.{loc.year}{when} · Kilde: Yahoo Finance"


def load(ticker: str, *, earn: Path | None = None, events: Path | None = None) -> list[tuple[str, str]]:
    """[(YYYY-MM-DD, tekst)] stigende. Tom liste for .OL, ukjent børs eller når cachen mangler."""
    if not is_us(ticker):
        return []
    raw: list = []
    try:
        d, _f = pickle.loads(((earn or EARN) / f"{ticker}.pkl").read_bytes())
        if d is not None and len(d):
            raw += list(d.index[d["Reported EPS"].notna()])
    except Exception:
        pass
    ev = events or EVENTS
    try:
        if ev.exists():
            raw += _events(str(ev), ev.stat().st_mtime).get(ticker, [])
    except Exception:
        pass
    out: dict[str, str] = {}
    for ts in raw:
        if pd.isna(ts):
            continue
        dd, t = text(ts)
        out.setdefault(dd, t)
    return sorted(out.items())
