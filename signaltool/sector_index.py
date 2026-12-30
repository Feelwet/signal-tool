"""Indeks-blokk på sektorkortene (sektorer.html), 14.12.2026.

UxBot-oppsett + AnalBot-låste ETF-er: USA Energi XLE, Materialer XLB, Industri XLI, Bank KBE, Forsvar ITA (alle «(ETF)»).
Shipping og Sjømat USA: «–». Norge: «–» på alle 7 (ingen norsk sektorindeks tilgjengelig ennå; OSESX ikke avklart PI/GI).
Sektor med < 5 Oslo-selskaper (sectors.SECTORS[...]["tickers"]): bare USA-raden.

Data: Yahoo daglig Close (auto_adjust=False, IKKE Adj Close), bare lukkede barer (stengetid + 30 min, closedbars).
Perioder = kursgrafens vinduer (pricechart.PERIODS): 1M = siste 22 sluttkurser, 1Å = siste 252; endring = siste / første i vinduet.
Cache: signaltool/sector_index_closes.json (offentlige ETF-kurser). Hentes på nytt ved bygg når cachen er eldre enn REFRESH_H timer.
Mangler data: «–» (aldri oppdiktede tall).
"""
from __future__ import annotations
import html
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

CACHE = Path(__file__).with_name("sector_index_closes.json")
ETF = {"energi": "XLE", "materialer": "XLB", "industri": "XLI", "bank": "KBE", "forsvar": "ITA"}   # AnalBot låst 14.12
SHORT = {"energi": "Energi", "sjomat": "Sjømat", "shipping": "Shipping", "forsvar": "Forsvar", "bank": "Bank",
         "industri": "Industri", "materialer": "Materialer"}
N_1M, N_1A = 22, 252          # pricechart.PERIODS
MIN_OSLO = 5
HIDE_NO_FEW = False   # True: skjul Norge-raden når sektoren har < MIN_OSLO Oslo-selskaper (UxBot/AnalBot 14.12)
REFRESH_H = 6
NO_TITLE = "ingen norsk sektorindeks tilgjengelig ennå"
PX_TITLE = "kurs, uten utbytte"


def _E(x):
    return html.escape("" if x is None else str(x), quote=True)


def fetch(now: datetime | None = None) -> dict | None:
    """Henter daglige Close for ETF-ene. Returnerer cache-dokument eller None ved feil."""
    now = now or datetime.now(timezone.utc)
    try:
        import yfinance as yf
        syms = sorted(set(ETF.values()))
        d = yf.download(syms, period="2y", auto_adjust=False, progress=False, group_by="column")["Close"]
        out = {}
        for t in syms:
            if t not in d.columns:
                continue
            s = d[t].dropna()
            if len(s):
                out[t] = [[str(k.date()), round(float(v), 4)] for k, v in s.items()]
        if not out:
            return None
        return {"source": "Yahoo Finance via yfinance", "field": "Close", "auto_adjust": False,
                "fetched": now.astimezone(timezone.utc).isoformat(timespec="seconds"), "closes": out}
    except Exception:
        return None


def _cache_path(path: Path | None = None) -> Path:
    """Eksplisitt sti > SECTOR_INDEX_CACHE > CACHE."""
    if path is not None:
        return Path(path)
    env = os.environ.get("SECTOR_INDEX_CACHE")
    return Path(env) if env else CACHE


def _write_cache(path: Path, doc: dict) -> None:
    """Skriv hele cachen til en midlertidig fil i samme katalog og bytt atomisk (parallelle bygg leser aldri halvskrevet JSON)."""
    import stat
    import tempfile
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
    tmp = None
    try:
        fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        tmp = Path(name)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
        except FileNotFoundError:
            mode = 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def load(path: Path | None = None) -> dict:
    try:
        return json.loads(_cache_path(path).read_text())
    except Exception:
        return {}


def refresh(path: Path | None = None, now: datetime | None = None) -> dict:
    """Nattlig/bygg-oppdatering: henter når cachen er eldre enn REFRESH_H. Feil => behold forrige cache. SECTOR_INDEX_FETCH=0 skrur av nett.
    Under pytest hentes aldri fra nett og repoets cache skrives aldri (bare eksplisitt sti eller SECTOR_INDEX_CACHE kan skrives)."""
    path = _cache_path(path)
    now = now or datetime.now(timezone.utc)
    doc = load(path)
    if os.environ.get("SECTOR_INDEX_FETCH", "1") == "0":
        return doc
    if os.environ.get("PYTEST_CURRENT_TEST") and path.resolve() == CACHE.resolve():
        return doc
    try:
        age_ok = doc and (now - datetime.fromisoformat(doc["fetched"])) < timedelta(hours=REFRESH_H)
    except Exception:
        age_ok = False
    if age_ok:
        return doc
    new = fetch(now)
    if new:
        _write_cache(path, new)
        return new
    return doc


