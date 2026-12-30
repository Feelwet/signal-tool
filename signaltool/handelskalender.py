"""Hardkodet børskalender for papirbøkene: stengte hverdager 2026-10-29 … 2027-12-31 (NYSE/Nasdaq og Oslo Børs).

Brukes bare til å avgjøre om en manglende sluttkurs skyldes at børsen var stengt (da gjelder forrige sluttkurs,
merket market_closed) eller om kursen faktisk mangler (da FLAG, tom nav). Utenfor perioden antas ingen stengte hverdager,
så en manglende kurs blir FLAG i stedet for gjetning.
Kilder: NYSE holidays & trading hours (Thanksgiving Day torsdag 26.11.2026, Christmas Day 25.12.2026; Veterans Day 11.11 er åpen);
Oslo Børs kalender (julaften 24.12, 1. juledag 25.12, nyttårsaften 31.12; ingen stengte hverdager 29.10–23.12).
2027 (30.12.2026): samme regler som pricechart._exchange_holidays (påske 28.03.2027). Bare hverdager er listet; 1. mai 2027 er
lørdag, 25.12.2027 lørdag og 26.12.2027 søndag. 17.05.2027 er både 17. mai og 2. pinsedag."""
from __future__ import annotations

from datetime import date, timedelta

COVER_FROM, COVER_TO = "2026-10-29", "2027-12-31"
US_CLOSED = {"2026-11-26": "Thanksgiving Day", "2026-12-25": "Christmas Day",
             "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King Jr. Day", "2027-02-15": "Presidents' Day",
             "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth (observert)",
             "2027-07-05": "Independence Day (observert)", "2027-09-06": "Labor Day", "2027-11-25": "Thanksgiving Day",
             "2027-12-24": "Christmas Day (observert)"}
OSLO_CLOSED = {"2026-12-24": "Julaften", "2026-12-25": "1. juledag", "2026-12-31": "Nyttårsaften",
               "2027-01-01": "1. nyttårsdag", "2027-03-25": "Skjærtorsdag", "2027-03-26": "Langfredag",
               "2027-03-29": "2. påskedag", "2027-05-06": "Kristi himmelfartsdag", "2027-05-17": "17. mai / 2. pinsedag",
               "2027-12-24": "Julaften", "2027-12-31": "Nyttårsaften"}
CLOSED = {"US": US_CLOSED, "OSLO": OSLO_CLOSED}


def exchange(sym: str) -> str | None:
    """OSLO for .OL (og OSEBX.OL), US for tickere uten børssuffiks og ^GSPC/SPY. Andre børser: None (ukjent kalender)."""
    s = str(sym or "")
    if "=" in s:      # valutakurser (NOK=X): handles hverdager, ingen børskalender
        return None
    if s.endswith(".OL"):
        return "OSLO"
    if s in ("^GSPC", "SPY") or ("." not in s and not s.startswith("^") and s):
        return "US"
    return None


def is_weekend(d: str) -> bool:
    return date.fromisoformat(str(d)[:10]).weekday() >= 5


def open_day(ex: str | None, d: str) -> bool:
    """Børsen holder åpent d (hverdag og ikke på stengtlista). Ukjent børs: hverdag = åpen."""
    d = str(d)[:10]
    if is_weekend(d):
        return False
    return d not in CLOSED.get(ex or "", {})


def prev_open_day(ex: str | None, d: str) -> str:
    x = date.fromisoformat(str(d)[:10]) - timedelta(days=1)
    while not open_day(ex, x.isoformat()):
        x -= timedelta(days=1)
    return x.isoformat()


def closed_reason(ex: str | None, d: str) -> str | None:
    """Navn på helligdagen når børsen er stengt en hverdag i dekningsperioden, ellers None (helg gir None)."""
    d = str(d)[:10]
    if is_weekend(d) or not (COVER_FROM <= d <= COVER_TO):
        return None
    return CLOSED.get(ex or "", {}).get(d)
