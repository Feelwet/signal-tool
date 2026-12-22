"""Fremover-logger for låste offentlige X-finansprofiler (Fase 3 – Forum, kun X).

Følger AnalBots og ScanBots krav (låst 2026-12-22):
- Kun profiler i config/x_forum_profiles.json (16 profiler, uten @DNBMarkets).
- Kun fremover-logging fra og med start_date_utc (aldri backfill).
- Kun originalposter (hopp over retweets, svar og automatiserte dagsoversikter).
- Eksplisitt retning (positiv / negativ); nøytrale omtaler logges ikke.
- Idempotent på (post_id, ticker) og maks 1 tellende observasjon per (handle, ticker)
  per 20 handelsdagers vindu (~28 kalenderdager; duplikater merkes status="dedup_20d").
- Treffrate skjules til minst n >= 20 lukkede 20d-omtaler på minst 10 unike tickere.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "x_forum_profiles.json"
DEFAULT_LOG_PATH = REPO_ROOT / "logs" / "x_forum_mentions.csv"
OSLO_UNIVERSE_PATH = Path(__file__).with_name("oslo_universe.txt")
NAMES_JSON_PATH = Path(__file__).with_name("names.json")

CSV_COLUMNS = [
    "post_id",
    "logged_at",
    "posted_at",
    "handle",
    "platform",
    "ticker",
    "direction",
    "post_url",
    "snippet",
    "t1_date",
    "t1_close",
    "t20_date",
    "t20_close",
    "bench_ticker",
    "bench_t1",
    "bench_t20",
    "excess_20d",
    "hit_20d",
    "status",
]

DEDUP_WINDOW_DAYS = 28
MIN_CLOSED_N = 20
MIN_UNIQUE_TICKERS = 10
SNIPPET_MAX_LEN = 240

_CASHTAG_RE = re.compile(
    r"(?<![A-Za-z0-9_])\$([A-Za-z][A-Za-z0-9]{0,5}(?:\.[A-Za-z]{1,3})?)(?![A-Za-z0-9_])"
)
_OL_TICKER_RE = re.compile(r"(?<![\w.])([A-Za-z0-9]{2,6}\.OL)(?![\w.])", re.IGNORECASE)
_CURRENCY_CODES = frozenset({"USD", "NOK", "EUR", "SEK", "DKK", "GBP", "CHF", "JPY", "CAD", "AUD"})

_AUTOMATED_SUMMARY_PATTERNS = (
    re.compile(r"\btop\s+(?:five|5)\s+today\b", re.IGNORECASE),
    re.compile(r"\bbottom\s+(?:five|5)\s+today\b", re.IGNORECASE),
    re.compile(r"\btop\s*5\b", re.IGNORECASE),
    re.compile(r"\bbottom\s*5\b", re.IGNORECASE),
    re.compile(r"\btopp\s*5\b", re.IGNORECASE),
    re.compile(r"\bbunn\s*5\b", re.IGNORECASE),
    re.compile(r"\bdagens\s+vinnere\b", re.IGNORECASE),
    re.compile(r"\bdagens\s+tapere\b", re.IGNORECASE),
    re.compile(r"\bdagens\s+topp\b", re.IGNORECASE),
    re.compile(r"\bdagens\s+bunn\b", re.IGNORECASE),
)

# Kuratert kjerne av Oslo-aliaser (samt dynamiske selskapsnavn fra names.json).
# Korte/tvetydige ord (FRO, VAR, SUB, HAV, KID, GOD, AUTO, LINK, LIFE, NEXT osv.)
# er bevisst utelatt uten $-prefiks eller .OL-suffiks.
_CURATED_OSLO_ALIASES: dict[str, str] = {
    "2020 Bulkers": "2020.OL",
    "Aker": "AKER.OL",
    "Aker BP": "AKRBP.OL",
    "Aker Solutions": "AKSO.OL",
    "Aker BioMarine": "AKBM.OL",
    "Akastor": "AKAST.OL",
    "Atea": "ATEA.OL",
    "AutoStore": "AUTO.OL",
    "Bakkafrost": "BAKKA.OL",
    "Borr Drilling": "BORR.OL",
    "Borregaard": "BRG.OL",
    "Bouvet": "BOUV.OL",
    "BW LPG": "BWLPG.OL",
    "CMB.TECH": "CMBTO.OL",
    "DFENS": "DFENS.OL",
    "DNB Bank": "DNB.OL",
    "DOF Group": "DOFG.OL",
    "Elkem": "ELK.OL",
    "Elopak": "ELO.OL",
    "Endur": "ENDUR.OL",
    "Endúr": "ENDUR.OL",
    "Entra": "ENTRA.OL",
    "Envipco": "ENVIP.OL",
    "Equinor": "EQNR.OL",
    "Europris": "EPR.OL",
    "Fjord Defence": "DFENS.OL",
    "Frontline": "FRO.OL",
    "Gjensidige": "GJF.OL",
    "Grieg Seafood": "GSF.OL",
    "Hafnia": "HAFNI.OL",
    "Hoegh Autoliners": "HAUTO.OL",
    "Höegh Autoliners": "HAUTO.OL",
    "Kitron": "KIT.OL",
    "Kongsberg Gruppen": "KOG.OL",
    "Lerøy Seafood": "LSG.OL",
    "Leroy Seafood": "LSG.OL",
    "Mowi": "MOWI.OL",
    "Norbit": "NORBT.OL",
    "Norsk Hydro": "NHY.OL",
    "Okeanis Eco Tankers": "OET.OL",
    "Orkla": "ORK.OL",
    "Protector Forsikring": "PROT.OL",
    "SalMar": "SALM.OL",
    "Storebrand": "STB.OL",
    "Subsea 7": "SUBC.OL",
    "Telenor": "TEL.OL",
    "Var Energi": "VAR.OL",
    "Vår Energi": "VAR.OL",
    "Yara": "YAR.OL",
    "Yara International": "YAR.OL",
}

_STOP_ALIASES = frozenset({
    "FRO", "VAR", "SUB", "HAV", "KID", "GOD", "MAS", "NEL", "AUTO",
    "LINK", "LIFE", "NEXT", "CODE", "CLOUD", "HUNT", "KING", "ARCH",
    "FLOW", "HERO", "GOOD", "BALT", "AQUA", "MULTI", "REACH",
})

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:ASA|AS|Ltd\.?|Limited|plc|Plc|N\.V\.|S\.A\.|AB|Corp\.?|Inc\.?|Group|Holding|Holdings)\b",
    re.IGNORECASE,
)

_OSLO_UNIVERSE_CACHE: frozenset[str] | None = None
_OSLO_ALIAS_PATTERNS_CACHE: list[tuple[re.Pattern[str], str]] | None = None


def load_profiles_config(path: Path = DEFAULT_CONFIG_PATH) -> dict:
    """Les låst profilkonfigurasjon fra JSON."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _clean_handle(handle: str | None) -> str:
    return (handle or "").strip().lstrip("@")