def closed(doc: dict, sym: str) -> list[tuple[str, float]]:
    """Sluttkurser for sym som var lukket (stengetid + 30 min) da de ble hentet."""
    from . import closedbars as CB
    rows = (doc.get("closes") or {}).get(sym) or []
    try:
        fat = datetime.fromisoformat(doc["fetched"])
    except Exception:
        return []
    return [(d, float(v)) for d, v in rows if v is not None and CB.ok(sym, d, fat)]


def metrics(series: list[tuple[str, float]]) -> dict | None:
    if len(series) < N_1M:
        return None
    w1 = series[-N_1M:]
    out = {"date": series[-1][0], "m1_from": w1[0][0], "m1": w1[-1][1] / w1[0][1] - 1, "spark": [v for _, v in w1],
           "y1": None, "y1_from": None}
    if len(series) >= N_1A:
        wy = series[-N_1A:]
        out["y1"], out["y1_from"] = wy[-1][1] / wy[0][1] - 1, wy[0][0]
    return out


def _pct(v: float | None, lab: str) -> str:
    if v is None:
        return f'<span class="sidx-p na">{lab} –</span>'
    p = round(v * 100, 1)
    cls = "z" if p == 0 else ("up" if p > 0 else "dn")
    s = f"{p:+.1f}".replace(".", ",").replace("+0,0", "0,0").replace("-0,0", "0,0").replace("-", "\u2212")
    return f'<span class="sidx-p {cls}" title="{PX_TITLE}">{lab} {s} %</span>'


def _spark(vals: list[float], up: bool | None) -> str:
    if len(vals) < 2:
        return '<span class="sidx-sp"></span>'
    W, H, pad = 64, 24, 2
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    pts = " ".join(f"{pad + i * (W - 2 * pad) / (len(vals) - 1):.1f},{pad + (hi - v) * (H - 2 * pad) / rng:.1f}" for i, v in enumerate(vals))
    col = "#94a3b8" if up is None else ("#4ade80" if up else "#f87171")
    return (f'<svg class="sidx-sp" width="{W}" height="{H}" viewBox="0 0 {W} {H}" aria-hidden="true">'
            f'<polyline fill="none" stroke="{col}" stroke-width="1.5" points="{pts}"/></svg>')


def _dm(d: str) -> str:
    return f"{d[8:10]}.{d[5:7]}"


def _dash(country: str, title: str | None = None) -> str:
    t = f' title="{_E(title)}"' if title else ""
    return f'<div class="sidx-r sidx-none"{t}><span class="sidx-c">{country}</span><span class="sidx-d">–</span></div>'


US_NONE_TITLE = "ingen amerikansk sektor-ETF godkjent for denne sektoren"


def _row_title(m: dict | None) -> str:
    if not m:
        return PX_TITLE
    d = _dm(m["date"])
    return f"{PX_TITLE} · per {d} · Yahoo · sluttkurs {d}"


def _us_row(key: str, doc: dict) -> str:
    sym = ETF.get(key)
    name = SHORT[key]
    if not sym:
        return _dash("USA", US_NONE_TITLE)
    m = metrics(closed(doc, sym))
    lab = f'{_E(name)} · {_E(sym)} (ETF)'
    if not m:
        return (f'<a class="sidx-r" href="https://finance.yahoo.com/quote/{sym}" target="_blank" rel="noopener" title="{_E(_row_title(None))}">'
                f'<span class="sidx-l"><span class="sidx-n"><span class="sidx-c">USA</span>{lab}</span>'
                f'<span class="sidx-s">Yahoo · sluttkurs –</span></span><span class="sidx-v">{_pct(None, "1M")}</span></a>')
    p1 = round(m["m1"] * 100, 1)
    up = None if p1 == 0 else p1 > 0
    return (f'<a class="sidx-r" href="https://finance.yahoo.com/quote/{sym}" target="_blank" rel="noopener" '
            f'title="{_E(_row_title(m))}" aria-label="{lab}, Yahoo-kurs (ny fane)">'
            f'<span class="sidx-l"><span class="sidx-n"><span class="sidx-c">USA</span>{lab}</span>'
            f'<span class="sidx-s">Yahoo · sluttkurs {_dm(m["date"])}</span></span>'
            f'<span class="sidx-v">{_spark(m["spark"], up)}<span class="sidx-ps">{_pct(m["m1"], "1M")}{_pct(m["y1"], "1Å")}</span></span></a>')


