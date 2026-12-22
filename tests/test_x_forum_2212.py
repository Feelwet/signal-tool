"""Tester for låst X-profilkonfig og fremover-logger (Fase 3 – 22.12.2026)."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from signaltool import x_forum


def test_locked_profiles_exact_16_without_dnbmarkets():
    cfg = x_forum.load_profiles_config()
    assert cfg["version_date"] == "2026-12-22"
    assert cfg["start_date_utc"] == "2026-12-22T00:00:00Z"
    assert cfg["platform"] == "X"
    assert cfg["public_tab_enabled"] is False

    profiles = cfg["profiles"]
    assert len(profiles) == 16

    handles = [p["handle"] for p in profiles]
    handles_lower = {h.lower() for h in handles}
    assert len(handles_lower) == 16
    assert "dnbmarkets" not in handles_lower

    expected = {
        "hanfarstockup",
        "aksjefokus",
        "d3ntyr",
        "jhannisdahl",
        "investeraren",
        "berg_bernt",
        "borrowed_ideas",
        "tsoh_investing",
        "scuttleblurb",
        "chitchatstocks",
        "rihardjarc",
        "jonahlupton",
        "thetranscript_",
        "ewhispers",
        "specialsitsnews",
        "koyfincharts",
    }
    assert handles_lower == expected


def test_rejects_posts_before_start_date_no_backfill(tmp_path: Path):
    log_path = tmp_path / "x_forum_mentions.csv"
    posts = [
        {
            "post_id": "old_1",
            "handle": "borrowed_ideas",
            "created_at": "2026-12-21T23:59:59Z",
            "text": "Strong quarter for $NVDA",
            "url": "https://x.com/borrowed_ideas/status/old_1",
            "direction": "positiv",
        },
        {
            "post_id": "new_1",
            "handle": "borrowed_ideas",
            "created_at": "2026-12-22T00:00:00Z",
            "text": "Strong quarter for $NVDA",
            "url": "https://x.com/borrowed_ideas/status/new_1",
            "direction": "positiv",
        },
    ]
    res = x_forum.ingest_posts(posts, log_path=log_path)
    assert res["added"] == 1
    assert res["skipped_old"] == 1

    with log_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["post_id"] == "new_1"
    assert rows[0]["ticker"] == "NVDA"
    assert rows[0]["bench_ticker"] == "SPY"


def test_filters_aksjefokus_automated_top5_bottom5_and_rt_reply(tmp_path: Path):
    log_path = tmp_path / "x_forum_mentions.csv"
    posts = [
        {
            "post_id": "auto_1",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T15:30:00Z",
            "text": "Top five today on Oslo Børs: $BORR, Frontline, DFENS",
            "url": "https://x.com/aksjefokus/status/auto_1",
            "direction": "positiv",
        },
        {
            "post_id": "auto_2",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T15:35:00Z",
            "text": "Dagens vinnere og Top 5 / Bottom 5: Vår Energi, Endúr",
            "url": "https://x.com/aksjefokus/status/auto_2",
            "direction": "positiv",
        },
        {
            "post_id": "rt_1",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T16:00:00Z",
            "text": "RT @someone: Bullish $BORR",
            "url": "https://x.com/aksjefokus/status/rt_1",
            "direction": "positiv",
        },
        {
            "post_id": "rep_1",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T16:05:00Z",
            "text": "@someone enig i Frontline",
            "url": "https://x.com/aksjefokus/status/rep_1",
            "direction": "positiv",
        },
        {
            "post_id": "dnb_1",
            "handle": "DNBMarkets",
            "created_at": "2026-12-22T07:00:00Z",
            "text": "Morning update: $BORR and Frontline",
            "url": "https://x.com/DNBMarkets/status/dnb_1",
            "direction": "positiv",
        },
        {
            "post_id": "neutral_1",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T16:10:00Z",
            "text": "Frontline rapporterer tall i morgen",
            "url": "https://x.com/aksjefokus/status/neutral_1",
            "direction": "noytral",
        },
        {
            "post_id": "real_1",
            "handle": "aksjefokus",
            "created_at": "2026-12-22T16:20:00Z",
            "text": "Sterke rater i VLCC taler for Frontline fremover",
            "url": "https://x.com/aksjefokus/status/real_1",
            "direction": "positiv",
        },
    ]
    res = x_forum.ingest_posts(posts, log_path=log_path)
    assert res["added"] == 1
    assert res["skipped_filter"] == 6

    with log_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["post_id"] == "real_1"
    assert rows[0]["ticker"] == "FRO.OL"
    assert rows[0]["bench_ticker"] == "OSEBX.OL"


def test_oslo_alias_word_boundaries_and_cashtags():
    # Ingen falske treff på vanlige ord som FRO, VAR, SUB, HAV, KID, GOD eller delord
    plain = "Det var en fro dag ved havet, sub-optimal god start for kid i en barnevogn og bakeri."
    assert x_forum.extract_tickers(plain) == []

    # Ekte Oslo-aliaser og $TICKER
    text = (
        "Ser på Endúr, Norbit, Vår Energi, Frontline, Yara, Aker BP, Bouvet, "
        "2020 Bulkers og Fjord Defence (DFENS) samt $NVDA og $TSM."
    )
    tickers = x_forum.extract_tickers(text)
    for expected in [
        "NVDA",
        "TSM",
        "ENDUR.OL",
        "NORBT.OL",
        "VAR.OL",
        "FRO.OL",
        "YAR.OL",
        "AKRBP.OL",
        "BOUV.OL",
        "2020.OL",
        "DFENS.OL",
    ]:
        assert expected in tickers
    # Aker BP skal ikke også gi falskt treff på AKER.OL
    assert "AKER.OL" not in tickers
    # DFENS skal normaliseres til DFENS.OL uten duplikat
    assert "DFENS" not in tickers


def test_dedup_20d_window_and_idempotency(tmp_path: Path):
    log_path = tmp_path / "x_forum_mentions.csv"
    posts = [
        {
            "post_id": "p1",
            "handle": "HanFarStockUp",
            "created_at": "2026-12-22T10:00:00Z",
            "text": "Liker caset i Endúr etter nye kontrakter.",
            "url": "https://x.com/HanFarStockUp/status/p1",
            "direction": "positiv",
        },
        {
            "post_id": "p2",
            "handle": "HanFarStockUp",
            "created_at": "2027-01-05T10:00:00Z",  # 14 dager senere -> innenfor 28d-vindu
            "text": "Fortsatt positiv til Endúr.",
            "url": "https://x.com/HanFarStockUp/status/p2",
            "direction": "positiv",
        },
        {
            "post_id": "p3",
            "handle": "HanFarStockUp",
            "created_at": "2027-01-25T10:00:00Z",  # 34 dager senere -> nytt vindu
            "text": "Ny oppdatering på Endúr.",
            "url": "https://x.com/HanFarStockUp/status/p3",
            "direction": "positiv",
        },
    ]
    res1 = x_forum.ingest_posts(posts, log_path=log_path)
    assert res1 == {"added": 2, "skipped_old": 0, "skipped_dedup": 1, "skipped_filter": 0}

    # Re-kjøring av samme poster skal være 100 % idempotent
    res2 = x_forum.ingest_posts(posts, log_path=log_path)
    assert res2 == {"added": 0, "skipped_old": 0, "skipped_dedup": 3, "skipped_filter": 0}

    with log_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3
    by_id = {r["post_id"]: r for r in rows}
    assert by_id["p1"]["status"] == "open"
    assert by_id["p2"]["status"] == "dedup_20d"
    assert by_id["p3"]["status"] == "open"


def test_summarize_profile_thresholds():
    # 19 lukkede på 19 unike tickere -> for lav n
    rows_19 = [
        {
            "handle": "scuttleblurb",
            "ticker": f"T{i}",
            "status": "closed",
            "excess_20d": "0.02",
            "hit_20d": "1",
        }
        for i in range(19)
    ]
    s19 = x_forum.summarize_profile(rows_19, "scuttleblurb")
    assert s19["n"] == 19
    assert s19["unique_tickers"] == 19
    assert s19["hit_rate"] is None
    assert s19["avg_excess_20d"] is None
    assert s19["label"] == "For lav n"
    assert s19["meets_threshold"] is False

    # 20 lukkede, men kun 9 unike tickere -> fortsatt for lav bredde
    rows_narrow = [
        {
            "handle": "scuttleblurb",
            "ticker": f"T{i % 9}",
            "status": "closed",
            "excess_20d": "0.03",
            "hit_20d": "1",
        }
        for i in range(20)
    ]
    sn = x_forum.summarize_profile(rows_narrow, "scuttleblurb")
    assert sn["n"] == 20
    assert sn["unique_tickers"] == 9
    assert sn["hit_rate"] is None
    assert sn["label"] == "For lav n"
    assert sn["meets_threshold"] is False

    # 20 lukkede på 10 unike tickere (+ åpne og dedup_20d som skal ignoreres) -> viser alle 4 tall
    rows_ok = [
        {
            "handle": "scuttleblurb",
            "ticker": f"T{i % 10}",
            "status": "closed",
            "excess_20d": "0.04" if i < 15 else "-0.02",
            "hit_20d": "1" if i < 15 else "0",
        }
        for i in range(20)
    ] + [
        {"handle": "scuttleblurb", "ticker": "EXTRA1", "status": "open", "excess_20d": "0.50", "hit_20d": "1"},
        {"handle": "scuttleblurb", "ticker": "EXTRA2", "status": "dedup_20d", "excess_20d": "0.50", "hit_20d": "1"},
    ]
    sok = x_forum.summarize_profile(rows_ok, "@Scuttleblurb")
    assert sok["n"] == 20
    assert sok["unique_tickers"] == 10
    assert sok["hit_rate"] == 0.75
    assert sok["avg_excess_20d"] == 0.025
    assert sok["label"] == "OK"
    assert sok["meets_threshold"] is True


def test_cli_returns_json_summary(tmp_path: Path):
    inp = tmp_path / "posts.json"
    log_path = tmp_path / "mentions.csv"
    inp.write_text(
        json.dumps(
            [
                {
                    "post_id": "cli_1",
                    "handle": "RihardJarc",
                    "created_at": "2026-12-22T12:00:00Z",
                    "text": "Deep dive on $AMZN cloud margins",
                    "url": "https://x.com/RihardJarc/status/cli_1",
                    "direction": "positiv",
                }
            ]
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "signaltool.x_forum", "--input", str(inp), "--log", str(log_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out == {"added": 1, "skipped_old": 0, "skipped_dedup": 0, "skipped_filter": 0}
    assert log_path.exists()
