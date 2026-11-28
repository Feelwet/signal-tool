"""AnalBot 28.11 runde 2 (3b): neste rentemøte fra sentralbankens kalender, dato ≥ i dag, ellers «ikke i kalenderen»."""
from datetime import date
from signaltool import inflation as I
from signaltool.collectors import calendar_cb as CB

CAL = [{"date": "2026-10-28", "time": "20:00", "source": "Federal Reserve", "title": "FOMC rentebeslutning", "kind": "sentralbank"},
       {"date": "2026-10-29", "time": "14:15", "source": "ECB", "title": "ECB rentebeslutning og pressekonferanse", "kind": "sentralbank"},
       {"date": "2026-12-09", "time": "20:00", "source": "Federal Reserve", "title": "FOMC rentebeslutning + prognoser (SEP)", "kind": "sentralbank"},
       {"date": "2026-12-17", "time": "14:15", "source": "ECB", "title": "ECB rentebeslutning og pressekonferanse", "kind": "sentralbank"}]
T = date(2026, 11, 28)


def test_fortid_hoppes_over():
    us = I._next_meeting(CAL, ("Federal Reserve", "FOMC"), T)
    ez = I._next_meeting(CAL, ("ECB",), T)
    assert us["date"] == "2026-12-09" and us["url"] == CB.FED_URL
    assert ez["date"] == "2026-12-17" and ez["url"] == CB.ECB_URL


def test_i_dag_teller():
    assert I._next_meeting(CAL, ("ECB",), date(2026, 12, 17))["date"] == "2026-12-17"


def test_ingen_fremtidige_gir_none():
    assert I._next_meeting(CAL, ("ECB",), date(2026, 12, 18)) is None
    assert I._next_meeting(CAL, ("Norges Bank",), T) is None


def test_estimert_brukes_ikke():
    cal = [{"date": "2026-12-20", "source": "Federal Reserve (estimert)", "title": "FOMC", "kind": "sentralbank"}]
    assert I._next_meeting(cal, ("Federal Reserve",), T) is None


def test_collector_setter_url():
    html = '<dt>17/12/2026</dt><dd>monetary policy meeting of the Governing Council of the ECB, Day 2</dd>'
    ev = CB.ecb(html)
    assert ev and ev[0]["url"] == CB.ECB_URL
