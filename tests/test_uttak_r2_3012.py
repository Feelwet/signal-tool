"""Faste testdata for runde 2 (30.12): kode_mangler_historisk ved lesing, seksjonsgrid og manglende navn."""
import csv
from pathlib import Path

from signaltool import ov_changes as C
from signaltool import utenfor_topp60 as U60
from signaltool import site


def _write(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_read_marks_historical_empty_code_without_rewriting(tmp_path):
    p = tmp_path / "list_exits.csv"
    _write(p, ["date", "ticker", "code", "old_score", "new_score"], [
        ["2026-11-16", "AAA.OL", "", "2.0", ""],
        ["2026-12-29", "BBB.OL", "", "1.9", ""],
        ["2026-12-29", "CCC.OL", "out_of_top60", "2.1", "1.6"],
        ["2026-12-30", "DDD.OL", "ukjent_ingen_signaler", "1.8", ""],
        ["2026-12-31", "EEE.OL", "", "1.7", ""],
    ])
    before = p.read_bytes()
    rows, held = C.read_exits_for_test(p)
    assert p.read_bytes() == before                      # loggen skrives ikke om
    assert [r["ticker"] for r in rows] == ["CCC.OL", "DDD.OL"]
    assert held == 3
    assert all((r["code"] or "").strip() for r in rows)
    marked = C.read_exits_marked(p)
    by = {r["ticker"]: r["code"] for r in marked}
    assert by["AAA.OL"] == "kode_mangler_historisk"
    assert by["BBB.OL"] == "kode_mangler_historisk"
    assert by["EEE.OL"] == ""                            # skrevet etter 2bbb2b5: ikke historisk
    assert by["CCC.OL"] == "out_of_top60"


def test_registered_time_decides_when_present(tmp_path):
    p = tmp_path / "list_exits.csv"
    _write(p, ["date", "ticker", "code", "old_score", "new_score", "registrert_tid"], [
        ["2026-12-30", "AAA.OL", "", "2.0", "", "2026-12-29T23:15:00Z"],
        ["2026-12-30", "BBB.OL", "", "2.0", "", "2026-12-30T06:20:00Z"],
    ])
    marked = {r["ticker"]: r["code"] for r in C.read_exits_marked(p)}
    assert marked["AAA.OL"] == "kode_mangler_historisk"
    assert marked["BBB.OL"] == ""


def test_section_grid_days_column_120_nowrap():
    css = U60.CSS
    assert "grid-template-columns:minmax(126px,1fr) 96px 96px 120px 44px" in css
    assert "grid-template-columns:minmax(126px,1fr) 96px 96px 120px;" in css
    assert ".o60-dd{padding-left:12px;font-variant-numeric:tabular-nums;font-size:13px;color:var(--mut);white-space:nowrap}" in css
    assert "sticky" not in css
    # 24 px flyttet: 150 - 24 = 126, 96 + 24 = 120
    assert 150 - 24 == 126 and 96 + 24 == 120


def test_section_missing_name_shows_ticker_once(tmp_path):
    ex = tmp_path / "list_exits.csv"
    _write(ex, ["date", "ticker", "code", "old_score", "new_score"], [
        ["2026-12-23", "COLOC.OL", "out_of_top60", "1.5", "1.5"],
        ["2026-12-23", "FRO.OL", "out_of_top60", "1.7", "1.6"],
    ])
    html = U60.section_html(listed=[], ref_date="2026-12-30", page_tickers={"COLOC.OL", "FRO.OL"},
                            slug_fn=lambda t: t.lower().replace(".", "_"),
                            name_fn=lambda t: {"FRO.OL": "Frontline"}.get(t), exits_path=ex)
    assert html.count("COLOC.OL") == html.count('data-t="COLOC.OL"') + 1 + html.count("coloc_ol")
    assert '<span class="o60-name">COLOC.OL</span></span>' in html
    assert '<span class="o60-name">Frontline</span><span class="o60-tk">FRO.OL</span>' in html


def test_main_row_missing_name_shows_ticker_once(monkeypatch):
    monkeypatch.setattr(site.NM, "name", lambda t, fallback=None: None)
    row = site.ticker_row({"ticker": "FIVE", "points": {}, "stats": {}})
    tk_cell = row.split('<td class="n6-tk">', 1)[1].split("</td>", 1)[0]
    assert "FIVE" not in tk_cell
    assert '<span class="nm" title="FIVE">FIVE</span>' in row


def test_sticky_release_script_present():
    assert "tf-released" in site.TF_MAIN_JS
    assert "tf-released" in site.full_css()
