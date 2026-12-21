"""AnalBot 20:09: write_members skriver ranked_candidates(); historikk før 28.11 er låst;
ETF (quoteType) og tvangsinnløsning er ikke i list_members."""
from __future__ import annotations
import pytest

import csv
import hashlib
from pathlib import Path

from signaltool import ov_changes as C
from signaltool import overview as OV
from signaltool.config import ROOT
from signaltool.ikke_rangert import excluded

MEMBERS = ROOT / "logs" / "list_members.csv"
# Innhold av rader med date < 2026-11-28, i filrekkefølge, som «date,ticker\\n». Låst 29.11 før 28.11 ble regenerert.
PRE_2811_MD5 = "99c0b5c8d0247d37e7ddcbe1fc5ae8db"
CUTOFF = "2026-11-28"


def _pre_blob(rows: list[dict]) -> str:
    return "".join(f"{r['date']},{r['ticker']}\n" for r in rows if (r.get("date") or "") < CUTOFF)


def test_write_members_source_uses_ranked_candidates_not_candidates():
    src = Path(C.__file__).read_text()
    body = src[src.index("def write_members"):src.index("\ndef _model")]
    assert "ranked_candidates" in body
    assert "import candidates" not in body


def test_write_members_drops_etf_and_tvangsinnlosning_and_keeps_older_dates(tmp_path):
    p = tmp_path / "list_members.csv"
    p.write_text("date,ticker\n2026-11-27,VAR.OL\n2026-11-27,SPY\n2026-11-11,EQNR.OL\n", encoding="utf-8")
    snap = {
        "date": "2026-11-28",
        "tickers": [
            {"ticker": "VAR.OL", "score": 4.0, "decision": {"quoteType": "EQUITY"}},
            {"ticker": "SPY", "score": 3.0, "decision": {"quoteType": "ETF"}},
            {"ticker": "GDX", "score": 2.0, "decision": {"quoteType": "ETF"}},
            {"ticker": "EWZ", "score": 2.0, "decision": {"quoteType": "ETF"}},
            {"ticker": "JACK.OL", "score": 9.0, "decision": {"quoteType": "EQUITY"}},
            {"ticker": "EQNR.OL", "score": 1.0, "decision": {"quoteType": "EQUITY"}},
            {"ticker": "NOSCORE", "score": None, "decision": {"quoteType": "EQUITY"}},
        ],
    }
    assert "JACK.OL" in excluded()
    n = C.write_members(snap, p)
    rows = list(csv.DictReader(p.open()))
    pre = [r for r in rows if r["date"] < CUTOFF]
    now = {r["ticker"] for r in rows if r["date"] == CUTOFF}
    assert pre == [
        {"date": "2026-11-27", "ticker": "VAR.OL"},
        {"date": "2026-11-27", "ticker": "SPY"},
        {"date": "2026-11-11", "ticker": "EQNR.OL"},
    ]
    assert now == {"VAR.OL", "EQNR.OL"}
    assert n == 2
    for bad in ("SPY", "GDX", "EWZ", "JACK.OL", "NOSCORE"):
        assert bad not in now
    # samme dato kan erstattes
    snap["tickers"] = [e for e in snap["tickers"] if e["ticker"] == "VAR.OL"]
    assert C.write_members(snap, p) == 1
    rows = list(csv.DictReader(p.open()))
    assert [r for r in rows if r["date"] < CUTOFF] == pre
    assert {r["ticker"] for r in rows if r["date"] == CUTOFF} == {"VAR.OL"}


@pytest.mark.live_logs
def test_list_members_historical_rows_before_28_11_locked():
    rows = list(csv.DictReader(MEMBERS.open()))
    blob = _pre_blob(rows)
    assert hashlib.md5(blob.encode()).hexdigest() == PRE_2811_MD5
    assert all((r.get("date") or "") >= "2026-11-11" for r in rows if (r.get("date") or "") < CUTOFF)


@pytest.mark.live_logs
def test_live_list_members_last_date_has_no_etf_or_tvangsinnlosning():
    rows = list(csv.DictReader(MEMBERS.open()))
    last = max(r["date"] for r in rows)
    now = {r["ticker"] for r in rows if r["date"] == last}
    ex = excluded()
    assert not (now & ex)
    for etf in ("SPY", "GDX", "EWZ"):
        assert etf not in now
    assert "JACK.OL" not in now
