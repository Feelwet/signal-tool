"""Strukturell sikring mot tom NAV uten flagg (30.12). Kun faste testdata."""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

import yaml

from signaltool import portfolio as P

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fill_pending_nav as FPN  # noqa: E402
from tests.test_navfyll_1312 import FROZEN_1412, empty_nav_without_flag  # noqa: E402


def _read(p: Path) -> list[dict]:
    return list(csv.DictReader(p.open(newline=""))) if p.exists() else []


def test_write_nav_row_tom_nav_skriver_alltid_flagg_og_fjerner_ved_fyll(tmp_path):
    nav = tmp_path / "portfolio_hoy_risiko_v1_nav.csv"
    flags = tmp_path / "portfolio_nav_flags.csv"
    P._write_nav_row(nav, {
        "rules_version": "hoy_risiko_v1", "date": "2026-12-29", "nav": "",
        "nav_v0": "", "cash": 3926.01, "n_open": 20, "usdnok": 9.9826,
        "osebx": "", "spx": "", "w_ose": "", "w_us": "", "bench_index": "", "fx_kilde": "norges_bank",
    }, missing=["NVDA", "MSFT"])
    fl = _read(flags)
    assert len(fl) == 1
    assert fl[0]["book"] == "hoy_risiko_v1" and fl[0]["date"] == "2026-12-29"
    assert fl[0]["kind"] == "missing_close" and fl[0]["tickers"] == "NVDA|MSFT" and fl[0]["nav_v0"] == ""
    assert empty_nav_without_flag(tmp_path, "2026-12-30") == []

    # Når NAV fylles inn, fjernes flagget automatisk
    P._write_nav_row(nav, {
        "rules_version": "hoy_risiko_v1", "date": "2026-12-29", "nav": 1044948.04,
        "nav_v0": "", "cash": 3926.01, "n_open": 20, "usdnok": 9.9826,
        "osebx": 2191.81, "spx": 7393.40, "w_ose": 0.3723, "w_us": 0.624, "bench_index": 99.3906, "fx_kilde": "norges_bank",
    })
    assert _read(flags) == []
    assert empty_nav_without_flag(tmp_path, "2026-12-30") == []