def parse_utc_timestamp(value: str | None) -> datetime | None:
    """Parse ISO-8601-tidspunkt til timezone-aware UTC datetime."""
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_oslo_universe() -> frozenset[str]:
    global _OSLO_UNIVERSE_CACHE
    if _OSLO_UNIVERSE_CACHE is not None:
        return _OSLO_UNIVERSE_CACHE
    tickers: set[str] = set()
    if OSLO_UNIVERSE_PATH.exists():
        for line in OSLO_UNIVERSE_PATH.read_text(encoding="utf-8").splitlines():
            t = line.strip().upper()
            if t and not t.startswith("#") and t.endswith(".OL"):
                tickers.add(t)
    if NAMES_JSON_PATH.exists():
        try:
            data = json.loads(NAMES_JSON_PATH.read_text(encoding="utf-8")).get("names") or {}
            for k in data:
                ku = str(k).strip().upper()
                if ku.endswith(".OL"):
                    tickers.add(ku)
        except Exception:
            pass
    _OSLO_UNIVERSE_CACHE = frozenset(tickers)
    return _OSLO_UNIVERSE_CACHE


def _build_oslo_alias_patterns() -> list[tuple[re.Pattern[str], str]]:
    global _OSLO_ALIAS_PATTERNS_CACHE
    if _OSLO_ALIAS_PATTERNS_CACHE is not None:
        return _OSLO_ALIAS_PATTERNS_CACHE

    aliases: dict[str, str] = {}

    # 1) Dynamiske Oslo-selskapsnavn fra signaltool/names.json
    if NAMES_JSON_PATH.exists():
        try:
            data = json.loads(NAMES_JSON_PATH.read_text(encoding="utf-8")).get("names") or {}
            for ticker, meta in data.items():
                tu = str(ticker).strip().upper()
                if not tu.endswith(".OL"):
                    continue
                full_name = str((meta or {}).get("name") or "").strip()
                if not full_name:
                    continue
                short_name = re.sub(r"\s+", " ", _LEGAL_SUFFIX_RE.sub("", full_name)).strip(" ,.-")
                for candidate in (full_name, short_name):
                    if len(candidate) >= 4 and candidate.upper() not in _STOP_ALIASES:
                        aliases.setdefault(candidate, tu)
        except Exception:
            pass

    # 2) Kuraterte aliaser har forrang
    for alias, ticker in _CURATED_OSLO_ALIASES.items():
        aliases[alias] = ticker

    # Sorter lengste alias først for å unngå at «Aker» matcher før «Aker BP»
    ordered = sorted(aliases.items(), key=lambda kv: (-len(kv[0]), kv[0].lower()))
    compiled: list[tuple[re.Pattern[str], str]] = []
    for alias, ticker in ordered:
        pat = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE)
        compiled.append((pat, ticker))

    _OSLO_ALIAS_PATTERNS_CACHE = compiled
    return _OSLO_ALIAS_PATTERNS_CACHE


