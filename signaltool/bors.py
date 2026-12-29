"""Børs fra tickersuffiks alene. Aldri gjett, og aldri bruk market i risk_levels.csv.

Share-class (BRK.B, MOG.A) er USA: ett bokstavsuffiks som ikke er en kjent børs.
Bare Oslo og USA rangeres for risikonivå; andre børser får ikke nivå.
"""
from __future__ import annotations

import re
import unicodedata

# Kjente børssuffiks i data eller eksplisitt nevnt (AnalBot: .T, .TWO).
# Ikke utvid med børser vi ikke har dekning for.
EXCHANGE = {
    "OL": "Oslo",
    "DE": "Tyskland",
    "CO": "Danmark",
    "ST": "Sverige",
    "HE": "Finland",
    "L": "Storbritannia",
    "PA": "Frankrike",
    "MI": "Italia",
    "AS": "Nederland",
    "TO": "Canada",
    "AX": "Australia",
    "KS": "Sør-Korea",
    "T": "Japan",
    "TWO": "Taiwan",
    "TW": "Taiwan",
}
UKJENT_BORS = "Ukjent børs"
# UxBot 29.12: landskoder i ticker-kolonnen på Tickere PC.
CODES = {
    "USA": "USA", "Tyskland": "DE", "Danmark": "DK", "Sverige": "SE", "Finland": "FI",
    "Storbritannia": "UK", "Frankrike": "FR", "Italia": "IT", "Nederland": "NL",
    "Canada": "CA", "Australia": "AU", "Sør-Korea": "KR", "Japan": "JP", "Taiwan": "TW",
}
# Markeder som får risikonivå (rangert innen hver børs).
RANKED = frozenset({"Oslo", "USA"})


def _slug(s: str) -> str:
    t = (s or "").strip().lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def bors_of(ticker: str) -> str:
    """Børs/land fra suffiks. Ukjent suffiks → «Ukjent børs». Aldri gjett."""
    t = (ticker or "").strip()
    if not t:
        return UKJENT_BORS
    if "." not in t:
        return "USA"
    suf = t.rsplit(".", 1)[-1]
    if suf in EXCHANGE:
        return EXCHANGE[suf]
    # Ett bokstavsuffiks som ikke er kjent børs (.A, .B, .C, …) = share-class, USA.
    if len(suf) == 1 and suf.isalpha():
        return "USA"
    return UKJENT_BORS


def bors_slug(ticker: str) -> str:
    return _slug(bors_of(ticker))


def suffix_of(ticker: str) -> str:
    t = (ticker or "").strip()
    if "." not in t:
        return ""
    return t.rsplit(".", 1)[-1]

# Hovedindeks per børs (Yahoo-symbol, visningsnavn) for sammenligning av kursgraf mot hjemmebørsen.
EXCHANGE_INDEX: dict[str, tuple[str, str]] = {
    "Oslo": ("OSEBX.OL", "OSEBX"),
    "USA": ("^GSPC", "S&P 500"),
    "Sverige": ("^OMX", "OMXS30"),
    "Danmark": ("^OMXC25", "OMXC25"),
    "Finland": ("^OMXH25", "OMXH25"),
    "Storbritannia": ("^FTSE", "FTSE 100"),
    "Tyskland": ("^GDAXI", "DAX"),
    "Frankrike": ("^FCHI", "CAC 40"),
    "Nederland": ("^AEX", "AEX"),
    "Italia": ("FTSEMIB.MI", "FTSE MIB"),
    "Canada": ("^GSPTSE", "S&P/TSX"),
    "Australia": ("^AXJO", "ASX 200"),
    "Sør-Korea": ("^KS11", "KOSPI"),
    "Japan": ("^N225", "Nikkei 225"),
    "Taiwan": ("^TWII", "TAIEX"),
}


def benchmark_of(ticker: str) -> tuple[str, str] | None:
    """(yahoo_symbol, visningsnavn) for hjemmebørsens hovedindeks; None ved ukjent børs."""
    return EXCHANGE_INDEX.get(bors_of(ticker))
