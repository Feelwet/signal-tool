"""Faste testdata for Form 25 (ingen nettverk)."""
import csv
import gzip
import json
from datetime import date

import pytest

from signaltool import sec_bulk as sb
from signaltool import sec_form25 as f25

MASTER = b"""Description: Master Index of EDGAR Dissemination Feed by Company CIK

CIK|Company Name|Form Type|Date Filed|Filename
--------------------------------------------------------------------------------
100|Issuer A|25-NSE|2010-03-10|edgar/data/100/0000000100-10-000001.txt
200|Issuer B|X|25|2018-05-01|edgar/data/200/0000000200-18-000001.txt
100|Issuer A|25-NSE/A|2010-03-12|edgar/data/100/0000000100-10-000002.txt
300|Issuer C|25/A|2022-01-05|edgar/data/300/0000000300-22-000001.txt
100|Issuer A|25-NSE|2010-03-10|edgar/data/100/0000000100-10-000001.txt
400|Other|10-K|2010-03-10|edgar/data/400/0000000400-10-000001.txt
500|Other|15-12B|2010-03-10|edgar/data/500/0000000500-10-000001.txt
"""

HISTORY = [
    {"cik": "100", "ticker": "AAA", "gyldig_fra": "2008-01-01", "gyldig_til": "2010-03-10"},
    {"cik": "200", "ticker": "BBB", "gyldig_fra": "2012-01-01", "gyldig_til": "2018-04-20"},
    {"cik": "700", "ticker": "OLD", "gyldig_fra": "2006-01-01", "gyldig_til": "2007-01-01"},
    {"cik": "700", "ticker": "NEW", "gyldig_fra": "2009-01-01", "gyldig_til": "2011-01-01"},
]


def cov(t, last, f4, gone="1"):
    return {"ticker": t, "p_hendelser": "3", "siste_kursdato": last, "siste_form4_dato": f4, "antatt_stroket": gone}


def test_parse_master_keeps_forms_and_duplicates():
    rows = f25.parse_master(MASTER, "https://sec/master.idx", "h")
    assert [r["form_type"] for r in rows] == ["25-NSE", "25", "25-NSE/A", "25/A", "25-NSE"]
    assert rows[1]["selskapsnavn"] == "Issuer B|X"
    assert rows[0]["accession"] == "0000000100-10-000001"
    assert rows[0]["kilde"] == "https://sec/master.idx" and rows[0]["hentet_tid"] == "h"
    with pytest.raises(ValueError):
        f25.parse_master(b"<html>denied</html>", "u", "h")


def test_ticker_only_when_valid_on_filing_date():
    rows = f25.add_tickers(f25.parse_master(MASTER, "u", "h"), HISTORY)
    assert [(r["ticker"], r["ticker_markor"]) for r in rows[:4]] == [
        ("AAA", ""), ("", "ingen_gyldig_ticker"), ("", "ingen_gyldig_ticker"), ("", "ingen_gyldig_ticker")]
    assert all(r["bors"] == "" and r["effektiv_dato"] == "" and r["dokument_markor"] == "FLAG" for r in rows)
    multi = HISTORY + [{"cik": "100", "ticker": "AAA-B", "gyldig_fra": "2008-01-01", "gyldig_til": "2011-01-01"}]
    assert f25.add_tickers(rows[:1], multi)[0]["ticker"] == "AAA|AAA-B"


def test_coverage_periods_and_median():
    rows = f25.add_tickers(f25.parse_master(MASTER, "u", "h"), HISTORY)
    rows.append({"cik": "700", "selskapsnavn": "New", "form_type": "25", "filed_date": "2011-01-02",
                 "accession": "0000000700-11-000001", "ticker": "", "kilde": "u", "hentet_tid": "h"})
    coverage = [
        cov("AAA", "2010-03-08", "2010-03-01"),
        cov("BBB", "", "2018-04-20"),
        cov("ZZZ", "2018-01-01", "2018-01-01"),
        cov("OLD", "2007-01-01", "2007-01-01"),
        cov("NEW", "2010-12-20", "2010-12-20"),
        cov("ACTIVE", "2026-01-01", "2022-01-01", "0"),
    ]
    details, summary = f25.build_coverage(rows, HISTORY, coverage, "u", "h")
    by = {d["ticker"]: d for d in details}
    assert "ACTIVE" not in by
    assert by["AAA"]["dager_siste_kurs_til_filed"] == 2
    assert by["AAA"]["antall_form25"] == 2
    assert by["BBB"]["har_form25"] == "1" and by["BBB"]["treff_ticker_pa_filed_date"] == "0"
    assert by["BBB"]["markor"] == "ingen_kursdato"
    assert by["OLD"]["har_form25"] == "0"
    assert by["NEW"]["har_form25"] == "1"
    p = {r["periode"]: r for r in summary}
    assert p["2006-2014"]["antatt_strokne_p_tickere"] == 3
    assert p["2006-2014"]["med_form25"] == 2
    assert p["2006-2014"]["median_dager_siste_kurs_til_filed"] == 7.5
    assert p["2015-2020"]["andel_med_form25_pct"] == 50.0
    assert p["2015-2020"]["median_dager_siste_kurs_til_filed"] == ""
    assert p["2021-2026"]["antatt_strokne_p_tickere"] == 0


def test_run_writes_files_and_manifest(tmp_path, monkeypatch):
    work, out = tmp_path / "work", tmp_path / "out"
    work.mkdir()
    sb.write_csv_gz(work / f25.HISTORY_FILE, ["cik", "ticker", "gyldig_fra", "gyldig_til"],
                    ([h[k] for k in ["cik", "ticker", "gyldig_fra", "gyldig_til"]] for h in HISTORY))
    cols = ["ticker", "p_hendelser", "siste_kursdato", "siste_form4_dato", "antatt_stroket"]
    c = cov("AAA", "2010-03-08", "2010-03-01")
    sb.write_csv_gz(work / f25.COVERAGE_FILE, cols, [[c[k] for k in cols]])

    class Fake:
        def __init__(self):
            self.urls = []

        def get_text(self, url):
            if url == f25.BASE + "/index.json":
                names = ["2006"]
            else:
                names = ["QTR1"]
            return json.dumps({"directory": {"item": [{"name": n} for n in names]}})

        def get(self, url, dest):
            self.urls.append(url)
            dest.write_bytes(MASTER)
            return dest

    fx = Fake()
    res = f25.run(out, work, fx=fx, today=date(2006, 4, 1))
    assert fx.urls == [f25.BASE + "/2006/QTR1/master.idx"]
    assert res["rader"] == 5
    manifest = list(csv.DictReader(open(out / "MANIFEST.csv")))
    assert len(manifest) == 3
    assert manifest[0]["fil"].startswith("form25_") and manifest[0]["fil"].endswith(".csv.gz")
    with gzip.open(out / manifest[0]["fil"], "rt", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0])[:6] == ["cik", "selskapsnavn", "form_type", "filed_date", "accession", "ticker"]
    assert all(r["kilde"] and r["hentet_tid"] for r in rows)


def test_cli_dispatches_form25(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr(f25, "run", lambda out, work: called.append((out, work)))
    sb.main(["--del", "form25", "--out", str(tmp_path / "o"), "--work", str(tmp_path / "w")])
    assert called == [(tmp_path / "o", tmp_path / "w")]
