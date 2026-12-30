"""Sanity check of the built site before deploy (python -m signaltool check-site). Exit code 1 = do NOT deploy; the previous
GitHub Pages version stays live. Checks only structure (files, sizes, key sections), never content quality."""
from __future__ import annotations
import json
from pathlib import Path

MIN_INDEX, MAX_INDEX = 8_000, 15_000_000      # bytes (ny kompakt forside ~15 kB)
REQUIRED = {
    "index.html": ["<nav", "Oversikt", "Toppkandidater i dag", "Kandidater", "portefolje.html", "tickere.html"],
    "trender.html": ["Eksponert for trenden (ikke testet for avkastning)", "Ikke testet for tidlighet", "Mangelstatus: Mangler data"],
    "metode.html": ['id="datakvalitet"', 'id="kontroll"', "Kildestatus ved siste kjøring", 'id="aerlig"', "Ærlig status"],
    "kilder.html": ["metode.html"],
    "tickere.html": ["Tickere"],
    "temaer.html": ["Temaer", "Temascore"],
    "oslo.html": ["Oslo Børs"],
    "makro.html": [], "kalender.html": [], "style.css": [],
    "nyheter.html": ["Nyheter", "Børsmeldinger", "raw.githubusercontent.com/Feelwet/signal-tool/master/logs/nyheter.json"],
}


def _snap_path(snap: Path | None) -> Path:
    """Snapshotet bygget kom fra (data/snapshots/latest.json). site/data.json publiseres ikke lenger (AnalBot 28.11)."""
    if snap is not None:
        return Path(snap)
    from .config import ROOT
    return ROOT / "data" / "snapshots" / "latest.json"


def check(site: Path, snap: Path | None = None) -> list[str]:
    problems = []
    idx = site / "index.html"
    if not idx.exists():
        return [f"{idx} mangler"]
    n = idx.stat().st_size
    if not MIN_INDEX <= n <= MAX_INDEX:
        problems.append(f"index.html har urimelig størrelse ({n} byte, forventet {MIN_INDEX}–{MAX_INDEX})")
    for f, needles in REQUIRED.items():
        p = site / f
        if not p.exists():
            problems.append(f"{f} mangler")
            continue
        txt = p.read_text(errors="replace")
        problems += [f"{f}: mangler «{x}»" for x in needles if x not in txt]
    try:
        d = json.loads(_snap_path(snap).read_text())
        if not d.get("date") or not d.get("themes"):
            problems.append("snapshot mangler dato eller temaer")
    except (OSError, ValueError) as ex:
        problems.append(f"snapshot uleselig: {ex}")
    try:
        from .theme_maps import MAPS
        problems += [f"tema/{M['file']}.html mangler" for M in MAPS.values() if not (site / "tema" / f"{M['file']}.html").exists()]
    except Exception as ex:   # the check itself must not crash on an import problem
        problems.append(f"temakart-sjekk feilet: {ex}")
    if not list((site / "ticker").glob("*.html")):
        problems.append("ingen ticker-sider")
    try:
        from .config import LOGS
        problems += log_page_problems(site, LOGS / "categories.csv", snap)
    except Exception as ex:
        problems.append(f"loggsjekk feilet: {ex}")
    return problems


def log_page_problems(site: Path, log: Path, snap: Path | None = None) -> list[str]:
    """Hver ticker i fremoverloggen for siste dato (alle kategorier) skal ha ticker/<slug>.html. Sider for tickere som ikke er
    i dagens logg er bare lov for kandidater som bevisst ikke logges (ETF-er o.l., categories.loggable) – ellers feil."""
    import csv
    from .site import slug
    if not log.exists():
        return []
    rows = [r for r in csv.DictReader(log.open(newline="")) if r.get("date")]
    if not rows:
        return []
    last = max(r["date"] for r in rows)
    today = {r["ticker"] for r in rows if r["date"] == last}
    pages = {p.stem for p in (site / "ticker").glob("*.html")}
    out = [f"ticker/{slug(t)}.html mangler (i loggen {last})" for t in sorted(today) if slug(t) not in pages]
    try:
        dj = json.loads(_snap_path(snap).read_text())
    except (OSError, ValueError):
        dj = {}
    if str(dj.get("date")) != last:
        return []   # reserve-bygg fra eldre snapshot: sjekken gjelder bare når siden og loggen er fra samme kjøring
    snap = {e["ticker"]: e for e in dj.get("tickers", [])}
    from .categories import loggable
    from .paperbook_history import all_traded_tickers
    allowed = ({slug(t) for t, e in snap.items() if not loggable(t, (e.get("decision") or {}).get("quoteType"))}
               | {slug(t) for t in all_traded_tickers(log.parent)}
               | {slug(r["ticker"]) for r in rows if (r.get("category") or "").strip() != "tema"})
    out += [f"ticker/{p}.html finnes, men tickeren er ikke i loggen {last}" for p in sorted(pages - {slug(t) for t in today} - allowed)]
    return out