def n_oslo(key: str) -> int:
    from .sectors import SECTORS
    return len(SECTORS[key]["tickers"])


def _no_line() -> str:
    return f'<div class="sidx-sub" title="{_E(NO_TITLE)}">Norge –</div>'


def _both_line(show_no: bool) -> str:
    if not show_no:
        return f'<div class="sidx-sub" title="{_E(US_NONE_TITLE)}">USA –</div>'
    return (f'<div class="sidx-sub"><span title="{_E(US_NONE_TITLE)}">USA –</span> · '
            f'<span title="{_E(NO_TITLE)}">Norge –</span></div>')


def block(key: str, doc: dict | None = None) -> str:
    doc = load() if doc is None else doc
    # Rommet 14.12 kl. 18:45: Norge vises på alle 7 sektorer inntil videre. Skjul-logikken (< 5 Oslo-selskaper) beholdes,
    # men er slått av til selskapstallene for de norske indeksene er verifisert.
    show_no = not HIDE_NO_FEW or n_oslo(key) >= MIN_OSLO
    if key in ETF:
        # 14.12 runde 2: Norge «–» som grå 24 px linje under USA-raden (44 px)
        rows = _us_row(key, doc) + (_no_line() if show_no else "")
    else:
        rows = _both_line(show_no)
    # Overskriften «Indeks» er fjernet i runde 2 for å nå målhøyden (≈68 / ≈24 px vekst).
    return f'<div class="sidx"><div class="sidx-rows">{rows}</div></div>' 


CSS = """
div.scard{display:block;position:relative;text-decoration:none;color:inherit}
main div.scard{background:#1c2430;border:1px solid #3b4757;border-top:3px solid #58a6ff;border-radius:12px;padding:16px}
@media(max-width:599px){main div.scard{padding:12px}}
body.pg-sektorer div.scard h3{font-size:16px;line-height:22px;font-weight:600}
div.scard:hover{border-color:#5b9cff}
a.scard-l{color:inherit;text-decoration:none}
a.scard-l::after{content:"";position:absolute;inset:0;border-radius:12px}
a.scard-l:focus-visible::after{outline:2px solid #5b9cff}
.sidx{position:relative;z-index:1;margin:0}
.sidx-r{display:flex;align-items:center;justify-content:space-between;gap:8px;height:44px;box-sizing:border-box;color:inherit;text-decoration:none;min-width:0}
.sidx-l{display:flex;flex-direction:column;min-width:0}
.sidx-n{font-size:14px;line-height:18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sidx-s{font-size:12px;line-height:16px;color:#94a3b8}
.sidx-c{display:none;font-size:12px;color:#94a3b8;margin-right:6px}
.sidx-v{display:flex;align-items:center;gap:6px;flex:none}
.sidx-sp{display:block;width:64px;height:24px;flex:none}
.sidx-ps{display:flex;flex-direction:column;align-items:flex-end}
.sidx-p{font-size:14px;line-height:18px;font-weight:700;white-space:nowrap;font-variant-numeric:tabular-nums}
.sidx-p.up{color:#4ade80}.sidx-p.dn{color:#f87171}.sidx-p.z,.sidx-p.na{color:#94a3b8}
.sidx-ps .sidx-p:nth-child(2){display:none}
.sidx-none{justify-content:flex-start;gap:6px}
.sidx-none .sidx-c{display:inline}
.sidx-d{color:#94a3b8;font-size:14px}
a.sidx-r{position:relative}
a.sidx-r::after{content:"";position:absolute;inset:0}
a.sidx-r:hover .sidx-n{text-decoration:underline}
/* 14.12 runde 2: samme oppsett på 390 og 1280. USA-rad 44 px, Norge-linje 24 px under; uten US-ETF én 24 px linje. */
.sidx-rows{display:block;height:auto}
.sidx-sub{height:24px;line-height:24px;font-size:12px;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sidx-sub span{color:#94a3b8}
/* h3 har margin-bottom 6 px som i base kollapset med ul sin margin-top; blokken hindrer kollapsen, så den nulles her (ellers +6 px). */
div.scard h3{margin-bottom:0!important}
@media(min-width:1024px){.sidx-s{display:none}.sidx-l{flex:1 1 auto}.sidx-n{white-space:normal;line-height:16px}}
@media(min-width:1024px){.sidx-ps{flex-direction:column;gap:0}.sidx-ps .sidx-p:nth-child(2){display:block}}
"""
