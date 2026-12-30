"""Faste testdata for SEC bulk del 1, 2 og 3 (ingen nettverk)."""
import csv
import gzip
import json
import zipfile
from collections import Counter
from pathlib import Path

import pandas as pd

from signaltool import sec_bulk as sb

TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1652044, "ticker": "GOOGL", "title": "Alphabet Inc."},
    "2": {"cik_str": 1652044, "ticker": "GOOG", "title": "Alphabet Inc."},
}

DOC_AAPL = {
    "cik": 320193,
    "entityName": "Apple Inc.",
    "facts": {
        "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            {"end": "2020-01-17", "val": 4375480000, "accn": "0000320193-20-000010", "fy": 2020, "fp": "Q1",
             "form": "10-Q", "filed": "2020-01-29", "frame": "CY2019Q4I"},
            {"end": "2020-01-17", "val": 4375480000, "accn": "0000320193-20-000050", "fy": 2020, "fp": "Q1",
             "form": "10-Q/A", "filed": "2020-03-01"},
        ]}}},
        "us-gaap": {
            "NetIncomeLoss": {"units": {"USD": [
                {"start": "2019-09-29", "end": "2019-12-28", "val": 22236000000, "accn": "0000320193-20-000010",
                 "fy": 2020, "fp": "Q1", "form": "10-Q", "filed": "2020-01-29"},
            ]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                {"start": "2019-09-29", "end": "2019-12-28", "val": 30516000000, "accn": "0000320193-20-000010",
                 "fy": 2020, "fp": "Q1", "form": "10-Q", "filed": "2020-01-29"},
            ]}},
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations": {"units": {"USD": [
                {"start": "2019-09-29", "end": "2019-12-28", "val": 30516000000, "accn": "0000320193-20-000010",
                 "fy": 2020, "fp": "Q1", "form": "10-Q", "filed": "2020-01-29"},
            ]}},
            "Assets": {"units": {"USD": [
                {"end": "2019-12-28", "val": 1, "accn": "x", "form": "10-Q", "filed": "2020-01-29"}]}},
        },
    },
}
DOC_OTHER = {"cik": 9999999, "entityName": "Uten ticker", "facts": {"us-gaap": {"Liabilities": {"units": {"USD": [
    {"end": "2018-12-31", "val": 5, "accn": "0009999999-19-000001", "fy": 2018, "fp": "FY", "form": "10-K",
     "filed": "2019-02-01"}]}}}}}
DOC_NO_CIK_FIELD = {"entityName": "Mangler cik-felt", "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
    {"end": "2021-12-31", "val": 99, "accn": "0000759667-22-000001", "fy": 2021, "fp": "FY", "form": "10-K",
     "filed": "2022-02-15"}]}}}}}


def _zip(tmp_path: Path) -> Path:
    p = tmp_path / "companyfacts.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("CIK0000320193.json", json.dumps(DOC_AAPL))
        z.writestr("CIK0009999999.json", json.dumps(DOC_OTHER))
        z.writestr("CIK0000759667.json", json.dumps(DOC_NO_CIK_FIELD))
        z.writestr("CIK0000759828.json", "{}")
        z.writestr("CIK0000759866.json", "")
        z.writestr("CIK0000000001.json", "{ikke json")
    return p


def _read(path):
    with gzip.open(path, "rt", newline="") as f:
        return list(csv.DictReader(f))


