"""Norges Banks offisielle USD/NOK (SDMX EXR B.USD.NOK.SP, data.norges-bank.no). Bare nett her; resten av koden leser den lagrede filen
logs/portfolio_fx_norgesbank.csv. Kursen publiseres hver norske bankdag (ECB concertation time 14:15 CET); ingen kurs på helg og
norske helligdager."""
from __future__ import annotations

import csv
import io
import urllib.request

URL = "https://data.norges-bank.no/api/data/EXR/B.USD.NOK.SP?format=csv&startPeriod={start}&endPeriod={end}"
SERIES = "EXR/B.USD.NOK.SP"


def parse(text: str) -> dict[str, float]:
    """SDMX-CSV (semikolon) -> {TIME_PERIOD: OBS_VALUE}. Rader uten tall hoppes over."""
    out = {}
    for r in csv.DictReader(io.StringIO(text), delimiter=";"):
        try:
            out[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def fetch(start: str, end: str, timeout: int = 20) -> dict[str, float]:
    req = urllib.request.Request(URL.format(start=start, end=end), headers={"User-Agent": "signal-tool"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return parse(r.read().decode("utf-8"))
