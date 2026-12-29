"""Faste testdata for SEC bulk del 1 (ingen nettverk)."""
import csv
import gzip
import io
import json
import zipfile
from pathlib import Path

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
            "Assets": {"units": {"USD": [
                {"end": "2019-12-28", "val": 1, "accn": "x", "form": "10-Q", "filed": "2020-01-29"}]}},
        },
    },
}
DOC_OTHER = {"cik": 9999999, "entityName": "Uten ticker", "facts": {"us-gaap": {"Liabilities": {"units": {"USD": [
    {"end": "2018-12-31", "val": 5, "accn": "0009999999-19-000001", "fy": 2018, "fp": "FY", "form": "10-K",
     "filed": "2019-02-01"}]}}}}}


def _zip(tmp_path: Path) -> Path:
    p = tmp_path / "companyfacts.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("CIK0000320193.json", json.dumps(DOC_AAPL))
        z.writestr("CIK0009999999.json", json.dumps(DOC_OTHER))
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
        ("us-gaap", "InterestExpense"),
    ]


def test_extract_keeps_all_filings_and_columns(tmp_path):
    mapping = sb.parse_company_tickers(json.dumps(TICKERS).encode())
    parts, st = sb.extract_companyfacts(_zip(tmp_path), mapping, tmp_path, "T", "2026-12-30T00:00:00Z")
    rows = [r for p in parts for r in _read(p["path"])]
    assert list(rows[0].keys()) == sb.FACT_COLS
    aapl = [r for r in rows if r["cik"] == "320193"]
    # begge innleveringer av samme periode beholdes, også 10-Q/A
    dei = [r for r in aapl if r["tag"] == "EntityCommonStockSharesOutstanding"]
    assert sorted(r["form"] for r in dei) == ["10-Q", "10-Q/A"]
    assert {r["filed"] for r in dei} == {"2020-01-29", "2020-03-01"}
    # tagger utenfor lista tas ikke med
    assert not any(r["tag"] == "Assets" for r in rows)
    ni = [r for r in aapl if r["tag"] == "NetIncomeLoss"][0]
    assert ni["start"] == "2019-09-29" and ni["unit"] == "USD" and ni["val"] == "22236000000"
    assert ni["kilde"] == sb.COMPANYFACTS_URL and ni["hentet_tid"] == "2026-12-30T00:00:00Z"
    assert st["parsefeil"] == ["CIK0000000001.json"]
    assert st["forste_filed"] == "2019-02-01" and st["siste_filed"] == "2020-03-01"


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
