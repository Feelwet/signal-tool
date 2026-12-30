"""Faste data for H010-fremoverloggen. Ingen nettverk."""
from datetime import date
from pathlib import Path

from signaltool.logmerge import merge
from signaltool.utvanning_fwd import (
    COLS,
    append_rows,
    is_first_trading_day_after_month_change,
    last_completed_month_end,
    outcome_for,
    pit_obs,
)


def _row(radtype, D, ticker, **kw):
    r = {c: "" for c in COLS}
    r.update(radtype=radtype, D=D, ticker=ticker)
    r.update(kw)
    return r


def test_append_only_ny_kjoring_endrer_aldri_skrevne_rader(tmp_path: Path):
    p = tmp_path / "utvanning_fwd.csv"
    first = [_row("signal", "2026-12-31", "AAA", cik="1", iss12="0.1", kvintil="5")]
    assert append_rows(p, first) == 1
    before = p.read_bytes()
    again = [
        _row("signal", "2026-12-31", "AAA", cik="1", iss12="9.9", kvintil="1"),
        _row("signal", "2027-01-29", "BBB", cik="2", iss12="0.2", kvintil="4"),
    ]
    assert append_rows(p, again) == 1
    after = p.read_bytes()
    assert after.startswith(before)
    assert b"9.9" not in after
    assert b"BBB" in after


def test_filed_etter_D_brukes_ikke():
    D = date(2026, 11, 30)
    rows = [
        ("2026-11-01", "2026-09-30", 100.0, 0),
        ("2026-12-01", "2026-09-30", 999.0, 1),  # filed etter D
        ("2026-10-15", "2025-09-30", 80.0, 2),
    ]
    obs = pit_obs(rows, D)
    assert obs["2026-09-30"] == 100.0
    assert 999.0 not in obs.values()


def test_utfall_fylles_ikke_inn_i_ettertid(tmp_path: Path):
    p = tmp_path / "utvanning_fwd.csv"
    append_rows(p, [
        _row("signal", "2026-12-31", "AAA", cik="1"),
        _row("utfall", "2026-12-31", "AAA", cik="1", status="mangler"),
    ])
    before = p.read_bytes()
    append_rows(p, [
        _row("utfall", "2026-12-31", "AAA", cik="1", status="ok", net20="0.12", close_20="10"),
    ])
    assert p.read_bytes() == before
    assert b"mangler" in before
    assert b"0.12" not in p.read_bytes()


def test_forste_handelsdag_etter_manedsskifte():
    assert is_first_trading_day_after_month_change(date(2027, 1, 4))
    assert not is_first_trading_day_after_month_change(date(2027, 1, 5))
    assert not is_first_trading_day_after_month_change(date(2027, 1, 1))  # helligdag
    assert not is_first_trading_day_after_month_change(date(2027, 1, 2))  # lørdag
    assert is_first_trading_day_after_month_change(date(2026, 12, 1))
    assert not is_first_trading_day_after_month_change(date(2026, 12, 2))
    assert last_completed_month_end(date(2026, 12, 30)) == date(2026, 11, 30)
    assert last_completed_month_end(date(2027, 1, 4)) == date(2026, 12, 31)


def test_logmerge_beholder_origin_rader():
    origin = "radtype,D,ticker,cik\nsignal,2026-12-31,AAA,1\n"
    ours = "radtype,D,ticker,cik\nsignal,2026-12-31,AAA,9\nsignal,2027-01-29,BBB,2\n"
    out = merge(ours, origin, "logs/utvanning_fwd.csv")
    assert "signal,2026-12-31,AAA,1" in out
    assert "AAA,9" not in out
    assert "signal,2027-01-29,BBB,2" in out


def test_utfall_venter_til_20_handelsdager():
    sig = {"D": "2026-11-30", "ticker": "AAA", "cik": "1"}
    prices = {"AAA": {"dato": [], "close": [], "volume": []}, "SPY": {"dato": [], "close": [], "volume": []}}
    # utgang er inngang + 20 handelsdager; før den dagen skrives ingenting
    assert outcome_for(sig, prices, {}, date(2026, 12, 15)) is None


import json
import zipfile

from signaltool import utvanning_fwd as uf


def _fixture(folder: Path):
    import csv
    import gzip

    def save(name, cols, rows):
        with gzip.open(folder / name, "wt", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)

    D = date(2026, 12, 31)
    days = []
    x = date(2026, 9, 1)
    while x <= date(2027, 2, 12):
        if uf.us_open(x):
            days.append(x.isoformat())
        x = uf.next_us_open(x)
    prices = []
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE", "SPY"]
    for t in tickers:
        for d in days:
            # CCC mangler kurs på utgangsdagen
            if t == "CCC" and d == "2027-02-02":
                continue
            prices.append([t, d, 100 if d <= D.isoformat() else 110, 100000])
    save("prices_yfinance_fixed_part01.csv.gz", ["ticker", "dato", "close", "volume"], prices)
    cs = tickers[:-1]
    save(uf.HISTORY_NAME, ["cik", "ticker", "gyldig_fra", "gyldig_til"], 
         [[i + 1, t, "2026-01-01", "2026-12-30"] for i, t in enumerate(cs)])
    save(uf.CURRENT_NAME, ["cik", "ticker"], [[i + 1, t] for i, t in enumerate(cs)])
    save(uf.SPLITS_NAME, ["ticker", "dato", "faktor"], [])
    save(uf.FORM25_NAME, ["cik", "filed_date"], [])
    facts = []
    for i, _ in enumerate(cs):
        facts.append([i + 1, "EntityCommonStockSharesOutstanding", "shares", "", "2025-12-31", "2026-01-30", "10-K", 100])
        facts.append([i + 1, "EntityCommonStockSharesOutstanding", "shares", "", "2026-12-01", "2026-12-31", "10-K", 100 + i])
        # Innsendt etter D: skal ikke brukes.
        facts.append([i + 1, "EntityCommonStockSharesOutstanding", "shares", "", "2026-12-01", "2027-01-04", "10-K", 190])
    save("companyfacts_fixed.csv.gz", ["cik", "tag", "unit", "start", "end", "filed", "form", "val"], facts)