def snapshot_context(snap: Path | None = None) -> str:
    """Tilleggsopplysning til feilmeldingen. Endrer ikke hvilke avvik som stopper deploy."""
    try:
        d = json.loads(_snap_path(snap).read_text())
        gen = d.get("generated")
    except Exception:
        gen = None
    return f"snapshot generated={gen or 'ukjent'}"


def flyt_warnings(site: Path, root: Path | None = None, logs: Path | None = None) -> list[str]:
    """AnalBot 30.12: ikke-blokkerende kontroll av live Flyt-graf mot dagens rangerte liste og bygde tickersider."""
    import csv
    import re
    from urllib.parse import unquote
    from .config import ROOT, LOGS
    from .flyt_schema import ticker_of, ticker_har_publisert_flyt, published_only
    from .site import slug

    root = Path(root) if root is not None else ROOT
    logs = Path(logs) if logs is not None else LOGS

    def lst(d, key):
        d = d.get(key) if isinstance(d, dict) else d
        if not isinstance(d, list):
            raise ValueError(f"Flyt-data mangler lista {key}")
        return d

    n = lst(json.loads((root / "flyt" / "noder.json").read_text(encoding="utf-8")), "noder")
    k = lst(json.loads((root / "flyt" / "kanter.json").read_text(encoding="utf-8")), "kanter")
    with (logs / "list_members.csv").open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("date") and r.get("ticker")]
    last = max((r["date"] for r in rows), default="")
    uni = {r["ticker"] for r in rows if r["date"] == last}
    out = []
    if not uni:
        out.append("den rangerte lista i logs/list_members.csv er tom")

    nodes = [x for x in n if isinstance(x, dict)]
    graph = {ticker_of(x) for x in nodes if x.get("type") in ("ticker", "selskap") or x.get("ticker")} - {None, ""}
    published = {t for t in graph if ticker_har_publisert_flyt(t, nodes, k)}
    linked = uni & published
    if not linked:
        out.append(f"ingen rangert ticker har publisert selskapskant ({len(uni)} rangerte per {last or 'ukjent dato'})")

    outside = sorted(published - uni)
    if outside:
        out.append(f"{len(outside)} av {len(published)} selskaper med publisert selskapskant er ikke i den rangerte lista: {', '.join(outside)}")
    # Grafen dekker bare selskaper med Flyt-data; at en rangert ticker mangler der er normalt.

    ids = {x.get("id") for x in nodes}
    dangling = [e for e in published_only(k) if e.get("fra") not in ids or e.get("til") not in ids]
    if dangling:
        out.append(f"{len(dangling)} publiserte Flyt-kanter peker til noder som mangler i grafen")

    try:
        d = json.loads(_snap_path(None).read_text()) if root == ROOT else json.loads((root / "data" / "snapshots" / "latest.json").read_text())
        snap_date = str(d.get("date") or "")
        if snap_date and last and snap_date != last:
            out.append(f"den rangerte lista er fra {last}, men snapshotet er fra {snap_date}")
    except (OSError, ValueError, AttributeError):
        pass   # selve check() melder uleselig snapshot

    bad = []
    for p in sorted((Path(site) / "ticker").glob("*.html")):
        text = p.read_text(encoding="utf-8", errors="replace")
        found = set()
        for block in re.findall(r'<p class="flyt-jump">(.*?)</p>', text, flags=re.S):
            found.update(unquote(m) for m in re.findall(r'flyt[.]html[?]fokus=([^"&<>]+)', block))
        expected = {t for t in linked if slug(t) == p.stem}
        if found != expected:
            bad.append(p.stem)
    page_names = {p.stem for p in (Path(site) / "ticker").glob("*.html")}
    bad += [slug(t) for t in sorted(linked) if slug(t) not in page_names]
    if bad:
        bad = sorted(set(bad))
        out.append(f"Flyt-lenker på {len(bad)} tickersider stemmer ikke med grafen og den rangerte lista: {', '.join(bad[:20])}")
    result = FlytWarnings(out)
    result.count = len(linked)
    return result


