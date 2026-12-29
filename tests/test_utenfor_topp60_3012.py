"""Faste testdata for DEL B (30.12): seksjon «Fortsatt aktiv, utenfor topp 60 (n)» på Tickere."""
import csv
import re
from pathlib import Path
from signaltool import utenfor_topp60 as U60


def _write_exits(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "ticker", "code", "old_score", "new_score", "tema", "tema_score", "tema_score_kilde"])
        w.writerows(rows)


def test_select_rows_filters_score_days_dedup_and_active(tmp_path):
    ex = tmp_path / "list_exits.csv"
    _write_exits(
        ex,
        [
            # Kvalifisert, nyeste
            ["2026-12-24", "FRO.OL", "out_of_top60", "2.1", "1.8", "shipping", "2.0", "logs/theme_score.csv"],
            # Samme ticker eldre dato -> skal dedupliseres (kun 2026-12-24 beholdes)
            ["2026-12-10", "FRO.OL", "out_of_top60", "2.0", "1.6", "", "", ""],
            # Kvalifisert, eldre enn FRO.OL men innenfor 20 handelsdager
            ["2026-12-18", "TLN", "out_of_top60", "2.4", "1.5", "", "", ""],
            # Tilbake på topp 60 -> skal ekskluderes
            ["2026-12-24", "BACK.OL", "out_of_top60", "2.5", "2.0", "", "", ""],
            # Poeng < 1,5 -> skal ekskluderes
            ["2026-12-24", "LOW.OL", "out_of_top60", "2.2", "1.49", "", "", ""],
            # Feil uttakskode -> skal ekskluderes
            ["2026-12-24", "DROP.OL", "score_dropped", "2.2", "1.9", "", "", ""],
            # Eldre enn 20 handelsdager fra 2026-12-30 -> skal ekskluderes
            ["2026-11-15", "OLD.OL", "out_of_top60", "2.2", "1.9", "", "", ""],
        ],
    )
    items = U60.select_rows(active_tickers={"BACK.OL"}, ref_date="2026-12-30", exits_path=ex)
    assert [i["ticker"] for i in items] == ["FRO.OL", "TLN"]
    assert items[0]["date"] == "2026-12-24"
    assert items[0]["score"] == 1.8
    assert items[1]["date"] == "2026-12-18"
    assert items[1]["score"] == 1.5


def test_section_html_spec_closed_subtitle_mobile_and_no_pcin(tmp_path):
    ex = tmp_path / "list_exits.csv"
    _write_exits(
        ex,
        [
            ["2026-12-24", "FRO.OL", "out_of_top60", "2.1", "1.8", "", "", ""],
            ["2026-12-18", "TLN", "out_of_top60", "2.4", "1.53", "", "", ""],
        ],
    )
    html_out = U60.section_html(
        listed=[{"ticker": "EQNR.OL"}],
        ref_date="2026-12-30",
        page_tickers={"FRO.OL", "TLN"},
        slug_fn=lambda t: t.lower().replace(".", "-"),
        name_fn=lambda t: {"FRO.OL": "Frontline", "TLN": "Talen Energy"}.get(t),
        exits_path=ex,
    )
    # Lukket som standard
    assert html_out.startswith('<details class="o60-sec" id="utenfor-topp60">')
    assert " open" not in html_out.split(">", 1)[0]
    # Overskrift og eksakt undertekst
    assert "Fortsatt aktiv, utenfor topp 60 (2)" in html_out
    assert U60.SUBTITLE in html_out
    # Lenker til tickersider og har ☆-knapp
    assert 'href="ticker/fro-ol.html"' in html_out
    assert 'href="ticker/tln.html"' in html_out
    assert 'class="mstar"' in html_out
    # Mobil linje 2 med desimalkomma og d-format
    assert "Poeng 1,8 ved uttak · ut 24.12 · " in html_out
    assert "Poeng 1,5 ved uttak · ut 18.12 · " in html_out
    # Ingen pcin-prefiks, ingen font < 12px i CSS
    assert "pcin" not in html_out.lower()
    assert "pcin" not in U60.CSS.lower()
    fonts = [int(m) for m in re.findall(r"font-size:(\d+)px", U60.CSS)]
    assert fonts and min(fonts) >= 12


def test_empty_section_hidden_completely(tmp_path):
    ex = tmp_path / "list_exits.csv"
    _write_exits(ex, [["2026-12-24", "LOW.OL", "out_of_top60", "2.0", "0.5", "", "", ""]])
    html_out = U60.section_html(
        listed=[],
        ref_date="2026-12-30",
        page_tickers=set(),
        slug_fn=lambda t: t.lower(),
        exits_path=ex,
    )
    assert html_out == ""