def test_hele_kjoringer_append_only_og_ingen_etterfylling(tmp_path: Path):
    import csv
    import gzip
    src = tmp_path / "src"
    src.mkdir()
    _fixture(src)
    log = tmp_path / "utvanning_fwd.csv"
    work = tmp_path / "work"

    def go(d, dry=False):
        return uf.run(today=d, dry_run=dry, log_path=log, work=work, local_dir=src)

    go(date(2027, 1, 4), dry=True)
    assert not log.exists()
    go(date(2027, 1, 5))
    assert not log.exists()
    first = go(date(2027, 1, 4))
    assert first["D"] == "2026-12-31"
    assert first["univers"] == 5 and first["q5"] == 1
    rows = uf.load_log(log)
    assert [float(r["iss12"]) for r in rows] == [0.0, 0.01, 0.02, 0.03, 0.04]
    assert all(r["kilde"] == "dei" for r in rows)
    before = log.read_bytes()
    go(date(2027, 1, 4))
    assert log.read_bytes() == before

    entry = date(2027, 1, 4)
    exit_d = uf.nth_us_open_after(entry, 20)
    assert exit_d == date(2027, 2, 2)
    go(exit_d)
    assert log.read_bytes() == before
    out = go(date(2027, 2, 3))
    assert out["nye_utfall"] == 5
    assert log.read_bytes().startswith(before)
    outcomes = {r["ticker"]: r for r in uf.load_log(log) if r["radtype"] == "utfall"}
    assert outcomes["AAA"]["status"] == "ok"
    assert float(outcomes["AAA"]["net20"]) == -0.004
    assert outcomes["CCC"]["status"] == "stroket"
    assert outcomes["CCC"]["net20"] == ""

    # Kursen dukker opp senere, men utfallet skal ikke fylles inn.
    saved = log.read_bytes()
    with gzip.open(src / "prices_yfinance_fixed_part01.csv.gz", "at", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["CCC", "2027-02-02", 120, 100000])
    go(date(2027, 2, 4))
    assert log.read_bytes() == saved


def test_filer_og_workflow_er_registrert():
    root = Path(__file__).resolve().parents[1]
    nightly = (root / ".github/workflows/nightly.yml").read_text()
    files = next(l for l in nightly.splitlines() if 'FILES="' in l)
    assert "logs/utvanning_fwd.csv" in files
    import yaml
    wf = yaml.safe_load((root / ".github/workflows/utvanning_fwd.yml").read_text())
    job = wf["jobs"]["logg"]
    assert job["continue-on-error"] is True
    for step in job["steps"]:
        assert step.get("continue-on-error") is True


def test_fersk_form25_og_nye_tickere(tmp_path: Path):
    master = (
        "Description: test\n\nCIK|Company Name|Form Type|Date Filed|Filename\n"
        "--------------------------------------------------------------------------------\n"
        "3|CCC|25-NSE|2027-01-20|edgar/data/3/0000000003-27-000001.txt\n"
    )

    class Fake:
        def get_text(self, url):
            if url.endswith("/full-index/index.json"):
                return json.dumps({"directory": {"item": [{"name": "2026/"}, {"name": "2027/"}]}})
            if "/2026/" in url:
                return json.dumps({"directory": {"item": [{"name": "QTR4/"}]}})
            return json.dumps({"directory": {"item": [{"name": "QTR1/"}]}})

        def get(self, url, dest):
            dest.write_text(master if "/2027/" in url else master.split("3|CCC")[0])
            return dest

    rows = uf.refresh_form25(Fake(), [], uf.FORM25_NAME, tmp_path, date(2027, 2, 3))
    assert [(r["cik"], r["filed_date"]) for r in rows] == [("3", "2027-01-20")]
    sig = {"D": "2026-12-31", "ticker": "CCC", "cik": "3"}
    prices = {
        "CCC": {"dato": ["2027-01-04", "2027-02-02"], "close": [10, 11], "volume": [1, 1]},
        "SPY": {"dato": ["2027-01-04", "2027-02-02"], "close": [10, 10], "volume": [1, 1]},
    }
    assert uf.outcome_for(sig, prices, {"3": ["2027-01-20"]}, date(2027, 2, 3))["status"] == "stroket"

    h, _ = uf.extend_forward_mapping(date(2027, 1, 29), [], [], {7: [("NEW", "New Co")]})
    assert h == [{"cik": "7", "ticker": "NEW", "gyldig_fra": "2027-01-29", "gyldig_til": "2027-01-29"}]


def test_companyfacts_zip_og_beslutningsregel(tmp_path: Path):
    z = tmp_path / "cf.zip"
    doc = {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"val": 100, "end": "2025-09-30", "filed": "2025-10-30", "form": "10-K"},
        {"val": 102, "end": "2026-09-30", "filed": "2026-10-30", "form": "10-Q"},
    ]}}}}}
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("CIK0000000007.json", json.dumps(doc))
    dei, wa = uf.extract_shares_zip(z)
    iss, src = uf.issuance(dei["7"], wa.get("7"), [("2026-06-01", 1.0)], date(2026, 11, 30))
    assert src == "dei" and abs(iss - 0.02) < 1e-12
    assert uf.decision([])["dom"] == "venter"
