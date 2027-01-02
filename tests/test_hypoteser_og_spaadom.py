"""Faste testdata for logs/hypoteser.csv og spådomsloggen, pluss PEAD-terskel som ikke er frosset."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pandas as pd

from signaltool import logmerge, pead_book, spaadom

ROOT = Path(__file__).resolve().parent.parent
SEED_HEADER = "id,hypotese,kilde,eier,status,frist,resultat,n,testdato,konfidens,gjenapnes_hvis"


def _write(path: Path, header: str, rows: list[list[str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split(","))
        w.writerows(rows)


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_hypoteser_matches_seed_exactly_and_h006_blank_n():
    raw = (ROOT / "logs" / "hypoteser.csv").read_bytes()
    assert raw.decode("utf-8").splitlines()[0] == SEED_HEADER
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    assert [r["id"] for r in rows[:6]] == ["H001", "H002", "H003", "H004", "H005", "H006"]
    assert [r["id"] for r in rows[6:8]] == ["H007", "H008"]
    assert [r["id"] for r in rows[8:9]] == ["H009"]
    assert [r["id"] for r in rows[9:10]] == ["H010"]
    prefix = raw[:1784]
    assert hashlib.sha256(prefix).hexdigest() == "15102bebc913565499815860cde123322c8e1442d1e5bce7d1fce57e58c2a011"   # H001–H006 byte-identiske med før H007/H008
    assert hashlib.sha256(raw[:2462]).hexdigest() == "fc429bb053b2a339f1f647e90906628207972a37e55266eda18539715e0570fa"   # H001–H008 byte-identiske med før H009
    assert hashlib.sha256(raw[2462:2904]).hexdigest() == "3c7a2a88b86eda6995ee322393919a481f7203b4b9054f30d912b97d0b33b5d2"   # H009 ordrett fra AnalBot
    assert hashlib.sha256(raw[:2904]).hexdigest() == "8701b7c82cfe22aeff0e7b174d1a1ceeb05623ac1df52e69527636a76ecd4250"   # H001–H009 byte-identiske med før H010
    assert hashlib.sha256(raw[2904:3298]).hexdigest() == "2189fbecad001582778bd3372695ed4834f075773b20663a2527e8b15c3c48cf"   # H010 ordrett fra AnalBot
    assert all(len(r) == 11 for r in csv.reader(raw.decode("utf-8").splitlines()))
    h6 = next(r for r in rows if r["id"] == "H006")
    assert h6["n"] == ""
    assert h6["testdato"] == "2026-12"
    assert h6["hypotese"] == "Kjøp på svakhet (blind -10 %) Oslo"


def test_logmerge_hypoteser_keeps_origin_and_appends_new_id():
    seed = (ROOT / "logs" / "hypoteser.csv").read_text(encoding="utf-8")
    assert logmerge.merge(seed, seed, "logs/hypoteser.csv") == seed
    ours = seed.replace(",middels,", ",ENDRET,", 1) + "H999,ny hypotese,kilde,AnalBot,åpen,,,,,,\n"
    merged = logmerge.merge(ours, seed, "logs/hypoteser.csv")
    assert merged.startswith(seed)
    assert "ENDRET" not in merged
    assert merged.strip().splitlines()[-1].startswith("H999,")
    assert len(merged.strip().splitlines()) == len(seed.strip().splitlines()) + 1


def test_spaadom_logs_new_names_with_p_v1(tmp_path):
    members = tmp_path / "list_members.csv"
    cats = tmp_path / "categories.csv"
    sp = tmp_path / "spaadom.csv"
    ut = tmp_path / "spaadom_utfall.csv"
    dq = tmp_path / "dq_flags.jsonl"
    _write(members, "date,ticker", [
        ["2026-12-29", "OLD"],
        ["2026-12-29", "KEEP.OL"],
        ["2026-12-30", "OLD"],
        ["2026-12-30", "KEEP.OL"],
        ["2026-12-30", "NEW"],
        ["2026-12-30", "NY.OL"],
        ["2026-12-30", "BA.L"],
        ["2026-12-30", "STALE"],
    ])
    _write(cats, "date,ticker,category,price,price_date,benchmark", [
        ["2026-12-30", "NEW", "watch", "10.5", "2026-12-30", "SPY"],
        ["2026-12-30", "NY.OL", "hold", "20", "2026-12-30", "OSEBX.OL"],
        ["2026-12-30", "STALE", "tema", "7", "2026-12-29", "SPY"],
        ["2026-12-29", "OLD", "watch", "1", "2026-12-29", "SPY"],
    ])
    res = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                      dq_path=dq, logged={}, start="2026-12-29", today="2026-12-31")
    assert res["ok"] is True
    rows = {r["ticker"]: r for r in _rows(sp)}
    assert set(rows) == {"NEW", "NY.OL", "BA.L", "STALE"}
    assert rows["NEW"]["p"] == "0.50" and rows["NY.OL"]["p"] == "0.50" and rows["STALE"]["p"] == "0.50"
    assert rows["BA.L"]["p"] == ""
    assert all(r["p_versjon"] == "p_v1" for r in rows.values())
    assert all(r["p_kilde"] == "logg 27.09–29.12, ingen kategori signifikant ≠ 0,5" for r in rows.values())
    assert rows["NEW"]["entry_close"] == "10.5" and rows["STALE"]["entry_close"] == ""
    before = sp.read_bytes()
    res2 = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                       dq_path=dq, logged={}, start="2026-12-29", today="2026-12-31")
    assert res2["new_spaadom"] == 0
    assert sp.read_bytes() == before


def test_p_table_is_versioned_and_locked():
    assert spaadom.P_VERSION == "p_v1"
    assert dict(spaadom.P_TABLE["p_v1"]) == {"hold": 0.50, "watch": 0.50, "tema": 0.50}
    assert spaadom.p_for("buy") == ""
    assert spaadom.P_KILDE == "logg 27.09–29.12, ingen kategori signifikant ≠ 0,5"


def test_repo_spaadom_headers():
    root = Path(__file__).resolve().parent.parent / "logs"
    assert (root / "spaadom.csv").read_text(encoding="utf-8").splitlines()[0].split(",") in (spaadom.S_COLS, spaadom.S_COLS[:8])
    assert (root / "spaadom_utfall.csv").read_text(encoding="utf-8").splitlines()[0].split(",") in (spaadom.U_COLS, spaadom.U_COLS[:5])


def _bdays_after(start, n, ticker):
    return spaadom.nth_open_after(ticker, start, n)


def test_spaadom_outcome_uses_logged_closes_and_marks_missing(tmp_path):
    sp = tmp_path / "spaadom.csv"
    ut = tmp_path / "spaadom_utfall.csv"
    members = tmp_path / "list_members.csv"
    cats = tmp_path / "categories.csv"
    _write(members, "date,ticker", [["2026-12-29", "OLD"]])
    _write(cats, "date,ticker,category,price,price_date,benchmark", [])
    _write(sp, ",".join(spaadom.S_COLS), [
        ["2026-12-30", "WIN", "USA", "watch", "0.50", "SPY", "100", "2026-12-30", "p_v1", "x"],
        ["2026-12-30", "LOSE.OL", "Oslo", "hold", "0.50", "OSEBX", "50", "2026-12-30", "p_v1", "x"],
        ["2026-12-30", "GAP", "USA", "watch", "0.50", "SPY", "10", "2026-12-30", "p_v1", "x"],
        ["2026-12-30", "OPEN", "USA", "watch", "0.50", "SPY", "10", "2026-12-30", "p_v1", "x"],
    ])
    end_us = _bdays_after("2026-12-30", 20, "WIN")
    end_ol = _bdays_after("2026-12-30", 20, "LOSE.OL")
    logged = {
        ("WIN", "2026-12-30"): 100.0, ("WIN", end_us): 110.0,
        ("SPY", "2026-12-30"): 100.0, ("SPY", end_us): 101.0,
        ("LOSE.OL", "2026-12-30"): 50.0, ("LOSE.OL", end_ol): 50.5,
        ("OSEBX.OL", "2026-12-30"): 200.0, ("OSEBX.OL", end_ol): 204.0,
        ("GAP", "2026-12-30"): 10.0,   # slutkurs mangler
        ("OPEN", "2026-12-30"): 10.0,
    }
    before = sp.read_bytes()
    # dagen før sluttdato: ingenting skrives
    early = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                        dq_path=tmp_path / "dq.jsonl", logged=logged, start="2026-12-29", today=end_us)
    assert early["new_utfall"] == 0

    later = max(end_us, end_ol)
    from datetime import date, timedelta
    today = (date.fromisoformat(later) + timedelta(days=1)).isoformat()
    res = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                      dq_path=tmp_path / "dq.jsonl", logged=logged, start="2026-12-29", today=today)
    assert res["ok"] is True
    assert sp.read_bytes() == before
    out = {r["ticker"]: r for r in _rows(ut)}
    assert out["WIN"]["utfall"] == "1" and out["WIN"]["grunn"] == ""
    assert out["WIN"]["sluttdato"] == end_us
    net = (110 / 100 - 1) - (101 / 100 - 1) - 0.004
    assert abs(float(out["WIN"]["meravkastning_netto"]) - net) < 1e-6
    assert out["LOSE.OL"]["utfall"] == "0"
    assert out["GAP"]["utfall"] == "" and out["GAP"]["meravkastning_netto"] == ""
    assert out["GAP"]["grunn"] == "mangler_logget_kurs"
    again = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                        dq_path=tmp_path / "dq.jsonl", logged=logged, start="2026-12-29", today=today)
    assert again["new_utfall"] == 0


def test_logged_closes_read_own_logs_only(tmp_path):
    pt = tmp_path / "price_log_times.csv"
    ps = tmp_path / "price_source.csv"
    cats = tmp_path / "categories.csv"
    pc = tmp_path / "portfolio_closes.csv"
    bf = tmp_path / "portfolio_closes_backfill.csv"
    _write(pt, "date,ticker,price_date,price,logged_at,basis", [
        ["2026-12-31", "WIN", "2026-12-30", "100", "", "run_start"],
        ["2026-12-31", "SPY", "2026-12-30", "500", "", "run_start"],
    ])
    _write(ps, "date,ticker,price_date,close,source", [["2026-12-31", "WIN", "2026-12-30", "999", "daily"]])
    _write(cats, "date,ticker,category,price,price_date,benchmark", [])
    _write(pc, "date,ticker,close,price_date,source", [["2026-12-31", "OSEBX.OL", "2100", "2026-12-30", "yahoo"]])
    _write(bf, "date,ticker,close,price_date,source,ref_date,replaces", [])
    got = spaadom.load_logged_closes(pt, ps, cats, pc, bf)
    assert got[("WIN", "2026-12-30")] == 100.0
    assert got[("SPY", "2026-12-30")] == 500.0
    assert got[("OSEBX.OL", "2026-12-30")] == 2100.0


def test_spaadom_failure_writes_no_rows(tmp_path):
    sp = tmp_path / "spaadom.csv"
    ut = tmp_path / "spaadom_utfall.csv"
    dq = tmp_path / "dq_flags.jsonl"
    bad = tmp_path / "list_members.csv"
    bad.write_text("date,ticker\n2026-12-30,NEW\n", encoding="utf-8")
    # categories path is a directory -> read fails
    cats = tmp_path / "categories_dir"
    cats.mkdir()
    res = spaadom.run(members_path=bad, categories_path=cats, spaadom_path=sp, utfall_path=ut, dq_path=dq, logged={})
    assert res["ok"] is False
    assert _rows(sp) == []
    assert _rows(ut) == []
    flags = [json.loads(l) for l in dq.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(f["type"] == "spaadom_error" for f in flags)


def test_pead_book_refuses_to_trade_while_thresholds_are_none(tmp_path, monkeypatch):
    monkeypatch.setattr(pead_book, "EPS_SURPRISE_MIN", None)
    monkeypatch.setattr(pead_book, "REACTION_MIN", None)
    trades = tmp_path / "t.csv"
    nav = tmp_path / "n.csv"
    dq = tmp_path / "dq.jsonl"
    res = pead_book.step(as_of="2027-01-04", prices={}, events_df=pd.DataFrame(), trades_path=trades,
                         nav_path=nav, dq_path=dq)
    assert res["status"] == "thresholds_not_frozen"
    assert _rows(trades) == [] and _rows(nav) == []
    flags = [json.loads(l) for l in dq.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(f["type"] == "pead_book_terskel_ikke_frosset" for f in flags)
