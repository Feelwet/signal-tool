"""Ekte data for utgåtte kandidater («Ute nå»): ferske Yahoo-nøkkeltall (parallelt med 7d disk-cache),
siste kjente risikonivå fra logs/risk_levels.csv og historiske signaler/flagg fra logs/categories.csv.
Aldri diktet opp data; manglende felt forblir None / «–».
"""
from __future__ import annotations

import csv
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from html import escape as E
from pathlib import Path

from .config import CACHE, LOGS
from .decision import INFO_KEYS

log = logging.getLogger(__name__)

CACHE_FILE = CACHE / "exited_info.json"
DEFAULT_MAX_AGE_DAYS = 7

CAT_NO = {"buy": "Kjøp", "hold": "Hold", "watch": "Følg"}
TYPE_NO = {
    "ose_contract": "Kontrakter (Newsweb)",
    "ose_contracts": "Kontrakter (Newsweb)",
    "ose_insider": "Innsidemeldinger (Newsweb)",
    "ose_insider_notices": "Innsidemeldinger (Newsweb)",
    "pead": "Sterk kvartalsrapport",
    "theme_market": "Tema-oppmerksomhet",
    "theme_attention": "Tema-oppmerksomhet",
    "gov_contract": "Offentlig kontrakt (USA)",
    "federal_award": "Offentlig kontrakt (USA)",
    "dod_contract": "DoD-kontrakt",
    "insider_cluster": "Innsidekjøp (USA)",
    "congress_buys": "Kongresskjøp",
    "tema_kat": "Tema-katalysator",
    "unusual_volume": "Uvanlig volum",
    "price_move": "Uvanlig kursbevegelse",
    "reddit_mentions": "Reddit-omtale",
}
FLAG_NO = {
    "crash": "Kraftig kursfall",
    "illiquid": "Lav omsetning",
    "weak_px": "Svak kursutvikling",
    "penny": "Lav aksjekurs",
    "neg_ebit": "Negativt driftsresultat",
    "high_vol": "Høy kurssvingning",
    "placement": "Emisjon",
    "december": "Desembereffekt",
}


def _dmy(d: str | None) -> str:
    s = str(d or "")[:10]
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if len(s) == 10 else "–"


def _is_fresh(info_date: str | None, today: date, max_age_days: int) -> bool:
    if not info_date or len(info_date) < 10:
        return False
    try:
        return (today - date.fromisoformat(info_date[:10])).days <= max_age_days
    except ValueError:
        return False


def _next_earnings_from_info(inf: dict, today: date) -> str | None:
    for k in ("earningsTimestampStart", "earningsTimestamp"):
        ts = inf.get(k)
        if ts is None:
            continue
        try:
            d = datetime.fromtimestamp(float(ts), tz=timezone.utc).date()
            if d >= today:
                return d.isoformat()
        except (TypeError, ValueError, OSError):
            continue
    return None


_MEM: dict[str, dict[str, dict]] = {}   # prosess-cache per cache_path for deterministiske gjentatte bygg


def _fetch_one(ticker: str, today: date) -> tuple[str, dict, bool]:
    """Returner (ticker, record, persist_to_disk). Transiente feil (401/429) lagres bare i _MEM, ikke på disk."""
    try:
        import yfinance as yf
        inf = yf.Ticker(ticker).info or {}
        if not any(inf.get(k) is not None for k in ("sector", "marketCap", "trailingPE", "quoteType", "sharesOutstanding")):
            return ticker, {"_miss": True, "info_date": today.isoformat()}, True
        out = {k: inf.get(k) for k in INFO_KEYS if inf.get(k) is not None}
        if inf.get("averageVolume") is not None:
            out["avg_volume"] = inf.get("averageVolume")
        if inf.get("marketCap") is not None:
            out["market_cap"] = inf.get("marketCap")
        ne = _next_earnings_from_info(inf, today)
        if ne:
            out["next_earnings"] = ne
        out["info_date"] = today.isoformat()
        return ticker, out, True
    except Exception as ex:
        msg = str(ex)
        transient = any(k in msg for k in ("401", "429", "Crumb", "Rate limit", "Too Many Requests", "timed out"))
        log.debug("exited_data info %s: %s", ticker, ex)
        return ticker, {"_miss": True, "info_date": today.isoformat()}, (not transient)


def fetch_info(
    tickers: list[str],
    *,
    cache_path: Path | None = None,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
    max_workers: int = 4,
    today: date | None = None,
) -> dict[str, dict]:
    """Hent Yahoo-nøkkeltall for utgåtte tickere med disk-cache (7d TTL) + prosess-minnecache."""
    want = sorted(set(tickers or ()))
    if not want:
        return {}
    ref_day = today or date.today()
    cpath = Path(cache_path or CACHE_FILE)
    mem_key = str(cpath.resolve())
    mem = _MEM.setdefault(mem_key, {})

    disk: dict[str, dict] = {}
    if cpath.exists():
        try:
            raw = json.loads(cpath.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                disk = raw
        except Exception:
            disk = {}

    for t, rec in disk.items():
        if t not in mem and isinstance(rec, dict) and _is_fresh(rec.get("info_date"), ref_day, max_age_days):
            mem[t] = rec

    todo = [t for t in want if not _is_fresh((mem.get(t) or {}).get("info_date"), ref_day, max_age_days)]
    if todo:
        dirty = False
        try:
            # Varm opp yfinance-crumb med første ticker før parallell henting (unngår 401 Invalid Crumb)
            t0, rec0, save0 = _fetch_one(todo[0], ref_day)
            mem[t0] = rec0
            if save0:
                disk[t0] = rec0
                dirty = True
            rest = todo[1:]
            if rest:
                with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(rest)))) as pool:
                    for t, rec, save in pool.map(lambda tk: _fetch_one(tk, ref_day), rest):
                        mem[t] = rec
                        if save:
                            disk[t] = rec
                            dirty = True
            if dirty:
                cpath.parent.mkdir(parents=True, exist_ok=True)
                cpath.write_text(json.dumps(disk, ensure_ascii=False), encoding="utf-8")
        except Exception as ex:
            log.warning("exited_data fetch_info: %s", ex)

    return {
        t: dict(mem[t])
        for t in want
        if isinstance(mem.get(t), dict) and not mem[t].get("_miss")
    }


