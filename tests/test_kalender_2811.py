"""AnalBot 28.11 runde 3 (3): kalenderen har bare datoer fra og med i dag, i snapshotet og ved bygging."""
import json
from datetime import date
from signaltool import calendar_view as CV, site


def _ev(d, t="X"):
    return {"date": d, "time": "10:00", "source": "S", "title": t, "kind": "makro"}


def test_upcoming_filtrerer(tmp_path):
    cal = [_ev("2026-10-28"), _ev("2026-11-27"), _ev("2026-11-28"), _ev("2026-12-09")]
    assert [e["date"] for e in CV.upcoming(cal, date(2026, 11, 28))] == ["2026-11-28", "2026-12-09"]
    assert CV.upcoming(None) == []


def test_merge_log_beholder_historikk_men_returnerer_bare_fremtid(tmp_path):
    p = tmp_path / "calendar.json"
    today = date.today().isoformat()
    p.write_text(json.dumps([_ev("2026-10-28", "gammel")]))
    out = CV.merge_log([_ev("2099-01-01", "ny")], p)
    assert [e["title"] for e in out] == ["ny"]
    assert "gammel" in p.read_text() and "ny" in p.read_text()      # loggen er uendret historikk


def test_prep_fjerner_passerte_fra_eldre_snapshot():
    snap = {"calendar": [_ev("2026-10-28"), _ev("2099-01-01")], "themes": [], "tickers": []}
    out = site._prep(snap)
    assert [e["date"] for e in out["calendar"]] == ["2099-01-01"]