def is_retweet_or_reply(post: dict, text: str) -> bool:
    """True hvis posten er retweet eller svar."""
    if post.get("is_retweet") or post.get("is_reply"):
        return True
    stripped = (text or "").lstrip()
    if not stripped:
        return False
    if stripped.startswith("@"):
        return True
    if re.match(r"^RT\s+@", stripped, re.IGNORECASE):
        return True
    return False


def is_automated_summary(text: str, handle: str = "") -> bool:
    """True for automatiserte daglige topp-5/bunn-5-lister (særlig @aksjefokus)."""
    t = text or ""
    return any(pat.search(t) for pat in _AUTOMATED_SUMMARY_PATTERNS)


def normalize_direction(raw: str | None) -> str | None:
    """Godtar kun eksplisitt 'positiv' eller 'negativ'. Nøytral/tom gir None."""
    val = (raw or "").strip().lower()
    if val in ("positiv", "negativ"):
        return val
    return None


def extract_tickers(text: str) -> list[str]:
    """Ekstraher unike tickere fra posttekst ($TICKER, verifiserte .OL og Oslo-aliaser)."""
    if not text:
        return []

    found: list[str] = []
    seen: set[str] = set()
    oslo_universe = _load_oslo_universe()

    def _add(tk: str) -> None:
        t = tk.strip().upper()
        if t and t not in seen:
            seen.add(t)
            found.append(t)

    # 1) Eksplisitte $TICKER
    for m in _CASHTAG_RE.finditer(text):
        tk = m.group(1).upper()
        if tk in _CURRENCY_CODES:
            continue
        _add(tk)

    # 2) Verifiserte .OL-tickere direkte i teksten
    for m in _OL_TICKER_RE.finditer(text):
        tk = m.group(1).upper()
        if tk in oslo_universe:
            _add(tk)

    # 3) Oslo-aliaser med ordgrense og span-maskering (lengste først)
    masked = text
    for pat, ticker in _build_oslo_alias_patterns():
        matches = list(pat.finditer(masked))
        if matches:
            _add(ticker)
            chars = list(masked)
            for m in matches:
                for i in range(m.start(), m.end()):
                    chars[i] = " "
            masked = "".join(chars)

    # Hvis både bare symbol (f.eks. DFENS) og DFENS.OL finnes, behold .OL-varianten
    ol_bases = {t[:-3] for t in found if t.endswith(".OL")}
    cleaned: list[str] = []
    for t in found:
        if not t.endswith(".OL") and t in ol_bases:
            continue
        cleaned.append(t)
    return cleaned


