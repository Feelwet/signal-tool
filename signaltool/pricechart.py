"""Kursgraf på tickersiden: daglige sluttkurser (Yahoo, ekte historikk) + av/på-brytbart stiplet 50-dagers snitt,
egen høyre Y-akse med valuta og siste-kurs-pille, X-akse med datoer, dempet grått bakgrunnsfelt for perioder på
kandidatlista, triangelmarkører (▲/▼) rett på kurslinjen for papirhandler med klynging og popover, samt valgfri
sammenligning mot hjemmebørsens hovedindeks (rebasert til 0,0 % i valgt periode)."""
from __future__ import annotations
import json, math
from datetime import date, timedelta
from html import escape as E
from pathlib import Path

PERIODS = [("1M", 22), ("6M", 126), ("1Å", 252), ("5Å", 1260)]
DEFAULT = "6M"
COL = "#58a6ff"
BENCH_COL = "#94a3b8"
_CACHE: dict = {}

# Vertikal padding i SVG (H=240): gir plass til valuta i aksehodet øverst og ▲/▼-trekanter over/under kurven
PAD_X = 6
PAD_TOP = 22
PAD_BOT = 14
PILL_CLAMP = 10   # px fra plotTop/plotBottom (UxBot 22.12)
TICK_GAP = 14     # px: Y-ticks nærmere enn dette til en pille skjules
INN_COL = "#60a5fa"


DOWNLOAD_CHUNK = 80
DISK_CACHE = Path(__file__).resolve().parent.parent / "data" / "cache" / "pricechart_5y.json.gz"


def _load_disk_cache(path: Path) -> dict:
    try:
        import gzip
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                return raw
    except Exception:
        pass
    return {}


def _save_disk_cache(path: Path, data: dict) -> None:
    try:
        import gzip
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".gz.tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as fh:
            json.dump(data, fh, separators=(",", ":"))
        tmp.replace(path)
    except Exception:
        pass


def download(tickers: list[str], *, disk_cache: Path | None = None) -> dict:
    """{ticker: [(YYYY-MM-DD, close|None), ...]} for 5 år i batcher mot Yahoo med disk-cache og 429-fallback."""
    import os, time
    want = sorted(set(tickers or ()))
    if "v" in _CACHE:
        tried = _CACHE.setdefault("tried", set(_CACHE["v"].keys()))
        missing = [t for t in want if t not in _CACHE["v"] and t not in tried]
        if not missing:
            return _CACHE["v"]
        want = missing
    else:
        _CACHE["v"] = {}
        _CACHE["tried"] = set()
    if not want:
        return _CACHE["v"]
    out = _CACHE["v"]
    vol_out = _CACHE.setdefault("vol", {})
    ohlc_out = _CACHE.setdefault("ohlc", {})
    today_s = date.today().isoformat()
    use_disk = disk_cache is not None or not os.environ.get("PYTEST_CURRENT_TEST")
    cpath = Path(disk_cache) if disk_cache is not None else DISK_CACHE
    dcache = _load_disk_cache(cpath) if use_disk else {}
    px_disk = dcache.get("px") if isinstance(dcache.get("px"), dict) else {}
    vol_disk = dcache.get("vol") if isinstance(dcache.get("vol"), dict) else {}
    dt_disk = dcache.get("dates") if isinstance(dcache.get("dates"), dict) else {}
    ohlc_disk = dcache.get("ohlc") if isinstance(dcache.get("ohlc"), dict) else {}

    # Bruk fersk dagens disk-cache direkte uten Yahoo-kall
    to_fetch: list[str] = []
    for t in want:
        if use_disk and dt_disk.get(t) == today_s and px_disk.get(t) and ohlc_disk.get(t):
            out[t] = [tuple(x) for x in px_disk[t]]
            if vol_disk.get(t):
                vol_out[t] = [tuple(x) for x in vol_disk[t]]
            if ohlc_disk.get(t):
                ohlc_out[t] = [tuple(x) for x in ohlc_disk[t]]
        else:
            to_fetch.append(t)

    fetched_any = False
    if to_fetch:
        try:
            import yfinance as yf
        except Exception:
            yf = None
        if yf is not None:
            for i in range(0, len(to_fetch), DOWNLOAD_CHUNK):
                chunk = to_fetch[i:i + DOWNLOAD_CHUNK]
                got: set[str] = set()
                for attempt in range(2):
                    rem = [t for t in chunk if t not in got]
                    if not rem:
                        break
                    if attempt > 0:
                        time.sleep(2.5)
                    try:
                        raw = yf.download(rem, period="5y", auto_adjust=False, progress=False, group_by="column")
                        d = raw["Close"]
                        if hasattr(d, "to_frame") and not hasattr(d, "columns"):
                            d = d.to_frame(rem[0])
                        d = d.dropna(how="all")
                        for t in d.columns:
                            ser = d[t]
                            first = ser.first_valid_index()
                            if first is None:
                                continue
                            ser = ser.loc[first:]
                            pts = [(str(k.date()), None if v != v else round(float(v), 4)) for k, v in ser.items()]
                            if pts:
                                out[str(t)] = pts
                                px_disk[str(t)] = pts
                                dt_disk[str(t)] = today_s
                                got.add(str(t))
                                fetched_any = True
                        try:
                            vd = raw["Volume"]
                            if hasattr(vd, "to_frame") and not hasattr(vd, "columns"):
                                vd = vd.to_frame(rem[0])
                            for t in vd.columns:
                                vser = vd[t].dropna()
                                if len(vser):
                                    vpts = [(str(k.date()), float(v)) for k, v in vser.items()]
                                    vol_out[str(t)] = vpts
                                    vol_disk[str(t)] = vpts
                        except Exception:
                            pass
                        try:
                            for t, rows in _ohlc_from_raw(raw, rem).items():
                                ohlc_out[t] = rows
                                ohlc_disk[t] = rows
                        except Exception:
                            pass
                    except Exception:
                        pass
                    if len(got) >= len(rem) * 0.7 or not use_disk:
                        break

    # Fallback til tidligere disk-cache for tickere som feilet (f.eks. Yahoo 429) — overskriv aldri gyldige kurser med tomt
    if use_disk:
        for t in to_fetch:
            if t not in out and px_disk.get(t):
                out[t] = [tuple(x) for x in px_disk[t]]
                if vol_disk.get(t) and t not in vol_out:
                    vol_out[t] = [tuple(x) for x in vol_disk[t]]
                if ohlc_disk.get(t) and t not in ohlc_out:
                    ohlc_out[t] = [tuple(x) for x in ohlc_disk[t]]
        if fetched_any:
            _save_disk_cache(cpath, {"px": px_disk, "vol": vol_disk, "dates": dt_disk, "ohlc": ohlc_disk})

    _CACHE["tried"].update(want)
    _CACHE["date"] = today_s
    return out


def _ohlc_from_raw(raw, rem) -> dict:
    """Plukk splittjustert Open/High/Low/Close fra samme yf.download-svar (0 ekstra kall)."""
    cols = {}
    for k in ("Open", "High", "Low", "Close"):
        d = raw[k]
        if hasattr(d, "to_frame") and not hasattr(d, "columns"):
            d = d.to_frame(rem[0])
        cols[k] = d
    res: dict = {}
    for t in cols["Close"].columns:
        rows = []
        for k_, c in cols["Close"][t].items():
            try:
                o, h, l_ = cols["Open"][t].get(k_), cols["High"][t].get(k_), cols["Low"][t].get(k_)
                vals = [float(o), float(h), float(l_), float(c)]
            except Exception:
                continue
            if any(v != v for v in vals):
                continue
            rows.append((str(k_.date()), *[round(v, 4) for v in vals]))
        if rows:
            res[str(t)] = rows
    return res


def ohlc(ticker: str) -> list[tuple] | None:
    """[(YYYY-MM-DD, open, high, low, close), ...] fra siste download(), eller None."""
    return (_CACHE.get("ohlc") or {}).get(ticker)