def test_step_manglende_kurs_gir_flagg_og_ikke_tom_nav_uten_flagg(tmp_path):
    """En bok som mangler kurs på en handelsdag skriver tom nav (variant A: tom nav_v0) + missing_close-flagg.
    Når kursen kommer neste dag fylles raden og flagget fjernes."""
    logs = tmp_path / "logs"
    logs.mkdir()
    tp = logs / "portfolio_hoy_risiko_v1_trades.csv"
    np = logs / "portfolio_hoy_risiko_v1_nav.csv"
    # Én åpen posisjon i AAPL kjøpt 2026-12-22
    P._append(tp, P.T_COLS + [P.FXK_COL], [{
        "rules_version": "hoy_risiko_v1", "event": "fill", "order_id": "2026-12-21-0001",
        "run_date": "2026-12-21", "signal_date": "2026-12-21", "ticker": "AAPL", "side": "buy",
        "reason": "test", "price_date": "2026-12-21", "price": 200.0, "currency": "USD",
        "fx": 10.0, "shares": 50.0, "nok_value": 100000.0, "cost_nok": 50.0,
        "fx_effect_nok": "", "pnl_nok": "", "fx_kilde": "NB",
    }])
    # Første komplette rad 2026-12-22
    P._append(logs / "portfolio_fx_norgesbank.csv", ["date", "usdnok", "source"], [
        {"date": "2026-12-22", "usdnok": 10.0, "source": "norges_bank"},
        {"date": "2026-12-23", "usdnok": 10.0, "source": "norges_bank"},
    ])
    P._append(logs / P.CLOSES.name, ["date", "ticker", "price_date", "close", "source"], [
        {"date": "2026-12-22", "ticker": "AAPL", "price_date": "2026-12-22", "close": 200.0, "source": "test"},
        {"date": "2026-12-22", "ticker": "OSEBX.OL", "price_date": "2026-12-22", "close": 2100.0, "source": "test"},
        {"date": "2026-12-22", "ticker": "^GSPC", "price_date": "2026-12-22", "close": 7000.0, "source": "test"},
    ])
    rules = {**P.RULES, "version": "hoy_risiko_v1"}
    bench_22 = {"osebx": 2100.0, "spx": 7000.0, "hist": {"OSEBX.OL": {"2026-12-22": 2100.0}, "^GSPC": {"2026-12-22": 7000.0}},
                "fx_nb": {"2026-12-22": 10.0}}
    P.step({"date": "2026-12-22", "tickers": []}, 10.0, bench_22, tp, np, rules=rules, picks=[], logs=logs)
    assert len(_read(np)) == 1 and P._f(_read(np)[0]["nav"]) is not None

    # 2026-12-23: AAPL mangler sluttkurs -> raden får tom nav (nav_v0 tom) OG flagg i portfolio_nav_flags.csv
    bench_23 = {"osebx": 2110.0, "spx": 7050.0, "hist": {"OSEBX.OL": {"2026-12-23": 2110.0}, "^GSPC": {"2026-12-23": 7050.0}},
                "fx_nb": {"2026-12-23": 10.0}}
    P.step({"date": "2026-12-23", "tickers": []}, 10.0, bench_23, tp, np, rules=rules, picks=[], logs=logs)
    rows_23 = {r["date"]: r for r in _read(np)}
    assert rows_23["2026-12-23"]["nav"] == "" and rows_23["2026-12-23"]["nav_v0"] == ""
    fl = _read(logs / "portfolio_nav_flags.csv")
    assert len(fl) == 1 and fl[0]["book"] == "hoy_risiko_v1" and fl[0]["date"] == "2026-12-23"
    assert fl[0]["kind"] == "missing_close" and "AAPL" in fl[0]["tickers"]
    assert empty_nav_without_flag(logs, "2026-12-24") == []

    # Når kursen for 23.12 kommer inn i closes, fyller neste kjøring 23.12 og fjerner flagget
    P._append(logs / P.CLOSES.name, ["date", "ticker", "price_date", "close", "source"], [
        {"date": "2026-12-23", "ticker": "AAPL", "price_date": "2026-12-23", "close": 205.0, "source": "test"},
    ])
    P.step({"date": "2026-12-23", "tickers": []}, 10.0, bench_23, tp, np, rules=rules, picks=[], logs=logs)
    rows_23_after = {r["date"]: r for r in _read(np)}
    assert P._f(rows_23_after["2026-12-23"]["nav"]) is not None
    assert _read(logs / "portfolio_nav_flags.csv") == []


def test_heal_all_flagger_manglende_dag_uten_at_invariant_feiler(tmp_path):
    """Selvreparerende heal_all() flagger en gammel tom NAV-rad uten kurs slik at invarianten (a) består."""
    logs = tmp_path / "logs"
    logs.mkdir()
    for f in FROZEN_1412.glob("portfolio_*"):
        if f.is_file():
            shutil.copy(f, logs / f.name)
    np = logs / "portfolio_hoy_risiko_v1_nav.csv"
    rows = _read(np)
    cols = list(rows[0])
    # Sett inn en gammel tom rad uten kurs og uten flagg (som 29.12-feilen)
    rows.append({**{k: "" for k in cols}, "rules_version": "hoy_risiko_v1", "date": "2026-12-14", "cash": "56634.7", "n_open": "19"})
    with np.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    assert ("hoy_risiko_v1", "2026-12-14") in empty_nav_without_flag(logs, "2026-12-15")

    res = FPN.heal_all(logs, as_of="2026-12-15")
    assert "2026-12-14" in res["hoy_risiko_v1"]["missing"]
    assert empty_nav_without_flag(logs, "2026-12-15") == []
    fl = _read(logs / "portfolio_nav_flags.csv")
    assert any(f["book"] == "hoy_risiko_v1" and f["date"] == "2026-12-14" and f["kind"] == "missing_close" for f in fl)


def test_nightly_yml_har_selvreparerende_nav_steg_foer_invarianter_og_lagrer_flagg():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "nightly.yml").read_text())
    steps = wf["jobs"]["build"]["steps"]
    names = [s.get("name", s.get("uses", "")) for s in steps]
    heal = next(s for s in steps if s.get("id") == "nav_heal")
    inv = next(s for s in steps if s.get("id") == "invariants")
    assert "scripts/fill_pending_nav.py" in heal["run"]
    assert "site_only" not in str(heal.get("if", ""))          # kjører også på site_only
    assert names.index(heal["name"]) < names.index(inv["name"])
    commit = next(s for s in steps if s.get("name") == "Commit forward log")
    assert "logs/portfolio_nav_flags.csv" in commit["run"]
