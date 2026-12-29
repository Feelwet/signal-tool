"""Faste testdata for logs/hypoteser.csv og spådomsloggen, pluss PEAD-terskel som ikke er frosset."""
from __future__ import annotations

import csv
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
    assert [r["id"] for r in rows] == ["H001", "H002", "H003", "H004", "H005", "H006"]
    h6 = rows[-1]
    assert h6["n"] == ""
    assert h6["testdato"] == "2026-12"
    assert h6["hypotese"] == "Kjøp på svakhet (blind -10 %) Oslo"


def test_logmerge_hypoteser_keeps_origin_and_appends_new_id():
    seed = (ROOT / "logs" / "hypoteser.csv").read_text(encoding="utf-8")
    assert logmerge.merge(seed, seed, "logs/hypoteser.csv") == seed
    ours = seed.replace(",middels,", ",ENDRET,", 1) + "H007,ny hypotese,kilde,AnalBot,åpen,,,,,,\n"
    merged = logmerge.merge(ours, seed, "logs/hypoteser.csv")
    assert merged.startswith(seed)
    assert "ENDRET" not in merged
    assert merged.strip().splitlines()[-1].startswith("H007,")
    assert len(merged.strip().splitlines()) == len(seed.strip().splitlines()) + 1


def test_spaadom_logs_only_new_names_after_start_and_leaves_p_empty(tmp_path):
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
                      dq_path=dq, closes={}, start="2026-12-29")
    assert res["ok"] is True
    rows = {r["ticker"]: r for r in _rows(sp)}
    assert set(rows) == {"NEW", "NY.OL", "BA.L", "STALE"}
    assert rows["NEW"]["marked"] == "USA" and rows["NEW"]["indeks"] == "SPY"
    assert rows["NEW"]["kategori"] == "watch" and rows["NEW"]["entry_close"] == "10.5"
    assert rows["NEW"]["price_date"] == "2026-12-30"
    assert rows["NY.OL"]["marked"] == "Oslo" and rows["NY.OL"]["indeks"] == "OSEBX"
    assert rows["NY.OL"]["kategori"] == "hold"
    assert rows["BA.L"]["kategori"] == "" and rows["BA.L"]["indeks"] == "" and rows["BA.L"]["entry_close"] == ""
    assert rows["STALE"]["entry_close"] == "" and rows["STALE"]["price_date"] == ""
    assert all(r["p"] == "" for r in rows.values())
    before = sp.read_bytes()
    res2 = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                       dq_path=dq, closes={}, start="2026-12-29")
    assert res2["new_spaadom"] == 0
    assert sp.read_bytes() == before


def test_spaadom_outcome_after_20_trading_days_does_not_change_main_file(tmp_path):
    sp = tmp_path / "spaadom.csv"
    ut = tmp_path / "spaadom_utfall.csv"
    members = tmp_path / "list_members.csv"
    cats = tmp_path / "categories.csv"
    _write(members, "date,ticker", [["2026-12-29", "OLD"]])
    _write(cats, "date,ticker,category,price,price_date,benchmark", [])
    _write(sp, ",".join(spaadom.S_COLS), [
        ["2026-12-30", "WIN", "USA", "watch", "", "SPY", "100", "2026-12-30"],
        ["2026-12-30", "LOSE.OL", "Oslo", "hold", "", "OSEBX", "50", "2026-12-30"],
        ["2026-12-30", "OPEN", "USA", "watch", "", "SPY", "10", "2026-12-30"],
    ])
    idx = pd.bdate_range("2026-12-30", periods=25)
    # WIN: +10 % mens SPY +1 % -> netto 0.10 - 0.01 - 0.004 > 0
    win = pd.Series([100.0] + [110.0] * 24, index=idx)
    spy = pd.Series([100.0] + [101.0] * 24, index=idx)
    # LOSE: +1 % mens OSEBX +2 % -> negativ netto
    lose = pd.Series([50.0] + [50.5] * 24, index=idx)
    ose = pd.Series([200.0] + [204.0] * 24, index=idx)
    short = pd.bdate_range("2026-12-30", periods=10)
    opn = pd.Series([10.0] * 10, index=short)
    closes = {"WIN": win, "SPY": spy, "LOSE.OL": lose, "OSEBX.OL": ose, "OPEN": opn}
    before = sp.read_bytes()
    res = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                      dq_path=tmp_path / "dq.jsonl", closes=closes, start="2026-12-29")
    assert res["ok"] is True and res["new_utfall"] == 2
    assert sp.read_bytes() == before
    out = {r["ticker"]: r for r in _rows(ut)}
    assert set(out) == {"WIN", "LOSE.OL"}
    assert out["WIN"]["utfall"] == "1"
    assert out["LOSE.OL"]["utfall"] == "0"
    assert out["WIN"]["opptaksdato"] == "2026-12-30"
    assert out["WIN"]["sluttdato"] == idx[20].date().isoformat()
    net = (110 / 100 - 1) - (101 / 100 - 1) - 0.004
    assert abs(float(out["WIN"]["meravkastning_netto"]) - net) < 1e-6
    again = spaadom.run(members_path=members, categories_path=cats, spaadom_path=sp, utfall_path=ut,
                        dq_path=tmp_path / "dq.jsonl", closes=closes, start="2026-12-29")
    assert again["new_utfall"] == 0


def test_spaadom_failure_writes_no_rows(tmp_path):
    sp = tmp_path / "spaadom.csv"
    ut = tmp_path / "spaadom_utfall.csv"
    dq = tmp_path / "dq_flags.jsonl"
    bad = tmp_path / "list_members.csv"
    bad.write_text("date,ticker\n2026-12-30,NEW\n", encoding="utf-8")
    # categories path is a directory -> read fails
    cats = tmp_path / "categories_dir"
    cats.mkdir()
    res = spaadom.run(members_path=bad, categories_path=cats, spaadom_path=sp, utfall_path=ut, dq_path=dq, closes={})
    assert res["ok"] is False
    assert _rows(sp) == []
    assert _rows(ut) == []
    flags = [json.loads(l) for l in dq.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(f["type"] == "spaadom_error" for f in flags)


def test_pead_book_refuses_to_trade_while_thresholds_are_none(tmp_path):
    trades = tmp_path / "t.csv"
    nav = tmp_path / "n.csv"
    dq = tmp_path / "dq.jsonl"
    res = pead_book.step(as_of="2027-01-04", prices={}, events_df=pd.DataFrame(), trades_path=trades,
                         nav_path=nav, dq_path=dq)
    assert res["status"] == "thresholds_not_frozen"
    assert _rows(trades) == [] and _rows(nav) == []
    flags = [json.loads(l) for l in dq.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(f["type"] == "pead_book_terskel_ikke_frosset" for f in flags)