def _extract_text(post: dict) -> str:
    note_tweet = post.get("note_tweet")
    if isinstance(note_tweet, dict) and note_tweet.get("text"):
        return str(note_tweet["text"])
    return str(post.get("text") or post.get("full_text") or "")


def _make_snippet(text: str) -> str:
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if len(compact) <= SNIPPET_MAX_LEN:
        return compact
    return compact[: SNIPPET_MAX_LEN - 1].rstrip() + "…"


def _bench_for_ticker(ticker: str) -> str:
    return "OSEBX.OL" if ticker.upper().endswith(".OL") else "SPY"


def _read_existing_rows(log_path: Path) -> list[dict[str, str]]:
    if not log_path.exists():
        return []
    with log_path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write_rows(log_path: Path, rows: list[dict[str, str]]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in CSV_COLUMNS})


def ingest_posts(
    posts: list[dict],
    log_path: Path = DEFAULT_LOG_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Filtrer, dedupliser og logg nye X-omtaler til CSV."""
    cfg = load_profiles_config(config_path)
    start_dt = parse_utc_timestamp(cfg.get("start_date_utc"))
    if start_dt is None:
        raise ValueError("Manglende eller ugyldig start_date_utc i x_forum_profiles.json")

    platform = str(cfg.get("platform") or "X")
    allowed_handles: dict[str, str] = {
        _clean_handle(p["handle"]).lower(): _clean_handle(p["handle"])
        for p in cfg.get("profiles", [])
        if p.get("handle")
    }

    existing_rows = _read_existing_rows(log_path)
    seen_post_ticker: set[tuple[str, str]] = {
        (str(r.get("post_id", "")), str(r.get("ticker", "")).upper())
        for r in existing_rows
    }

    # Aktive/tellende tidspunkter per (handle_lower, ticker_upper) for 20d-vindu (~28 kalenderdager)
    active_times: dict[tuple[str, str], list[datetime]] = {}
    for r in existing_rows:
        if (r.get("status") or "").strip().lower() == "dedup_20d":
            continue
        dt = parse_utc_timestamp(r.get("posted_at"))
        if dt is None:
            continue
        key = (_clean_handle(r.get("handle")).lower(), str(r.get("ticker", "")).upper())
        active_times.setdefault(key, []).append(dt)

    logged_at_str = _format_utc(now_utc or datetime.now(timezone.utc))
    counts = {
        "added": 0,
        "skipped_old": 0,
        "skipped_dedup": 0,
        "skipped_filter": 0,
    }

    new_rows: list[dict[str, str]] = []
    window_seconds = DEDUP_WINDOW_DAYS * 86400

    for post in posts:
        if not isinstance(post, dict):
            counts["skipped_filter"] += 1
            continue

        raw_handle = _clean_handle(post.get("handle"))
        canonical_handle = allowed_handles.get(raw_handle.lower())
        if not canonical_handle:
            counts["skipped_filter"] += 1
            continue

        posted_dt = parse_utc_timestamp(post.get("created_at") or post.get("posted_at"))
        if posted_dt is None:
            counts["skipped_filter"] += 1
            continue
        if posted_dt < start_dt:
            counts["skipped_old"] += 1
            continue

        text = _extract_text(post)
        if is_retweet_or_reply(post, text):
            counts["skipped_filter"] += 1
            continue
        if is_automated_summary(text, canonical_handle):
            counts["skipped_filter"] += 1
            continue

        direction = normalize_direction(post.get("direction"))
        if direction is None:
            counts["skipped_filter"] += 1
            continue

        tickers = extract_tickers(text)
        if not tickers:
            counts["skipped_filter"] += 1
            continue

        post_id = str(post.get("post_id") or "").strip()
        if not post_id:
            counts["skipped_filter"] += 1
            continue

        post_url = str(post.get("url") or post.get("post_url") or "").strip()
        snippet = _make_snippet(text)
        posted_at_str = _format_utc(posted_dt)

        for ticker in tickers:
            pt_key = (post_id, ticker)
            if pt_key in seen_post_ticker:
                counts["skipped_dedup"] += 1
                continue

            ht_key = (canonical_handle.lower(), ticker)
            prev_dts = active_times.get(ht_key, [])
            in_window = any(abs((posted_dt - prev).total_seconds()) < window_seconds for prev in prev_dts)

            status = "dedup_20d" if in_window else "open"
            row = {
                "post_id": post_id,
                "logged_at": logged_at_str,
                "posted_at": posted_at_str,
                "handle": canonical_handle,
                "platform": platform,
                "ticker": ticker,
                "direction": direction,
                "post_url": post_url,
                "snippet": snippet,
                "t1_date": "",
                "t1_close": "",
                "t20_date": "",
                "t20_close": "",
                "bench_ticker": _bench_for_ticker(ticker),
                "bench_t1": "",
                "bench_t20": "",
                "excess_20d": "",
                "hit_20d": "",
                "status": status,
            }
            new_rows.append(row)
            seen_post_ticker.add(pt_key)
            if status == "dedup_20d":
                counts["skipped_dedup"] += 1
            else:
                active_times.setdefault(ht_key, []).append(posted_dt)
                counts["added"] += 1

    if new_rows or not log_path.exists():
        _write_rows(log_path, existing_rows + new_rows)

    return counts


def _is_truthy_hit(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    s = str(value or "").strip().lower()
    return s in ("1", "true", "yes", "ja")


def summarize_profile(rows: Iterable[dict], handle: str) -> dict:
    """Oppsummer lukkede 20d-omtaler for én profil etter AnalBots krav.

    Skjuler treffrate og meravkastning til minst n >= 20 lukkede 20d-omtaler
    fordelt på minst 10 unike tickere.
    """
    target = _clean_handle(handle).lower()
    closed: list[dict] = []
    for r in rows:
        if _clean_handle(r.get("handle")).lower() != target:
            continue
        if str(r.get("status") or "").strip().lower() != "closed":
            continue
        closed.append(r)

    n = len(closed)
    unique_tickers = len({str(r.get("ticker") or "").strip().upper() for r in closed if r.get("ticker")})

    if n < MIN_CLOSED_N or unique_tickers < MIN_UNIQUE_TICKERS:
        return {
            "handle": _clean_handle(handle),
            "n": n,
            "unique_tickers": unique_tickers,
            "hit_rate": None,
            "avg_excess_20d": None,
            "label": "For lav n",
            "meets_threshold": False,
        }

    hits = sum(1 for r in closed if _is_truthy_hit(r.get("hit_20d")))
    excess_vals: list[float] = []
    for r in closed:
        raw_ex = r.get("excess_20d")
        if raw_ex is not None and str(raw_ex).strip() != "":
            try:
                excess_vals.append(float(raw_ex))
            except (TypeError, ValueError):
                pass

    avg_excess = round(sum(excess_vals) / len(excess_vals), 6) if excess_vals else 0.0
    hit_rate = round(hits / n, 4)

    return {
        "handle": _clean_handle(handle),
        "n": n,
        "unique_tickers": unique_tickers,
        "hit_rate": hit_rate,
        "avg_excess_20d": avg_excess,
        "label": "OK",
        "meets_threshold": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fremover-logger for låste offentlige X-finansprofiler (Fase 3)."
    )
    parser.add_argument(
        "--input",
        default="-",
        help="Sti til JSON-fil med X-poster, eller '-' for stdin (standard: stdin).",
    )
    parser.add_argument(
        "--log",
        default=str(DEFAULT_LOG_PATH),
        help="Sti til CSV-loggfil (standard: logs/x_forum_mentions.csv).",
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        help="Sti til låst profilkonfig (standard: config/x_forum_profiles.json).",
    )
    args = parser.parse_args(argv)

    if args.input == "-":
        raw_json = sys.stdin.read()
    else:
        raw_json = Path(args.input).read_text(encoding="utf-8")

    posts = json.loads(raw_json) if raw_json.strip() else []
    if not isinstance(posts, list):
        raise ValueError("Input må være et JSON-array av poster.")

    summary = ingest_posts(
        posts=posts,
        log_path=Path(args.log),
        config_path=Path(args.config),
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
