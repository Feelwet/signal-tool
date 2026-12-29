"""Daglige automatiske fakta-linjer (bot=pipeline) til logs/laerdom.csv.

AnalBot-regel: bare målte fakta med n og dato, ingen tolkning.
Append-only og idempotent per (dato, bot, kilde): re-kjøring samme dag legger ikke til duplikater.
Ved feil i hovedkjøringen kjøres ikke denne jobben (ingen rader den dagen).
Backfill kjøres bare eksplisitt med --date YYYY-MM-DD --backfill og merkes som backfill.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
LAERDOM = LOGS / "laerdom.csv"
COLS = ["dato", "bot", "laerdom", "kilde", "konsekvens"]


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _ensure_header(path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(COLS)


def build_pipeline_rows(run_date: str, logs_dir: Path = LOGS, backfill: bool = False) -> list[dict[str, str]]:
    """Bygger dagens fakta-linjer for bot=pipeline fra loggene i logs_dir. Bare målte tall (n og dato), ingen tolkning."""
    prefix = "backfill: " if backfill else ""
    konsekvens = "ingen (backfill)" if backfill else "ingen (automatisk nattmåling)"

    sb = _read_csv(logs_dir / "store_bevegelser.csv")
    if backfill:
        n_sb = sum(1 for r in sb if (r.get("sluttdato") or "").strip() == run_date)
    else:
        n_sb = sum(
            1
            for r in sb
            if (r.get("registrert_tid") or "").strip().startswith(run_date)
            or (not (r.get("registrert_tid") or "").strip() and (r.get("sluttdato") or "").strip() == run_date)
        )

    ex = [r for r in _read_csv(logs_dir / "list_exits.csv") if (r.get("date") or "").strip() == run_date]
    n_ex = len(ex)
    n_ex_tom = sum(1 for r in ex if not (r.get("code") or "").strip())
    n_ex_ukj = sum(1 for r in ex if (r.get("code") or "").strip().startswith("ukjent_"))

    sp = _read_csv(logs_dir / "spaadom.csv")
    su = _read_csv(logs_dir / "spaadom_utfall.csv")
    n_sp = sum(1 for r in sp if (r.get("dato") or "").strip() == run_date)
    n_su = sum(1 for r in su if (r.get("sluttdato") or "").strip() == run_date)

    pead = _read_csv(logs_dir / "portfolio_pead_us_v1_trades.csv")
    n_pead_day = sum(1 for r in pead if (r.get("run_date") or "").strip() == run_date)
    n_pead_tot = len(pead)

    return [
        {
            "dato": run_date,
            "bot": "pipeline",
            "laerdom": f"{prefix}{run_date}: store_bevegelser n={n_sb} nye (totalt n={len(sb)})",
            "kilde": "logs/store_bevegelser.csv",
            "konsekvens": konsekvens,
        },
        {
            "dato": run_date,
            "bot": "pipeline",
            "laerdom": f"{prefix}{run_date}: list_exits n={n_ex} uttak (tom_kode n={n_ex_tom}, ukjent_kode n={n_ex_ukj})",
            "kilde": "logs/list_exits.csv",
            "konsekvens": konsekvens,
        },
        {
            "dato": run_date,
            "bot": "pipeline",
            "laerdom": f"{prefix}{run_date}: spaadom n={n_sp} nye, spaadom_utfall n={n_su} nye",
            "kilde": "logs/spaadom.csv;logs/spaadom_utfall.csv",
            "konsekvens": konsekvens,
        },
        {
            "dato": run_date,
            "bot": "pipeline",
            "laerdom": f"{prefix}{run_date}: portfolio_pead_us_v1_trades n={n_pead_day} nye (totalt n={n_pead_tot})",
            "kilde": "logs/portfolio_pead_us_v1_trades.csv",
            "konsekvens": konsekvens,
        },
    ]


def append_pipeline_laerdom(
    run_date: str | None = None,
    logs_dir: Path = LOGS,
    path: Path | None = None,
    backfill: bool = False,
) -> int:
    """Append-only og idempotent per (dato, bot, kilde). Returnerer antall nye rader skrevet."""
    d = run_date or dt.date.today().isoformat()
    target = path if path is not None else (logs_dir / "laerdom.csv")
    _ensure_header(target)
    existing = _read_csv(target)
    have = {((r.get("dato") or "").strip(), (r.get("bot") or "").strip(), (r.get("kilde") or "").strip()) for r in existing}
    rows = build_pipeline_rows(d, logs_dir=logs_dir, backfill=backfill)
    new_rows = [r for r in rows if (r["dato"], r["bot"], r["kilde"]) not in have]
    if not new_rows:
        return 0
    with target.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        for r in new_rows:
            w.writerow(r)
    return len(new_rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Skriv daglige bot=pipeline-linjer til logs/laerdom.csv")
    ap.add_argument("--date", default=None, help="Dato YYYY-MM-DD (standard: i dag)")
    ap.add_argument("--backfill", action="store_true", help="Marker rader som backfill")
    args = ap.parse_args(argv)
    n = append_pipeline_laerdom(run_date=args.date, backfill=args.backfill)
    print(f"laerdom.csv: skrev {n} nye bot=pipeline-rader")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
