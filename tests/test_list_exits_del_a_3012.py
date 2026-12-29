"""Faste testdata for DEL A (30.12): temascore ved uttak + aldri tom uttakskode i list_exits.csv."""
from __future__ import annotations

import csv
from pathlib import Path

from signaltool import logmerge, ov_changes as C


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def test_list_exits_logs_theme_score_and_never_empty_code(tmp_path):
    cat = _write_csv(
        tmp_path / "categories.csv",
        ["date", "ticker", "category", "price", "price_date", "benchmark", "score", "n_types", "types", "flags"],
        [
            ["2026-12-28", "KEEP", "watch", "10", "2026-12-28", "SPY", "5.0", "1", "pead", ""],
            ["2026-12-28", "LMT", "watch", "500", "2026-12-28", "SPY", "2.5", "1", "pead", ""],       # 1 tema: conflict_defense
            ["2026-12-28", "KOG.OL", "watch", "200", "2026-12-28", "OSEBX.OL", "2.2", "1", "", ""],   # 2 tema: conflict_defense + nordic_arctic
            ["2026-12-28", "YAR.OL", "watch", "300", "2026-12-28", "OSEBX.OL", "1.8", "1", "", ""],   # tema food_agri mangler score i dag
            ["2026-12-28", "NO_THEME.OL", "watch", "50", "2026-12-28", "OSEBX.OL", "1.5", "1", "", ""],  # intet tema
            ["2026-12-29", "KEEP", "watch", "10", "2026-12-29", "SPY", "5.0", "1", "pead", ""],
        ],
    )
    ts = _write_csv(
        tmp_path / "theme_score.csv",
        ["date", "theme", "score", "mean_close_candidates", "n_candidates", "info_ticker", "info_ticker_close"],
        [
            ["2026-12-29", "conflict_defense", "1.234", "100", "5", "ITA", "100"],
            ["2026-12-29", "nordic_arctic", "2.500", "100", "4", "KOG.OL", "200"],
        ],
    )
    snap = {"date": "2026-12-29", "tickers": [{"ticker": f"T{i}", "score": 5.0 - i * 0.01} for i in range(60)]}
    ranked = snap["tickers"] + [{"ticker": "LMT", "score": 1.9}]  # KOG.OL, YAR.OL, NO_THEME.OL er ikke i ranked

    rows = {r["ticker"]: r for r in C.exit_rows(snap, ranked, cat, members_path=None, theme_score_path=ts)}
    assert set(rows) == {"LMT", "KOG.OL", "YAR.OL", "NO_THEME.OL"}
    # Ingen tom kode
    assert all(r["code"] for r in rows.values())
    assert rows["LMT"]["code"] == "out_of_top60"
    assert rows["KOG.OL"]["code"] == "ukjent_ingen_signaler"

    # Temascore fra theme_score.csv
    assert rows["LMT"]["tema"] == "conflict_defense"
    assert rows["LMT"]["tema_score"] == "1.234"
    assert rows["LMT"]["tema_score_kilde"] == "logs/theme_score.csv"

    # Flere tema -> høyeste score den dagen
    assert rows["KOG.OL"]["tema"] == "nordic_arctic"
    assert rows["KOG.OL"]["tema_score"] == "2.500"
    assert rows["KOG.OL"]["tema_score_kilde"] == "logs/theme_score.csv:flere_tema"

    # Har tema, men mangler score i theme_score.csv den dagen -> tom score + grunn
    assert rows["YAR.OL"]["tema"] == "food_agri"
    assert rows["YAR.OL"]["tema_score"] == ""
    assert rows["YAR.OL"]["tema_score_kilde"] == "mangler_tema_score"

    # Intet tema -> tomme felt + grunn
    assert rows["NO_THEME.OL"]["tema"] == ""
    assert rows["NO_THEME.OL"]["tema_score"] == ""
    assert rows["NO_THEME.OL"]["tema_score_kilde"] == "mangler_tema"


def test_list_exits_backward_compatible_header_and_logmerge(tmp_path):
    # Gammel 5-kolonners origin-fil merges med ny 8-kolonners fil: gamle rader får tomme felt, verdier uendret
    origin = "date,ticker,code,old_score,new_score\n2026-11-16,ENDUR.OL,,3.0,\n"
    ours = (
        ",".join(C.EXIT_COLS)
        + "\n2026-11-16,ENDUR.OL,,3.0,,,,"
        + "\n2026-12-30,LMT,out_of_top60,2.5,1.9,conflict_defense,1.234,logs/theme_score.csv\n"
    )
    merged = logmerge.merge(ours, origin, "logs/list_exits.csv").splitlines()
    assert merged[0] == ",".join(C.EXIT_COLS)
    assert merged[1] == "2026-11-16,ENDUR.OL,,3.0,,,,"
    assert merged[2] == "2026-12-30,LMT,out_of_top60,2.5,1.9,conflict_defense,1.234,logs/theme_score.csv"