class FlytWarnings(list):
    count = 0


FLYT_HEADER = "key,count,checked_at"


def parse_flyt_state(text: str):
    """(checked_at, count) eller None hvis lagret tilstand mangler eller er ugyldig."""
    try:
        import csv
        import io
        from datetime import datetime
        rows = list(csv.DictReader(io.StringIO(text)))
        if len(rows) != 1 or rows[0].get("key") != "flyt":
            return None
        count = int(rows[0]["count"])
        at = datetime.fromisoformat(rows[0]["checked_at"])
        if count < 0 or at.tzinfo is None:
            return None
        return at, count
    except Exception:
        return None


def flyt_state_files() -> tuple[Path, Path]:
    from .config import LOGS, ROOT
    return LOGS / "flyt_varsel.csv", ROOT / ".flyt-varsel-cache" / "flyt_varsel.csv"


def run_flyt_warnings(site: Path, paths=None, persist: bool = False, now=None) -> list[str]:
    """Varsle bare når antallet er endret siden forrige kjøring eller er 0."""
    warnings = flyt_warnings(site)
    if paths is None:
        paths = flyt_state_files()
    count = warnings.count
    previous = None
    states = []
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            text = ""
        state = parse_flyt_state(text)
        states.append(state)
        if state is not None and (previous is None or state[0] > previous[0]):
            previous = state

    changed = previous is not None and previous[1] != count
    out = []
    if changed or count == 0:
        if changed:
            out.append(f"antall rangerte selskaper med publisert selskapskant er endret fra {previous[1]} til {count}")
        out.extend(warnings)

    if persist:
        from datetime import datetime, timezone, timedelta
        try:
            if changed or previous is None:
                at = now or datetime.now(timezone.utc)
                if previous is not None and at <= previous[0]:
                    at = previous[0] + timedelta(microseconds=1)
                current = (at, count)
            else:
                current = previous
            text = f"{FLYT_HEADER}\nflyt,{current[1]},{current[0].isoformat()}\n"
            for path, state in zip(paths, states):
                if state == current:
                    continue
                try:
                    path = Path(path)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_name(path.name + ".tmp")
                    tmp.write_text(text, encoding="utf-8")
                    tmp.replace(path)
                except Exception as ex:
                    out.append(f"kunne ikke lagre forrige Flyt-antall i {path.name} ({type(ex).__name__}: {ex})")
        except Exception as ex:
            out.append(f"kunne ikke lagre forrige Flyt-antall ({type(ex).__name__}: {ex})")
    return out


def print_flyt_warnings(site: Path) -> None:
    """Printer bare advarsler. Ingen feil her skal stoppe check-site."""
    try:
        import os
        persist = os.environ.get("SIGNAL_FLYT_PERSIST") == "1"
        for w in run_flyt_warnings(site, persist=persist):
            w = str(w).replace("%", "%25").replace(chr(13), " ").replace(chr(10), " ")
            print(f"::warning::site check flyt: {w}")
    except Exception as ex:
        try:
            msg = f"{type(ex).__name__}: {ex}".replace("%", "%25").replace(chr(13), " ").replace(chr(10), " ")
            print(f"::warning::site check flyt: kunne ikke sammenligne Flyt-grafen og den rangerte lista ({msg})")
        except Exception:
            pass
