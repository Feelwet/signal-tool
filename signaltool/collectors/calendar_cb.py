"""Central-bank meeting calendars scraped from official public pages (no key):
Federal Reserve FOMC and ECB Governing Council. Norges Bank's meeting page renders dates
client-side, so Norges Bank dates are not automated (see backlog)."""
from __future__ import annotations
import re
from datetime import date, datetime
from .. import http

FED_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
ECB_URL = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"

NB_URL = "https://www.norges-bank.no/aktuelt/kalender/?selectedFacets%5BType%5D=145879"
RB_URL = "https://www.riksbank.se/sv/penningpolitik/penningpolitisk-rapport/penningpolitiska-rapporter-och-uppdateringar/"
BOE_URL = "https://www.bankofengland.co.uk/news/2026/september/mpc-dates-for-2027"
# Offisielle, publiserte møtedatoer (verifisert mot sentralbankenes egne sider 22.12.2026). Aldri utledet/gjettet:
# mangler en dato her (f.eks. Norges Bank nov. 2027), vises «ikke publisert» etter siste kjente dato.
_OFF = {
    ("Norges Bank", NB_URL, "Norges Bank rentebeslutning", "10:00"): ["2027-01-21", "2027-03-18", "2027-05-05", "2027-06-17", "2027-08-19", "2027-09-23"],
    ("Riksbank", RB_URL, "Riksbank penningpolitiskt beslut", ""): ["2027-02-03", "2027-03-24", "2027-05-05", "2027-06-22", "2027-08-19", "2027-09-23", "2027-10-28", "2027-12-16"],
    ("Bank of England", BOE_URL, "Bank of England MPC-beslutning", "13:00"): ["2027-02-04", "2027-03-18", "2027-04-29", "2027-06-17", "2027-07-29", "2027-09-16", "2027-11-04", "2027-12-16"],
    ("Federal Reserve", FED_URL, "FOMC rentebeslutning", "20:00"): ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17"],
    ("ECB", ECB_URL, "ECB rentebeslutning og pressekonferanse", "14:15"): ["2027-02-04", "2027-03-18", "2027-04-29", "2027-06-10", "2027-07-22", "2027-09-09", "2027-10-28", "2027-12-16"],
}
OFFICIAL = [{"date": d, "time": t, "source": src, "url": u, "title": ti, "kind": "sentralbank"} for (src, u, ti, t), ds in _OFF.items() for d in ds]
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                        "September", "October", "November", "December"], 1)}


def fomc(html: str) -> list[dict]:
    out = []
    for block in re.split(r'<a id="\d+">', html)[1:]:
        ym = re.match(r"(\d{4}) FOMC Meetings", block)
        if not ym:
            continue
        year = int(ym[1])
        for mon, days in re.findall(r'fomc-meeting__month[^>]*><strong>([A-Za-z/]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<', block, re.S):
            mon = mon.split("/")[-1]
            last = re.findall(r"\d+", days)
            if mon in MONTHS and last:
                out.append({"date": date(year, MONTHS[mon], int(last[-1])).isoformat(), "time": "20:00",
                            "source": "Federal Reserve", "url": FED_URL, "title": "FOMC rentebeslutning" + (" + prognoser (SEP)" if "*" in days else "")})
    return out


def ecb(html: str) -> list[dict]:
    out = []
    for d, txt in re.findall(r"<dt>\s*(\d{2}/\d{2}/\d{4})\s*</dt>\s*<dd>\s*([^<]+)", html):
        if "monetary policy meeting" in txt and "non-monetary" not in txt and ("Day 2" in txt or "Day" not in txt):
            out.append({"date": datetime.strptime(d, "%d/%m/%Y").date().isoformat(), "time": "14:15",
                        "source": "ECB", "url": ECB_URL, "title": "ECB rentebeslutning og pressekonferanse"})
    return out


def collect() -> tuple[list[dict], dict]:
    ev, st = [], {}
    try:
        f = fomc(http.get(FED_URL, cache_hours=24).text)
        ev += f; st["Fed FOMC calendar"] = f"ok ({len(f)} meetings)"
    except Exception as e:
        st["Fed FOMC calendar"] = f"FAILED: {e}"
    try:
        e_ = ecb(http.get(ECB_URL, cache_hours=24).text)
        ev += e_; st["ECB meeting calendar"] = f"ok ({len(e_)} meetings)"
    except Exception as e:
        st["ECB meeting calendar"] = f"FAILED: {e}"
    st["Norges Bank meeting calendar"] = "not automated (dates rendered client-side); press releases RSS used"
    today = date.today().isoformat()
    return sorted([e for e in ev if e["date"] >= today], key=lambda e: e["date"]), st