def _okf(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def compute_obv(closes, volumes) -> list[float | None]:
    """OBV_t = OBV_{t-1} + sign(Close_t − Close_{t-1}) · Volume_t på samme (splittjusterte) serie.
    Dager med manglende kurs gir None (hoppes over, ingen falsk kursendring); manglende/0 volum gir +0."""
    out: list[float | None] = []
    obv = 0.0
    prev = None
    for c, v in zip(closes, volumes):
        cf = _okf(c)
        if cf is None:
            out.append(None)
            continue
        vf = _okf(v)
        if prev is not None and vf is not None and vf > 0:
            if cf > prev:
                obv += vf
            elif cf < prev:
                obv -= vf
        prev = cf
        out.append(obv)
    return out


OBV_EXPL = ("OBV (kumulativt volum, nullstilt ved periodestart): legger til volum på dager med oppgang og "
            "trekker fra på dager med nedgang. Kun visuell indikator – ikke testet som signal.")
OBV_HIDE_TXT = "For lite volumdata for OBV i valgt periode."


def obv_window(series, vol, n: int) -> dict:
    """OBV for vinduet series[-n:], beregnet over hele serien og nullstilt til 0 ved første gyldige dag i vinduet.
    status: "ok" | "partial" (0,50 ≤ andel < 0,80) | "hidden" (< 0,50 eller < 10 gyldige volumdager)."""
    vmap: dict[str, float] = {}
    items = vol.items() if isinstance(vol, dict) else (vol or ())
    for d, v in items:
        vf = _okf(v)
        if vf is not None:
            vmap[str(d)[:10]] = vf
    dates = [str(d)[:10] for d, _ in series]
    closes = [v for _, v in series]
    vols = [vmap.get(d) for d in dates]
    full = compute_obv(closes, vols)
    w0 = max(0, len(series) - n)
    win = full[w0:]
    base = next((x for x in win if x is not None), None)
    vals = [None if (x is None or base is None) else x - base for x in win]
    total = sum(1 for c in closes[w0:] if _okf(c) is not None)
    valid = sum(1 for c, v in zip(closes[w0:], vols[w0:]) if _okf(c) is not None and v is not None and v > 0)
    ratio = valid / total if total else 0.0
    if valid < 10 or ratio < 0.5:
        status, msg = "hidden", OBV_HIDE_TXT
    elif ratio < 0.8:
        status, msg = "partial", f"Ufullstendig volumdata ({total - valid} av {total} handelsdager mangler volum)."
    else:
        status, msg = "ok", ""
    return {"vals": vals, "valid": valid, "total": total, "ratio": ratio, "status": status, "msg": msg}


def fmt_obv(v: float, *, signed: bool = True) -> str:
    """Kompakt antall aksjer: +1,2M / −450k / +2,1B, norsk komma, ekte minustegn, aldri %."""
    f = float(v)
    a = abs(f)
    if a >= 1e9:
        body = f"{a / 1e9:.1f}B"
    elif a >= 1e6:
        body = f"{a / 1e6:.1f}M"
    elif a >= 1e4:
        body = f"{a / 1e3:.0f}k"
    elif a >= 1e3:
        body = f"{a / 1e3:.1f}k"
    else:
        body = f"{a:.0f}"
    body = body.replace(".", ",")
    if body in ("0", "0,0k"):
        return "0"
    if f < 0:
        return "−" + body
    return ("+" + body) if signed else body


def aggregate_weekly_ohlc(rows) -> list[dict]:
    """Slå sammen daglige (dato, open, high, low, close[, volum]) til ISO-uker: første open, max high, min low,
    siste close, sum volum. i0/i1 er posisjoner i rows."""
    out: list[dict] = []
    for i, r in enumerate(rows):
        d = date.fromisoformat(str(r[0])[:10])
        wk = d.isocalendar()[:2]
        vol = _okf(r[5]) if len(r) > 5 else None
        if out and out[-1]["wk"] == wk:
            w = out[-1]
            w["h"] = max(w["h"], float(r[2]))
            w["l"] = min(w["l"], float(r[3]))
            w["c"] = float(r[4])
            w["end"] = str(r[0])[:10]
            w["i1"] = i
            if vol is not None:
                w["v"] = (w["v"] or 0.0) + vol
        else:
            out.append({"wk": wk, "start": str(r[0])[:10], "end": str(r[0])[:10], "o": float(r[1]), "h": float(r[2]),
                        "l": float(r[3]), "c": float(r[4]), "v": vol, "i0": i, "i1": i})
    return out


def _ohlc_map(rows) -> dict[str, tuple]:
    m: dict[str, tuple] = {}
    for r in rows or ():
        try:
            vals = tuple(float(x) for x in r[1:5])
        except (TypeError, ValueError, IndexError):
            continue
        if all(math.isfinite(x) for x in vals):
            m[str(r[0])[:10]] = vals
    return m


def _candles(s, omap, lab: str) -> list[dict]:
    """Lysestaker for vinduet s (kun dager med både sluttkurs og OHLC; ingen falske lys på stengte dager).
    5Å: ukentlige. Hvert lys: i0/i1 = indekser i s."""
    if not omap:
        return []
    rows, idx = [], []
    for i, (d, v) in enumerate(s):
        k = str(d)[:10]
        if v is None or k not in omap:
            continue
        rows.append((k, *omap[k]))
        idx.append(i)
    if len(rows) < 2:
        return []
    if lab == "5Å":
        res = []
        for w in aggregate_weekly_ohlc(rows):
            res.append({**w, "i0": idx[w["i0"]], "i1": idx[w["i1"]], "weekly": True})
        return res
    return [{"start": r[0], "end": r[0], "o": r[1], "h": r[2], "l": r[3], "c": r[4], "i0": i, "i1": i, "weekly": False}
            for r, i in zip(rows, idx)]


CDL_UP, CDL_DN, CDL_DOJI = "#22c55e", "#ef4444", "#94a3b8"


def _candles_svg(cds, fx, fy, W: int) -> tuple[str, list]:
    if not cds:
        return "", []
    step = (W - 2 * PAD_X) / max(1, len(cds))
    bw = max(2.0, min(step * 0.65, 10.0))
    parts, tip = [], []
    prev_c = None
    for k in cds:
        x = (fx(k["i0"]) + fx(k["i1"])) / 2.0
        o, h, l_, c = k["o"], k["h"], k["l"], k["c"]
        if c == o:
            col = CDL_DOJI
        else:
            col = CDL_UP if c >= o else CDL_DN
        parts.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{fy(h):.1f}" y2="{fy(l_):.1f}" stroke="{col}" stroke-width="1" vector-effect="non-scaling-stroke"/>')
        if c == o:
            parts.append(f'<line class="pcdoji" x1="{x - bw / 2:.1f}" x2="{x + bw / 2:.1f}" y1="{fy(c):.1f}" y2="{fy(c):.1f}" stroke="{CDL_DOJI}" stroke-width="1" vector-effect="non-scaling-stroke"/>')
        else:
            y0, y1 = fy(max(o, c)), fy(min(o, c))
            parts.append(f'<rect class="{"pccu" if c > o else "pccd"}" x="{x - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(0.8, y1 - y0):.1f}" fill="{col}"/>')
        st, en = k["start"], k["end"]
        dl = f"{st[8:10]}.{st[5:7]}.{st[0:4]}" if not k["weekly"] else f"Uke {st[8:10]}.{st[5:7]}–{en[8:10]}.{en[5:7]}.{en[0:4]}"
        chg = _fmt_pct((c / prev_c - 1.0) * 100.0) if prev_c else "–"
        tip.append([k["i0"], k["i1"], dl, _fmt_price(o), _fmt_price(h), _fmt_price(l_), _fmt_price(c),
                    ("Ukeendring " if k["weekly"] else "Dagsendring ") + chg])
        prev_c = c
    return f'<g class="pccdl">{"".join(parts)}</g>', tip


OBV_H = 84


def _obv_html(series, vol, n: int, lab: str, ticker: str, k: int, W: int = 600) -> str:
    """Valgfritt OBV-underpanel (standard skjult via CSS; .obv-on viser)."""
    ow = obv_window(series, vol, n)
    s = series[-n:]
    L = len(s)
    if L < 2:
        return ""
    fx = lambda i: PAD_X + i * (W - 2 * PAD_X) / max(1, L - 1)
    dates = [str(d)[:10] for d, _ in s]
    x_parts = []
    for target, cls_x in ((5, "pcx-d"), (4, "pcx-m")):
        xt = _x_ticks(dates, target, lab)
        for j, (idx, txt) in enumerate(xt):
            edge = " pcx-first" if j == 0 else (" pcx-last" if j == len(xt) - 1 else "")
            x_parts.append(f'<span class="pcx-tk {cls_x}{edge}" style="left:{fx(idx) / W * 100:.2f}%">{E(txt)}</span>')
    xax = f'<div class="pcx pcobv-x" aria-hidden="true">{"".join(x_parts)}</div>'
    ttl = f'<span class="pcobv-t">OBV<span class="pcobv-tk"> ({E(ticker)})</span></span>'
    info = f'<span class="ri pcobv-i" tabindex="0" aria-label="{E(OBV_EXPL)}">ⓘ<span class="tip">{E(OBV_EXPL)}</span></span>'
    if ow["status"] == "hidden":
        return (f'<div class="pcobv pcobv-hid" data-p="{E(lab)}"><div class="pcobv-h">{ttl}{info}</div>'
                f'<div class="pcobv-g"><div class="pcobv-a"><p class="pcobv-msg">{E(ow["msg"])}</p></div>'
                f'<div class="pcobv-y"></div>{xax}<div class="pccorner"></div></div></div>')
    vals = ow["vals"]
    ok = [v for v in vals if v is not None]
    lo, hi = min(ok + [0.0]), max(ok + [0.0])
    if hi == lo:
        hi, lo = lo + 1.0, lo - 1.0
    H = OBV_H
    fy = lambda v: 6 + (hi - v) * (H - 12) / (hi - lo)
    line = _path(range(L), vals, fx, fy)
    pts = [(fx(i), fy(v)) for i, v in enumerate(vals) if v is not None]
    area = ""
    if len(pts) >= 2:
        area = (f'M{pts[0][0]:.1f},{H}' + "".join(f'L{x:.1f},{y:.1f}' for x, y in pts) + f'L{pts[-1][0]:.1f},{H}Z')
    gid = f"pcobvg{k}"
    ticks = [t for t in _nice_ticks(lo, hi, 4) if 8.0 <= fy(t) / H * 100 <= 92.0]
    if len(ticks) < 2:
        ticks = [t for t in _nice_ticks(lo, hi, 3) if 6.0 <= fy(t) / H * 100 <= 94.0]
    y_parts = "".join(
        f'<span class="pcy-tk" style="top:{fy(t) / H * 100:.2f}%">{E(fmt_obv(t))}</span>' for t in ticks[:3]
    )
    last = fmt_obv(ok[-1]) if ok else "–"
    txt = json.dumps([None if v is None else fmt_obv(v) for v in vals], ensure_ascii=False, separators=(",", ":"))
    note = f'<span class="pcobv-note">{E(ow["msg"])}</span>' if ow["status"] == "partial" else ""
    return (
        f'<div class="pcobv" data-p="{E(lab)}"><div class="pcobv-h">{ttl}'
        f'<span class="pcobv-v" data-last="{E(last)}">{E(last)}</span>{info}{note}</div>'
        f'<div class="pcobv-g"><div class="pcobv-a" data-v="{E(txt)}">'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="OBV {E(lab)}">'
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgba(168,85,247,0.10)"/>'
        f'<stop offset="1" stop-color="rgba(168,85,247,0)"/></linearGradient></defs>'
        f'<path class="pcobv-f" d="{area}" fill="url(#{gid})" stroke="none"/>'
        f'<path class="pcobv-l" d="{line}" fill="none" stroke="#a855f7" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>'
        f'<span class="pcvx" hidden></span></div>'
        f'<div class="pcobv-y pcy" aria-hidden="true">{y_parts}</div>{xax}<div class="pccorner" aria-hidden="true"></div></div></div>'
    )


def volume(ticker: str) -> list[tuple[str, float]] | None:
    """Daglig omsetningsvolum fra siste download()-kall (0 ekstra nettverkskall)."""
    return (_CACHE.get("vol") or {}).get(ticker)


def _sma(vals, n=50):
    """50-dagers snitt over de siste 50 handelsdagene MED kurs (manglende dager hoppes over, ikke fylt inn)."""
    out, win = [], []
    for v in vals:
        if v is None:
            out.append(None)
            continue
        win.append(v)
        if len(win) > n:
            win.pop(0)
        out.append(sum(win) / n if len(win) == n else None)
    return out


def _path(xs, ys, fx, fy):
    d, pen = [], False
    for x, y in zip(xs, ys):
        if y is None:
            pen = False
            continue
        d.append(f'{"L" if pen else "M"}{fx(x):.1f},{fy(y):.1f}')
        pen = True
    return "".join(d)



_HOL_CACHE: dict[tuple[str, int], dict[date, str]] = {}


def _easter(y: int) -> date:
    """Påskedag (anonym gregoriansk algoritme)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(y, month, day)


def _nth_weekday(y: int, m: int, wd: int, n: int) -> date:
    """n-te ukedag wd (0=man..6=søn) i måned m (n > 0 fra start, n == -1 siste i måneden)."""
    if n > 0:
        d = date(y, m, 1)
        off = (wd - d.weekday()) % 7
        return d + timedelta(days=off + 7 * (n - 1))
    nxt = date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1) - timedelta(days=1)
    off = (nxt.weekday() - wd) % 7
    return nxt - timedelta(days=off)


def _observed_us(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def _exchange_holidays(ex: str, y: int) -> dict[date, str]:
    key = (ex, y)
    if key in _HOL_CACHE:
        return _HOL_CACHE[key]
    ea = _easter(y)
    out: dict[date, str] = {}
    if ex == "OSLO":
        out = {
            date(y, 1, 1): "1. nyttårsdag",
            ea - timedelta(days=3): "Skjærtorsdag",
            ea - timedelta(days=2): "Langfredag",
            ea + timedelta(days=1): "2. påskedag",
            date(y, 5, 1): "1. mai",
            date(y, 5, 17): "17. mai",
            ea + timedelta(days=39): "Kristi himmelfartsdag",
            ea + timedelta(days=50): "2. pinsedag",
            date(y, 12, 24): "Julaften",
            date(y, 12, 25): "1. juledag",
            date(y, 12, 26): "2. juledag",
            date(y, 12, 31): "Nyttårsaften",
        }
    elif ex == "US":
        ny = date(y, 1, 1)
        if ny.weekday() == 6:
            ny = date(y, 1, 2)
        if ny.weekday() < 5:
            out[ny] = "Nyttårsdag"
        out[_nth_weekday(y, 1, 0, 3)] = "Martin Luther King Jr.-dagen"
        out[_nth_weekday(y, 2, 0, 3)] = "Presidents' Day"
        out[ea - timedelta(days=2)] = "Langfredag"
        out[_nth_weekday(y, 5, 0, -1)] = "Memorial Day"
        if y >= 2022:
            out[_observed_us(date(y, 6, 19))] = "Juneteenth"
        out[_observed_us(date(y, 7, 4))] = "Independence Day"
        out[_nth_weekday(y, 9, 0, 1)] = "Labor Day"
        out[_nth_weekday(y, 11, 3, 4)] = "Thanksgiving"
        out[_observed_us(date(y, 12, 25))] = "Jul"
        if y == 2025:
            out[date(2025, 1, 9)] = "Nasjonal sørgedag"
    _HOL_CACHE[key] = out
    return out


def _chart_exchange(ticker: str) -> str | None:
    s = str(ticker or "").strip()
    if not s or "=" in s:
        return None
    if s.endswith(".OL"):
        return "OSLO"
    if "." not in s and not s.startswith("^"):
        return "US"
    return None


def _fmt_gap_period(days: list[date]) -> str:
    a, b = days[0], days[-1]
    if a == b:
        return f"{a.day:02d}.{a.month:02d}.{a.year}"
    if a.year == b.year:
        return f"{a.day:02d}.{a.month:02d}–{b.day:02d}.{b.month:02d}.{b.year}"
    return f"{a.day:02d}.{a.month:02d}.{a.year}–{b.day:02d}.{b.month:02d}.{b.year}"


def closed_gap_info(ticker: str, missing_wdays: list[date]) -> tuple[str, str]:
    """Returner (årsak, periode) for stengte hverdager. AnalBots bindende fallback ved ukjent opphold eller børs uten kalender:
    «Ingen handel / kursdata mangler» (aldri gjettet helligdag)."""
    period = _fmt_gap_period(missing_wdays)
    ex = _chart_exchange(ticker)
    if ex not in ("OSLO", "US"):
        return "Ingen handel / kursdata mangler", period
    names: list[str] = []
    for d in missing_wdays:
        nm = _exchange_holidays(ex, d.year).get(d)
        if not nm:
            return "Ingen handel / kursdata mangler", period
        if nm not in names:
            names.append(nm)
    prefix = "Oslo Børs stengt" if ex == "OSLO" else "NYSE/Nasdaq stengt"
    if len(names) > 1 and set(names) <= {"Skjærtorsdag", "Langfredag", "2. påskedag"}:
        return f"{prefix} — Påske", period
    if len(names) > 1 and set(names) <= {"Julaften", "1. juledag", "2. juledag"}:
        return f"{prefix} — Jul", period
    return f"{prefix} — {', '.join(names)}", period


def _price_paths(dates: list[str], vals: list[float | None], fx, fy, ticker: str) -> tuple[str, str, list[dict]]:
    """Del kurslinjen i heltrukken blå path (normale handelsdager + vanlige helger fre→man) og
    blå stiplet path (minst én hverdag man–fre uten handel), samt liste over stengte strekk for (i)-ikoner."""
    solid: list[str] = []
    dashed: list[str] = []
    gaps: list[dict] = []
    prev: tuple[int, date, float] | None = None
    pen_solid = False
    for i, (ds, v) in enumerate(zip(dates, vals)):
        if v is None:
            continue
        try:
            d = date.fromisoformat(str(ds)[:10])
        except ValueError:
            continue
        x, y = float(fx(i)), float(fy(v))
        if prev is None:
            solid.append(f"M{x:.1f},{y:.1f}")
            pen_solid = True
            prev = (i, d, float(v))
            continue
        pi, pd_, pv = prev
        # Finn hverdager (man–fre) strengt mellom pd_ og d
        missing: list[date] = []
        if (d - pd_).days > 1:
            cur = pd_ + timedelta(days=1)
            while cur < d:
                if cur.weekday() < 5:
                    missing.append(cur)
                cur += timedelta(days=1)
        if not missing:
            if not pen_solid:
                px, py = float(fx(pi)), float(fy(pv))
                solid.append(f"M{px:.1f},{py:.1f}")
            solid.append(f"L{x:.1f},{y:.1f}")
            pen_solid = True
        else:
            px, py = float(fx(pi)), float(fy(pv))
            dashed.append(f"M{px:.1f},{py:.1f}L{x:.1f},{y:.1f}")
            pen_solid = False
            reason, period = closed_gap_info(ticker, missing)
            gaps.append({
                "x": (px + x) / 2.0,
                "y": (py + y) / 2.0,
                "reason": reason,
                "period": period,
                "days": [m.isoformat() for m in missing],
            })
        prev = (i, d, float(v))
    return "".join(solid), "".join(dashed), gaps


def _gap_markers_html(gaps: list[dict], W: int, H: int, *, lab: str = "", pb_clusters: list[dict] | None = None) -> str:
    """Render (i)-sirkel midt på blått stiplet strekk. Klynger tette strekk så (i)-ikoner aldri overlapper hverandre eller ▲/▼."""
    if not gaps:
        return ""
    min_dx = 56.0 if lab == "5Å" else 28.0
    grouped: list[dict] = []
    for g in sorted(gaps, key=lambda z: z["x"]):
        if grouped and abs(g["x"] - grouped[-1]["anchor_x"]) < min_dx:
            c = grouped[-1]
            c["items"].append(g)
            mid = c["items"][len(c["items"]) // 2]
            c["x"], c["y"] = mid["x"], mid["y"]
        else:
            grouped.append({"anchor_x": g["x"], "x": g["x"], "y": g["y"], "items": [g]})

    pb_pts: list[tuple[float, float]] = []
    for c in pb_clusters or ():
        is_buy = c["kind"] == "Kjøp"
        py = min(H - 6.0, c["y"] + 10.0) if is_buy else max(6.0, c["y"] - 10.0)
        pb_pts.append((c["x"], py))

    out: list[str] = []
    for c in grouped:
        gx, gy = c["x"], c["y"]
        # Unngå overlapp med ▲/▼ papirhandel-markører
        for px, py in pb_pts:
            if abs(gx - px) < 18.0 and abs(gy - py) < 20.0:
                gy = gy - 18.0 if gy > H * 0.45 else gy + 18.0
                gy = max(16.0, min(H - 16.0, gy))
        x_pct = gx / W * 100.0
        y_pct = gy / H * 100.0
        below = " pcgap-low" if y_pct > 62.0 else ""
        rows = "".join(
            f'<span class="pcgap-row"><strong>{E(it["reason"])}</strong><span class="pcgap-per">{E(it["period"])}</span></span>'
            for it in c["items"]
        )
        aria = " · ".join(f'{it["reason"]} ({it["period"]})' for it in c["items"])
        out.append(
            f'<button type="button" class="pcgap-i{below}" aria-label="{E(aria)}" '
            f'style="left:{x_pct:.2f}%;top:{y_pct:.2f}%">'
            f'<span class="pcgap-dot" aria-hidden="true">i</span>'
            f'<span class="tip" role="tooltip">{rows}</span></button>'
        )
    return "".join(out)


def _fmt_price(v: float, *, pill: bool = False) -> str:
    """Formater kurs på norsk med komma og mellomrom som tusenskille."""
    av = abs(float(v))
    if av >= 1000:
        s = f"{v:,.0f}"
    elif av >= 100 and not pill:
        s = f"{v:,.1f}"
    else:
        s = f"{v:,.2f}"
    return s.replace(",", " ").replace(".", ",").replace("-", "−")


def _fmt_pct(v: float, *, signed: bool = True) -> str:
    """Formater prosentverdi på norsk med komma og ekte minustegn U+2212."""
    r = round(float(v), 1)
    if r == 0.0:
        return "0,0 %"
    if r < 0:
        return f"−{abs(r):.1f} %".replace(".", ",")
    pref = "+" if signed else ""
    return f"{pref}{r:.1f} %".replace(".", ",")


def _fmt_pct_tick(v: float, decimals: int = 0) -> str:
    """Formater %-nivå på Y-aksen med ekte minustegn U+2212."""
    r = round(float(v), decimals)
    if r == 0.0:
        return "0 %" if decimals == 0 else "0,0 %"
    fmt = f"{abs(r):.{decimals}f}".replace(".", ",")
    return f"−{fmt} %" if r < 0 else f"+{fmt} %"


def _fmt_pp(v: float) -> str:
    """Formater prosentpoengforskjell med komma og ekte minustegn U+2212."""
    r = round(float(v), 1)
    if r == 0.0:
        return "0,0 pp"
    if r < 0:
        return f"−{abs(r):.1f} pp".replace(".", ",")
    return f"+{r:.1f} pp".replace(".", ",")


def _nice_ticks(lo: float, hi: float, target: int) -> list[float]:
    """Beregn ~target (eksakt 4 eller 5) jevne akse-nivåer innenfor [lo, hi]."""
    if hi <= lo:
        return [lo]
    span = hi - lo
    best: list[float] | None = None
    best_score = 1e9
    raw = span / max(1, target - 1)
    exp = math.floor(math.log10(raw))
    for e in (exp - 1, exp, exp + 1):
        base = 10.0 ** e
        for mult in (1.0, 1.5, 2.0, 2.5, 5.0):
            step = mult * base
            if step <= 0:
                continue
            start = math.ceil((lo - 1e-9) / step) * step
            ticks: list[float] = []
            cur = start
            while cur <= hi + 1e-9 and len(ticks) <= 12:
                ticks.append(round(cur, 8))
                cur += step
            n = len(ticks)
            if n < 2:
                continue
            # Foretrekk eksakt target (5 på PC, 4 på mobil), deretter god dekning av [lo, hi]
            cov = (ticks[-1] - ticks[0]) / span
            score = abs(n - target) * 10.0 + (1.0 - cov)
            if score < best_score:
                best_score = score
                best = ticks
    if best and len(best) == target:
        return best
    # Fallback: eksakt target jevnt fordelte nivåer
    return [lo + i * span / max(1, target - 1) for i in range(target)]


def _x_ticks(dates: list[str], target: int, lab: str) -> list[tuple[int, str]]:
    """Velg target jevnt fordelte datoer langs X-aksen (dd.mm, eller mm.yy for 5Å)."""
    L = len(dates)
    if L < 2:
        return []
    idxs = sorted({round(i * (L - 1) / max(1, target - 1)) for i in range(target)})
    out: list[tuple[int, str]] = []
    for idx in idxs:
        d = str(dates[idx])[:10]
        if len(d) >= 10:
            txt = f"{d[5:7]}.{d[2:4]}" if lab == "5Å" else f"{d[8:10]}.{d[5:7]}"
        else:
            txt = d
        out.append((idx, txt))
    return out


def _bench_map(bench_series) -> dict[str, float]:
    """Konverter indeksserie (liste av (dato, kurs) eller {dato: kurs}) til {YYYY-MM-DD: close} for gyldige lukkede kurser."""
    if not bench_series:
        return {}
    items = bench_series.items() if isinstance(bench_series, dict) else bench_series
    out: dict[str, float] = {}
    for d, v in items:
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv) and fv > 0:
            out[str(d)[:10]] = fv
    return out


def rebase_compare(series, bench_series, n: int) -> dict | None:
    """Rebaser aksje og hjemmebørs-indeks til 0,0 % på første felles handelsdag i vinduet s = series[-n:].
    Bare ekte lukkede kurser alignet på eksakt dato; ingen oppdiktede/interpolerte tall. Returnerer None ved < 2 felles dager."""
    if not series or not bench_series:
        return None
    s = series[-n:]
    if len(s) < 2:
        return None
    bmap = _bench_map(bench_series)
    if not bmap:
        return None
    i0 = None
    v0 = b0 = 0.0
    for i, (d, v) in enumerate(s):
        dd = str(d)[:10]
        if v is not None and math.isfinite(v) and v > 0 and dd in bmap:
            i0, v0, b0 = i, float(v), bmap[dd]
            break
    if i0 is None:
        return None
    dates = [str(d)[:10] for d, _ in s]
    tk: list[float | None] = []
    bm: list[float | None] = []
    common = 0
    for i, (d, v) in enumerate(s):
        if i < i0:
            tk.append(None)
            bm.append(None)
            continue
        dd = dates[i]
        tv = round((float(v) / v0 - 1.0) * 100.0, 2) if (v is not None and math.isfinite(v) and v > 0) else None
        bv = round((bmap[dd] / b0 - 1.0) * 100.0, 2) if dd in bmap else None
        if tv is not None and bv is not None:
            common += 1
        tk.append(tv)
        bm.append(bv)
    if common < 2:
        return None
    last_i = next((i for i in range(len(s) - 1, -1, -1) if tk[i] is not None and bm[i] is not None), i0)
    last_tk = tk[last_i]
    last_bm = bm[last_i]
    return {
        "dates": dates,
        "tk": tk,
        "bm": bm,
        "i0": i0,
        "base_date": dates[i0],
        "last_date": dates[last_i],
        "last_tk": last_tk,
        "last_bm": last_bm,
        "last_diff": round(last_tk - last_bm, 2) if (last_tk is not None and last_bm is not None) else None,
    }


def _idx_ge(s, d):
    return next((i for i, (dd, _) in enumerate(s) if dd >= d), None)


def _pct(x, W):
    return f"{x / W * 100:.2f}"


def _nearest_val(vals: list[float | None], idx: int) -> float | None:
    """Finn verdi på indeks idx, eller nærmeste gyldige kurs i nabolaget ved enkeltdags-hull."""
    if 0 <= idx < len(vals) and vals[idx] is not None:
        return vals[idx]
    for off in range(1, min(6, len(vals))):
        if idx - off >= 0 and vals[idx - off] is not None:
            return vals[idx - off]
        if idx + off < len(vals) and vals[idx + off] is not None:
            return vals[idx + off]
    return None


def cluster_paper_markers(
    paper_markers,
    s,
    fx,
    fy,
    *,
    W: int = 600,
    H: int = 240,
    min_dx: float = 14.0,
    values: list[float | None] | None = None,
) -> list[dict]:
    """Klyng kjøp (▲) for seg og salg (▼) for seg når flere porteføljer handler på samme dato eller nærmere enn min_dx px.
    Kjøp (under kurven) og salg (over kurven) på samme dato holdes alltid adskilt."""
    if not paper_markers or not s:
        return []
    lo_d, hi_d = s[0][0], s[-1][0]
    vals = values if values is not None else [v for _, v in s]
    by_kind: dict[str, list[dict]] = {"Kjøp": [], "Salg": []}
    for pm in paper_markers:
        pd_ = str(pm.get("date") or "")[:10]
        if not pd_ or not (lo_d <= pd_ <= hi_d):
            continue
        jp = _idx_ge(s, pd_)
        if jp is None:
            continue
        yv = _nearest_val(vals, jp)
        if yv is None:
            continue
        kind = "Kjøp" if (pm.get("kind") or "Kjøp") == "Kjøp" else "Salg"
        by_kind[kind].append({
            "kind": kind,
            "date": pd_,
            "x": float(fx(jp)),
            "y": float(fy(yv)),
            "book": str(pm.get("book") or ""),
            "reason": str(pm.get("reason") or f"{kind} {pd_[8:10]}.{pd_[5:7]}"),
        })
    clusters: list[dict] = []
    for kind in ("Kjøp", "Salg"):
        pts = sorted(by_kind[kind], key=lambda p: (p["x"], p["date"], p["book"]))
        for p in pts:
            if clusters and clusters[-1]["kind"] == kind and abs(p["x"] - clusters[-1]["anchor_x"]) < min_dx:
                c = clusters[-1]
                c["items"].append(p)
                c["count"] = len(c["items"])
                # Plasser markøren på siste (eller midtre) punktet i klyngen så trekanten holder seg på kurven
                mid = c["items"][len(c["items"]) // 2]
                c["x"] = mid["x"]
                c["y"] = mid["y"]
            else:
                clusters.append({
                    "kind": kind,
                    "anchor_x": p["x"],
                    "x": p["x"],
                    "y": p["y"],
                    "items": [p],
                    "count": 1,
                })
    return clusters


def _paper_markers_html(clusters: list[dict], W: int, H: int) -> str:
    """Render triangelmarkører (▲ under kurven for kjøp, ▼ over kurven for salg) med ev. ×N-teller og kompakt popover."""
    if not clusters:
        return ""
    out: list[str] = []
    for c in clusters:
        is_buy = c["kind"] == "Kjøp"
        cls = "pcpb-buy" if is_buy else "pcpb-sell"
        # Kjøp rett under kurven (y + 10 px), salg rett over kurven (y - 10 px)
        y_px = min(H - 6.0, c["y"] + 10.0) if is_buy else max(6.0, c["y"] - 10.0)
        x_pct = c["x"] / W * 100.0
        y_pct = y_px / H * 100.0
        ico = (
            '<svg class="pcpb-ico" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">'
            '<polygon points="6,1.5 11,10.5 1,10.5" fill="#22c55e" stroke="#0d1117" stroke-width="1.5" stroke-linejoin="round"/></svg>'
            if is_buy else
            '<svg class="pcpb-ico" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">'
            '<polygon points="1,1.5 11,1.5 6,10.5" fill="#ef4444" stroke="#0d1117" stroke-width="1.5" stroke-linejoin="round"/></svg>'
        )
        cnt = f'<span class="pcpb-cnt">×{c["count"]}</span>' if c["count"] > 1 else ""
        rows = "".join(f'<span class="pcpb-row">{E(it["reason"])}</span>' for it in c["items"])
        aria = " · ".join(it["reason"] for it in c["items"])
        below = " pcpb-low" if y_pct > 62.0 else ""
        out.append(
            f'<button type="button" class="pcpb {cls}{below}" data-k="{E(c["kind"])}" data-n="{c["count"]}" '
            f'aria-label="{E(aria)}" style="left:{x_pct:.2f}%;top:{y_pct:.2f}%">'
            f'{ico}{cnt}<span class="tip" role="tooltip">{rows}</span></button>'
        )
    return "".join(out)


def _grid_and_axes(
    lo: float,
    hi: float,
    fy,
    fx,
    dates: list[str],
    W: int,
    H: int,
    *,
    last_val: float | None,
    currency: str,
    is_pct: bool,
    lab: str,
) -> tuple[str, str, str]:
    """Bygg horisontale hjelpelinjer (SVG), høyre Y-akse (.pcy) med valuta + siste-kurs-pille, og bunn X-akse (.pcx)."""
    td = _nice_ticks(lo, hi, 5)
    tm = _nice_ticks(lo, hi, 4)
    step_d = (td[1] - td[0]) if len(td) >= 2 else 1.0
    step_m = (tm[1] - tm[0]) if len(tm) >= 2 else 1.0
    dec_d = 1 if (is_pct and abs(step_d) < 1.0) else 0
    dec_m = 1 if (is_pct and abs(step_m) < 1.0) else 0

    grid_parts: list[str] = []
    y_parts: list[str] = []
    head_txt = "%" if is_pct else currency
    if head_txt:
        y_parts.append(f'<span class="pcy-cur">{E(head_txt)}</span>')

    # UxBot 22.12: siste-kurs-pillen clampes til [plotTop + 10 px, plotBottom - 10 px]; ticks innen ±14 px skjules
    yl_px = None
    if last_val is not None and math.isfinite(last_val):
        yl_px = max(PAD_TOP + PILL_CLAMP, min(H - PAD_BOT - PILL_CLAMP, fy(last_val)))
    for ticks, cls_g, cls_y, dec in ((td, "pcg-d", "pcy-d", dec_d), (tm, "pcg-m", "pcy-m", dec_m)):
        for v in ticks:
            yv = fy(v)
            yp = yv / H * 100.0
            grid_parts.append(
                f'<line class="pcg {cls_g}" x1="0" x2="{W}" y1="{yv:.1f}" y2="{yv:.1f}" '
                f'stroke="rgba(148,163,184,0.08)" stroke-width="1" vector-effect="non-scaling-stroke"/>'
            )
            txt = _fmt_pct_tick(v, dec) if is_pct else _fmt_price(v)
            # Unngå at øverste tick krasjer med valuta-hodet
            if head_txt and yp < 10.5:
                continue
            if yl_px is not None and abs(yv - yl_px) < TICK_GAP:
                continue
            y_parts.append(f'<span class="pcy-tk {cls_y}" style="top:{yp:.2f}%">{E(txt)}</span>')

    if last_val is not None and math.isfinite(last_val):
        yl_pct = yl_px / H * 100.0
        ltxt = _fmt_pct(last_val) if is_pct else _fmt_price(last_val, pill=True)
        y_parts.append(f'<span class="pcy-last" style="top:{yl_pct:.2f}%">{E(ltxt)}</span>')

    x_parts: list[str] = []
    for target, cls_x in ((5, "pcx-d"), (4, "pcx-m")):
        xt = _x_ticks(dates, target, lab)
        for k, (idx, txt) in enumerate(xt):
            xp = fx(idx) / W * 100.0
            edge = " pcx-first" if k == 0 else (" pcx-last" if k == len(xt) - 1 else "")
            x_parts.append(f'<span class="pcx-tk {cls_x}{edge}" style="left:{xp:.2f}%">{E(txt)}</span>')

    return "".join(grid_parts), f'<div class="pcy" aria-hidden="true">{"".join(y_parts)}</div>', f'<div class="pcx" aria-hidden="true">{"".join(x_parts)}</div>'


def events(s, bands) -> list[tuple]:
    """(type, dato, periode) for Inn/Ut innenfor vinduet s. «på lista fra før» (loggstart) er ingen Inn-hendelse."""
    if not s:
        return []
    lo, hi = s[0][0], s[-1][0]
    out = []
    for b in bands or ():
        if not b.get("first") and lo <= b["inn"] <= hi:
            out.append(("Inn", b["inn"], b))
        if b.get("ut") and lo <= b["ut"] <= hi:
            out.append(("Ut", b["ut"], b))
    return sorted(out, key=lambda e: e[1])


def _bands(s, bands, fx, W, H):
    """Dempet grått bakgrunnsfelt (rgba(148,163,184,0.08), uten vertikale sidekanter eller kant-etiketter)
    for perioder på kandidatlista, samt stiplet toppkant ved datahull og hover-tooltip."""
    bd, gp, ov = "", "", ""
    for b in bands or ():
        ix = [i for i, (dd, _) in enumerate(s) if dd >= b["inn"] and (b["ut"] is None or dd < b["ut"])]
        tip = E(b.get("tip") or b.get("title") or "")
        if ix:
            x0, x1 = fx(ix[0]), fx(ix[-1])
            if x1 - x0 < 2:
                x0, x1 = x0 - 1, x1 + 1
            bd += f'<rect class="pcband" x="{x0:.1f}" y="0" width="{x1 - x0:.1f}" height="{H}" fill="rgba(148,163,184,0.08)"/>'
            ov += (f'<span class="pcbd" tabindex="0" aria-label="{tip}" style="left:{_pct(x0, W)}%;width:{_pct(x1 - x0, W)}%">'
                   f'<span class="tip">{tip}</span></span>')
        for g0, g1 in b.get("gap_ranges") or ():
            gi = [i for i, (dd, _) in enumerate(s) if g0 <= dd <= g1]
            if gi:
                x0, x1 = fx(gi[0]) - 2, fx(gi[-1]) + 2
            else:
                j = _idx_ge(s, g0)
                if j is None or j == 0 or not (s[0][0] <= g0 <= s[-1][0]):
                    continue
                xm = (fx(j - 1) + fx(j)) / 2
                x0, x1 = xm - 3, xm + 3
            gp += (f'<line class="pcgap" x1="{x0:.1f}" x2="{x1:.1f}" y1="0.5" y2="0.5" stroke="#8b949e" stroke-width="1" '
                   f'stroke-dasharray="3 2" vector-effect="non-scaling-stroke"/>')
    return bd, gp, ov


def _inn_markers(s, bands, fx, W, H, currency: str = "", reasons: dict | None = None):
    """UxBot 22.12: diskret «Inn»-markør langs X-aksen (y = plotBottom - 8 px) + tynn stiplet vertikal strek opp
    gjennom inngangsdatoen. Samme på linjegraf og lysestaker. Tooltip: «Tatt inn dd.mm.åååå · kurs valuta · grunn»."""
    line_svg, ov = "", ""
    yb = H - PAD_BOT - 8
    for typ, dd, b in events(s, bands):
        if typ != "Inn":
            continue
        i = _idx_ge(s, dd)
        if i is None:
            continue
        x = fx(i)
        v = s[i][1]
        parts = [f"Tatt inn {dd[8:10]}.{dd[5:7]}.{dd[0:4]}"]
        if v is not None:
            parts.append((_fmt_price(v, pill=True) + (" " + currency if currency else "")).strip())
        why = (reasons or {}).get(dd)
        if why:
            parts.append(why)
        tip = E(" · ".join(parts))
        line_svg += (f'<line class="pcentl" x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{yb:.1f}" stroke="rgba(148,163,184,0.35)" '
                     f'stroke-width="1" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>')
        edge = " pcent-r" if x / W > 0.7 else (" pcent-l" if x / W < 0.3 else "")
        ov += (f'<span class="pcent{edge}" tabindex="0" role="img" aria-label="{tip}" data-d="{E(dd)}" '
               f'style="left:{x / W * 100:.2f}%;top:{yb / H * 100:.2f}%"><span class="tip">{tip}</span></span>')
    return line_svg, ov


def svg(
    series,
    n,
    mark_date=None,
    W=600,
    H=240,
    bands=None,
    *,
    first_entry_date=None,
    paper_markers=None,
    currency: str = "",
    lab: str = "",
    ticker: str = "",
    ohlc_map: dict | None = None,
    inn_reasons: dict | None = None,
):
    full = series
    sm = _sma([v for _, v in full])
    s, m = full[-n:], sm[-n:]
    okv = [v for _, v in s if v is not None]
    if len(okv) < 2:
        return ""
    vals = okv + [v for v in m if v is not None]
    cds = _candles(s, ohlc_map, lab)
    if cds:
        vals = vals + [k["h"] for k in cds] + [k["l"] for k in cds]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1.0
    L = len(s)
    fx = lambda i: PAD_X + i * (W - 2 * PAD_X) / max(1, L - 1)
    fy = lambda v: PAD_TOP + (hi - v) * (H - PAD_TOP - PAD_BOT) / (hi - lo)
    xs = range(L)
    dates = [str(d)[:10] for d, _ in s]
    cdl_svg, cdl_tip = _candles_svg(cds, fx, fy, W)
    p1, p1_gap, gaps = _price_paths(dates, [v for _, v in s], fx, fy, ticker)
    p2 = _path(xs, m, fx, fy)

    ov = ""
    if mark_date and bands:
        for i, (dd, v) in enumerate(s):
            if dd == mark_date and v is not None:
                ov = f'<span class="pcdot" aria-hidden="true" style="left:{fx(i) / W * 100:.2f}%;top:{fy(v) / H * 100:.2f}%"></span>'
    bd, gp, ov_b = _bands(s, bands, fx, W, H)
    inn_l, ov_inn = _inn_markers(s, bands, fx, W, H, currency=currency, reasons=inn_reasons)
    clusters = cluster_paper_markers(paper_markers, s, fx, fy, W=W, H=H)
    ov_pb = _paper_markers_html(clusters, W, H)
    ov_gap = _gap_markers_html(gaps, W, H, lab=lab, pb_clusters=clusters)

    last_val = next((v for _, v in reversed(s) if v is not None), None)
    grid_svg, y_axis, x_axis = _grid_and_axes(
        lo, hi, fy, fx, dates, W, H, last_val=last_val, currency=currency, is_pct=False, lab=lab
    )
    gap_path = (
        f'<path class="pcpx-gap" d="{p1_gap}" fill="none" stroke="{COL}" stroke-width="1.8" '
        f'stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>'
        if p1_gap else ""
    )

    cdl_attr = (f' data-c="{E(json.dumps(cdl_tip, ensure_ascii=False, separators=(",", ":")))}"' if cdl_tip else "")
    return (
        f'<div class="pcgrid"><div class="pcarea{" has-cdl" if cdl_svg else ""}"{cdl_attr}>'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Sluttkurs siste {n} handelsdager">'
        f'{bd}{grid_svg}{gp}{inn_l}'
        f'<path class="pcsma" d="{p2}" fill="none" stroke="{COL}" stroke-width="1.2" stroke-dasharray="4 3" opacity=".7" vector-effect="non-scaling-stroke"/>'
        f'<path class="pcpx" d="{p1}" fill="none" stroke="{COL}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>{gap_path}{cdl_svg}</svg>'
        f'<span class="pcvx" hidden></span><div class="pcctip" hidden></div>'
        f'<div class="pcl">{ov_b}{ov}{ov_gap}{ov_pb}{ov_inn}</div>'
        f'<svg class="pcdraw" data-p="{E(lab)}" data-n="{L}" data-lo="{lo:.6g}" data-hi="{hi:.6g}" aria-hidden="true"></svg>'
        f'<div class="pcdl" aria-hidden="true"></div></div>'
        f'{y_axis}{x_axis}<div class="pccorner" aria-hidden="true"></div></div>'
    )


def svg_compare(
    series,
    bench_series,
    bench_name: str,
    n: int,
    mark_date=None,
    W=600,
    H=240,
    bands=None,
    *,
    first_entry_date=None,
    paper_markers=None,
    ticker: str = "",
    lab: str = "",
) -> str:
    """SVG for sammenligningsmodus: aksje og hjemmebørs-indeks rebasert til 0,0 % i valgt periode, med egen %-Y-akse,
    stiplet 0 %-linje, %-pille på siste punkt og kompakt forklaringslinje som oppdateres ved hover/klikk."""
    cmp = rebase_compare(series, bench_series, n)
    if not cmp:
        return ""
    s = series[-n:]
    tk, bm, dates = cmp["tk"], cmp["bm"], cmp["dates"]
    vals = [v for v in tk if v is not None] + [v for v in bm if v is not None] + [0.0]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi, lo = lo + 1.0, lo - 1.0
    L = len(s)
    fx = lambda i: PAD_X + i * (W - 2 * PAD_X) / max(1, L - 1)
    fy = lambda v: PAD_TOP + (hi - v) * (H - PAD_TOP - PAD_BOT) / (hi - lo)
    xs = range(L)
    p_tk, p_tk_gap, gaps_c = _price_paths(dates, tk, fx, fy, ticker)
    p_bm = _path(xs, bm, fx, fy)
    y0 = fy(0.0)
    zline = (
        f'<line class="pczero" x1="0" x2="{W}" y1="{y0:.1f}" y2="{y0:.1f}" '
        f'stroke="#8b949e" stroke-width="1" stroke-dasharray="3 3" opacity=".6" vector-effect="non-scaling-stroke"/>'
    )
    ov = ""
    if mark_date and bands:
        for i, (dd, _) in enumerate(s):
            if dd == mark_date and tk[i] is not None:
                ov = f'<span class="pcdot" aria-hidden="true" style="left:{fx(i) / W * 100:.2f}%;top:{fy(tk[i]) / H * 100:.2f}%"></span>'
    bd, gp, ov_b = _bands(s, bands, fx, W, H)
    clusters = cluster_paper_markers(paper_markers, s, fx, fy, W=W, H=H, values=tk)
    ov_pb = _paper_markers_html(clusters, W, H)
    ov_gap_c = _gap_markers_html(gaps_c, W, H, lab=lab, pb_clusters=clusters)
    gap_path_c = (
        f'<path class="pcpx-gap" d="{p_tk_gap}" fill="none" stroke="{COL}" stroke-width="1.8" '
        f'stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>'
        if p_tk_gap else ""
    )

    last_tk_v = next((v for v in reversed(tk) if v is not None), cmp["last_tk"])
    grid_svg, y_axis, x_axis = _grid_and_axes(
        lo, hi, fy, fx, dates, W, H, last_val=last_tk_v, currency="", is_pct=True, lab=lab
    )

    ld = cmp["last_date"]
    ld_no = f"{ld[8:10]}.{ld[5:7]}.{ld[:4]}"
    d_tk = _fmt_pct(cmp["last_tk"]) if cmp["last_tk"] is not None else "–"
    d_bm = _fmt_pct(cmp["last_bm"]) if cmp["last_bm"] is not None else "–"
    d_pp = _fmt_pp(cmp["last_diff"]) if cmp["last_diff"] is not None else "–"
    default_ro = f"{ld_no} · {d_tk} mot {bench_name} {d_bm} ({d_pp})"
    payload = E(json.dumps({"n": bench_name, "t": ticker, "d": dates, "a": tk, "b": bm, "r": default_ro}, separators=(",", ":")))
    leg = (
        f'<div class="pcleg" data-cmp="{payload}">'
        f'<span class="pcsw"><i class="pcsw-tk"></i>{E(ticker or "Aksje")}</span>'
        f'<span class="pcsw"><i class="pcsw-bm"></i>{E(bench_name)}</span>'
        f'<span class="pcro">{E(default_ro)}</span></div>'
    )
    return (
        f'{leg}<div class="pcgrid pcplot"><div class="pcarea">'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Utvikling i prosent mot {E(bench_name)} siste {n} handelsdager">'
        f'{bd}{grid_svg}{gp}{zline}'
        f'<path class="pcbm" d="{p_bm}" fill="none" stroke="{BENCH_COL}" stroke-width="1.5" stroke-dasharray="5 3" opacity=".9" vector-effect="non-scaling-stroke"/>'
        f'<path class="pctk" d="{p_tk}" fill="none" stroke="{COL}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>{gap_path_c}</svg>'
        f'<div class="pcl"><span class="pcxh" aria-hidden="true" hidden></span>{ov_b}{ov}{ov_gap_c}{ov_pb}</div></div>'
        f'{y_axis}{x_axis}<div class="pccorner" aria-hidden="true"></div></div>'
    )


def entry_point(series, periods, entry_date=None):
    """AnalBot 11.11: innkurspunktet = innkursens price_date i GJELDENDE listeperiode (samme som avkastningen i Siden-raden,
    since.from_period). Ikke på lista nå / ingen perioder / price_date uten sluttkurs i serien: None (ingen punkt, aldri flyttet)."""
    if not periods or periods[-1].get("ut") is not None or not series or not entry_date:
        return None
    d = str(entry_date)[:10]
    return d if d in {x for x, v in series if v is not None} else None


def html(
    ticker: str,
    series,
    mark_date=None,
    upd: str | None = None,
    periods=None,
    *,
    first_entry_date=None,
    paper_markers=None,
    header_html: str = "",
    note_html: str = "",
    bench: tuple[str, list] | None = None,
    currency: str = "",
    ohlc=None,
    vol=None,
) -> str:
    if not series:
        return ""
    if ohlc is None:
        ohlc = globals()["ohlc"](ticker)
    if vol is None:
        vol = volume(ticker)
    omap = _ohlc_map(ohlc)
    mark_date = entry_point(series, periods, mark_date)
    b_name, b_ser = (bench[0], bench[1]) if (bench and len(bench) == 2 and bench[0] and bench[1]) else (None, None)
    pms = list(paper_markers or ())
    has_paper = len(pms) > 0
    has_buy = any((m.get("kind") or "Kjøp") == "Kjøp" for m in pms)
    has_sell = any((m.get("kind") or "") == "Salg" for m in pms)

    inn_reasons = _inn_reasons(ticker, periods)
    rows = []
    has_cmp = False
    for lab, n in PERIODS:
        g = svg(
            series, n, mark_date, bands=periods, first_entry_date=first_entry_date,
            paper_markers=pms, currency=currency, lab=lab, ticker=ticker, ohlc_map=omap, inn_reasons=inn_reasons,
        )
        if not g:
            continue
        gc = (
            svg_compare(
                series, b_ser, b_name, n, mark_date, bands=periods, first_entry_date=first_entry_date,
                paper_markers=pms, ticker=ticker, lab=lab,
            )
            if b_name and b_ser else ""
        )
        if gc:
            has_cmp = True
        rows.append((lab, g, gc, n))
    if not rows:
        return ""
    has_cdl = any("has-cdl" in r[1] for r in rows)
    has_obv = bool(vol)

    panes, btns = [], []
    for k_i, (lab, g, gc, n) in enumerate(rows):
        on = lab == DEFAULT
        btns.append(f'<button type="button" class="pcb" aria-pressed="{"true" if on else "false"}" data-p="{lab}">{lab}</button>')
        if has_cmp:
            cmp_body = gc or '<p class="mut pcnocmp">Indeksdata mangler for denne perioden.</p>'
            inner = f'<div class="pcv pcv-px">{g}</div><div class="pcv pcv-cmp" hidden>{cmp_body}</div>'
        else:
            inner = g
        if has_obv:
            inner += _obv_html(series, vol, n, lab, ticker, k_i)
        panes.append(f'<div class="pcp" data-p="{lab}"{"" if on else " hidden"}>{inner}</div>')
    if not any(b for b in btns if 'aria-pressed="true"' in b):
        btns[-1] = btns[-1].replace('aria-pressed="false"', 'aria-pressed="true"')
        panes[-1] = panes[-1].replace(" hidden", "", 1)

    # Av/på-brytere i verktøylinja
    sma_btn = '<button type="button" class="pctog pctog-sma" aria-pressed="true"><span class="pctog-d" aria-hidden="true">┄</span> 50d snitt</button>'
    pb_btn = (
        '<button type="button" class="pctog pctog-pb" aria-pressed="true"><span class="pctog-tri" aria-hidden="true">▲▼</span> Papirhandler</button>'
        if has_paper else ""
    )
    onl_btn = (
        '<button type="button" class="pctog pctog-onl" aria-pressed="true" '
        'title="Vis/skjul På lista-felt og Inn-markører" aria-label="På lista: vis/skjul felt og Inn-markører">På lista</button>'
        if periods else ""
    )
    cmp_btn = (
        f'<button type="button" class="pccmp" aria-pressed="false" data-bench="{E(b_name)}" '
        f'aria-label="Sammenlign med {E(b_name)}" title="Sammenlign med {E(b_name)}">'
        f'vs {E(b_name)}</button>'
        if has_cmp else ""
    )
    obv_btn = (
        '<button type="button" class="pctog pctog-obv" aria-pressed="false" '
        'title="On-Balance Volume — eget volum-underpanel" aria-label="OBV: On-Balance Volume — eget volum-underpanel">OBV</button>'
        if has_obv else ""
    )
    sty_html = (
        '<span class="pcsep" aria-hidden="true"></span>'
        '<div class="pcsty" role="group" aria-label="Graftype">'
        '<button type="button" class="pcsty-b" data-s="line" aria-pressed="true" aria-label="Linjegraf" title="Linjegraf">'
        + _ico15('<path d="M1.5 11.5l3.5-4 3 2.5 5-6.5"/>') + '</button>'
        f'<button type="button" class="pcsty-b" data-s="cdl" aria-pressed="false" aria-label="Lysestaker (OHLC)" '
        f'title="{"Lysestaker (OHLC)" if has_cdl else "Lysestaker mangler OHLC-data"}"{"" if has_cdl else " disabled"}>'
        + _ico15('<path d="M4.5 1.5v13M11.5 2.5v11"/><rect x="2.8" y="4" width="3.4" height="7" rx=".5" fill="currentColor"/>'
                 '<rect x="9.8" y="5" width="3.4" height="5" rx=".5"/>') + '</button></div>'
    )

    # Kompakt inline-legend rett under verktøylinja (viser kun aktive lag)
    leg_items = [
        '<span class="pcil pcil-px"><i class="pcil-l"></i>Kurs</span>',
        '<span class="pcil pcil-sma"><i class="pcil-d"></i>50d snitt</span>',
    ]
    if has_cmp and b_name:
        leg_items.append(f'<span class="pcil pcil-bm"><i class="pcil-dbm"></i>{E(b_name)}</span>')
    if periods:
        leg_items.append('<span class="pcil pcil-band"><i class="pcil-b"></i>På lista</span>')
        leg_items.append('<span class="pcil pcil-inn"><i class="pcil-inn-i">▲</i>Inn</span>')
    if has_buy:
        leg_items.append('<span class="pcil pcil-buy"><i class="pcil-up">▲</i>Kjøp</span>')
    if has_sell:
        leg_items.append('<span class="pcil pcil-sell"><i class="pcil-dn">▼</i>Salg</span>')
    if has_cdl:
        leg_items.append('<span class="pcil pcil-wk">Ukentlige lysestaker (5Å)</span>')
    inleg = f'<div class="pcileg" aria-label="Tegnforklaring">{"".join(leg_items)}</div>'

    tools_html = _tools_html(ticker, series, currency)
    u = f" · {upd[8:10]}.{upd[5:7]}" if upd else ""
    full = f"Kilde: Yahoo Finance, daglige sluttkurser{' · oppdatert ' + upd[8:10] + '.' + upd[5:7] if upd else ''}"

    cmp_js = (
        'const cb=c.querySelector(".pccmp");'
        'if(cb){cb.addEventListener("click",()=>{const on=cb.getAttribute("aria-pressed")!=="true";'
        'cb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("cmp-on",on);'
        'c.querySelectorAll(".pcv-px").forEach(v=>v.hidden=on);'
        'c.querySelectorAll(".pcv-cmp").forEach(v=>v.hidden=!on);'
        'if(sb){sb.disabled=on;if(on){sb.setAttribute("aria-disabled","true");sb.title="Kun i kursmodus"}'
        'else{sb.removeAttribute("aria-disabled");sb.removeAttribute("title")}}clsPop()});'
        'const fP=v=>v==null?"–":(Math.abs(Math.round(v*10)/10)===0?"0,0\u00a0%":(v<0?"\u2212":"+")+(Math.abs(v).toFixed(1).replace(".",","))+"\u00a0%");'
        'const fD=v=>v==null?"–":(Math.abs(Math.round(v*10)/10)===0?"0,0\u00a0pp":(v<0?"\u2212":"+")+(Math.abs(v).toFixed(1).replace(".",","))+"\u00a0pp");'
        'c.querySelectorAll(".pcv-cmp").forEach(v=>{const lg=v.querySelector(".pcleg"),pl=v.querySelector(".pcarea");'
        'if(!lg||!pl)return;let D;try{D=JSON.parse(lg.dataset.cmp)}catch{return}'
        'const ro=lg.querySelector(".pcro"),xh=pl.querySelector(".pcxh"),L=D.d.length;'
        'const upd=ev=>{const R=pl.getBoundingClientRect();if(!R.width||L<2)return;'
        'const rx=Math.max(0,Math.min(1,(ev.clientX-R.left)/R.width)),i=Math.round(rx*(L-1));'
        'const dd=D.d[i],a=D.a[i],b=D.b[i];if(!dd)return;'
        'if(xh){xh.hidden=false;xh.style.left=(i/(L-1)*100).toFixed(2)+"%"}'
        'const dno=dd.slice(8,10)+"."+dd.slice(5,7)+"."+dd.slice(0,4);'
        'const diff=(a!=null&&b!=null)?a-b:null;'
        'ro.textContent=dno+" · "+fP(a)+" mot "+D.n+" "+fP(b)+" ("+fD(diff)+")"};'
        'const rst=()=>{if(xh)xh.hidden=true;ro.textContent=D.r};'
        'pl.addEventListener("pointermove",upd);pl.addEventListener("click",upd);pl.addEventListener("pointerleave",rst)})}'
    ) if has_cmp else ""

    return (
        f'<div class="card pc nofold" id="kursgraf">{header_html}'
        f'<div class="pch"><h2 class="pct">Kurs</h2>'
        f'<div class="pcleft"><div class="pcbs" role="group" aria-label="Periode">{"".join(btns)}</div>'
        f'{sty_html}<span class="pcsep" aria-hidden="true"></span>{tools_html}</div>'
        f'<div class="pctogs" role="group" aria-label="Graflag">{sma_btn}{obv_btn}{onl_btn}{pb_btn}{cmp_btn}</div></div>'
        f'<div class="pchint" hidden></div>{inleg}{"".join(panes)}'
        f'{_periods_html(periods)}{note_html}'
        f'<p class="mut pcs">Yahoo{u} <span class="ri" tabindex="0" aria-expanded="false" aria-label="{full}">ⓘ<span class="tip">{full}</span></span></p>'
        '<script>(()=>{const c=document.getElementById("kursgraf");if(!c)return;'
        'const clsPop=()=>c.querySelectorAll(".pcpb.is-open,.pcgap-i.is-open").forEach(x=>x.classList.remove("is-open"));'
        'c.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>{'
        'c.querySelectorAll(".pcb").forEach(x=>x.setAttribute("aria-pressed",x===b?"true":"false"));'
        'c.querySelectorAll(".pcp").forEach(p=>p.hidden=p.dataset.p!==b.dataset.p);clsPop()}));'
        'const sb=c.querySelector(".pctog-sma");'
        'if(sb)sb.addEventListener("click",()=>{if(sb.disabled)return;const on=sb.getAttribute("aria-pressed")!=="true";'
        'sb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("sma-off",!on)});'
        'const pb=c.querySelector(".pctog-pb");'
        'if(pb)pb.addEventListener("click",()=>{const on=pb.getAttribute("aria-pressed")!=="true";'
        'pb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("pb-off",!on);clsPop()});'
        + TIP_JS + cmp_js +
        'c.querySelectorAll(".pcbd").forEach(x=>{x.addEventListener("pointerenter",pcTip);x.addEventListener("focus",pcTip)});'
        'c.querySelectorAll(".pcpb,.pcgap-i").forEach(x=>{'
        'x.addEventListener("pointerenter",pcTip);x.addEventListener("focus",pcTip);'
        'x.addEventListener("click",ev=>{ev.stopPropagation();const was=x.classList.contains("is-open");clsPop();'
        'if(!was){x.classList.add("is-open");pcTip({currentTarget:x})}})});'
        'document.addEventListener("click",clsPop)})()</script>'
        '<script>' + DRAW_JS + '</script><script>' + STYLE_JS + '</script><script>' + ONL_JS + '</script></div>'
    )


def _ico15(body: str) -> str:
    return ('<svg class="pcti" width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>')


def _ico(body: str) -> str:
    return ('<svg class="pcti" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
            f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>')


TOOL_ICONS = {
    "cursor": '<path d="M3.5 2.5l9 5-4 1-1.6 4z"/>',
    "trend": '<circle cx="3.5" cy="12.5" r="1.6"/><circle cx="12.5" cy="3.5" r="1.6"/><path d="M4.7 11.3l6.6-6.6"/>',
    "hline": '<path d="M1.5 8h4.3M10.2 8h4.3"/><circle cx="8" cy="8" r="1.9" fill="currentColor"/>',
    "measure": '<rect x="1.5" y="5" width="13" height="6" rx="1"/><path d="M4.5 5v2.5M7 5v1.8M9.5 5v2.5M12 5v1.8"/>',
    "lock": ('<rect x="3" y="7" width="10" height="7" rx="1.5"/>'
             '<path class="pcl-open" d="M5.5 7V5a2.5 2.5 0 0 1 4.9-.7"/><path class="pcl-closed" d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/>'),
    "delete": '<path d="M2.5 4.5h11M6 4.5V3h4v1.5M4 4.5l.7 9h6.6l.7-9M6.8 7v4.5M9.2 7v4.5"/>',
}
TOOL_LABELS = {
    "cursor": "Markør",
    "trend": "Trendlinje (2 punkter)",
    "hline": "Horisontal linje (1 punkt)",
    "measure": "Mål endring og handelsdager",
    "lock": "Lås tegninger",
    "delete": "Slett tegning",
}


def _tools_html(ticker: str, series, currency: str) -> str:
    """UxBot 22.12: 6 tegne-/måleknapper (Markør, Trendlinje, Horisontal linje, Mål | Lås, Slett) + inline Tøm alle-popover."""
    tail = [(str(d)[:10], v) for d, v in series][-1260:]
    ser = json.dumps({"d": [d for d, _ in tail], "v": [None if v is None else round(float(v), 4) for _, v in tail]},
                     separators=(",", ":"))
    btn = []
    for t in ("cursor", "trend", "hline", "measure", "sep", "lock", "delete"):
        if t == "sep":
            btn.append('<span class="pcsep pcsep-t" aria-hidden="true"></span>')
            continue
        lab = TOOL_LABELS[t]
        pressed = ' aria-pressed="true"' if t == "cursor" else (' aria-pressed="false"' if t != "delete" else "")
        dis = " disabled" if t == "delete" else ""
        btn.append(f'<button type="button" class="pctool pctool-{t}" data-tool="{t}" title="{lab}" aria-label="{lab}"{pressed}{dis}>'
                   f'{_ico(TOOL_ICONS[t])}</button>')
    pop = ('<div class="pcdelpop" role="dialog" aria-label="Tøm alle tegninger" hidden>Tøm alle (<span class="pcdel-n">0</span>)? '
           '<button type="button" class="pcdel-ok">Tøm</button><button type="button" class="pcdel-no">Avbryt</button></div>')
    return (f'<div class="pctools" role="group" aria-label="Tegneverktøy" data-tk="{E(ticker)}" data-cur="{E(currency or "")}" '
            f"data-ser='{E(ser)}'>{''.join(btn)}{pop}</div>")


DRAW_JS = '(()=>{const c=document.getElementById("kursgraf");if(!c)return;const T=c.querySelector(".pctools");if(!T)return;\nlet D;try{D=JSON.parse(T.dataset.ser)}catch(e){return}\nconst tk=T.dataset.tk||"",cur=T.dataset.cur||"",K="st_chart_drawings_v1_"+tk,N=D.d.length,NS="http://www.w3.org/2000/svg";\nconst hint=c.querySelector(".pchint"),pop=c.querySelector(".pcdelpop"),mob=()=>matchMedia("(max-width:599px)").matches;\nlet S={locked:false,items:[]};try{const o=JSON.parse(localStorage.getItem(K)||"null");if(o&&Array.isArray(o.items))S={locked:!!o.locked,items:o.items}}catch(e){}\nconst save=()=>{try{localStorage.setItem(K,JSON.stringify(S))}catch(e){}};\nlet mT=0,tool="cursor",sel=-1,pend=null,meas=null,drag=null,mdown=null;\nconst B=n=>T.querySelector(\'[data-tool="\'+n+\'"]\');\nconst fN=(v,d)=>Math.abs(v).toFixed(d).replace(".",",").replace(/\\B(?=(\\d{3})+(?!\\d))/g,"\\u00a0");\nconst sg=v=>v<0?"\\u2212":"+";\nconst idxOf=ds=>{let lo=0,hi=N-1;if(ds<=D.d[0])return 0;if(ds>=D.d[N-1])return N-1;while(hi-lo>1){const m=(lo+hi)>>1;if(D.d[m]<=ds)lo=m;else hi=m}return(ds.localeCompare(D.d[lo])===0)?lo:lo};\nconst pane=()=>{const p=[...c.querySelectorAll(".pcp")].find(x=>!x.hidden);if(!p)return null;const o=p.querySelector(".pcv-px .pcdraw")||p.querySelector(".pcdraw");if(!o||o.closest("[hidden]"))return null;return o};\nconst geo=o=>{const r=o.getBoundingClientRect(),L=+o.dataset.n,lo=+o.dataset.lo,hi=+o.dataset.hi,off=N-L,w=r.width,h=r.height;\nconst X=i=>(6+(i-off)*588/Math.max(1,L-1))/600*w,Y=p=>(22+(hi-p)*204/(hi-lo))/240*h;\nconst I=x=>Math.max(off,Math.min(N-1,Math.round(off+(x/w*600-6)*(L-1)/588))),P=y=>hi-(y/h*240-22)*(hi-lo)/204;\nreturn{r,w,h,off,L,X,Y,I,P}};\nconst el=(n,a,p)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e};\nconst pt=(ev,o,G,snap)=>{const x=ev.clientX-G.r.left,y=ev.clientY-G.r.top,i=G.I(x);let p=G.P(y);const cv=D.v[i];if(snap&&cv!=null&&Math.abs(G.Y(cv)-y)<=12)p=cv;return{d:D.d[i],p:p}};\nconst fmtP=p=>fN(p,p>=1000?0:2);\nfunction render(){c.querySelectorAll(".pcdraw").forEach(o=>{o.innerHTML="";const l=o.parentNode.querySelector(".pcdl");if(l)l.innerHTML=""});\nconst o=pane();if(!o)return;const G=geo(o);if(!G.w||!G.h)return;const m=mob(),lay=o.parentNode.querySelector(".pcdl");\no.setAttribute("viewBox","0 0 "+G.w+" "+G.h);const cid="pcclip-"+o.dataset.p;\nconst df=el("defs",{},o),cp=el("clipPath",{id:cid},df);el("rect",{x:0,y:0,width:G.w,height:G.h},cp);\nconst g=el("g",{"clip-path":"url(#"+cid+")"},o);\nS.items.forEach((it,k)=>{const on=k===sel&&!S.locked;\nif(it.t==="trend"){const x1=G.X(idxOf(it.a[0])),y1=G.Y(it.a[1]),x2=G.X(idxOf(it.b[0])),y2=G.Y(it.b[1]);\nel("line",{x1,y1,x2,y2,stroke:"#f59e0b","stroke-width":on?2.25:1.75,class:"pcd-tr"},g);\nconst hit=el("line",{x1,y1,x2,y2,stroke:"transparent","stroke-width":m?22:14,class:"pcd-hit","data-k":k},g);\nif(on)[[x1,y1,"a"],[x2,y2,"b"]].forEach(([x,y,w])=>el("circle",{cx:x,cy:y,r:m?7:5,fill:"#0f172a",stroke:"#f59e0b","stroke-width":2,class:"pcd-anc","data-k":k,"data-a":w},g))}\nelse if(it.t==="hline"){const y=G.Y(it.p);\nel("line",{x1:0,x2:G.w,y1:y,y2:y,stroke:"#38bdf8","stroke-width":on?2:1.5,"stroke-dasharray":on?"none":"5 3",class:"pcd-hl"},g);\nel("line",{x1:0,x2:G.w,y1:y,y2:y,stroke:"transparent","stroke-width":m?22:14,class:"pcd-hit","data-k":k},g);\nif(lay&&y>=0&&y<=G.h){const s=document.createElement("span");s.className="pcd-pill";s.style.top=y+"px";s.textContent=fmtP(it.p);lay.appendChild(s)}}});\nif(pend&&(tool==="trend")&&pend.b){el("line",{x1:G.X(idxOf(pend.d)),y1:G.Y(pend.p),x2:G.X(idxOf(pend.b.d)),y2:G.Y(pend.b.p),stroke:"#f59e0b","stroke-width":1.75,"stroke-dasharray":"4 4",opacity:.75},g)}\nif(meas&&lay){const ia=idxOf(meas.a.d),ib=idxOf(meas.b.d),xa=G.X(ia),xb=G.X(ib),ya=G.Y(meas.a.p),yb=G.Y(meas.b.p),dv=meas.b.p-meas.a.p,up=dv>=0,\nfc=up?"rgba(34,197,94,0.16)":"rgba(239,68,68,0.16)",sc=up?"#22c55e":"#ef4444",mc=up?"rgba(34,197,94,0.55)":"rgba(239,68,68,0.55)";\nconst x0=Math.min(xa,xb),y0=Math.min(ya,yb),bw=Math.abs(xb-xa),bh=Math.abs(yb-ya);\nel("rect",{x:x0,y:y0,width:bw,height:bh,fill:fc,stroke:sc,"stroke-width":1,class:"pcd-mbox"},g);\nel("line",{x1:x0+bw/2,x2:x0+bw/2,y1:y0,y2:y0+bh,stroke:mc,"stroke-width":1},g);el("line",{x1:x0,x2:x0+bw,y1:y0+bh/2,y2:y0+bh/2,stroke:mc,"stroke-width":1},g);\nconst pc=meas.a.p?dv/meas.a.p*100:0,nd=Math.abs(ib-ia),d1=D.d[Math.min(ia,ib)],d2=D.d[Math.max(ia,ib)];\nconst pl=document.createElement("div");pl.className="pcd-mpill "+(up?"up":"dn");\nconst l1=document.createElement("b");l1.textContent=sg(dv)+fN(pc,1)+"\\u00a0% ("+sg(dv)+fN(dv,2)+(cur?"\\u00a0"+cur:"")+")";\nconst l2=document.createElement("span");l2.className="pcd-ml2";l2.textContent=nd+" handelsdager"+(G.w>=480?" \\u00b7 "+d1.slice(8,10)+"."+d1.slice(5,7)+"\\u2013"+d2.slice(8,10)+"."+d2.slice(5,7):"");\npl.appendChild(l1);pl.appendChild(l2);\nif(m){const x=document.createElement("button");x.type="button";x.className="pcd-mx";x.setAttribute("aria-label","Fjern måling");x.textContent="\\u00d7";x.addEventListener("click",ev=>{ev.stopPropagation();if(Date.now()-mT<450)return;meas=null;pend=null;render()});pl.appendChild(x)}\nlay.appendChild(pl);const pw=pl.offsetWidth,ph=pl.offsetHeight;let L=x0+bw/2-pw/2,Tp=up?y0-ph-6:y0+bh+6;\nL=Math.max(0,Math.min(G.w-pw,L));Tp=Math.max(0,Math.min(G.h-ph,Tp));pl.style.left=L+"px";pl.style.top=Tp+"px"}\nsync()}\nfunction sync(){const cmp=c.classList.contains("cmp-on");\nT.querySelectorAll(".pctool[data-tool]").forEach(b=>{const t=b.dataset.tool;if(["cursor","trend","hline","measure"].includes(t))b.setAttribute("aria-pressed",t===tool?"true":"false")});\nconst dis=(n,v)=>{const b=B(n);if(b)b.disabled=v};dis("trend",S.locked||cmp);dis("hline",S.locked||cmp);dis("measure",cmp);\nconst lk=B("lock");if(lk){lk.setAttribute("aria-pressed",S.locked?"true":"false");lk.classList.toggle("is-locked",S.locked)}\ndis("delete",S.locked||!S.items.length);\nconst act=tool!=="cursor"||!!drag;c.classList.toggle("pcd-active",act);if(act)c.querySelectorAll(".pcpb.is-open,.pcgap-i.is-open,.pcent.is-open").forEach(x=>x.classList.remove("is-open"));c.classList.toggle("pcd-locked",S.locked);\nc.querySelectorAll(".pcdraw").forEach(o=>{o.style.touchAction=act?"none":"";o.style.pointerEvents=tool!=="cursor"?"all":"none";o.style.cursor=tool!=="cursor"?"crosshair":""});\nif(hint){const tx=tool==="trend"?(mob()?"Trykk start- og sluttpunkt":"Klikk start- og sluttpunkt \\u00b7 Esc avbryter"):tool==="hline"?"Klikk kursnivå i grafen":tool==="measure"?(mob()?"Trykk 2 punkter for å måle":"Dra eller klikk 2 punkter for å måle"):"";hint.textContent=tx;hint.hidden=!tx}}\nconst setTool=t=>{tool=t;pend=null;if(t!=="measure")meas=null;closePop();render()};\nconst closePop=()=>{if(pop)pop.hidden=true};\nT.addEventListener("click",ev=>ev.stopPropagation());\nT.querySelectorAll(".pctool[data-tool]").forEach(b=>b.addEventListener("click",()=>{if(b.disabled)return;const t=b.dataset.tool;\nif(t==="lock"){S.locked=!S.locked;if(S.locked)sel=-1;save();closePop();render();return}\nif(t==="delete"){if(S.locked||!S.items.length)return;if(sel>=0){S.items.splice(sel,1);sel=-1;save();render();return}\nif(pop){pop.querySelector(".pcdel-n").textContent=S.items.length;pop.hidden=!pop.hidden}return}\nsetTool(tool===t&&t!=="cursor"?"cursor":t)}));\nif(pop){pop.querySelector(".pcdel-ok").addEventListener("click",()=>{S.items=[];sel=-1;save();closePop();render()});pop.querySelector(".pcdel-no").addEventListener("click",closePop)}\nc.querySelectorAll(".pcdraw").forEach(o=>{\no.addEventListener("pointerdown",ev=>{const G=geo(o);if(tool==="cursor")return;ev.preventDefault();ev.stopPropagation();\nif(tool==="hline"){if(S.locked)return;const q=pt(ev,o,G,true);S.items.push({t:"hline",p:q.p});sel=S.items.length-1;save();setTool("cursor");return}\nif(tool==="trend"){if(S.locked)return;const q=pt(ev,o,G,true);if(!pend){pend={d:q.d,p:q.p,b:q};render()}else{S.items.push({t:"trend",a:[pend.d,pend.p],b:[q.d,q.p]});sel=S.items.length-1;save();setTool("cursor")}return}\nif(tool==="measure"){const q=pt(ev,o,G,true);if(!pend){pend=q;meas={a:q,b:q};mdown={x:ev.clientX,y:ev.clientY,t:ev.pointerType};try{o.setPointerCapture(ev.pointerId)}catch(e){}}else{meas.b=q;pend=null;mdown=null;mT=Date.now()}render()}});\no.addEventListener("pointermove",ev=>{if(tool==="cursor")return;const G=geo(o);\nif(tool==="trend"&&pend){pend.b=pt(ev,o,G,true);render()}\nelse if(tool==="measure"&&pend&&(ev.pointerType!=="touch")){meas.b=pt(ev,o,G,true);render()}});\no.addEventListener("pointerup",ev=>{if(tool==="measure"&&pend&&mdown&&mdown.t!=="touch"&&Math.hypot(ev.clientX-mdown.x,ev.clientY-mdown.y)>5){meas.b=pt(ev,o,geo(o),true);pend=null;mT=Date.now();render()}mdown=null});\no.addEventListener("click",ev=>ev.stopPropagation())});\nc.addEventListener("pointerdown",ev=>{const h=ev.target.closest&&ev.target.closest(".pcd-hit,.pcd-anc");if(!h||tool!=="cursor"||S.locked)return;\nev.preventDefault();ev.stopPropagation();const k=+h.dataset.k,o=h.closest(".pcdraw"),G=geo(o);sel=k;closePop();\nconst q0=pt(ev,o,G,false);drag={k,a:h.dataset.a||null,i0:idxOf(q0.d),p0:q0.p,orig:JSON.parse(JSON.stringify(S.items[k])),o};render();\nconst mv=e=>{const G2=geo(o),q=pt(e,o,G2,!!drag.a),it=S.items[k],di=idxOf(q.d)-drag.i0,dp=q.p-drag.p0,O=drag.orig;\nconst sh=ds=>D.d[Math.max(0,Math.min(N-1,idxOf(ds)+di))];\nif(it.t==="hline")it.p=O.p+dp;else if(drag.a)it[drag.a]=[q.d,q.p];else{it.a=[sh(O.a[0]),O.a[1]+dp];it.b=[sh(O.b[0]),O.b[1]+dp]}render()};\nconst up=()=>{document.removeEventListener("pointermove",mv);document.removeEventListener("pointerup",up);drag=null;save();render()};\ndocument.addEventListener("pointermove",mv);document.addEventListener("pointerup",up)},true);\nc.addEventListener("click",ev=>{if(ev.target.closest&&ev.target.closest(".pcd-hit,.pcd-anc"))ev.stopPropagation()},true);\ndocument.addEventListener("click",ev=>{if(c.contains(ev.target)&&ev.target.closest(".pcdelpop"))return;let ch=false;\nif(sel>=0&&!drag){sel=-1;ch=true}if(meas&&!pend&&Date.now()-mT>450&&!(ev.target.closest&&ev.target.closest(".pcdraw,.pcd-mpill"))){meas=null;ch=true}closePop();if(ch)render()});\ndocument.addEventListener("keydown",ev=>{const tg=ev.target,inp=tg&&(tg.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName));\nif(ev.key==="Escape"){pend=null;meas=null;sel=-1;closePop();setTool("cursor")}\nelse if((ev.key==="Delete"||ev.key==="Backspace")&&!inp&&sel>=0&&!S.locked){ev.preventDefault();S.items.splice(sel,1);sel=-1;save();render()}});\nc.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>{pend=null;meas=null;requestAnimationFrame(render)}));\nconst cb=c.querySelector("button[data-bench]");if(cb)cb.addEventListener("click",()=>{if(c.classList.contains("cmp-on")){tool="cursor";pend=null;meas=null}requestAnimationFrame(render)});\nlet rt;addEventListener("resize",()=>{clearTimeout(rt);rt=setTimeout(render,80)});render()})()'

DRAW_CSS = """.pch{min-height:36px;gap:6px 8px}.pcleft{display:flex;align-items:center;gap:8px;flex-wrap:wrap;position:relative}
.pcsep{display:inline-block;width:1px;height:18px;background:rgba(255,255,255,0.12);flex:0 0 1px}
.pctools{display:flex;align-items:center;gap:4px;position:relative}
.pctool{display:inline-flex;align-items:center;justify-content:center;height:30px;min-width:32px;padding:0 7px;border-radius:6px;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.10);color:#cbd5e1;cursor:pointer;flex:0 0 auto}
.pctool[aria-pressed=true]:not(.pctool-lock):not(.pctool-cursor){background:rgba(59,130,246,0.22);border-color:#3b82f6;color:#93c5fd}
.pctool-cursor[aria-pressed=true]{border-color:rgba(255,255,255,0.22);color:#e2e8f0}
.pctool-lock[aria-pressed=true]{background:rgba(245,158,11,0.18);border-color:#f59e0b;color:#fcd34d}
.pctool:disabled{opacity:.35;cursor:not-allowed}
.pctool-lock .pcl-closed,.pctool-lock.is-locked .pcl-open{display:none}.pctool-lock.is-locked .pcl-closed{display:inline}
.pcdelpop{position:absolute;top:calc(100% + 4px);right:0;z-index:20;white-space:nowrap;font-size:12px;color:#e6edf3;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:6px 8px;box-shadow:0 6px 18px rgba(0,0,0,.45);display:flex;align-items:center;gap:6px}
.pcdelpop[hidden]{display:none}.pcdelpop button{font:inherit;font-size:12px;padding:3px 8px;border-radius:4px;border:1px solid #30363d;background:none;color:#e6edf3;cursor:pointer}.pcdelpop .pcdel-ok{background:#dc2626;border-color:#dc2626;color:#fff}
.pchint{font-size:12px;color:#94a3b8;height:20px;line-height:20px;margin:0}.pchint[hidden]{display:none}
.pcarea>svg.pcdraw{position:absolute;inset:0;width:100%;height:100%;overflow:hidden;pointer-events:none;z-index:3}
.pcd-hit,.pcd-anc{pointer-events:stroke;cursor:move}.pcd-anc{pointer-events:all}.pcd-locked .pcd-hit,.pcd-locked .pcd-anc{pointer-events:none}
.pcdl{position:absolute;inset:0;pointer-events:none;z-index:4}
.pcd-pill{position:absolute;right:-58px;transform:translateY(-50%);background:#0284c7;color:#fff;font-size:12px;font-weight:700;line-height:14px;font-variant-numeric:tabular-nums;border-radius:4px;padding:2px 5px;white-space:nowrap}
.pcd-mpill{position:absolute;display:flex;flex-direction:column;align-items:center;color:#fff;font-size:12px;line-height:16px;font-variant-numeric:tabular-nums;border-radius:6px;padding:4px 8px;box-shadow:0 4px 12px rgba(0,0,0,0.45);white-space:nowrap;pointer-events:none}
.pcd-mpill.up{background:#16a34a}.pcd-mpill.dn{background:#dc2626}.pcd-mpill b{font-weight:700}.pcd-ml2{opacity:.9}
.pcd-mx{position:absolute;top:-10px;right:-10px;width:22px;height:22px;border-radius:11px;border:0;background:#0f172a;color:#fff;font-size:14px;line-height:22px;padding:0;cursor:pointer;pointer-events:auto}
.pcd-active .pcarea>svg.pcdraw{cursor:crosshair}
.pcd-active .pcpb,.pcd-active .pcgap-i,.pcd-active .pcbd,.pcd-active .pcent{pointer-events:none}
@media(max-width:599px){.pcleft{width:100%}.pcleft>.pcsep{display:none}
.pctools{width:100%;display:flex;gap:6px;overflow-x:auto;padding:4px 0;flex-wrap:nowrap}
.pctool{min-width:44px;min-height:44px;height:44px}.pctool .pcti{width:18px;height:18px}
.pcdelpop{right:auto;left:0;position:fixed;top:auto}.pcd-pill{right:-48px}}"""


# Posisjonerer popover/verktøytips innenfor grafboksen [0, W] (maks 260 px for papirhandler, 240 px for bånd).
TIP_JS = (
    'function pcTip(e){const el=e.currentTarget,t=el.querySelector(".tip"),p=el.closest(".pcarea")||el.closest(".pcp");if(!t||!p)return;'
    'const lim=el.classList.contains("pcpb")?260:240,P=p.getBoundingClientRect(),W=P.width,a=el.getBoundingClientRect();'
    't.style.maxWidth=Math.min(lim,W)+"px";t.style.left="0px";t.style.right="auto";'
    'const tw=Math.min(t.getBoundingClientRect().width||lim,W),x0=a.left-P.left,cx=x0+a.width/2;'
    'let L=cx-tw/2;if(L+tw>W)L=W-tw;if(L<0)L=0;t.style.left=(L-x0)+"px"}'
)


def _inn_reasons(ticker: str, periods) -> dict:
    """{inn-dato: «Hold · sterk kvartalsrapport»} fra Inn-raden i loggen (posisjon.why_in). Mangler: ingen grunn i tooltip."""
    out: dict = {}
    if not periods:
        return out
    try:
        from . import posisjon as _P
        c = _P.ctx()
        for b in periods:
            if b.get("first") or not b.get("inn"):
                continue
            w = _P.why_in(ticker, b["inn"], c)
            if w.get("chips"):
                out[b["inn"]] = " · ".join(x for x, _ in w["chips"])
    except Exception:
        return {}
    return out


def _periods_html(periods) -> str:
    from .ov_changes import periods_html
    return periods_html(periods or [])


CSS = """.pc{padding-top:8px;padding-bottom:8px}.pch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px 8px;margin-bottom:4px}.pcbs{display:flex;gap:6px;margin-bottom:0}.pctogs{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.pcb{min-height:32px;height:32px;min-width:44px;padding:0 10px;border:1px solid #30363d;border-radius:6px;background:none;color:inherit;font:inherit;font-size:13px;cursor:pointer}
.pcb[aria-pressed=true]{border-color:#58a6ff;color:#58a6ff}
.pctog,.pccmp{min-height:32px;height:32px;padding:0 10px;border:1px solid #30363d;border-radius:6px;background:none;color:#cbd5e1;font:inherit;font-size:13px;cursor:pointer;white-space:nowrap;display:inline-flex;align-items:center;gap:5px}
.pctog[aria-pressed=true],.pccmp[aria-pressed=true]{border-color:#58a6ff;color:#58a6ff;background:rgba(88,166,255,.12)}
.pctog:disabled,.pctog[aria-disabled=true]{opacity:.42;cursor:not-allowed;border-color:#30363d;color:#94a3b8;background:none}
.pctog-d{color:#58a6ff;font-size:12px}.pctog-tri{font-size:12px;letter-spacing:-1px;color:#94a3b8}
.pcileg{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;margin:0 0 6px;font-size:12px;line-height:16px;color:#94a3b8}
.pcil{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.pcil-l{display:inline-block;width:14px;height:0;border-top:2px solid #58a6ff}
.pcil-d{display:inline-block;width:14px;height:0;border-top:1.5px dashed #58a6ff;opacity:.85}
.pcil-dbm{display:inline-block;width:14px;height:0;border-top:1.5px dashed #94a3b8}
.pcil-b{display:inline-block;width:12px;height:10px;border-radius:2px;background:rgba(148,163,184,.22)}
.pcil-up{font-style:normal;font-size:12px;color:#22c55e;line-height:1}.pcil-dn{font-style:normal;font-size:12px;color:#ef4444;line-height:1}
.pcil-bm{display:none}.cmp-on .pcil-bm{display:inline-flex}.cmp-on .pcil-sma,.sma-off .pcil-sma{display:none}.pb-off .pcil-buy,.pb-off .pcil-sell{display:none}
.sma-off .pcsma{display:none}.pb-off .pcpb{display:none}
.pcp{position:relative;overflow-x:clip}.pcv-cmp{position:relative}
.pcgrid{display:grid;grid-template-columns:minmax(0,1fr) 60px;grid-template-rows:240px 22px;align-items:stretch}
.pcarea{position:relative;grid-column:1;grid-row:1;min-width:0;height:100%}
.pcarea>svg{display:block;width:100%;height:100%}.pcl{position:absolute;inset:0}
.pcy{position:relative;grid-column:2;grid-row:1;border-left:1px solid rgba(148,163,184,.12);user-select:none}
.pcy-cur{position:absolute;top:0;right:4px;font-size:12px;line-height:16px;font-weight:600;color:#94a3b8}
.pcy-tk{position:absolute;right:4px;transform:translateY(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcy-last{position:absolute;right:2px;transform:translateY(-50%);z-index:2;padding:1px 5px;border-radius:4px;background:#2563eb;color:#fff;font-size:12px;line-height:16px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcy-m,.pcg-m,.pcx-m{display:none}
.pcx{position:relative;grid-column:1;grid-row:2;height:22px;user-select:none}
.pcx-tk{position:absolute;top:4px;transform:translateX(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcx-first{transform:none}.pcx-last{transform:translateX(-100%)}
.pccorner{grid-column:2;grid-row:2;border-left:1px solid rgba(148,163,184,.12)}
.pcleg{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;margin:0 0 4px;font-size:12px;line-height:16px;color:#cbd5e1}.pcsw{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.pcsw-tk{display:inline-block;width:14px;height:0;border-top:2px solid #58a6ff}.pcsw-bm{display:inline-block;width:14px;height:0;border-top:2px dashed #94a3b8}.pcro{color:#94a3b8;font-variant-numeric:tabular-nums}.pcnocmp{font-size:13px;margin:8px 0}
.pcdot{position:absolute;z-index:3;width:6px;height:6px;margin:-3px 0 0 -3px;border-radius:50%;background:#94a3b8;box-shadow:0 0 0 1.5px #0d1117;pointer-events:none}
.pcxh{position:absolute;top:0;bottom:0;width:1px;background:rgba(203,213,225,.45);pointer-events:none;z-index:2}
.pcs{font-size:12px;margin:4px 0 0;line-height:16.5px;text-align:right}.pct{display:none}
.pcbd{position:absolute;top:0;bottom:0;z-index:1;outline-offset:-2px}
.pcpb{position:absolute;z-index:5;width:24px;height:24px;margin:-12px 0 0 -12px;padding:0;border:0;background:transparent;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;color:#e6edf3}
.pcpb-ico{display:block;width:12px;height:12px;flex:0 0 auto;pointer-events:none}
.pcpb-cnt{position:absolute;left:calc(50% + 7px);top:50%;transform:translateY(-50%);font-size:12px;line-height:14px;font-weight:700;color:#e6edf3;text-shadow:0 1px 2px #0d1117;pointer-events:none;white-space:nowrap}
.pcbd .tip,.pcpb .tip{display:none;position:absolute;top:calc(100% + 4px);left:0;z-index:8;width:max-content;max-width:240px;white-space:pre-line;overflow-wrap:anywhere;box-sizing:border-box;font-size:12px;line-height:17px;color:#e6edf3;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:6px 8px;text-align:left;box-shadow:0 6px 18px rgba(0,0,0,.45)}
.pcpb .tip{max-width:260px}.pcpb.pcpb-low .tip{top:auto;bottom:calc(100% + 4px)}
.pcpb-row{display:block}.pcpb-row+.pcpb-row{margin-top:4px;padding-top:4px;border-top:1px solid rgba(148,163,184,.16)}
.pcgap-i{position:absolute;z-index:4;width:24px;height:24px;margin:-12px 0 0 -12px;padding:0;border:0;background:transparent;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;color:#e2e8f0}
.pcgap-dot{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:50%;background:#161b22;border:1px solid rgba(148,163,184,.65);font-size:12px;line-height:1;font-weight:700;color:#e2e8f0;box-shadow:0 1px 3px rgba(0,0,0,.5);pointer-events:none}
.pcgap-i:hover .pcgap-dot,.pcgap-i:focus .pcgap-dot,.pcgap-i.is-open .pcgap-dot{border-color:#58a6ff;color:#58a6ff}
.pcgap-i .tip{display:none;position:absolute;top:calc(100% + 4px);left:0;z-index:8;width:max-content;max-width:240px;white-space:normal;overflow-wrap:anywhere;box-sizing:border-box;font-size:12px;line-height:17px;color:#e6edf3;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:6px 8px;text-align:left;box-shadow:0 6px 18px rgba(0,0,0,.45)}
.pcgap-i.pcgap-low .tip{top:auto;bottom:calc(100% + 4px)}
.pcgap-row{display:block}.pcgap-row strong{display:block;font-weight:600;color:#f1f5f9}.pcgap-per{display:block;color:#94a3b8;font-variant-numeric:tabular-nums}
.pcgap-row+.pcgap-row{margin-top:4px;padding-top:4px;border-top:1px solid rgba(148,163,184,.16)}
.pcbd .tip{top:28px}.pcbd:hover .tip,.pcbd:focus .tip,.pcpb:hover .tip,.pcpb:focus .tip,.pcpb.is-open .tip{display:block}.pcgap-i:hover .tip,.pcgap-i:focus .tip,.pcgap-i.is-open .tip{display:block}
@media(max-width:599px){.card.pc{padding:4px 10px;margin:0 0 12px}
.pch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;height:auto;gap:6px;margin-bottom:4px}.pct{display:block;font-size:14px;margin:0}
.pcbs{margin:0;gap:4px}.pcb{min-height:44px;height:44px;min-width:44px;padding:0 10px;font-size:13px}
.pctogs{width:100%;gap:6px}.pctog,.pccmp{min-height:44px;height:44px;padding:0 12px;font-size:13px}
.pcgrid{grid-template-columns:minmax(0,1fr) 50px;grid-template-rows:170px 22px}
.pcy-d,.pcg-d,.pcx-d{display:none}.pcy-m,.pcg-m,.pcx-m{display:block}
.pcpb{width:44px;height:44px;margin:-22px 0 0 -22px}.pcgap-i{width:44px;height:44px;margin:-22px 0 0 -22px}
.pcs{font-size:12px;margin:4px 0 0;line-height:13.2px}}"""


def write_json(ticker, series, path, upd=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ticker": ticker, "source": "Yahoo Finance", "updated": upd, "close": series}, separators=(",", ":")))

CSS += "\n" + DRAW_CSS


STYLE_JS = (
    '(()=>{const c=document.getElementById("kursgraf");if(!c)return;'
    'const KS="st_chart_style_v1",KO="st_chart_obv_v1";'
    'const g=k=>{try{return localStorage.getItem(k)}catch(e){return null}},st=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};'
    'const SB=[...c.querySelectorAll(".pcsty-b")],CB=c.querySelector(\'.pcsty-b[data-s="cdl"]\'),OB=c.querySelector(".pctog-obv"),'
    'XB=c.querySelector("button[data-bench]"),hasC=!!c.querySelector(".pccdl");'
    'let sty=(g(KS)==="cdl"&&hasC)?"cdl":"line",obv=!!OB&&g(KO)==="1";'
    'const per=()=>{const b=c.querySelector(\'.pcb[aria-pressed="true"]\');c.dataset.per=b?b.dataset.p:""};'
    'const cm=()=>!!XB&&XB.getAttribute("aria-pressed")==="true";'
    'const ap=()=>{const m=cm(),e=(sty==="cdl"&&!m&&hasC)?"cdl":"line";c.classList.toggle("cdl-on",e==="cdl");'
    'SB.forEach(b=>b.setAttribute("aria-pressed",b.dataset.s===e?"true":"false"));'
    'if(CB){CB.disabled=m||!hasC;CB.title=m?"Lysestaker er av i sammenligningsmodus":(hasC?"Lysestaker (OHLC)":"Lysestaker mangler OHLC-data")}'
    'c.classList.toggle("obv-on",obv);if(OB)OB.setAttribute("aria-pressed",obv?"true":"false");per()};'
    'SB.forEach(b=>b.addEventListener("click",ev=>{ev.stopPropagation();if(b.disabled)return;sty=b.dataset.s;st(KS,sty);ap()}));'
    'if(OB)OB.addEventListener("click",()=>{obv=!obv;st(KO,obv?"1":"0");ap()});'
    'c.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>setTimeout(ap,0)));'
    'if(XB)XB.addEventListener("click",ap);'
    'c.querySelectorAll(".pcp").forEach(p=>{const dr=p.querySelector(".pcdraw");if(!dr)return;const L=+dr.dataset.n||0;if(L<2)return;'
    'const M=p.querySelector(".pcv-px .pcarea")||p.querySelector(".pcarea"),O=p.querySelector(".pcobv-a"),'
    'VX=[...p.querySelectorAll(".pcvx")],tip=M?M.querySelector(".pcctip"):null,ov=p.querySelector(".pcobv-v");'
    'let C=null,V=null;try{if(M&&M.dataset.c)C=JSON.parse(M.dataset.c)}catch(e){}try{if(O&&O.dataset.v)V=JSON.parse(O.dataset.v)}catch(e){}'
    'const hv=ev=>{const R=ev.currentTarget.getBoundingClientRect();if(!R.width)return;'
    'let i=Math.round(((ev.clientX-R.left)/R.width*600-6)/588*(L-1));i=Math.max(0,Math.min(L-1,i));'
    'const xp=((6+i*588/(L-1))/600*100).toFixed(2)+"%";'
    'if(c.classList.contains("obv-on"))VX.forEach(v=>{v.hidden=false;v.style.left=xp});'
    'if(ov&&V){const v=V[i];ov.textContent=v==null?"–":v}'
    'if(tip&&C&&c.classList.contains("cdl-on")&&!cm()){const k=C.find(r=>i>=r[0]&&i<=r[1]);'
    'if(k){tip.hidden=false;tip.innerHTML="";const a=[k[2],"Åpning "+k[3],"Høy "+k[4],"Lav "+k[5],"Slutt "+k[6],k[7]];'
    'a.forEach((t,j)=>{const s=document.createElement("span");s.textContent=t;if(j===0)s.className="pcct-d";tip.appendChild(s)})}'
    'else tip.hidden=true}};'
    'const lv=()=>{VX.forEach(v=>v.hidden=true);if(ov)ov.textContent=ov.dataset.last||"–";if(tip)tip.hidden=true};'
    'p.querySelectorAll(".pcarea,.pcobv-a").forEach(a=>{a.addEventListener("pointermove",hv);a.addEventListener("pointerdown",hv);'
    'a.addEventListener("pointerleave",lv)})});'
    'ap()})()'
)

ONL_JS = (
    '(()=>{const c=document.getElementById("kursgraf");if(!c)return;const K="st_chart_onlist_v1";'
    'const g=k=>{try{return localStorage.getItem(k)}catch(e){return null}},st=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};'
    'const B=c.querySelector(".pctog-onl");let on=g(K)!=="0";'
    'const ap=()=>{c.classList.toggle("onl-off",!on);if(B)B.setAttribute("aria-pressed",on?"true":"false")};'
    'if(B)B.addEventListener("click",()=>{on=!on;st(K,on?"1":"0");ap()});'
    'c.querySelectorAll(".pcent").forEach(x=>x.addEventListener("click",ev=>{ev.stopPropagation();if(c.classList.contains("pcd-active"))return;'
    'const w=x.classList.contains("is-open");c.querySelectorAll(".pcent.is-open").forEach(y=>y.classList.remove("is-open"));if(!w)x.classList.add("is-open")}));'
    'document.addEventListener("click",()=>c.querySelectorAll(".pcent.is-open").forEach(x=>x.classList.remove("is-open")));'
    'const yfix=()=>{c.querySelectorAll(".pcgrid").forEach(gr=>{if(!gr.offsetParent)return;'
    'const P=[...gr.querySelectorAll(".pcy-last,.pcd-pill")].map(e=>e.getBoundingClientRect()).filter(r=>r.height>0).map(r=>r.top+r.height/2);'
    'gr.querySelectorAll(".pcy-tk").forEach(t=>{t.classList.remove("pcy-hid");const r=t.getBoundingClientRect();if(!r.height)return;'
    'const m=r.top+r.height/2;if(P.some(y=>Math.abs(y-m)<14))t.classList.add("pcy-hid")})})};'
    'let q=0;const sch=()=>{if(q)return;q=requestAnimationFrame(()=>{q=0;yfix()})};'
    'try{new MutationObserver(sch).observe(c,{subtree:true,childList:true,attributes:true,attributeFilter:["hidden","style"]})}catch(e){}'
    'window.addEventListener("resize",sch);ap();sch()})()'
)

ONL_CSS = """.onl-off .pcband,.onl-off .pcbd,.onl-off .pcent,.onl-off .pcentl,.onl-off .pcil-band,.onl-off .pcil-inn{display:none}
.pcent{position:absolute;z-index:4;width:12px;height:12px;margin:-6px 0 0 -6px;display:flex;align-items:center;justify-content:center;cursor:default}
.pcent::before{content:"";width:0;height:0;border-left:5px solid transparent;border-right:5px solid transparent;border-bottom:8px solid #60a5fa}
.pcent .tip{display:none;position:absolute;bottom:calc(100% + 4px);left:50%;transform:translateX(-50%);z-index:8;width:max-content;max-width:240px;white-space:normal;padding:4px 8px;border-radius:6px;background:#161b22;border:1px solid #30363d;color:#e6edf3;font-size:12px;line-height:16px}
.pcent-r .tip{left:auto;right:-6px;transform:none}.pcent-l .tip{left:-6px;transform:none}
.pcent:hover .tip,.pcent:focus .tip,.pcent.is-open .tip{display:block}
.pcil-inn-i{font-style:normal;font-size:12px;color:#60a5fa;line-height:1}
.pcy-hid{visibility:hidden}
@media (max-width:599px){.pcent{width:24px;height:24px;margin:-12px 0 0 -12px}}"""

STYLE_CSS = """.pcsty{display:inline-flex;gap:0;border:1px solid rgba(255,255,255,0.10);border-radius:6px;overflow:hidden}
.pcsty-b{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;padding:0;border:0;background:rgba(255,255,255,0.04);color:#cbd5e1;cursor:pointer}
.pcsty-b+.pcsty-b{border-left:1px solid rgba(255,255,255,0.10)}
.pcsty-b[aria-pressed="true"]{background:rgba(59,130,246,0.22);color:#93c5fd}
.pcsty-b:disabled{opacity:.35;cursor:not-allowed}
.pccdl{display:none}.cdl-on .pcarea.has-cdl .pccdl{display:inline}
.cdl-on .pcarea.has-cdl .pcpx,.cdl-on .pcarea.has-cdl .pcpx-gap{display:none}
.pcil-wk{display:none}.cdl-on[data-per="5Å"]:not(.cmp-on) .pcil-wk{display:inline-flex}
.pcctip{position:absolute;top:2px;left:4px;z-index:6;display:flex;flex-wrap:wrap;gap:2px 10px;max-width:calc(100% - 8px);padding:3px 8px;border-radius:6px;background:rgba(13,17,23,.92);border:1px solid #30363d;font-size:12px;line-height:16px;color:#e6edf3;font-variant-numeric:tabular-nums;pointer-events:none}
.pcctip[hidden]{display:none}.pcct-d{color:#94a3b8;font-weight:600}
.pcvx{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed rgba(148,163,184,.55);pointer-events:none;z-index:3}.pcvx[hidden]{display:none}
.pcobv{display:none}.obv-on .pcobv{display:block;border-top:1px solid rgba(255,255,255,0.10)}
.obv-on .pcgrid{grid-template-rows:240px 0}.obv-on .pcgrid>.pcx{visibility:hidden;overflow:hidden}
.pcobv-h{display:flex;align-items:center;gap:8px;height:16px;font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap;overflow:visible;position:relative}
.pcobv-t{font-weight:600}.pcobv-tk{display:none}.cmp-on .pcobv-tk{display:inline}
.pcobv-v{color:#c4b5fd;font-variant-numeric:tabular-nums}.pcobv-note{color:#f59e0b;white-space:normal}
.pcobv-g{display:grid;grid-template-columns:minmax(0,1fr) 60px;grid-template-rows:84px 22px}
.pcobv-a{position:relative;grid-column:1;grid-row:1;min-width:0}.pcobv-a>svg{display:block;width:100%;height:100%}
.pcobv-y{grid-column:2;grid-row:1}.pcobv-x{grid-column:1;grid-row:2}.pcobv-g>.pccorner{grid-column:2;grid-row:2}
.pcobv-msg{margin:0;padding:28px 8px 0;font-size:12px;color:#94a3b8}
@media(max-width:599px){.pcsty-b{width:44px;height:44px}.pcobv-h{height:auto;min-height:16px;flex-wrap:wrap}
.pcobv-g{grid-template-columns:minmax(0,1fr) 50px;grid-template-rows:84px 22px}.obv-on .pcgrid{grid-template-rows:170px 0}}"""

_di = CSS.rindex(DRAW_CSS)
CSS = CSS[:_di] + STYLE_CSS + "\n" + CSS[_di:]

# UxBot 22.12: På lista-bryter, Inn-markør og Y-akse-fiks
CSS = CSS + "\n" + ONL_CSS
