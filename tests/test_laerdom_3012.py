"""Faste testdata for logs/laerdom.csv (bot=pipeline daglige fakta-linjer)."""
import csv
from pathlib import Path
from signaltool import laerdom as L
from signaltool import logmerge


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_append_pipeline_laerdom_idempotent_and_append_only(tmp_path):
    _write_csv(
        tmp_path / "store_bevegelser.csv",
        ["ticker", "marked", "startdato", "sluttdato", "oppgang_pct", "registrert_tid"],
        [
            ["AAA.OL", "Oslo", "2026-11-26", "2026-12-29", "35.0", "2026-12-30T05:20:00Z"],
            ["BBB.OL", "Oslo", "2026-11-25", "2026-12-28", "32.0", "2026-12-29T05:20:00Z"],
        ],
    )
    _write_csv(
        tmp_path / "list_exits.csv",
        ["date", "ticker", "code", "old_score", "new_score", "tema", "tema_score", "tema_score_kilde"],
        [
            ["2026-12-30", "AAA.OL", "out_of_top60", "2.1", "1.6", "shipping", "2.4", "logs/theme_score.csv"],
            ["2026-12-30", "CCC.OL", "ukjent_ingen_signaler", "1.9", "", "", "", "mangler_tema"],
            ["2026-12-29", "OLD.OL", "", "2.0", "", "", "", ""],
        ],
    )
    _write_csv(
        tmp_path / "spaadom.csv",
        ["dato", "ticker", "marked", "kategori", "p", "indeks", "entry_close", "price_date"],
        [["2026-12-30", "DDD.OL", "Oslo", "hold", "0.50", "OSEBX", "100", "2026-12-29"]],
    )
    _write_csv(
        tmp_path / "spaadom_utfall.csv",
        ["ticker", "opptaksdato", "utfall", "meravkastning_netto", "sluttdato"],
        [
            ["EEE.OL", "2026-12-01", "1", "0.04", "2026-12-30"],
            ["FFF.OL", "2026-12-01", "0", "-0.02", "2026-12-30"],
        ],
    )
    _write_csv(
        tmp_path / "portfolio_pead_us_v1_trades.csv",
        ["rules_version", "event", "order_id", "run_date", "signal_date", "ticker"],
        [["pead_us_v1", "ORDER", "1", "2026-12-30", "2026-12-29", "MSFT"]],
    )
    # Eksisterende rad fra annen bot må bevares urørt
    target = tmp_path / "laerdom.csv"
    _write_csv(
        target,
        L.COLS,
        [["2026-12-29", "analbot", "faste fakta n=10", "logs/test.csv", "ingen"]],
    )

    n1 = L.append_pipeline_laerdom(run_date="2026-12-30", logs_dir=tmp_path, path=target)
    assert n1 == 4
    # Re-kjøring samme dag er idempotent (ingen duplikater)
    n2 = L.append_pipeline_laerdom(run_date="2026-12-30", logs_dir=tmp_path, path=target)
    assert n2 == 0

    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert len(rows) == 5
    assert rows[0]["bot"] == "analbot"
    by_kilde = {r["kilde"]: r for r in rows[1:]}
    assert "n=1 nye (totalt n=2)" in by_kilde["logs/store_bevegelser.csv"]["laerdom"]
    assert "n=2 uttak (tom_kode n=0, ukjent_kode n=1)" in by_kilde["logs/list_exits.csv"]["laerdom"]
    assert "spaadom n=1 nye, spaadom_utfall n=2 nye" in by_kilde["logs/spaadom.csv;logs/spaadom_utfall.csv"]["laerdom"]
    assert "n=1 nye (totalt n=1)" in by_kilde["logs/portfolio_pead_us_v1_trades.csv"]["laerdom"]
    assert all(r["bot"] == "pipeline" and r["dato"] == "2026-12-30" for r in rows[1:])


def test_backfill_marked_and_uses_requested_date(tmp_path):
    target = tmp_path / "laerdom.csv"
    n = L.append_pipeline_laerdom(run_date="2026-12-20", logs_dir=tmp_path, path=target, backfill=True)
    assert n == 4
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert all(r["dato"] == "2026-12-20" for r in rows)
    assert all(r["laerdom"].startswith("backfill: 2026-12-20:") for r in rows)
    assert all("backfill" in r["konsekvens"] for r in rows)


def test_logmerge_laerdom_append_only():
    origin = (
        "dato,bot,laerdom,kilde,konsekvens\n"
        "2026-12-29,pipeline,2026-12-29: list_exits n=3 uttak,logs/list_exits.csv,ingen\n"
    )
    ours = (
        "dato,bot,laerdom,kilde,konsekvens\n"
        "2026-12-29,pipeline,ENDRET_FORSOEK,logs/list_exits.csv,ingen\n"
        "2026-12-30,pipeline,2026-12-30: list_exits n=2 uttak,logs/list_exits.csv,ingen\n"
    )
    merged = logmerge.merge(ours, origin, "logs/laerdom.csv").splitlines()
    assert len(merged) == 3
    assert "ENDRET_FORSOEK" not in merged[1]
    assert "2026-12-29: list_exits n=3 uttak" in merged[1]
    assert "2026-12-30: list_exits n=2 uttak" in merged[2]


def test_nightly_workflow_has_laerdom_step_and_files():
    wf = Path(".github/workflows/nightly.yml").read_text(encoding="utf-8")
    assert "logs/laerdom.csv" in wf
    assert "python -m signaltool.laerdom" in wf
    assert "steps.run.outcome == 'success'" in wf