def load_latest_risk(logs_dir: Path | None = None) -> dict[str, dict]:
    """Siste ikke-erstattede risikonivå per ticker fra logs/risk_levels.csv."""
    p = Path(logs_dir or LOGS) / "risk_levels.csv"
    if not p.exists():
        return {}
    out: dict[str, dict] = {}
    try:
        with p.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if (r.get("erstattet") or "").strip() == "1":
                    continue
                t = (r.get("ticker") or "").strip()
                d = (r.get("date") or "").strip()[:10]
                lv = (r.get("level") or "").strip()
                if not t or not d or not lv:
                    continue
                prev = out.get(t)
                if prev is None or d >= prev["date"]:
                    try:
                        iu = int(r.get("in_universe") or 0) == 1
                    except ValueError:
                        iu = False
                    try:
                        comp = float(r["comp"]) if r.get("comp") not in (None, "") else None
                    except ValueError:
                        comp = None
                    out[t] = {
                        "date": d,
                        "market": (r.get("market") or "").strip(),
                        "comp": comp,
                        "level": lv,
                        "in_universe": iu,
                    }
    except Exception:
        return {}
    return out


def _split_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    out = []
    for part in str(raw).replace(";", "|").split("|"):
        s = part.strip()
        if s and s not in out:
            out.append(s)
    return out


def load_signal_history(logs_dir: Path | None = None, *, limit: int = 8) -> dict[str, list[dict]]:
    """Historiske signaler og flagg per ticker fra logs/categories.csv (nyeste først, uten duplikat-dager)."""
    p = Path(logs_dir or LOGS) / "categories.csv"
    if not p.exists():
        return {}
    by_t: dict[str, list[dict]] = {}
    try:
        with p.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cat = (r.get("category") or "").strip()
                if not cat or cat == "tema":
                    continue
                t = (r.get("ticker") or "").strip()
                d = (r.get("date") or "").strip()[:10]
                if not t or not d:
                    continue
                types = [TYPE_NO.get(x, x.replace("_", " ")) for x in _split_tokens(r.get("types"))]
                flags = [FLAG_NO.get(x, x.replace("_", " ")) for x in _split_tokens(r.get("flags"))]
                if not types and not flags:
                    continue
                sc = None
                try:
                    if r.get("score") not in (None, ""):
                        sc = float(r["score"])
                except ValueError:
                    sc = None
                by_t.setdefault(t, []).append({
                    "date": d,
                    "category": CAT_NO.get(cat, cat),
                    "score": sc,
                    "types": types,
                    "flags": flags,
                })
    except Exception:
        return {}

    out: dict[str, list[dict]] = {}
    for t, rows in by_t.items():
        rows.sort(key=lambda x: x["date"], reverse=True)
        dedup: list[dict] = []
        seen_sig: set[tuple] = set()
        for row in rows:
            sig = (row["category"], tuple(row["types"]), tuple(row["flags"]))
            if sig in seen_sig and len(dedup) >= 3:
                continue
            seen_sig.add(sig)
            dedup.append(row)
            if len(dedup) >= limit:
                break
        if dedup:
            out[t] = dedup
    return out


def signal_history_html(rows: list[dict]) -> str:
    """HTML-kort med historiske signaler/flagg for en utgått ticker (ren norsk, ingen intern sjargong)."""
    if not rows:
        return ""
    trs = []
    for r in rows:
        sc = "–" if r.get("score") is None else f"{r['score']:.1f}".replace(".", ",").replace("-", "−")
        sig_txt = ", ".join(r.get("types") or []) or "–"
        flg_txt = ", ".join(r.get("flags") or []) or "–"
        trs.append(
            f'<tr><td>{E(_dmy(r.get("date")))}</td><td>{E(r.get("category") or "–")}</td>'
            f'<td>{E(sc)}</td><td>{E(sig_txt)}</td><td>{E(flg_txt)}</td></tr>'
        )
    return (
        '<div class="card tw"><h2 style="margin-top:0">Historiske signaler på kandidatlista</h2>'
        '<p class="mut" style="margin-top:0">Loggede signaltyper og risikomerknader fra tidligere dager på kandidatlista.</p>'
        '<table><tr><th>Dato</th><th>Kategori</th><th>Score</th><th>Signaler</th><th>Merknader</th></tr>'
        + "".join(trs)
        + '</table></div>'
    )