def test_tags_match_analbot_krav():
    assert sb.TAGS == [
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
        ("us-gaap", "CommonStockSharesOutstanding"),
        ("us-gaap", "NetIncomeLoss"),
        ("us-gaap", "StockholdersEquity"),
        ("us-gaap", "Liabilities"),
        ("us-gaap", "OperatingIncomeLoss"),
        ("us-gaap", "Revenues"),
        ("us-gaap", "NetCashProvidedByOperatingActivities"),
        ("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
        ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
        ("us-gaap", "InterestExpense"),
    ]


def test_extract_keeps_all_filings_and_columns(tmp_path):
    mapping = sb.parse_company_tickers(json.dumps(TICKERS).encode())
    parts, st = sb.extract_companyfacts(_zip(tmp_path), mapping, tmp_path, "T", "2026-12-30T00:00:00Z")
    rows = [r for p in parts for r in _read(p["path"])]
    assert list(rows[0].keys()) == sb.FACT_COLS
    aapl = [r for r in rows if r["cik"] == "320193"]
    dei = [r for r in aapl if r["tag"] == "EntityCommonStockSharesOutstanding"]
    assert sorted(r["form"] for r in dei) == ["10-Q", "10-Q/A"]
    assert {r["filed"] for r in dei} == {"2020-01-29", "2020-03-01"}
    cf_tags = {r["tag"] for r in aapl if "OperatingActivities" in r["tag"]}
    assert cf_tags == {
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    }
    assert not any(r["tag"] == "Assets" for r in rows)
    nocik = [r for r in rows if r["cik"] == "759667"]
    assert len(nocik) == 1 and nocik[0]["val"] == "99"
    assert sorted(st["tomme_filer"]) == ["CIK0000759828.json", "CIK0000759866.json"]
    assert st["parsefeil"] == ["CIK0000000001.json"]
    assert st["forste_filed"] == "2019-02-01" and st["siste_filed"] == "2022-02-15"


def test_ticker_mapping_multi_and_missing(tmp_path):
    mapping = sb.parse_company_tickers(json.dumps(TICKERS).encode())
    parts, st = sb.extract_companyfacts(_zip(tmp_path), mapping, tmp_path, "T", "h")
    rows = [r for p in parts for r in _read(p["path"])]
    assert {r["ticker"] for r in rows if r["cik"] == "320193"} == {"AAPL"}
    other = [r for r in rows if r["cik"] == "9999999"]
    assert other and other[0]["ticker"] == ""
    tr = sb.ticker_rows(mapping, "2026-12-30", "h")
    assert [r[1] for r in tr if r[0] == 1652044] == ["GOOGL", "GOOG"]
    assert all(r[3] == "2026-12-30" for r in tr)


def test_writer_splits_files_under_limit(tmp_path):
    w = sb.GzCsvWriter(tmp_path, "x", ["a"], max_bytes=2000)
    for i in range(200000):
        w.writerow([f"{i}-{i*7919 % 1000003}"])
    parts = w.close()
    assert len(parts) > 1
    assert sum(p["rader"] for p in parts) == 200000
    for p in parts:
        assert p["path"].stat().st_size < 50 * 1024 * 1024


def test_manifest_appends_without_rewriting(tmp_path):
    m = tmp_path / "MANIFEST.csv"
    sb.append_manifest(m, [{"fil": "a", "rader": 1}])
    sb.append_manifest(m, [{"fil": "b", "rader": 2}])
    rows = list(csv.DictReader(open(m)))
    assert [r["fil"] for r in rows] == ["a", "b"]
    assert list(rows[0].keys()) == sb.MANIFEST_COLS


def test_user_agent_requires_secret(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT_EMAIL", raising=False)
    import pytest
    with pytest.raises(SystemExit):
        sb.user_agent()
    monkeypatch.setenv("SEC_USER_AGENT_EMAIL", "x@example.invalid")
    assert sb.user_agent() == "signal-tool x@example.invalid"


def test_discover_form345_zips_sorts_chronologically():
    html = """
    <a href="/files/structureddata/data/insider-transactions-data-sets/2026q3_form345.zip">2026 Q3</a>
    <a href="/files/structureddata/data/insider-transactions-data-sets/2006q1_form345.zip">2006 Q1</a>
    <a href="https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/2006q2_form345.zip">2006 Q2</a>
    """
    res = sb.discover_form345_zips(html)
    assert [q for q, _ in res] == ["2006q1", "2006q2", "2026q3"]
    assert res[0][1] == "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/2006q1_form345.zip"


def test_extract_form4_quarter_joins_keeps_all_codes_and_no_dedup(tmp_path):
    zpath = tmp_path / "2024q1_form345.zip"
    sub = (
        "ACCESSION_NUMBER\tFILING_DATE\tPERIOD_OF_REPORT\tDOCUMENT_TYPE\tISSUERCIK\tISSUERTRADINGSYMBOL\n"
        "0001-24-0001\t15-JAN-2024\t12-JAN-2024\t4\t0000320193\tAAPL\n"
        "0001-24-0002\t20-FEB-2024\t18-FEB-2024\t4/A\t0000320193\tAAPL\n"
        "0001-24-0003\t25-FEB-2024\t24-FEB-2024\t3\t0000320193\tAAPL\n"
    )
    own = (
        "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\tRPTOWNER_RELATIONSHIP\tRPTOWNER_TITLE\n"
        "0001-24-0001\t0001111111\tCOOK \"TIM\"\tOfficer\tCEO\n"
        "0001-24-0001\t0002222222\tTRUST A\tDirector\t\n"
        "0001-24-0002\t0001111111\tCOOK TIM\tOfficer\tCEO\n"
    )
    trn = (
        "ACCESSION_NUMBER\tNONDERIV_TRANS_SK\tTRANS_CODE\tTRANS_DATE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\t"
        "TRANS_ACQUIRED_DISP_CD\tSHRS_OWND_FOLWNG_TRANS\tDIRECT_INDIRECT_OWNERSHIP\n"
        "0001-24-0001\t1\tP\t12-JAN-2024\t1000\t185.50\tA\t50000\tD\n"
        "0001-24-0001\t2\tP\t12-JAN-2024\t1000\t185.50\tA\t51000\tD\n"
        "0001-24-0002\t3\tS\t18-FEB-2024\t500\t190.00\tD\t50500\tI\n"
        "0001-24-0003\t4\tP\t24-FEB-2024\t99\t10\tA\t99\tD\n"
    )
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("SUBMISSION.tsv", sub)
        z.writestr("REPORTINGOWNER.tsv", own)
        z.writestr("NONDERIV_TRANS.tsv", trn)

    parts, st = sb.extract_form4_quarter(zpath, "2024q1", tmp_path, "T", "2026-12-30T00:00:00Z", "https://sec/2024q1.zip")
    assert len(parts) == 1
    assert parts[0]["path"].name == "form4_2024q1_T.csv.gz"
    rows = _read(parts[0]["path"])
    assert list(rows[0].keys()) == sb.FORM4_COLS
    assert len(rows) == 5
    assert st["p_hendelser"] == 4
    assert st["unike_utstedere"] == 1
    assert st["unike_eiere"] == 2
    assert st["forste_filing_date"] == "2024-01-15"
    assert st["siste_filing_date"] == "2024-02-20"
    assert {r["DOCUMENT_TYPE"] for r in rows} == {"4", "4/A"}
    assert {r["TRANS_CODE"] for r in rows} == {"P", "S"}
    assert rows[0]["SHRS_OWND_FOLLWNG_TRANS"] == "50000"


def test_fetch_prices_retries_rate_limit_and_gets_spy(tmp_path):
    idx = pd.to_datetime(["2005-01-03", "2026-12-29"])
    calls = {"n": 0}
    cur_errs = {}

    def fake_dl(chunk, **kwargs):
        calls["n"] += 1
        cur_errs.clear()
        if chunk == ["SPY"]:
            return pd.DataFrame({"Close": [120.0, 600.0], "Adj Close": [82.0, 600.0], "Volume": [500, 600]}, index=idx)
        # Første gang: rate-limit på AAPL, ekte manglende på DEAD
        if calls["n"] == 2:
            cur_errs["AAPL"] = "YFRateLimitError('Too Many Requests')"
            cols = pd.MultiIndex.from_product([["AAPL", "DEAD"], ["Close", "Adj Close", "Volume"]])
            return pd.DataFrame([[float("nan")] * 6, [float("nan")] * 6], index=idx, columns=cols)
        # Retry-kallet får bare ["AAPL"] og lykkes
        assert chunk == ["AAPL"]
        return pd.DataFrame({"Close": [10.0, 250.0], "Adj Close": [1.0, 250.0], "Volume": [100, 200]}, index=idx)

    parts, st = sb.fetch_prices_from_2005(
        {"AAPL": 10, "DEAD": 5, "NONE": 3},
        tmp_path, "T", "2026-12-30T00:00:00Z",
        pause=0.0, backoff_secs=(0, 0), download_fn=fake_dl, errors_getter=lambda: dict(cur_errs),
    )
    rows = [r for p in parts for r in _read(p["path"])]
    assert {r["ticker"] for r in rows} == {"AAPL", "SPY"}
    assert st["spy_rader"] == 2
    assert st["rate_limit_retries"] == 1
    assert st["rate_limited_igjen"] == 0
    assert st["p_tickere_med_data"] == 1
    assert st["p_tickere_uten_data"] == 2


def test_cik_ticker_history_and_coverage_periods(tmp_path):
    f4 = tmp_path / "form4_2010q1_T.csv.gz"
    sb.write_csv_gz(f4, sb.FORM4_COLS, [
        ["a1", "10-JAN-2010", "08-JAN-2010", "4", "0000100001", "OLDX", "1", "A", "Officer", "CEO",
         "P", "08-JAN-2010", "100", "10", "A", "100", "D", "u", "h"],
        ["a2", "15-MAR-2024", "14-MAR-2024", "4", "0000100001", "NEWX", "1", "A", "Officer", "CEO",
         "P", "14-MAR-2024", "200", "20", "A", "300", "D", "u", "h"],
        ["a3", "20-JUN-2018", "18-JUN-2018", "4", "0000200002", "GONE", "2", "B", "Director", "",
         "P", "18-JUN-2018", "50", "5", "A", "50", "D", "u", "h"],
    ])
    ct = tmp_path / "company_tickers_T.csv.gz"
    sb.write_csv_gz(ct, sb.TICKER_COLS, [
        [100001, "NEWX", "New Corp", "2026-12-30", "u", "h"],
    ])

    sc = sb.scan_form4_and_company_tickers([f4], [ct])
    hpath, n_h, fd, sd = sb.write_cik_ticker_history(sc["spans"], tmp_path, "T", "h")
    assert n_h == 3 and fd == "2010-01-10" and sd == "2026-12-30"
    hrows = {(r["cik"], r["ticker"]): r for r in _read(hpath)}
    assert hrows[("100001", "OLDX")]["gyldig_fra"] == "2010-01-10"
    assert hrows[("100001", "NEWX")]["gyldig_til"] == "2026-12-30"
    assert hrows[("100001", "NEWX")]["kilde"] == "company_tickers+form4"

    cov_path, n_cov, st_cnt, per = sb.build_coverage_report(
        dict(sc["p_counts"]), sc["p_first"], sc["p_last"], sc["p_events_by_period"],
        price_first={"NEWX": "2020-01-02", "OLDX": "2006-01-03"},
        price_last={"NEWX": "2026-12-29", "OLDX": "2010-01-10"},
        active_tickers=sc["active_tickers"],
        outdir=tmp_path, stamp="T", hentet="h",
    )
    assert n_cov == 3
    assert st_cnt == {"full": 2, "ingen_data": 1}
    assert per["2006-2014"]["strokne_p_tickere_totalt"] == 1
    assert per["2006-2014"]["krav_80_pct_naadd"] is True
    assert per["2015-2020"]["strokne_p_tickere_totalt"] == 1
    assert per["2015-2020"]["strokne_med_kurs_til_siste_handelsdag"] == 0
    assert per["2015-2020"]["krav_80_pct_naadd"] is False
    assert per["2021-2026"]["andel_p_hendelser_full_pct"] == 100.0


def test_rate_limit_detected_from_yfinance_log(tmp_path):
    import logging
    idx = pd.to_datetime(["2005-01-03", "2026-12-29"])
    calls = {"n": 0}

    def fake_dl(chunk, **kwargs):
        calls["n"] += 1
        if chunk == ["SPY"]:
            return pd.DataFrame({"Close": [120.0, 600.0], "Adj Close": [82.0, 600.0], "Volume": [500, 600]}, index=idx)
        if calls["n"] == 2:
            logging.getLogger("yfinance").error(
                "['AAPL']: YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')"
            )
            cols = pd.MultiIndex.from_product([["AAPL", "DEAD"], ["Close", "Adj Close", "Volume"]])
            return pd.DataFrame([[float("nan")] * 6, [float("nan")] * 6], index=idx, columns=cols)
        assert chunk == ["AAPL"]
        return pd.DataFrame({"Close": [10.0, 250.0], "Adj Close": [1.0, 250.0], "Volume": [100, 200]}, index=idx)

    parts, st = sb.fetch_prices_from_2005(
        {"AAPL": 10, "DEAD": 5},
        tmp_path, "T", "2026-12-30T00:00:00Z",
        pause=0.0, backoff_secs=(0, 0), download_fn=fake_dl,
    )
    rows = [r for p in parts for r in _read(p["path"])]
    assert {r["ticker"] for r in rows} == {"AAPL", "SPY"}
    assert st["rate_limit_retries"] == 1
    assert st["p_tickere_med_data"] == 1
    miss = _read(st["missing_path"])
    assert [r["ticker"] for r in miss] == ["DEAD"]
