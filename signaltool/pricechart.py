"""Kursgraf på tickersiden: daglige sluttkurser (Yahoo, ekte historikk) + av/på-brytbart stiplet 50-dagers snitt,
egen høyre Y-akse med valuta og siste-kurs-pille, X-akse med datoer, dempet grått bakgrunnsfelt for perioder på
kandidatlista, triangelmarkører (▲/▼) rett på kurslinjen for papirhandler med klynging og popover, samt valgfri
sammenligning mot hjemmebørsens hovedindeks (rebasert til 0,0 % i valgt periode)."""
from __future__ import annotations
import json, math
from datetime import date, datetime, timedelta, timezone
from html import escape as E
from pathlib import Path

PERIODS = [("1M", 22), ("6M", 126), ("1Å", 252), ("5Å", 1260)]
DEFAULT = "6M"
DEFAULT_STYLE = "candle"   # Feelwet/UxBot 22.12; localStorage st_chart_style_v1 overstyrer, "line" når OHLC mangler
RES = [("D", "Daglige barer"), ("U", "Ukentlige barer"), ("M", "Månedlige barer")]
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
SMA50_COL = "#60a5fa"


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


# STALE(ticker, hentet_iso) -> True: disk-cachen er hentet før børsens stengetid og må hentes på nytt. Settes av site.py.
STALE = None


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

    at_disk = dcache.get("at") if isinstance(dcache.get("at"), dict) else {}
    # Bruk fersk dagens disk-cache direkte uten Yahoo-kall
    to_fetch: list[str] = []
    for t in want:
        if use_disk and dt_disk.get(t) == today_s and px_disk.get(t) and ohlc_disk.get(t) and not (STALE and STALE(t, at_disk.get(t))):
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
                        fetch_at = datetime.now(timezone.utc).isoformat()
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
                                at_disk[str(t)] = fetch_at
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
            _save_disk_cache(cpath, {"px": px_disk, "vol": vol_disk, "dates": dt_disk, "at": at_disk, "ohlc": ohlc_disk})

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


def _aggregate_ohlc(rows, keyf) -> list[dict]:
    out: list[dict] = []
    for i, r in enumerate(rows):
        wk = keyf(date.fromisoformat(str(r[0])[:10]))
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


def aggregate_weekly_ohlc(rows) -> list[dict]:
    """Slå sammen daglige (dato, open, high, low, close[, volum]) til ISO-uker: første open, max high, min low,
    siste close, sum volum. i0/i1 er posisjoner i rows."""
    return _aggregate_ohlc(rows, lambda d: tuple(d.isocalendar()[:2]))


def aggregate_monthly_ohlc(rows) -> list[dict]:
    """Som aggregate_weekly_ohlc, men per kalendermåned (YYYY-MM)."""
    return _aggregate_ohlc(rows, lambda d: d.strftime("%Y-%m"))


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
    xax = f'<div class="pcx pcobv-x pcsp-x" aria-hidden="true">{_x_ticks_html(dates, fx, W)}</div>'
    ttl = f'<span class="pcobv-t">OBV<span class="pcobv-tk"> ({E(ticker)})</span></span>'
    info = f'<span class="pcsp-i pcobv-i" tabindex="0" role="button" aria-label="{E(OBV_EXPL)}">ⓘ<span class="tip">{E(OBV_EXPL)}</span></span>'
    off = '<button type="button" class="pcoff" data-off="obv" aria-label="Skru av OBV (Volumflyt)" title="Skru av">×</button>'
    if ow["status"] == "hidden":
        return (f'<div class="pcobv pcsp pcobv-hid" data-k="obv" data-p="{E(lab)}"><div class="pcobv-h pcsp-h">{ttl}{off}{info}</div>'
                f'<div class="pcobv-g pcsp-g"><div class="pcobv-a pcsp-a"><p class="pcobv-msg">{E(ow["msg"])}</p></div>'
                f'<div class="pcobv-y pcsp-y"></div>{xax}<div class="pccorner"></div></div></div>')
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
        f'<div class="pcobv pcsp" data-k="obv" data-p="{E(lab)}"><div class="pcobv-h pcsp-h">{ttl}'
        f'<span class="pcobv-v" data-last="{E(last)}">{E(last)}</span>{off}{info}{note}</div>'
        f'<div class="pcobv-g pcsp-g"><div class="pcobv-a pcsp-a" data-v="{E(txt)}">'
        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="OBV {E(lab)}">'
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgba(168,85,247,0.10)"/>'
        f'<stop offset="1" stop-color="rgba(168,85,247,0)"/></linearGradient></defs>'
        f'<path class="pcobv-f" d="{area}" fill="url(#{gid})" stroke="none"/>'
        f'<path class="pcobv-l" d="{line}" fill="none" stroke="#a855f7" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>'
        f'<span class="pcvx" hidden></span><svg class="pcdraw pcdraw-o" data-k="obv" data-p="{E(lab)}" data-n="{L}" aria-hidden="true"></svg>'
        f'<div class="pcdl" aria-hidden="true"></div></div>'
        f'<div class="pcobv-y pcsp-y pcy" aria-hidden="true">{y_parts}</div>{xax}<div class="pccorner" aria-hidden="true"></div></div></div>'
    )


def cut_closed(pxs: dict, now, *, is_closed) -> dict:
    """AnalBot 22.12 (bindende): bare bekreftede sluttkurser i grafen. Fjerner de siste barene der is_closed(ticker, dato, now) er usann.
    Regelen (børsens stengetid + 30 min, samme som kursen i headeren) gis av site.py. Kutter også volum og OHLC."""
    def cut(t, rows):
        k = len(rows or ())
        while k and not is_closed(t, str(rows[k - 1][0])[:10], now):
            k -= 1
        return rows if k == len(rows or ()) else rows[:k]

    for key in ("vol", "ohlc"):
        src = _CACHE.get(key)
        if src:
            for t in pxs or ():
                if t in src:
                    src[t] = cut(t, src[t])
    return {t: cut(t, rows) for t, rows in (pxs or {}).items()}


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
                "i0": pi,
                "i1": i,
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


MND = ["Jan", "Feb", "Mar", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Des"]


def x_ticks(dates: list[str], xpx, w: float, gap: float, nmin: int, nmax: int) -> list[tuple[int, str, bool, float]]:
    """Adaptiv X-akse (UxBot 22.12): [(indeks, tekst, fet, x i px)]. Samme regler som XT i STYLE_JS.
    > 730 kalenderdager: årstall + kvartal/halvår · 150-730: måneder, årstall ved januar · 45-149: måneder + dag-tall ·
    < 45: DD.MM. Velger det tetteste trinnet som får plass; dag-tall er alltid den faktiske handelsdagen."""
    L = len(dates)
    if L < 2:
        return []
    ds = [str(d)[:10] for d in dates]
    span = (date.fromisoformat(ds[-1]) - date.fromisoformat(ds[0])).days

    def put(i, txt, bold=False):
        hw = len(txt) * 3.6 + 1
        return (i, txt, bold, max(hw, min(w - hw, xpx(i))))

    def cal(k, anchors=(), bold=False):
        out = []
        for i in range(1, L):
            y, m, d = int(ds[i][:4]), int(ds[i][5:7]), int(ds[i][8:10])
            if ds[i][:7] != ds[i - 1][:7]:
                if (y * 12 + m - 1) % k == 0:
                    out.append(put(i, str(y) if m == 1 else MND[m - 1], m == 1 or bold))
            elif sum(a <= d for a in anchors) != sum(a <= int(ds[i - 1][8:10]) for a in anchors):
                out.append(put(i, str(d)))
        return out

    if span > 730:
        steps = [cal(k) for k in (3, 6, 12, 24, 60)]
    elif span >= 150:
        steps = [cal(1, (15,), True)] + [cal(k) for k in (1, 2, 3, 6, 12)]
    elif span >= 45:
        steps = [cal(1, a, True) for a in ((5, 10, 15, 20, 25), (10, 20), (15,), ())]
    else:
        steps = [[put(i, f"{ds[i][8:10]}.{ds[i][5:7]}") for i in range(L) if (L - 1 - i) % k == 0] for k in range(1, L)]
    ok = lambda o, g: all(b[3] - a[3] >= g for a, b in zip(o, o[1:]))

    def trim(o):   # ett merke for mye: ta bort det eldste som ikke er et årstall
        if len(o) == nmax + 1:
            q = next((n for n, t in enumerate(o) if len(t[1]) != 4), 0)
            return o[:q] + o[q + 1:]
        return o
    for f, g in ((list, gap), (trim, gap), (list, gap * 0.7), (trim, gap * 0.7)):
        for o in steps:
            o = f(o)
            if nmin <= len(o) <= nmax and ok(o, g):
                return o
    for o in steps:
        if 2 <= len(o) <= nmax and ok(o, gap):
            return o
    return [put(0, f"{ds[0][8:10]}.{ds[0][5:7]}"), put(L - 1, f"{ds[-1][8:10]}.{ds[-1][5:7]}")]


def _x_ticks_html(dates: list[str], fx, W: int) -> str:
    """Server-tegnet X-akse (PC- og mobilsett). STYLE_JS tegner på nytt etter faktisk bredde."""
    out = []
    for w, gap, lo, hi, cls in ((888, 90, 6, 9, "pcx-d"), (290, 64, 4, 5, "pcx-m")):
        for _, txt, bold, x in x_ticks(dates, lambda i: fx(i) / W * w, w, gap, lo, hi):
            out.append(f'<span class="pcx-tk {cls}{" pcx-b" if bold else ""}" style="left:{x / w * 100:.2f}%">{E(txt)}</span>')
    return "".join(out)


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

    return "".join(grid_parts), f'<div class="pcy" aria-hidden="true">{"".join(y_parts)}</div>', f'<div class="pcx" aria-hidden="true">{_x_ticks_html(dates, fx, W)}</div>'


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


def _inn_tip(dd: str, v, currency: str, reasons: dict | None) -> str:
    parts = [f"Tatt inn {dd[8:10]}.{dd[5:7]}.{dd[0:4]}"]
    if v is not None:
        parts.append((_fmt_price(v, pill=True) + (" " + currency if currency else "")).strip())
    if (reasons or {}).get(dd):
        parts.append(reasons[dd])
    return " · ".join(parts)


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
        tip = E(_inn_tip(dd, v, currency, reasons))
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
        f'<path class="pcsma" d="{p2}" fill="none" stroke="{SMA50_COL}" stroke-width="1.4" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/>'
        f'<path class="pcpx" d="{p1}" fill="none" stroke="{COL}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>{gap_path}{cdl_svg}</svg>'
        f'<span class="pcvx" hidden></span><div class="pcctip" hidden></div>'
        f'<div class="pcl">{ov_b}{ov}{ov_gap}{ov_pb}{ov_inn}</div>'
        f'<svg class="pcdraw" data-k="price" data-p="{E(lab)}" data-n="{L}" data-lo="{lo:.6g}" data-hi="{hi:.6g}" aria-hidden="true"></svg>'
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
    q_events=None,
) -> str:
    if not series:
        return ""
    # AnalBot 22.12: Q-merker bare for amerikanske aksjer; .OL får aldri Q uansett hva kalleren sender inn
    qev = [(str(d)[:10], str(t)) for d, t in (q_events or ()) if str(d)[:10] <= str(series[-1][0])[:10]] if _chart_exchange(ticker) == "US" else []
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
    n_def = 1 + (1 if has_obv else 0) + (1 if qev else 0)   # standard på: SMA 50, volum og Q (der data finnes); STYLE_JS teller på nytt
    ind_btn = (
        '<button type="button" class="pctog pctog-ind" aria-haspopup="dialog" aria-expanded="false" title="Indikatorer">'
        + _ico15('<path d="M1.5 4.5h7M12 4.5h2.5M1.5 11.5H4M7.5 11.5h7"/><circle cx="10.2" cy="4.5" r="1.7"/><circle cx="5.8" cy="11.5" r="1.7"/>')
        + f'<span class="pcib-t">Indikatorer</span><span class="pcib-c"><span class="pcib-p">(</span><span class="pcib-n">{n_def}</span><span class="pcib-p">)</span></span></button>'
    )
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
    sty_html = (
        '<div class="pcres" role="group" aria-label="Oppløsning">'
        + "".join(f'<button type="button" class="pcres-b" data-r="{r}" aria-pressed="{"true" if r == "D" else "false"}" '
                  f'aria-label="{t}" title="{t}">{r}</button>' for r, t in RES)
        + '</div><span class="pcsep" aria-hidden="true"></span>'
        '<div class="pcsty" role="group" aria-label="Graftype">'
        f'<button type="button" class="pcsty-b" data-s="line" aria-pressed="{"false" if has_cdl else "true"}" aria-label="Linjegraf" title="Linjegraf">'
        + _ico15('<path d="M1.5 11.5l3.5-4 3 2.5 5-6.5"/>') + '</button>'
        f'<button type="button" class="pcsty-b" data-s="{DEFAULT_STYLE}" aria-pressed="{"true" if has_cdl else "false"}" aria-label="Lysestaker (OHLC)" '
        f'title="{"Lysestaker (OHLC)" if has_cdl else "Lysestaker mangler OHLC-data"}"{"" if has_cdl else " disabled"}>'
        + _ico15('<path d="M4.5 1.5v13M11.5 2.5v11"/><rect x="2.8" y="4" width="3.4" height="7" rx=".5" fill="currentColor"/>'
                 '<rect x="9.8" y="5" width="3.4" height="5" rx=".5"/>') + '</button></div>'
    )

    # UxBot 22.12: utvidet graf som overlegg i siden (ikke nettleserens fullskjerm). Tittelen fylles fra grafens egne data.
    fs_btn = (
        '<span class="pcfsw"><span class="pcsep" aria-hidden="true"></span>'
        '<button type="button" class="pcfs-b" title="Utvid graf" aria-label="Utvid graf">'
        + _ico15('<path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4M2.4 2.4l3.8 3.8M13.6 2.4L9.8 6.2M13.6 13.6L9.8 9.8M2.4 13.6l3.8-3.8"/>')
        + '</button></span>'
    )
    fs_head = (
        '<div class="pcfsh"><b class="pcfs-t"></b><button type="button" class="pcfs-x" aria-label="Lukk utvidet graf">'
        '✕<span class="pcfs-xt"> Lukk (Esc)</span></button></div>'
    )

    # Kompakt inline-legend rett under verktøylinja (viser kun aktive lag)
    leg_items = [
        '<span class="pcil pcil-px"><i class="pcil-l"></i>Kurs</span>',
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
    leg_items.append('<span class="pcil pcil-wk" hidden></span>')   # «Ukentlige/Månedlige lysestaker» settes av STYLE_JS
    inleg = f'<div class="pcileg" aria-label="Tegnforklaring">{"".join(leg_items)}</div>'

    tools_html = _tools_html(ticker, series, currency)
    data_json = _view_json(ticker, series, omap, vol, periods, inn_reasons, pms, mark_date, currency,
                           bench=(b_name, b_ser) if b_name else None, anchor=first_entry_date, q_events=qev)
    u = f" · {upd[8:10]}.{upd[5:7]}" if upd else ""
    full = f"Kilde: Yahoo Finance, daglige sluttkurser{' · oppdatert ' + upd[8:10] + '.' + upd[5:7] if upd else ''}"

    cmp_js = (
        'const cb=c.querySelector(".pccmp");'
        'if(cb){cb.addEventListener("click",()=>{const on=cb.getAttribute("aria-pressed")!=="true";'
        'cb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("cmp-on",on);'
        'c.querySelectorAll(".pcv-px").forEach(v=>v.hidden=on);'
        'c.querySelectorAll(".pcv-cmp").forEach(v=>v.hidden=!on);'
        'clsPop()});'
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
        f'<div class="card pc nofold{" cdl-on" if has_cdl else ""}" id="kursgraf">{fs_head}{header_html}'
        f'<div class="pch"><h2 class="pct">Kurs</h2>'
        f'<div class="pcleft">{sty_html}{ind_btn}</div>'
        f'<div class="pctogs" role="group" aria-label="Graflag">{pb_btn}{onl_btn}{cmp_btn}</div>{fs_btn}</div>'
        f'<div class="pchint" hidden></div>{inleg}'
        f'<div class="pcbody">{tools_html}<div class="pcmain">{"".join(panes)}'
        f'<div class="pcbot"><div class="pcbs" role="group" aria-label="Periode">{"".join(btns)}</div>'
        '<div class="pcbot-r"><button type="button" class="pcauto" title="Nullstill zoom" aria-label="Auto: nullstill zoom" hidden>Auto</button>'
        f'<p class="mut pcs">Yahoo{u} <span class="ri" tabindex="0" aria-expanded="false" aria-label="{full}">ⓘ<span class="tip">{full}</span></span></p>'
        '</div></div></div></div>'
        f'<script type="application/json" class="pcdata">{data_json}</script>'
        f'{_periods_html(periods)}{note_html}'
        '<script>(()=>{const c=document.getElementById("kursgraf");if(!c)return;'
        'const clsPop=()=>c.querySelectorAll(".pcpb.is-open").forEach(x=>x.classList.remove("is-open"));'
        'c.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>{'
        'c.querySelectorAll(".pcb").forEach(x=>x.setAttribute("aria-pressed",x===b?"true":"false"));'
        'c.querySelectorAll(".pcp").forEach(p=>p.hidden=p.dataset.p!==b.dataset.p);clsPop()}));'
        'const pb=c.querySelector(".pctog-pb");'
        'if(pb)pb.addEventListener("click",()=>{const on=pb.getAttribute("aria-pressed")!=="true";'
        'pb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("pb-off",!on);clsPop()});'
        + TIP_JS + cmp_js +
        'c.pcWire=r=>{r.querySelectorAll(".pcbd").forEach(x=>{x.addEventListener("pointerenter",pcTip);x.addEventListener("focus",pcTip)});'
        'r.querySelectorAll(".pcpb").forEach(x=>{'
        'x.addEventListener("pointerenter",pcTip);x.addEventListener("focus",pcTip);'
        'x.addEventListener("click",ev=>{ev.stopPropagation();const was=x.classList.contains("is-open");clsPop();'
        'if(!was){x.classList.add("is-open");pcTip({currentTarget:x})}})})};c.pcWire(c);c.addEventListener("pcview",e=>{if(e.detail)c.pcWire(e.detail)});'
        'document.addEventListener("click",clsPop)})()</script>'
        '<script>' + STYLE_JS + '</script><script>' + DRAW_JS + '</script><script>' + ONL_JS + '</script></div>'
    )


def _view_json(ticker, series, omap, vol, bands, reasons, pms, mark_date, currency, *, bench=None, anchor=None, q_events=None) -> str:
    """Dagsdata for STYLE_JS (samme 1260-dagers hale som data-ser). Indekser peker inn i halen; bare ekte verdier, null der data mangler."""
    s = [(str(d)[:10], v) for d, v in series][-1260:]
    n = len(s)
    col = lambda k: [None if (v is None or d not in omap) else round(omap[d][k], 4) for d, v in s]
    ob = vo = None
    if vol:
        vm = {str(d)[:10]: v for d, v in (vol.items() if isinstance(vol, dict) else vol)}
        ob = [None if x is None else round(x) for x in
              compute_obv([v for _, v in series], [vm.get(str(d)[:10]) for d, _ in series])[-1260:]]
        vo = [None if (x := _okf(vm.get(d))) is None else round(x) for d, _ in s]
    bmap = _bench_map(bench[1]) if bench else {}
    bm = [round(bmap[d], 4) if d in bmap else None for d, _ in s] if bmap else None
    # ankret VWAP: bare fra en opptaksdato som ligger inne i grafens data
    a0 = str(anchor)[:10] if anchor else ""
    anc = _idx_ge(s, a0) if (a0 and s and s[0][0] <= a0 <= s[-1][0]) else None
    qx = [[_idx_ge(s, d), t] for d, t in q_events or () if s and s[0][0] <= d <= s[-1][0]]
    bd, gapl = [], []
    for b in bands or ():
        ix = [i for i, (dd, _) in enumerate(s) if dd >= b["inn"] and (b["ut"] is None or dd < b["ut"])]
        if ix:
            bd.append([ix[0], ix[-1], b.get("tip") or b.get("title") or ""])
        for g0, g1 in b.get("gap_ranges") or ():
            gi = [i for i, (dd, _) in enumerate(s) if g0 <= dd <= g1]
            j = _idx_ge(s, g0)
            if gi:
                gapl.append([gi[0], gi[-1], 2])
            elif j:
                gapl.append([j - 0.5, j - 0.5, 3])
    inn = []
    for typ, dd, _b in events(s, bands):
        i = _idx_ge(s, dd)
        if typ == "Inn" and i is not None:
            inn.append([i, dd, _inn_tip(dd, s[i][1], currency, reasons)])
    pm = []
    for m in sorted(pms or (), key=lambda m: (str(m.get("date") or "")[:10], str(m.get("book") or ""))):
        dd = str(m.get("date") or "")[:10]
        if not dd or not n or not (s[0][0] <= dd <= s[-1][0]):
            continue
        kind = "Kjøp" if (m.get("kind") or "Kjøp") == "Kjøp" else "Salg"
        pm.append([_idx_ge(s, dd), kind, str(m.get("reason") or f"{kind} {dd[8:10]}.{dd[5:7]}")])
    _, _, gaps = _price_paths([d for d, _ in s], [v for _, v in s], float, float, ticker)
    out = {"cur": currency or "", "o": col(0) if omap else None, "h": col(1) if omap else None, "l": col(2) if omap else None,
           "pre": [v for _, v in series[:-1260] if v is not None][-199:], "ob": ob, "vo": vo,
           "bm": bm, "bn": bench[0] if bm else "", "anc": anc, "us": _chart_exchange(ticker) == "US", "q": qx, "bands": bd, "gapl": gapl, "inn": inn, "pm": pm,
           "hol": [[g["i0"], g["i1"], g["reason"], g["period"]] for g in gaps],
           "dot": next((i for i, (dd, v) in enumerate(s) if mark_date and bands and dd == mark_date and v is not None), None)}
    return json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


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


DRAW_JS = r"""(()=>{const c=document.getElementById("kursgraf");if(!c)return;const T=c.querySelector(".pctools");if(!T)return;
let D;try{D=JSON.parse(T.dataset.ser)}catch(e){return}
const tk=T.dataset.tk||"",cur=T.dataset.cur||"",K="st_chart_drawings_v1_"+tk,N=D.d.length,NS="http://www.w3.org/2000/svg";
const hint=c.querySelector(".pchint"),pop=c.querySelector(".pcdelpop"),mob=()=>matchMedia("(max-width:767px)").matches;
let S={locked:false,items:[]};try{const o=JSON.parse(localStorage.getItem(K)||"null");if(o&&Array.isArray(o.items))S={locked:!!o.locked,items:o.items}}catch(e){}
const save=()=>{try{localStorage.setItem(K,JSON.stringify(S))}catch(e){}};
let mT=0,tool="cursor",sel=-1,pend=null,meas=null,drag=null,mdown=null;
const B=n=>T.querySelector('[data-tool="'+n+'"]');
const fN=(v,d)=>Math.abs(v).toFixed(d).replace(".",",").replace(/\B(?=(\d{3})+(?!\d))/g,"\u00a0");
const sg=v=>v<0?"\u2212":"+";
const idxOf=ds=>{let lo=0,hi=N-1;if(ds<=D.d[0])return 0;if(ds>=D.d[N-1])return N-1;while(hi-lo>1){const m=(lo+hi)>>1;if(D.d[m]<=ds)lo=m;else hi=m}return(ds.localeCompare(D.d[lo])===0)?lo:lo};
const V=c.pcV;if(!V)return;
const kd=o=>o.dataset.k||"price",pn=it=>it.panel==="obv"?"obv":"price";
const panes=()=>{const p=[...c.querySelectorAll(".pcp")].find(x=>!x.hidden);if(!p)return[];const o=p.querySelector(".pcv-px .pcdraw")||p.querySelector(".pcdraw:not(.pcdraw-o)"),q=p.querySelector(".pcdraw-o");return[o,q].filter(x=>x&&!x.closest("[hidden]"))};
/* geometri per panel: felles X (zoom/panorering), egen Y. OBV-verdier vises relativt til periodestart */
const geo=o=>{const r=o.getBoundingClientRect(),w=r.width,h=r.height,ob=kd(o)==="obv",i0=Math.max(0,Math.ceil(V.a)),i1=Math.min(N-1,Math.floor(V.b));
const X=i=>V.X(i)/600*w,Y=ob?p=>V.OY(p)/84*h:p=>V.Y(p)/240*h,I=x=>Math.max(i0,Math.min(i1,Math.round(V.I(x/w*600)))),P=ob?y=>V.OP(y/h*84):y=>V.P(y/h*240);
return{r,w,h,ob,X,Y,I,P}};
/* OBV-tegninger lagres relativt til OBV på referansedatoen r, så de følger kurven når periode/5-årsvindu flytter seg */
const off=it=>pn(it)==="obv"&&it.r?V.obAt(idxOf(it.r))-V.ob0:0;
const mk=(o,q,it)=>{if(kd(o)==="obv"){it.panel="obv";it.r=q.d;const f=off(it);if(it.t==="hline")it.p-=f;else{it.a[1]-=f;it.b[1]-=f}}else it.panel="price";return it};
const el=(n,a,p)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e};
const pt=(ev,o,G,snap)=>{const x=ev.clientX-G.r.left,y=ev.clientY-G.r.top,i=G.I(x);let p=G.P(y);const cv=G.ob?(V.ob&&V.ob[i]!=null?V.ob[i]-V.ob0:null):D.v[i];if(snap&&cv!=null&&Math.abs(G.Y(cv)-y)<=12)p=cv;return{d:D.d[i],p:p}};
const fmtP=p=>fN(p,p>=1000?0:2);
function render(){c.querySelectorAll(".pcdraw").forEach(o=>{o.innerHTML="";const l=o.parentNode.querySelector(".pcdl");if(l)l.innerHTML=""});
panes().forEach(rone);c.classList.toggle("pcd-meas",!!meas);sync();if(c.pcYfix)c.pcYfix()}
function rone(o){const G=geo(o);if(!G.w||!G.h)return;const K=kd(o),fv=v=>G.ob?V.fO(v):fmtP(v);const m=mob(),lay=o.parentNode.querySelector(".pcdl");
o.setAttribute("viewBox","0 0 "+G.w+" "+G.h);const cid="pcclip-"+K+"-"+o.dataset.p;
const df=el("defs",{},o),cp=el("clipPath",{id:cid},df);el("rect",{x:0,y:0,width:G.w,height:G.h},cp);
const g=el("g",{"clip-path":"url(#"+cid+")"},o);
S.items.forEach((it,k)=>{if(pn(it)!==K)return;const on=k===sel&&!S.locked,f=off(it);
if(it.t==="trend"){const x1=G.X(idxOf(it.a[0])),y1=G.Y(it.a[1]+f),x2=G.X(idxOf(it.b[0])),y2=G.Y(it.b[1]+f);
el("line",{x1,y1,x2,y2,stroke:"#f59e0b","stroke-width":on?2.25:1.75,class:"pcd-tr"},g);
const hit=el("line",{x1,y1,x2,y2,stroke:"transparent","stroke-width":m?22:14,class:"pcd-hit","data-k":k},g);
if(on)[[x1,y1,"a"],[x2,y2,"b"]].forEach(([x,y,w])=>el("circle",{cx:x,cy:y,r:m?7:5,fill:"#0f172a",stroke:"#f59e0b","stroke-width":2,class:"pcd-anc","data-k":k,"data-a":w},g))}
else if(it.t==="hline"){const y=G.Y(it.p+f);
el("line",{x1:0,x2:G.w,y1:y,y2:y,stroke:"#38bdf8","stroke-width":on?2:1.5,"stroke-dasharray":on?"none":"5 3",class:"pcd-hl"},g);
el("line",{x1:0,x2:G.w,y1:y,y2:y,stroke:"transparent","stroke-width":m?22:14,class:"pcd-hit","data-k":k},g);
if(lay&&y>=0&&y<=G.h){const s=document.createElement("span");s.className="pcd-pill";s.style.top=y+"px";s.textContent=fv(it.p+f);lay.appendChild(s)}}});
if(pend&&pend.k===K&&(tool==="trend")&&pend.b){el("line",{x1:G.X(idxOf(pend.d)),y1:G.Y(pend.p),x2:G.X(idxOf(pend.b.d)),y2:G.Y(pend.b.p),stroke:"#f59e0b","stroke-width":1.75,"stroke-dasharray":"4 4",opacity:.75},g)}
if(meas&&meas.k===K&&lay){const ia=idxOf(meas.a.d),ib=idxOf(meas.b.d),xa=G.X(ia),xb=G.X(ib),ya=G.Y(meas.a.p),yb=G.Y(meas.b.p),dv=meas.b.p-meas.a.p,up=dv>=0,
fc=up?"rgba(34,197,94,0.16)":"rgba(239,68,68,0.16)",sc=up?"#22c55e":"#ef4444",mc=up?"rgba(34,197,94,0.55)":"rgba(239,68,68,0.55)";
const x0=Math.min(xa,xb),y0=Math.min(ya,yb),bw=Math.abs(xb-xa),bh=Math.abs(yb-ya);
el("rect",{x:x0,y:y0,width:bw,height:bh,fill:fc,stroke:sc,"stroke-width":1,class:"pcd-mbox"},g);
el("line",{x1:x0+bw/2,x2:x0+bw/2,y1:y0,y2:y0+bh,stroke:mc,"stroke-width":1},g);el("line",{x1:x0,x2:x0+bw,y1:y0+bh/2,y2:y0+bh/2,stroke:mc,"stroke-width":1},g);
const pc=meas.a.p?dv/meas.a.p*100:0,nd=Math.abs(ib-ia),d1=D.d[Math.min(ia,ib)],d2=D.d[Math.max(ia,ib)];
const pl=document.createElement("div");pl.className="pcd-mpill "+(up?"up":"dn");
const l1=document.createElement("b");l1.textContent=G.ob?V.fO(dv)+" aksjer":sg(dv)+fN(pc,1)+"\u00a0% ("+sg(dv)+fN(dv,2)+(cur?"\u00a0"+cur:"")+")";
const l2=document.createElement("span");l2.className="pcd-ml2";l2.textContent=nd+" handelsdager"+(G.w>=480?" \u00b7 "+d1.slice(8,10)+"."+d1.slice(5,7)+"\u2013"+d2.slice(8,10)+"."+d2.slice(5,7):"");
pl.appendChild(l1);pl.appendChild(l2);
if(m){const x=document.createElement("button");x.type="button";x.className="pcd-mx";x.setAttribute("aria-label","Fjern måling");x.textContent="\u00d7";x.addEventListener("click",ev=>{ev.stopPropagation();if(Date.now()-mT<450)return;meas=null;pend=null;render()});pl.appendChild(x)}
lay.appendChild(pl);const pw=pl.offsetWidth,ph=pl.offsetHeight;let L=x0+bw/2-pw/2,Tp=up&&y0>=48?y0-ph-6:y0+bh+6;
L=Math.max(0,Math.min(G.w-pw,L));Tp=Math.max(0,Math.min(G.h-ph,Tp));pl.style.left=L+"px";pl.style.top=Tp+"px"}}
function sync(){const cmp=c.classList.contains("cmp-on");
T.querySelectorAll(".pctool[data-tool]").forEach(b=>{const t=b.dataset.tool;if(["cursor","trend","hline","measure"].includes(t))b.setAttribute("aria-pressed",t===tool?"true":"false")});
const dis=(n,v)=>{const b=B(n);if(b)b.disabled=v};dis("trend",S.locked||cmp);dis("hline",S.locked||cmp);dis("measure",cmp);
const lk=B("lock");if(lk){lk.setAttribute("aria-pressed",S.locked?"true":"false");lk.classList.toggle("is-locked",S.locked)}
dis("delete",S.locked||!S.items.length);
const act=tool!=="cursor"||!!drag;c.classList.toggle("pcd-active",act);if(act&&c.pcPopX)c.pcPopX();if(act)c.querySelectorAll(".pcpb.is-open,.pcgap-i.is-open,.pcent.is-open").forEach(x=>x.classList.remove("is-open"));c.classList.toggle("pcd-locked",S.locked);
c.querySelectorAll(".pcdraw").forEach(o=>{o.style.touchAction=act?"none":"";o.style.pointerEvents=tool!=="cursor"?"all":"none";o.style.cursor=tool!=="cursor"?"crosshair":""});
if(hint){const tx=tool==="trend"?(mob()?"Trykk start- og sluttpunkt":"Klikk start- og sluttpunkt \u00b7 Esc avbryter"):tool==="hline"?"Klikk kursnivå i grafen":tool==="measure"?(mob()?"Trykk 2 punkter for å måle":"Dra eller klikk 2 punkter for å måle"):"";hint.textContent=tx;hint.hidden=!tx}}
const setTool=t=>{tool=t;pend=null;if(t!=="measure")meas=null;closePop();render()};
const closePop=()=>{if(pop)pop.hidden=true};
T.addEventListener("click",ev=>ev.stopPropagation());c.addEventListener("pcview",()=>render());
T.querySelectorAll(".pctool[data-tool]").forEach(b=>b.addEventListener("click",()=>{if(b.disabled)return;const t=b.dataset.tool;
if(t==="lock"){S.locked=!S.locked;if(S.locked)sel=-1;save();closePop();render();return}
if(t==="delete"){if(S.locked||!S.items.length)return;if(sel>=0){S.items.splice(sel,1);sel=-1;save();render();return}
if(pop){pop.querySelector(".pcdel-n").textContent=S.items.length;pop.hidden=!pop.hidden}return}
setTool(tool===t&&t!=="cursor"?"cursor":t)}));
if(pop){pop.querySelector(".pcdel-ok").addEventListener("click",()=>{S.items=[];sel=-1;save();closePop();render()});pop.querySelector(".pcdel-no").addEventListener("click",closePop)}
c.querySelectorAll(".pcdraw").forEach(o=>{
o.addEventListener("pointerdown",ev=>{const G=geo(o);if(tool==="cursor")return;ev.preventDefault();ev.stopPropagation();
if(tool==="hline"){if(S.locked)return;const q=pt(ev,o,G,true);S.items.push(mk(o,q,{t:"hline",p:q.p}));sel=S.items.length-1;save();setTool("cursor");return}
if(tool==="trend"){if(S.locked)return;const q=pt(ev,o,G,true);if(!pend||pend.k!==kd(o)){pend={k:kd(o),d:q.d,p:q.p,b:q};render()}else{S.items.push(mk(o,{d:pend.d},{t:"trend",a:[pend.d,pend.p],b:[q.d,q.p]}));sel=S.items.length-1;save();setTool("cursor")}return}
if(tool==="measure"){const q=pt(ev,o,G,true);if(!pend||pend.k!==kd(o)){pend=q;pend.k=kd(o);meas={k:kd(o),a:q,b:q};mdown={x:ev.clientX,y:ev.clientY,t:ev.pointerType};try{o.setPointerCapture(ev.pointerId)}catch(e){}}else{meas.b=q;pend=null;mdown=null;mT=Date.now()}render()}});
o.addEventListener("pointermove",ev=>{if(tool==="cursor")return;const G=geo(o);
if(!pend||pend.k!==kd(o))return;if(tool==="trend"&&pend){pend.b=pt(ev,o,G,true);render()}
else if(tool==="measure"&&pend&&(ev.pointerType!=="touch")){meas.b=pt(ev,o,G,true);render()}});
o.addEventListener("pointerup",ev=>{if(tool==="measure"&&pend&&pend.k===kd(o)&&mdown&&mdown.t!=="touch"&&Math.hypot(ev.clientX-mdown.x,ev.clientY-mdown.y)>5){meas.b=pt(ev,o,geo(o),true);pend=null;mT=Date.now();render()}mdown=null});
o.addEventListener("click",ev=>ev.stopPropagation())});
c.addEventListener("pointerdown",ev=>{const h=ev.target.closest&&ev.target.closest(".pcd-hit,.pcd-anc");if(!h||tool!=="cursor"||S.locked)return;
ev.preventDefault();ev.stopPropagation();const k=+h.dataset.k,o=h.closest(".pcdraw"),G=geo(o);sel=k;closePop();
const q0=pt(ev,o,G,false);drag={k,a:h.dataset.a||null,i0:idxOf(q0.d),p0:q0.p,orig:JSON.parse(JSON.stringify(S.items[k])),o};render();
const mv=e=>{const G2=geo(o),q=pt(e,o,G2,!!drag.a),it=S.items[k],di=idxOf(q.d)-drag.i0,dp=q.p-drag.p0,O=drag.orig;
const sh=ds=>D.d[Math.max(0,Math.min(N-1,idxOf(ds)+di))];
if(it.t==="hline")it.p=O.p+dp;else if(drag.a)it[drag.a]=[q.d,q.p-off(it)];else{it.a=[sh(O.a[0]),O.a[1]+dp];it.b=[sh(O.b[0]),O.b[1]+dp]}render()};
const up=()=>{document.removeEventListener("pointermove",mv);document.removeEventListener("pointerup",up);drag=null;save();render()};
document.addEventListener("pointermove",mv);document.addEventListener("pointerup",up)},true);
c.addEventListener("click",ev=>{if(ev.target.closest&&ev.target.closest(".pcd-hit,.pcd-anc"))ev.stopPropagation()},true);
document.addEventListener("click",ev=>{if(c.contains(ev.target)&&ev.target.closest(".pcdelpop"))return;let ch=false;
if(sel>=0&&!drag){sel=-1;ch=true}if(meas&&!pend&&Date.now()-mT>450&&!(ev.target.closest&&ev.target.closest(".pcdraw,.pcd-mpill"))){meas=null;ch=true}closePop();if(ch)render()});
document.addEventListener("keydown",ev=>{const tg=ev.target,inp=tg&&(tg.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName));
if(ev.key==="Escape"){const busy=tool!=="cursor"||!!pend||!!meas||!!drag||!!(pop&&!pop.hidden);if(!busy&&c.pcFs)c.pcFs(false);pend=null;meas=null;sel=-1;closePop();setTool("cursor")}
else if((ev.key==="Delete"||ev.key==="Backspace")&&!inp&&sel>=0&&!S.locked){ev.preventDefault();S.items.splice(sel,1);sel=-1;save();render()}});
c.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>{pend=null;meas=null;requestAnimationFrame(render)}));
const cb=c.querySelector("button[data-bench]");if(cb)cb.addEventListener("click",()=>{if(c.classList.contains("cmp-on")){tool="cursor";pend=null;meas=null}requestAnimationFrame(render)});
let rt;addEventListener("resize",()=>{clearTimeout(rt);rt=setTimeout(render,80)});render()})()"""

DRAW_CSS = """.pch{min-height:36px;gap:6px 8px}.pcleft{display:flex;align-items:center;gap:8px;flex-wrap:wrap;position:relative}
.pcsep-t{width:24px;height:1px;flex:0 0 1px}
.pcsep:not(.pcsep-t){display:inline-block;width:1px;height:18px;flex:0 0 1px}.pcsep{background:rgba(255,255,255,0.12)}
.pctools{display:flex;flex-direction:column;align-items:flex-start;box-sizing:border-box;width:40px;flex:0 0 40px;border-right:1px solid rgba(255,255,255,0.08);padding:6px 4px;gap:4px;position:relative}
.pctool{display:inline-flex;align-items:center;justify-content:center;height:32px;width:32px;min-width:32px;padding:0;border-radius:6px;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.10);color:#cbd5e1;cursor:pointer;flex:0 0 auto}
.pctool[aria-pressed=true]:not(.pctool-lock):not(.pctool-cursor){background:rgba(59,130,246,0.22);border-color:#3b82f6;color:#93c5fd}
.pctool-cursor[aria-pressed=true]{border-color:rgba(255,255,255,0.22);color:#e2e8f0}
.pctool-lock[aria-pressed=true]{background:rgba(245,158,11,0.18);border-color:#f59e0b;color:#fcd34d}
.pctool:disabled{opacity:.35;cursor:not-allowed}
.pctool-lock .pcl-closed,.pctool-lock.is-locked .pcl-open{display:none}.pctool-lock.is-locked .pcl-closed{display:inline}
.pcdelpop{position:absolute;left:46px;top:191px;z-index:20;white-space:nowrap;font-size:12px;color:#e6edf3;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:6px 8px;box-shadow:0 6px 18px rgba(0,0,0,.45);display:flex;align-items:center;gap:6px}
.pcdelpop[hidden]{display:none}.pcdelpop button{font:inherit;font-size:12px;padding:3px 8px;border-radius:4px;border:1px solid #30363d;background:none;color:#e6edf3;cursor:pointer}.pcdelpop .pcdel-ok{background:#dc2626;border-color:#dc2626;color:#fff}
.pchint{font-size:12px;color:#94a3b8;height:20px;line-height:20px;margin:0}.pchint[hidden]{display:none}
.pcarea>svg.pcdraw,.pcobv-a>svg.pcdraw{position:absolute;inset:0;width:100%;height:100%;overflow:hidden;pointer-events:none;z-index:3}
.pcd-hit,.pcd-anc{pointer-events:stroke;cursor:move}.pcd-anc{pointer-events:all}.pcd-locked .pcd-hit,.pcd-locked .pcd-anc{pointer-events:none}
.pcdl{position:absolute;inset:0;pointer-events:none;z-index:4}
.pcd-pill{position:absolute;right:-58px;transform:translateY(-50%);background:#0284c7;color:#fff;font-size:12px;font-weight:700;line-height:14px;font-variant-numeric:tabular-nums;border-radius:4px;padding:2px 5px;white-space:nowrap}
.pcd-mpill{position:absolute;display:flex;flex-direction:column;align-items:center;color:#fff;font-size:12px;line-height:16px;font-variant-numeric:tabular-nums;border-radius:6px;padding:4px 8px;box-shadow:0 4px 12px rgba(0,0,0,0.45);white-space:nowrap;pointer-events:none}
.pcd-mpill.up{background:#16a34a}.pcd-mpill.dn{background:#dc2626}.pcd-mpill b{font-weight:700}.pcd-ml2{opacity:.9}
.pcd-mx{position:absolute;top:-10px;right:-10px;width:22px;height:22px;border-radius:11px;border:0;background:#0f172a;color:#fff;font-size:14px;line-height:22px;padding:0;cursor:pointer;pointer-events:auto}
.pcd-active .pcarea>svg.pcdraw,.pcd-active .pcobv-a>svg.pcdraw{cursor:crosshair}
.pcd-active .pcpb,.pcd-active .pcgap-i,.pcd-active .pcbd,.pcd-active .pcent,.pcd-active .pcq,.pcd-active .pcis button{pointer-events:none}.pcd-meas .pcctip{display:none!important}
@media(max-width:767px){.pcleft{gap:8px}
.pctools{width:100%;flex:0 0 auto;flex-direction:row;align-items:center;border-right:0;gap:6px;overflow-x:auto;padding:4px 0;flex-wrap:nowrap}.pcsep-t{width:1px;height:24px}
.pctool{width:44px;min-width:44px;min-height:44px;height:44px}.pctool .pcti{width:18px;height:18px}
.pcdelpop{left:16px;position:fixed;top:auto}.pcd-pill{right:-48px}}"""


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
.pcil-bm{display:none}.cmp-on .pcil-bm{display:inline-flex}.pb-off .pcil-buy,.pb-off .pcil-sell{display:none}
.pb-off .pcpb{display:none}
.pcp{position:relative;overflow-x:clip}.pcv-cmp{position:relative}
.pcgrid{display:grid;grid-template-columns:minmax(0,1fr) 60px;grid-template-rows:var(--ph) var(--xh);align-items:stretch}
.pcarea{position:relative;grid-column:1;grid-row:1;min-width:0;height:100%}
.pcarea>svg{display:block;width:100%;height:100%}.pcl{position:absolute;inset:0}
.pcy{position:relative;grid-column:2;grid-row:1;border-left:1px solid rgba(148,163,184,.12);user-select:none}
.pcy-cur{position:absolute;top:0;right:4px;font-size:12px;line-height:16px;font-weight:600;color:#94a3b8}
.pcy-tk{position:absolute;right:4px;transform:translateY(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcy-last{position:absolute;right:2px;transform:translateY(-50%);z-index:2;padding:1px 5px;border-radius:4px;background:#2563eb;color:#fff;font-size:12px;line-height:16px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcy-m,.pcg-m,.pcx-m{display:none}
.pcx{position:relative;grid-column:1;grid-row:2;height:22px;user-select:none}
.pcx-tk{position:absolute;top:4px;transform:translateX(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}
.pcx-b{color:#cbd5e1;font-weight:700}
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
.pcgap-i .tip,.pcsp-i .tip,.pcq .tip{display:none!important}
.pcgap-row{display:block}.pcgap-row strong{display:block;font-weight:600;color:#f1f5f9}.pcgap-per{display:block;color:#94a3b8;font-variant-numeric:tabular-nums}
.pcgap-row+.pcgap-row{margin-top:4px;padding-top:4px;border-top:1px solid rgba(148,163,184,.16)}
.pcbd .tip{top:28px}.pcbd:hover .tip,.pcbd:focus .tip,.pcpb:hover .tip,.pcpb:focus .tip,.pcpb.is-open .tip{display:block}
@media(max-width:767px){.card.pc{padding:4px 10px;margin:0 0 12px}
.pch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;height:auto;gap:6px;margin-bottom:4px}.pct{display:block;font-size:14px;margin:0}
.pcbs{margin:0;gap:4px}.pcb{min-height:44px;height:44px;min-width:44px;padding:0 10px;font-size:13px}
.pctogs{width:100%;gap:6px}.pctog,.pccmp{min-height:44px;height:44px;padding:0 12px;font-size:13px}
.pcgrid{grid-template-columns:minmax(0,1fr) 50px}
.pcy-d,.pcg-d,.pcx-d{display:none}.pcy-m,.pcg-m,.pcx-m{display:block}
.pcpb{width:44px;height:44px;margin:-22px 0 0 -22px}.pcgap-i{width:44px;height:44px;margin:-22px 0 0 -22px}
.pcs{font-size:12px;margin:4px 0 0;line-height:13.2px}}"""


def write_json(ticker, series, path, upd=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ticker": ticker, "source": "Yahoo Finance", "updated": upd, "close": series}, separators=(",", ":")))

CSS += "\n" + DRAW_CSS


# UxBot 22.12 (TradingView-løftet): én visningsmotor for kurs + OBV. Eier stil (lysestaker standard), oppløsning D/U/M,
# X-/Y-zoom og panorering, og tegner det synlige panelet fra de samme dagsdataene (0 ekstra Yahoo-kall).
STYLE_JS = r"""(()=>{const c=document.getElementById("kursgraf");if(!c)return;
const KS="st_chart_style_v1",T=c.querySelector(".pctools"),J=c.querySelector("script.pcdata");
if(!T||!J)return;let D,Z;try{D=JSON.parse(T.dataset.ser);Z=JSON.parse(J.textContent)}catch(e){return}
const $=(s,r)=>(r||c).querySelector(s),A=(s,r)=>[...(r||c).querySelectorAll(s)];
const g=k=>{try{return localStorage.getItem(k)}catch(e){return null}},st=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};
const N=D.d.length,W=600,H=240,OH=84,cur=Z.cur||"";
const SB=A(".pcsty-b"),CB=$('.pcsty-b[data-s="candle"]'),XB=$("button[data-bench]"),RB=A(".pcres-b"),AU=$(".pcauto"),WK=$(".pcil-wk");
const hasC=!!(Z.o&&Z.o.some(v=>v!=null));
/* standard er lysestaker; "line" bare når brukeren har valgt det eller OHLC mangler */
let sty=(g(KS)==="line"||!hasC)?"line":"candle",res="D",xr=null,pz=null,oz=null;
const RD={"5Å":"U"},BD={D:1,U:5,M:21},PAD={D:.6,U:2,M:7};
const cm=()=>!!XB&&XB.getAttribute("aria-pressed")==="true";
const per=()=>{const b=$('.pcb[aria-pressed="true"]');return b?b.dataset.p:""};
const pane=()=>A(".pcp").find(p=>!p.hidden)||null;
const plen=p=>{const d=p&&$(".pcdraw",p);return d?+d.dataset.n:N};
const esc=s=>String(s).replace(/[&<>"]/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[x]));
/* K: klasse-attributt; holder rå klassemarkup ute av skriptet, så sidetestene teller bare ekte elementer */
const K=x=>' class="'+x+'"',MN="\u2212",cl=(v,a,b)=>Math.max(a,Math.min(b,v));
const th=s=>{const q=s.split(".");q[0]=q[0].replace(/\B(?=(\d{3})+(?!\d))/g,"\u00a0");return q.join(",")};
const need=(step,d)=>{while(d<4&&step>0&&Math.abs(step*10**d-Math.round(step*10**d))>1e-6)d++;return d};
const fP=(v,pill,step)=>{const a=Math.abs(v);let d=a>=1000?0:(a>=100&&!pill?1:2);if(step)d=need(step,d);return(v<0?MN:"")+th(a.toFixed(d))};
const fPct=v=>{const r=Math.round(v*10)/10;return r===0?"0,0\u00a0%":(r<0?MN:"+")+Math.abs(r).toFixed(1).replace(".",",")+"\u00a0%"};
/* OBV: antall aksjer i k/M/B, aldri prosent */
const fO=(v,step)=>{const a=Math.abs(v),u=a>=1e9?[1e9,"B",1]:a>=1e6?[1e6,"M",1]:a>=1e4?[1e3,"k",0]:a>=1e3?[1e3,"k",1]:[1,"",0];
let d=u[2];if(step)d=Math.min(3,need(step/u[0],0));const s=(a/u[0]).toFixed(d);return +s===0?"0":(v<0?MN:"+")+s.replace(".",",")+u[1]};
const nice=(lo,hi,t)=>{if(hi<=lo)return[lo];const sp=hi-lo,ex=Math.floor(Math.log10(sp/Math.max(1,t-1)));let best=null,bs=1e9;
for(const e of[ex-1,ex,ex+1])for(const m of[1,1.5,2,2.5,5]){const s=m*10**e,k=[];for(let q=Math.ceil((lo-1e-9)/s)*s;q<=hi+1e-9&&k.length<=12;q+=s)k.push(+q.toFixed(8));
if(k.length<2)continue;const sc=Math.abs(k.length-t)*10+1-(k[k.length-1]-k[0])/sp;if(sc<bs){bs=sc;best=k}}
if(best&&best.length>2)return best;return Array.from({length:t},(_,i)=>lo+i*sp/Math.max(1,t-1))};
/* INDIKATORER: rene beregninger på dagsdata (også i ukes-/månedsvisning). Rader uten kurs hoppes over, ingen verdier fylles inn */
const CI=[];for(let i=0;i<N;i++)if(D.v[i]!=null)CI.push(i);
const PR=Z.pre||[],CC=PR.concat(CI.map(i=>D.v[i]));
const bk=(o,ix,k0)=>{const r=Array(N).fill(null);ix.forEach((i,k)=>{const v=o[k+k0];if(v!=null)r[i]=v});return r};
const smaK=(v,n)=>{let s=0;return v.map((x,i)=>{s+=x;if(i>=n)s-=v[i-n];return i>=n-1?s/n:null})};
const emaK=(v,n)=>{const a=2/(n+1);let s=0,e=null;return v.map((x,i)=>{if(i<n){s+=x;if(i===n-1)e=s/n}else e+=a*(x-e);return i>=n-1?e:null})};
const bbK=(v,n,m)=>{const mid=smaK(v,n),sd=v.map((x,i)=>{if(i<n-1)return null;let q=0;for(let k=i-n+1;k<=i;k++)q+=(v[k]-mid[i])**2;return Math.sqrt(q/n)});
return[mid.map((x,i)=>x==null?null:x+m*sd[i]),mid,mid.map((x,i)=>x==null?null:x-m*sd[i])]};
const rsiK=(v,n)=>{let g=0,l=0;return v.map((x,i)=>{if(!i)return null;const d=x-v[i-1],u=Math.max(d,0),w=Math.max(-d,0);if(i<=n){g+=u/n;l+=w/n;if(i<n)return null}else{g=(g*(n-1)+u)/n;l=(l*(n-1)+w)/n}return l===0?(g===0?50:100):100-100/(1+g/l)})};
const macdK=v=>{const a=emaK(v,12),b=emaK(v,26),m=v.map((x,i)=>b[i]==null?null:a[i]-b[i]),k0=m.findIndex(x=>x!=null);if(k0<0)return[m,m,m];
const s=Array(k0).fill(null).concat(emaK(m.slice(k0),9));return[m,s,m.map((x,i)=>s[i]==null?null:x-s[i])]};
const donK=(h,l,n)=>[h.map((x,i)=>i<n-1?null:Math.max(...h.slice(i-n+1,i+1))),l.map((x,i)=>i<n-1?null:Math.min(...l.slice(i-n+1,i+1)))];
const atrK=(h,l,v,n)=>{let a=0;return h.map((x,i)=>{const t=i?Math.max(x-l[i],Math.abs(x-v[i-1]),Math.abs(l[i]-v[i-1])):x-l[i];if(i<n){a+=t/n;return i===n-1?a:null}return a=(a*(n-1)+t)/n})};
/* 20d snitt av volum: minst 16 av de 20 siste handelsdagene må ha volum */
const vmK=(v,n)=>v.map((x,i)=>{if(i<n-1)return null;const q=v.slice(i-n+1,i+1).filter(y=>y>0);return q.length>=n*.8?q.reduce((a,b)=>a+b,0)/q.length:null});
const vwK=(tp,v,k0)=>{let a=0,b=0;return tp.map((x,i)=>{if(i<k0)return null;if(v[i]>0){a+=x*v[i];b+=v[i]}return b?a/b:null})};
const rsK=(v,b,i0,i1)=>{const r=Array(v.length).fill(null);let k=null;for(let i=i0;i<=i1;i++){if(v[i]==null||b[i]==null)continue;const q=v[i]/b[i];if(k==null)k=q;r[i]=q/k*100}return r};
/* høyst mx underpaneler: det eldste faller ut */
const fifo=(on,sp,mx)=>{const a=on.filter(k=>sp.includes(k)),ut=a.slice(0,Math.max(0,a.length-mx));return on.filter(k=>!ut.includes(k))};
const QI=CI.filter(i=>Z.h&&Z.h[i]!=null&&Z.l[i]!=null),VO=Z.vo||null,memo={};
const qh=()=>[QI.map(i=>Z.h[i]),QI.map(i=>Z.l[i]),QI.map(i=>D.v[i])],cb=o=>bk(o,CI,PR.length),qb=o=>bk(o,QI,0),va=()=>CI.map(i=>VO[i]);
const CF={ema20:()=>[cb(emaK(CC,20))],sma50:()=>[cb(smaK(CC,50))],sma200:()=>[cb(smaK(CC,200))],bb:()=>bbK(CC,20,2).map(cb),
don20:()=>donK(...qh().slice(0,2),20).map(qb),don55:()=>donK(...qh().slice(0,2),55).map(qb),
vwap:()=>[bk(vwK(CI.map(i=>Z.h&&Z.h[i]!=null&&Z.l[i]!=null?(Z.h[i]+Z.l[i]+D.v[i])/3:D.v[i]),va(),CI.findIndex(i=>i>=Z.anc)),CI,0)],
vol:()=>[VO,bk(vmK(va(),20),CI,0)],rvol:()=>{const m=calc("vol")[1];return[VO.map((v,i)=>v>0&&m[i]?v/m[i]:null)]},
rsi:()=>[cb(rsiK(CC,14))],macd:()=>macdK(CC).map(cb),atr:()=>[qb(atrK(...qh(),14))]};
const calc=k=>memo[k]||(memo[k]=CF[k]());
const KI="st_chart_ind_v1",OV=["ema20","sma50","sma200","bb","don","vwap"],SP=["rvol","obv","rsi","macd","atr","rs"];
const NOSIG=" Kun visuell indikator \u2013 ikke testet som signal.";
const ID={ema20:["EMA 20","#facc15"],sma50:["SMA 50","#60a5fa"],sma200:["SMA 200","#fb923c"],bb:["Bollinger (20, 2\u03c3)","#38bdf8"],don:["Donchian","#2dd4bf"],vwap:["Ankret VWAP","#f472b6"],
vol:["Volum + 20d snitt","#94a3b8"],rvol:["Relativt volum (RVOL)","#64748b","Dagens volum delt på snittet av de siste 20 handelsdagene. Lyseblå stolper er 2,0\u00d7 eller mer."],obv:["OBV (Volumflyt)","#a855f7"],
rsi:["RSI (14)","#818cf8","Forholdet mellom gjennomsnittlig oppgang og nedgang siste 14 handelsdager (Wilder), skala 0\u2013100. Stiplede linjer ved 70 og 30."],
macd:["MACD (12, 26, 9)","#3b82f6","EMA 12 minus EMA 26 (blå), 9-dagers EMA av denne (oransje) og differansen mellom dem (stolper)."],
atr:["ATR (14)","#eab308","Gjennomsnittlig daglig svingningsrom siste 14 handelsdager (Wilder), i aksjens valuta."],
rs:["Relativ styrke (vs indeks)","#34d399","Aksjens kurs delt på "+(Z.bn||"indeksen")+", satt til 100 ved starten av vinduet. Over 100: aksjen har gått bedre enn indeksen siden da."],
q:["Kvartalsrapporter (Q)","#94a3b8"]};
const ALL=OV.concat(["vol"],SP,["q"]),DEF=["vol","sma50","q"];
let ion=DEF.slice(),don=20;
try{const o=JSON.parse(g(KI)||"null");if(o&&Array.isArray(o.on)){ion=[...new Set(o.on)].filter(k=>ALL.includes(k));don=o.don===55?55:20}}catch(e){}
const isave=()=>st(KI,JSON.stringify({on:ion,don}));
/* tom streng = kan vises; ellers kort grunn til at raden er av */
const why=k=>{if((OV.includes(k)||k==="vol"||k==="q")&&cm())return"Kun i kursmodus";if(k==="vwap"&&Z.anc==null)return"Ingen opptaksdato";
if((k==="vol"||k==="rvol"||k==="vwap"||k==="obv")&&!(VO&&VO.some(v=>v>0)))return"Mangler volumdata";if((k==="don"||k==="atr")&&!QI.length)return"Mangler OHLC-data";
if(k==="rs"&&!Z.bm)return"Mangler indeksdata";if(k==="q"&&!Z.us)return"Kun amerikanske aksjer";if(k==="q"&&!(Z.q||[]).length)return"Ingen rapportdatoer";return""};
const ac=k=>ion.includes(k)&&!why(k),spMax=()=>fsOn()?3:2,lim=()=>{ion=fifo(ion,SP.filter(k=>!why(k)),spMax())};
const setInd=(k,on)=>{ion=ion.filter(x=>x!==k);if(on)ion.push(k);if(!on&&k==="obv")oz=null;lim();isave();paint()};
const LN=k=>calc(k==="don"?"don"+don:k),SY={ema20:[1.5,""],sma50:[1.4,"4 3"],sma200:[1.5,""],bb:[1.2,""],don:[1.2,"3 3"],vwap:[1.75,""]};
const lst=(o,i)=>{if(!o)return null;if(i!=null)return o[i];for(let k=N-1;k>=0;k--)if(o[k]!=null)return o[k];return null};
const fV=v=>v==null?"\u2013":fO(v).replace("+",""),f0=v=>v==null?"\u2013":fP(v,true),f1k=(v,s)=>v==null?"\u2013":(v<0?MN:"")+th(Math.abs(v).toFixed(1))+(s||""),fS=v=>v==null?"\u2013":(v>0?"+":"")+fP(v,true);
const VT={vol:i=>{const[v,m]=calc("vol"),k=i!=null&&res!=="D"&&hasC?bars(res,true).find(r=>i>=r.i0&&i<=r.i1):null;return k?fV(vavg(k))+"/dag \u00b7 20d "+fV(lst(m,i)):fV(lst(v,i))+" \u00b7 20d "+fV(lst(m,i))},rvol:i=>f1k(lst(calc("rvol")[0],i),"\u00d7"),
rsi:i=>f1k(lst(calc("rsi")[0],i)),macd:i=>{const[m,s,h]=calc("macd");return fS(lst(m,i))+" \u00b7 snitt "+fS(lst(s,i))+" \u00b7 diff. "+fS(lst(h,i))},atr:i=>f0(lst(calc("atr")[0],i)),rs:i=>f1k(lst(V.rs,i))};
const ovT=(k,i)=>VT[k]?VT[k](i):LN(k).map(o=>f0(lst(o,i))).join(" / ");
const vavg=k=>{let s=0,n=0;for(let i=k.i0;i<=k.i1;i++)if(VO[i]>0){s+=VO[i];n++}return n?s/n:null};
const lp=(o,Y,ia,ib)=>{let q="",pen=false;for(let i=Math.max(0,ia-(xr?1:0));i<=Math.min(N-1,ib+(xr?1:0));i++){const v=o[i];if(v==null){if(D.v[i]!=null)pen=false;continue}q+=(pen?"L":"M")+f1(V.X(i))+","+f1(Y(v));pen=true}return q};
const pth=(d,col,w,ds,x)=>'<path d="'+d+'" fill="none" stroke="'+col+'" stroke-width="'+w+'"'+(ds?' stroke-dasharray="'+ds+'"':"")+(x||"")+NS+'/>';
/* overlegg i hovedgrafen: volum nederst (18 %), deretter bånd og linjer */
const ovl=(ia,ib)=>{let s="";if(ac("vol")){const[,m]=calc("vol"),bs=bars(res,hasC).filter(k=>k.i1>=V.a&&k.i0<=V.b).map(k=>({x:(V.X(k.i0)+V.X(k.i1))/2,v:vavg(k),up:hasC?k.c>=k.o:k.p==null||k.c>=k.p})).filter(k=>k.v!=null);
let mx=0;bs.forEach(k=>mx=Math.max(mx,k.v));for(let i=ia;i<=ib;i++)mx=Math.max(mx,m[i]||0);
if(mx>0){const y=v=>240-v/mx*43.2,w=Math.max(.6,Math.min(26,588/Math.max(1,bs.length)*.65));let a="",b="";
bs.forEach(k=>{const q="M"+f1(k.x-w/2)+",240V"+f1(y(k.v))+"h"+w.toFixed(2)+"V240Z";if(k.up)a+=q;else b+=q});
s+='<g class="pcvol" opacity="0.28"><path d="'+a+'" fill="'+GR+'"/><path d="'+b+'" fill="'+RE+'"/></g>'+pth(lp(m,y,ia,ib),"#94a3b8",1.2,"",' class="pcvol-m" opacity="0.8"')}}
OV.filter(ac).forEach(k=>{const L=LN(k),[w,ds]=SY[k],co=ID[k][1],op=k==="bb"?' opacity="0.65"':"";
if(k==="bb"){let u="",d="";for(let i=Math.max(0,ia-1);i<=Math.min(N-1,ib+1);i++)if(L[0][i]!=null){const x=f1(V.X(i));u+=(u?"L":"M")+x+","+f1(V.Y(L[0][i]));d="L"+x+","+f1(V.Y(L[2][i]))+d}if(u)s+='<path class="pcbbf" d="'+u+d+'Z" fill="rgba(56,189,248,0.06)"/>'}
L.forEach(o=>s+=pth(lp(o,V.Y,ia,ib),co,w,ds,' class="pcov pcov-'+k+(k==="sma50"?" "+"pcsma":"")+'"'+op))});return s};
/* live-stripe øverst til venstre: navn, verdi og x per aktivt overlegg */
const strip=p=>{const ar=$(".pcgrid:not(.pcplot)>.pcarea",p);if(!ar)return;let e=$(".pcis",ar);if(!e){e=document.createElement("div");e.className="pcis";ar.appendChild(e);
e.addEventListener("pointerdown",ev=>{if(ev.target.closest("button"))ev.stopPropagation()})}
const ks=OV.concat(["vol"]).filter(ac),sg=ks.join()+don;if(e.dataset.s!==sg){e.dataset.s=sg;e.innerHTML=ks.map(k=>'<span class="pcis-i" data-k="'+k+'"><i style="background:'+ID[k][1]+'"></i>'+(k==="vol"?"Volum":k==="bb"?"Bollinger":k==="don"?"Donchian "+don:ID[k][0])+': <b></b>'+offB(k)+'</span>').join("")}};
const offB=k=>'<button type="button" class="pcoff" data-off="'+k+'" aria-label="Skru av '+ID[k][0]+'" title="Skru av">\u00d7</button>';
const vals=(p,i)=>{A(".pcis-i",p).forEach(e=>{$("b",e).textContent=ovT(e.dataset.k,i)});A(".pcsp.on",p).forEach(e=>{const k=e.dataset.k,v=$(".pcsp-v",e);if(v&&VT[k])v.textContent=VT[k](i)})};
/* underpaneler: bygges ved første bruk i perioden, fast rekkefølge, bare nederste viser datoer */
const panel=(p,k)=>{let e=A(".pcsp",p).find(q=>q.dataset.k===k);if(e||k==="obv")return e;e=document.createElement("div");e.className="pcsp";e.dataset.k=k;
e.innerHTML='<div class="pcsp-h"><span class="pcsp-t">'+ID[k][0]+'<span'+K("pcobv-tk")+'> ('+esc(T.dataset.tk||"")+')</span></span><span class="pcsp-v" style="color:'+(k==="rvol"?"#cbd5e1":ID[k][1])+'"></span>'+offB(k)
+'<span class="pcsp-i" tabindex="0" role="button" aria-label="'+esc(ID[k][2]+NOSIG)+'">\u24d8<span'+K("tip")+'>'+esc(ID[k][2]+NOSIG)+'</span></span></div>'
+'<div class="pcsp-g"><div class="pcsp-a"><svg viewBox="0 0 600 84" preserveAspectRatio="none" role="img" aria-label="'+ID[k][0]+'"></svg><span'+K("pcvx")+' hidden></span></div><div class="pcsp-y pcy" aria-hidden="true"></div><div class="pcx pcsp-x" aria-hidden="true"></div><div'+K("pccorner")+'></div></div>';
const nx=A(".pcsp",p).find(q=>SP.indexOf(q.dataset.k)>SP.indexOf(k));p.insertBefore(e,nx||null);wPan($(".pcsp-a",e));wX($(".pcsp-x",e));if(p.pcHv)p.pcHv($(".pcsp-a",e));return e};
const layout=p=>{const a=SP.filter(k=>ac(k)&&panel(p,k));A(".pcsp",p).forEach(e=>{e.classList.toggle("on",a.includes(e.dataset.k));e.classList.toggle("last",a[a.length-1]===e.dataset.k)});
c.classList.toggle("sp-on",a.length>0);[1,2,3].forEach(n=>c.classList.toggle("sp-"+n,a.length===n));return a};
const REF="rgba(148,163,184,0.45)";
const spp=(p,k,ia,ib)=>{const e=panel(p,k),o=k==="rs"?[V.rs=rsK(D.v,Z.bm,ia,ib)]:calc(k);let lo=Infinity,hi=-Infinity,s="";for(const q of o)for(let i=ia;i<=ib;i++){const v=q[i];if(v!=null){if(v<lo)lo=v;if(v>hi)hi=v}}
const xe=$(".pcsp-x",e);xe.innerHTML=xax(xe);const sv=$("svg",e),ye=$(".pcsp-y",e);if(!(hi>=lo)){sv.innerHTML="";ye.innerHTML="";return}
if(k==="rsi"){lo=0;hi=100}else if(k==="rvol"){lo=0;hi=Math.max(hi,2)}else if(k==="macd"){lo=Math.min(lo,0);hi=Math.max(hi,0)}else if(k==="rs"){lo=Math.min(lo,100);hi=Math.max(hi,100)}if(hi===lo){hi+=1;lo-=1}
const Y=v=>6+(hi-v)*72/(hi-lo),bw=Math.max(.6,Math.min(10,588/Math.max(1,V.b-V.a)*.65)),bar=(i,v)=>"M"+f1(V.X(i)-bw/2)+","+f1(Y(0))+"V"+f1(Y(v))+"h"+bw.toFixed(2)+"V"+f1(Y(0))+"Z",ref=v=>ln(0,W,Y(v),Y(v),REF,1,"pcref",' stroke-dasharray="4 4"');
if(k==="rsi")s+=ref(70)+ref(30);if(k==="rs")s+=ref(100);
if(k==="rvol"){let a="",b="";for(let i=ia;i<=ib;i++){const v=o[0][i];if(v==null)continue;if(v>=2)b+=bar(i,v);else a+=bar(i,v)}s+='<path d="'+a+'" fill="#64748b"/><path class="pcrv2" d="'+b+'" fill="#38bdf8"/>'}
else if(k==="macd"){let a="",b="";for(let i=ia;i<=ib;i++){const v=o[2][i];if(v==null)continue;if(v>=0)a+=bar(i,v);else b+=bar(i,v)}s+=ln(0,W,Y(0),Y(0),REF,1)+'<g opacity="0.45"><path d="'+a+'" fill="'+GR+'"/><path d="'+b+'" fill="'+RE+'"/></g>'+pth(lp(o[0],Y,ia,ib),"#3b82f6",1.5)+pth(lp(o[1],Y,ia,ib),"#fb923c",1.3)}
else s+=pth(lp(o[0],Y,ia,ib),ID[k][1],1.5);sv.innerHTML=s;
let t=k==="rsi"?[70,30]:tkY(nice(lo,hi,4),nice(lo,hi,3),Y);const sp=t.length>1?Math.abs(t[1]-t[0]):0;
ye.innerHTML=t.map(v=>'<span'+K("pcy-tk")+' style="top:'+pc(Y(v),84)+'">'+(k==="rvol"?f1k(v,"\u00d7"):k==="rsi"?v:fP(v,false,sp))+'</span>').join("")};
const tkY=(a,b,Y)=>{const ok=(t,x,y)=>t.filter(v=>{const q=Y(v)/84*100;return q>=x&&q<=y});let t=ok(a,8,92);if(t.length<2)t=ok(b,6,94);return t.length>3?t.filter((v,i)=>i%2===(t.length>4?1:0)).slice(0,3):t};
/* D/U/M-barer fra de samme dagsdataene: første open, max high, min low, siste close */
const key=(ds,r)=>r==="M"?ds.slice(0,7):r==="U"?Math.floor((Date.UTC(+ds.slice(0,4),+ds.slice(5,7)-1,+ds.slice(8,10))/864e5+3)/7):ds;
const BC={};const bars=(r,cd)=>{const kk=r+(cd?"c":"l");if(BC[kk])return BC[kk];const o=[];let lk=null;
for(let i=0;i<N;i++){const v=D.v[i];if(v==null||(cd&&Z.o[i]==null))continue;const k=key(D.d[i],r),b=o[o.length-1];
if(b&&k===lk){if(cd){b.h=Math.max(b.h,Z.h[i]);b.l=Math.min(b.l,Z.l[i])}b.c=v;b.i1=i}
else{o.push({i0:i,i1:i,o:cd?Z.o[i]:v,h:cd?Z.h[i]:v,l:cd?Z.l[i]:v,c:v});lk=k}}
o.forEach((b,j)=>b.p=j?o[j-1].c:null);return BC[kk]=o};
const V={};c.pcV=V;V.N=N;V.fO=fO;V.ob=Z.ob||null;
V.X=i=>6+(i-V.a)*588/(V.b-V.a);V.I=x=>V.a+(x-6)*(V.b-V.a)/588;
V.Y=v=>22+(V.hi-v)*204/(V.hi-V.lo);V.P=y=>V.hi-(y-22)*(V.hi-V.lo)/204;
V.OY=v=>6+(V.ohi-v)*72/(V.ohi-V.olo);V.OP=y=>V.ohi-(y-6)*(V.ohi-V.olo)/72;
V.obAt=i=>{if(!Z.ob)return 0;for(let k=0;k<N;k++){if(i-k>=0&&Z.ob[i-k]!=null)return Z.ob[i-k];if(i+k<N&&Z.ob[i+k]!=null)return Z.ob[i+k]}return 0};
const f1=v=>v.toFixed(1),pc=(v,t)=>(v/t*100).toFixed(2)+"%",NS=' vector-effect="non-scaling-stroke"';
const ln=(x1,x2,y1,y2,col,w,cs,x)=>'<line'+(cs?' class="'+cs+'"':"")+' x1="'+f1(x1)+'" x2="'+f1(x2)+'" y1="'+f1(y1)+'" y2="'+f1(y2)+'" stroke="'+col+'" stroke-width="'+w+'"'+(x||"")+NS+'/>';
/* adaptiv X-akse: samme regler som x_ticks() i Python */
const MND=["Jan","Feb","Mar","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Des"];
const XT=(ds,a,b,xp,w,gap,mn,mx)=>{const L=b-a+1;if(L<2)return[];const dn=s=>Date.UTC(+s.slice(0,4),+s.slice(5,7)-1,+s.slice(8,10))/864e5,sp=dn(ds[b])-dn(ds[a]);
const put=(i,t,f)=>{const hw=t.length*3.6+1;return[i,t,!!f,Math.max(hw,Math.min(w-hw,xp(i)))]},dm=i=>put(i,ds[i].slice(8,10)+"."+ds[i].slice(5,7));
const cal=(k,an,f)=>{const o=[],n=d=>an.filter(q=>q<=d).length;for(let i=a+1;i<=b;i++){const s=ds[i],p=ds[i-1],y=+s.slice(0,4),m=+s.slice(5,7),d=+s.slice(8,10);
if(s.slice(0,7)!==p.slice(0,7)){if((y*12+m-1)%k===0)o.push(put(i,m===1?String(y):MND[m-1],m===1||f))}else if(an.length&&n(d)!==n(+p.slice(8,10)))o.push(put(i,String(d)))}return o};
let S;if(sp>730)S=[3,6,12,24,60].map(k=>cal(k,[]));else if(sp>=150)S=[cal(1,[15],true),...[1,2,3,6,12].map(k=>cal(k,[]))];
else if(sp>=45)S=[[5,10,15,20,25],[10,20],[15],[]].map(q=>cal(1,q,true));
else{S=[];for(let k=1;k<L;k++){const o=[];for(let i=a;i<=b;i++)if((ds.length-1-i)%k===0)o.push(dm(i));S.push(o)}}
const ok=(o,q)=>o.every((t,i)=>!i||t[3]-o[i-1][3]>=q),tr=o=>{if(o.length!==mx+1)return o;const q=o.findIndex(t=>t[1].length!==4);return o.filter((t,i)=>i!==(q<0?0:q))};
for(const[f,q]of[[o=>o,gap],[tr,gap],[o=>o,gap*.7],[tr,gap*.7]])for(const z of S){const o=f(z);if(o.length>=mn&&o.length<=mx&&ok(o,q))return o}
for(const o of S)if(o.length>=2&&o.length<=mx&&ok(o,gap))return o;return[dm(a),dm(b)]};
const mob=()=>matchMedia("(max-width:767px)").matches,fsOn=()=>c.classList.contains("pc-fs");
const xax=e=>{const w=e.clientWidth||600,a=Math.max(0,Math.ceil(V.a)),b=Math.min(N-1,Math.floor(V.b)),r=mob()?[64,4,5]:fsOn()?[95,8,12]:[90,6,9];
return XT(D.d,a,b,i=>V.X(i)/W*w,w,...r).map(t=>'<span class="pcx-tk'+(t[2]?" pcx-b":"")+'" data-d="'+D.d[t[0]]+'" style="left:'+pc(t[3],w)+'">'+t[1]+'</span>').join("")};
const GR="#22c55e",RE="#ef4444",BL="#58a6ff";
function paint(){const p=pane();if(!p)return;const m=cm(),cd=sty==="candle"&&hasC&&!m,L=plen(p);
V.a=xr?xr[0]:N-L;V.b=xr?xr[1]:N-1;if(V.b<=V.a)V.b=V.a+1;const a=V.a,b=V.b,ia=Math.max(0,Math.ceil(a)),ib=Math.min(N-1,Math.floor(b));
const bs=cd?bars(res,true).filter(k=>k.i1>=a&&k.i0<=b):[];
lim();const spa=layout(p),ova=OV.filter(ac).flatMap(LN);let lo=Infinity,hi=-Infinity;const ex=v=>{if(v!=null){if(v<lo)lo=v;if(v>hi)hi=v}};
for(let i=ia;i<=ib;i++){ex(D.v[i]);ova.forEach(o=>ex(o[i]));if(hasC&&Z.o[i]!=null){ex(Z.h[i]);ex(Z.l[i])}}
bs.forEach(k=>{ex(k.h);ex(k.l)});if(!(hi>=lo)){lo=0;hi=1}if(hi===lo)hi=lo+1;V.alo=lo;V.ahi=hi;[V.lo,V.hi]=pz||[lo,hi];
const zoomed=!!(xr||pz||oz);if(AU)AU.hidden=!zoomed;c.classList.toggle("x-zoom",!!xr&&!m);c.classList.toggle("cdl-on",cd);c.dataset.per=per();
SB.forEach(q=>q.setAttribute("aria-pressed",q.dataset.s===(cd?"candle":"line")?"true":"false"));
if(CB){CB.disabled=m||!hasC;CB.title=m?"Lysestaker er av i sammenligningsmodus":(hasC?"Lysestaker (OHLC)":"Lysestaker mangler OHLC-data")}
RB.forEach(q=>{q.setAttribute("aria-pressed",q.dataset.r===res?"true":"false");q.disabled=m;q.title=m?"Kun i kursmodus":q.getAttribute("aria-label")});
c.classList.toggle("obv-on",spa.includes("obv"));
if(WK){WK.hidden=m||res==="D";WK.textContent=res==="U"?(cd?"Ukentlige lysestaker":"Ukentlige barer"):(cd?"Månedlige lysestaker":"Månedlige barer")}
const gr=$(".pcv-px .pcgrid",p)||$(".pcgrid:not(.pcplot)",p);let root=null;if(gr&&!m)root=price(p,gr,cd,bs,ia,ib);spa.forEach(k=>k==="obv"?obvp(p,ia,ib):spp(p,k,ia,ib));strip(p);vals(p,null);imUp();if(pT&&!pT.isConnected)pCl();
c.dispatchEvent(new CustomEvent("pcview",{detail:root}))}
function price(p,gr,cd,bs,ia,ib){const X=V.X,Y=V.Y,a=V.a,b=V.b,ar=$(".pcarea",gr),sv=[...ar.children].find(e=>e.tagName==="svg"&&!e.classList.contains("pcdraw")),lay=$(".pcl",ar);const F=fsOn(),u=H/(ar.clientHeight||H);let s="",ov="";
Z.bands.forEach(([i0,i1,t])=>{const q0=Math.max(i0,a),q1=Math.min(i1,b);if(q0>q1)return;let x0=X(q0),x1=X(q1);if(x1-x0<2){x0-=1;x1+=1}
s+='<rect'+K("pc"+"band")+' x="'+f1(x0)+'" y="0" width="'+f1(x1-x0)+'" height="240" fill="rgba(148,163,184,0.08)"/>';
ov+='<span'+K("pcbd")+' tabindex="0" aria-label="'+esc(t)+'" style="left:'+pc(x0,W)+';width:'+pc(x1-x0,W)+'"><span'+K("tip")+'>'+esc(t)+'</span></span>'});
const td=nice(V.lo,V.hi,F?8:5),tm=nice(V.lo,V.hi,F?7:4);let y=cur?'<span'+K("pcy-cur")+'>'+esc(cur)+'</span>':"";let lv=null;for(let i=N-1;i>=0;i--)if(D.v[i]!=null){lv=D.v[i];break}
const yl=lv==null?null:cl(Y(lv),22+10*u,226-10*u);
for(const[t,k]of[[td,"d"],[tm,"m"]]){const sp=t.length>1?t[1]-t[0]:0,ns=pz?sp:0;for(const v of t){const q=Y(v);s+=ln(0,W,q,q,"rgba(148,163,184,0.08)",1,"pcg pcg-"+k);
if((cur&&q<25.2*u)||(yl!=null&&Math.abs(q-yl)<14*u)||(v<0&&V.alo>=0))continue;y+='<span class="pcy-tk pcy-'+k+'" style="top:'+pc(q,H)+'">'+fP(v,false,ns)+'</span>'}}
if(yl!=null)y+='<span'+K("pcy-last")+' style="top:'+pc(yl,H)+'">'+fP(lv,true)+'</span>';
Z.gapl.forEach(([g0,g1,w])=>{if(g1<a||g0>b)return;s+=ln(X(g0)-w,X(g1)+w,.5,.5,"#8b949e",1,"pcgap",' stroke-dasharray="3 2"')});
Z.inn.forEach(([i,d,t])=>{if(i<a||i>b)return;const x=X(i),yb=Math.min(218,240-30*u);s+=ln(x,x,0,yb,"rgba(148,163,184,0.35)",1,"pcentl",' stroke-dasharray="3 3"');
ov+='<span class="pcent'+(x/W>.7?" pcent-r":x/W<.3?" pcent-l":"")+'" tabindex="0" role="img" aria-label="'+esc(t)+'" data-d="'+d+'" style="left:'+pc(x,W)+';top:'+pc(yb,H)+'"><span'+K("tip")+'>'+esc(t)+'</span></span>'});
const i0=Math.max(0,ia-(xr?1:0)),i1=Math.min(N-1,ib+(xr?1:0));s+=ovl(ia,ib);
if(cd){const st_=bs.length>1?588/Math.max(1,(b-a)/((bs[bs.length-1].i1-bs[0].i0+1)/bs.length)):40,bw=Math.max(xr?1.2:(bs.length>400?1.2:2),Math.min(st_*.65,xr||res!=="D"?26:10));s+='<g'+K("pccdl")+'>';
for(const k of bs){const x=(X(k.i0)+X(k.i1))/2,col=k.c===k.o?"#94a3b8":k.c>k.o?GR:RE;s+=ln(x,x,Y(k.h),Y(k.l),col,1);
if(k.c===k.o)s+=ln(x-bw/2,x+bw/2,Y(k.c),Y(k.c),col,1,"pcdoji");
else{const y0=Y(Math.max(k.o,k.c)),y1=Y(Math.min(k.o,k.c));s+='<rect class="'+(k.c>k.o?"pccu":"pccd")+'" x="'+f1(x-bw/2)+'" y="'+f1(y0)+'" width="'+f1(bw)+'" height="'+f1(Math.max(.8,y1-y0))+'" fill="'+col+'"/>'}}s+='</g>'}
else{let d1="",d2="",pr=null,pn=false;const gm={};Z.hol.forEach(h=>gm[h[1]]=1);
const pts=res==="D"?null:bars(res,false);const push=(i,v,gap)=>{const x=f1(X(i)),yy=f1(Y(v));if(pr==null){d1+="M"+x+","+yy;pn=true}
else if(gap){d2+="M"+pr[0]+","+pr[1]+"L"+x+","+yy;pn=false}else{if(!pn)d1+="M"+pr[0]+","+pr[1];d1+="L"+x+","+yy;pn=true}pr=[x,yy]};
if(pts)pts.forEach((k,j)=>{const nx=pts[j+1];if((nx&&nx.i1<a)||(k.i1>b&&j&&pts[j-1].i1>b)||(!xr&&k.i1<a))return;push(k.i1,k.c,false)});
else for(let i=i0;i<=i1;i++)if(D.v[i]!=null)push(i,D.v[i],gm[i]);
s+='<path'+K("pcpx")+' d="'+d1+'" fill="none" stroke="'+BL+'" stroke-width="1.8"'+NS+'/>';if(d2)s+='<path'+K("pcpx-gap")+' d="'+d2+'" fill="none" stroke="'+BL+'" stroke-width="1.8" stroke-dasharray="4 4"'+NS+'/>'}
if(Z.dot!=null&&Z.dot>=a&&Z.dot<=b){const yy=Y(D.v[Z.dot]);if(yy>=0&&yy<=H)ov+='<span'+K("pc"+"dot")+' aria-hidden="true" style="left:'+pc(X(Z.dot),W)+';top:'+pc(yy,H)+'"></span>'}
const nv=i=>{if(D.v[i]!=null)return D.v[i];for(let k=1;k<6;k++){if(i-k>=0&&D.v[i-k]!=null)return D.v[i-k];if(i+k<N&&D.v[i+k]!=null)return D.v[i+k]}return null};
const cs=[];for(const kd of["Kjøp","Salg"]){let last=null;for(const[i,k,r]of Z.pm){if(k!==kd||i<a||i>b)continue;const v=nv(i);if(v==null)continue;const pt={x:X(i),y:Y(v),r};
if(last&&Math.abs(pt.x-last.ax)<14){last.it.push(pt);const md=last.it[last.it.length>>1];last.x=md.x;last.y=md.y}else{last={k:kd,ax:pt.x,x:pt.x,y:pt.y,it:[pt]};cs.push(last)}}}
const vis=cs.filter(k=>k.y>=-2&&k.y<=242);vis.forEach(k=>k.py=k.k==="Kjøp"?Math.min(240-6*u,k.y+10*u):Math.max(6*u,k.y-10*u));
const gs=[],gd=b-a>400?56:28;Z.hol.forEach(([p0,p1,re,pe])=>{const md=(p0+p1)/2;if(md<a||md>b||D.v[p0]==null||D.v[p1]==null)return;const it={x:X(md),y:(Y(D.v[p0])+Y(D.v[p1]))/2,re,pe},l=gs[gs.length-1];
if(l&&Math.abs(it.x-l.ax)<gd){l.it.push(it);const m2=l.it[l.it.length>>1];l.x=m2.x;l.y=m2.y}else gs.push({ax:it.x,x:it.x,y:it.y,it:[it]})});
gs.forEach(k=>{let gy=k.y;if(gy<0||gy>H)return;vis.forEach(q=>{if(Math.abs(k.x-q.x)<18&&Math.abs(gy-q.py)<20)gy=cl(gy>108?gy-18:gy+18,16,224)});
ov+='<button type="button"'+K("pcgap-i"+(gy/H>.62?" pcgap-low":""))+' aria-label="'+esc(k.it.map(z=>z.re+" ("+z.pe+")").join(" · "))+'" style="left:'+pc(k.x,W)+';top:'+pc(gy,H)+'"><span'+K("pcgap-dot")+' aria-hidden="true">i</span><span'+K("tip")+' role="tooltip">'
+k.it.map(z=>'<span'+K("pcgap-row")+'><strong>'+esc(z.re)+'</strong><span'+K("pcgap-per")+'>'+esc(z.pe)+'</span></span>').join("")+'</span></button>'});
vis.forEach(k=>{const by=k.k==="Kjøp",n=k.it.length;ov+='<button type="button" class="pcpb '+(by?"pcpb-buy":"pcpb-sell")+(k.py/H>.62?" pcpb-low":"")+'" data-k="'+k.k+'" data-n="'+n+'" aria-label="'+esc(k.it.map(z=>z.r).join(" · "))+'" style="left:'+pc(k.x,W)+';top:'+pc(k.py,H)+'">'
+'<svg'+K("pcpb-ico")+' width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><polygon points="'+(by?"6,1.5 11,10.5 1,10.5":"1,1.5 11,1.5 6,10.5")+'" fill="'+(by?GR:RE)+'" stroke="#0d1117" stroke-width="1.5" stroke-linejoin="round"/></svg>'
+(n>1?'<span'+K("pcpb-cnt")+'>×'+n+'</span>':"")+'<span'+K("tip")+' role="tooltip">'+k.it.map(z=>'<span'+K("pcpb-row")+'>'+esc(z.r)+'</span>').join("")+'</span></button>'});
/* Q: levert kvartalsrapport, bare i vinduer på inntil 1Å */
if(ac("q")&&b-a<=275)Z.q.forEach(([i,t])=>{if(i<a||i>b)return;ov+='<button type="button" class="pcq" aria-label="'+esc(t)+'" style="left:'+pc(X(i),W)+';top:'+pc(240-11*u,H)+'"><span aria-hidden="true">Q</span><span'+K("tip")+' role="tooltip">'+esc(t)+'</span></button>'});
sv.innerHTML=s;if(lay)lay.innerHTML=ov;const ye=$(".pcy",gr),xe=$(".pcx",gr);if(ye)ye.innerHTML=y;if(xe)xe.innerHTML=xax(xe);return lay}
function obvp(p,ia,ib){const o=$(".pcobv",p);if(!o)return;const xe=$(".pcobv-x",o);if(xe)xe.innerHTML=xax(xe);const ln_=$(".pcobv-l",o);if(!ln_||!Z.ob)return;
const L=plen(p);let base=null;for(let i=N-L;i<N;i++)if(Z.ob[i]!=null){base=Z.ob[i];break}V.ob0=base||0;let lo=xr?Infinity:0,hi=xr?-Infinity:0;
for(let i=ia;i<=ib;i++){const v=Z.ob[i];if(v==null)continue;const r=v-V.ob0;if(r<lo)lo=r;if(r>hi)hi=r}if(!(hi>=lo)){lo=-1;hi=1}if(hi===lo){hi=lo+1;lo-=1}
V.oalo=lo;V.oahi=hi;[V.olo,V.ohi]=oz||[lo,hi];let d="",pen=false,f=null,l=null;
for(let i=Math.max(0,ia-(xr?1:0));i<=Math.min(N-1,ib+(xr?1:0));i++){const v=Z.ob[i];if(v==null){pen=false;continue}const x=f1(V.X(i)),y=f1(V.OY(v-V.ob0));d+=(pen?"L":"M")+x+","+y;pen=true;if(f==null)f=x;l=x}
ln_.setAttribute("d",d);const ae=$(".pcobv-f",o);if(ae)ae.setAttribute("d",d&&f!==l?"M"+f+",84"+d.replace(/M/g,"L")+"L"+l+",84Z":"");
const ok=(t,a,b)=>t.filter(v=>{const q=V.OY(v)/OH*100;return q>=a&&q<=b});let t=ok(nice(V.olo,V.ohi,4),8,92);if(t.length<2)t=ok(nice(V.olo,V.ohi,3),6,94);t=t.slice(0,3);
const sp=t.length>1?t[1]-t[0]:0,ye=$(".pcobv-y",o);if(ye)ye.innerHTML=t.map(v=>'<span'+K("pcy-tk")+' style="top:'+pc(V.OY(v),OH)+'">'+fO(v,sp)+'</span>').join("")}
let rq=0;const sch=()=>{if(!rq)rq=requestAnimationFrame(()=>{rq=0;paint()})};
/* luft til høyre for siste kursdato: høyst 8 % av vinduet */
const air=s=>Math.max(PAD[res],.08*s);
const setX=(a,b)=>{const lim=N-1,mn=Math.min(lim,10*BD[res]);let s=Math.max(mn,b-a);const m=air(s);if(s>=lim){xr=[0,lim];return}
const mid=(a+b)/2;if(b-a<mn){a=mid-s/2;b=mid+s/2}if(b>lim+m){b=lim+m;a=b-s}if(a<0){a=0;b=s}xr=[a,b]};
const reset=()=>{xr=pz=oz=null};
/* zoom fra X-aksen: høyre kant står fast. Dra mot høyre = zoom ut (eldre datoer inn fra venstre), mot venstre = zoom inn. Minst 10 barer */
const zx=(v,f)=>{const s=cl((v[1]-v[0])*f,Math.min(N-1,10*BD[res]),N-1+PAD[res]);xr=[Math.max(0,v[1]-s),Math.min(v[1],N-1+air(s))]};
SB.forEach(b=>b.addEventListener("click",ev=>{ev.stopPropagation();if(b.disabled)return;sty=b.dataset.s;st(KS,sty);paint()}));
A(".pcb").forEach(b=>b.addEventListener("click",()=>{reset();res=RD[b.dataset.p]||"D";paint()}));
/* for få barer i vinduet: ukentlig på 1M -> 1Å, månedlig på 1M/6M -> 5Å */
const WIDE={U:{"1M":"1Å"},M:{"1M":"5Å","6M":"5Å"}};
RB.forEach(b=>b.addEventListener("click",()=>{if(b.disabled)return;const r=b.dataset.r,w=(WIDE[r]||{})[per()],t=w&&A(".pcb").find(q=>q.dataset.p===w);if(t)t.click();res=r;pz=null;if(xr)setX(xr[0],xr[1]);paint()}));
if(AU)AU.addEventListener("click",()=>{reset();paint()});
if(XB)XB.addEventListener("click",()=>{xr=pz=null;paint()});
/* akser: dra for zoom, dobbeltklikk/-trykk nullstiller */
const drag=(el,start,move,dbl,ok)=>{let s=null,lastTapMs=-1e9,lx=0,ly=0;const rs=()=>{lastTapMs=-1e9;dbl();paint()};
el.addEventListener("pointerdown",ev=>{if(ev.button||s||!ok())return;ev.preventDefault();try{el.setPointerCapture(ev.pointerId)}catch(e){}
s={x:ev.clientX,y:ev.clientY,on:false,id:ev.pointerId,v:start()}});
el.addEventListener("pointermove",ev=>{if(!s||ev.pointerId!==s.id)return;const dx=ev.clientX-s.x,dy=ev.clientY-s.y;if(!s.on&&Math.hypot(dx,dy)<(ev.pointerType==="touch"?8:4))return;s.on=true;move(s.v,dx,dy);sch()});
/* egen dobbelttrykk-måling: mobil sender ikke alltid dblclick når touch-action er none */
el.addEventListener("pointerup",ev=>{if(!s||ev.pointerId!==s.id)return;const on=s.on,t=ev.timeStamp;s=null;if(on){lastTapMs=-1e9;return}
if(t-lastTapMs<320&&Math.hypot(ev.clientX-lx,ev.clientY-ly)<24)rs();else{lastTapMs=t;lx=ev.clientX;ly=ev.clientY}});
el.addEventListener("pointercancel",()=>{s=null});el.addEventListener("dblclick",ev=>{ev.preventDefault();if(ok())rs()});el.addEventListener("click",ev=>ev.stopPropagation())};
const zy=(v,dy,al,ah)=>{const m=(v[0]+v[1])/2,h=cl((v[1]-v[0])/2*Math.exp(dy/110),(ah-al)*.01,(ah-al)*5);return[m-h,m+h]};
A(".pcgrid:not(.pcplot)>.pcy").forEach(e=>drag(e,()=>[V.lo,V.hi],(v,dx,dy)=>{pz=zy(v,dy,V.alo,V.ahi)},()=>{pz=null},()=>!cm()));
A(".pcobv-y.pcy").forEach(e=>drag(e,()=>[V.olo,V.ohi],(v,dx,dy)=>{oz=zy(v,dy,V.oalo,V.oahi)},()=>{oz=null},()=>true));
const wX=e=>drag(e,()=>[V.a,V.b>=N-1?Math.max(V.b,N-1+PAD[res]):V.b],(v,dx)=>zx(v,Math.exp(dx/200)),()=>{xr=null},()=>!cm());A(".pcgrid:not(.pcplot)>.pcx,.pcobv-x").forEach(wX);
/* panorering i Markør-modus, alltid: dra mot høyre = eldre datoer, mot venstre = nyere; Ctrl/Cmd + hjul zoomer, vanlig hjul røres ikke */
const wPan=el=>{let s=null;
el.addEventListener("pointerdown",ev=>{if(ev.button||s||cm()||c.classList.contains("pcd-active"))return;s={x:ev.clientX,id:ev.pointerId,v:[V.a,V.b],on:false}});
el.addEventListener("pointermove",ev=>{if(!s||ev.pointerId!==s.id)return;const dx=ev.clientX-s.x;if(!s.on){if(Math.abs(dx)<5)return;s.on=true;c.classList.add("x-pan");try{el.setPointerCapture(ev.pointerId)}catch(e){}}
const k=dx*W/588*(s.v[1]-s.v[0])/(el.clientWidth||1),w=s.v[1]-s.v[0];na=cl(s.v[0]-k,0,Math.max(0,N-1+air(w)-w));if(!xr&&na===V.a)return;xr=[na,na+w];sch()});
const up=()=>{s=null;c.classList.remove("x-pan")};el.addEventListener("pointerup",up);el.addEventListener("pointercancel",up);
el.addEventListener("wheel",ev=>{if(!(ev.ctrlKey||ev.metaKey)||cm())return;ev.preventDefault();const R=el.getBoundingClientRect(),q=V.I((ev.clientX-R.left)/R.width*W),f=Math.exp(cl(ev.deltaY,-120,120)*.0025);setX(q-(q-V.a)*f,q+(V.b-q)*f);sch()},{passive:false})};A(".pcgrid:not(.pcplot)>.pcarea,.pcobv-a").forEach(wPan);
/* hover: OHLC-boks, OBV-verdi og felles loddlinje */
A(".pcp").forEach(p=>{const M=$(".pcgrid:not(.pcplot)>.pcarea",p),tip=M?$(".pcctip",M):null,ov=$(".pcobv-v",p);
const dn=d=>d.slice(8,10)+"."+d.slice(5,7)+"."+d.slice(0,4);
const hv=ev=>{if(c.classList.contains("x-pan")){lv();return}const R=ev.currentTarget.getBoundingClientRect();if(!R.width)return;const i=cl(Math.round(V.I((ev.clientX-R.left)/R.width*W)),Math.max(0,Math.ceil(V.a)),Math.min(N-1,Math.floor(V.b)));
A(".pcvx",p).forEach(v=>{v.hidden=false;v.style.left=pc(V.X(i),W)});if(ov&&Z.ob){const v=Z.ob[i];ov.textContent=v==null?"–":fO(v-V.ob0)}vals(p,i);
if(!tip)return;const k=c.classList.contains("cdl-on")&&!cm()?bars(res,true).find(r=>i>=r.i0&&i<=r.i1):null;
if(!k){tip.hidden=true;return}const d0=D.d[k.i0],d1=D.d[k.i1];tip.hidden=false;tip.innerHTML="";
const lb=res==="D"?dn(d0):res==="U"?"Uke "+d0.slice(8,10)+"."+d0.slice(5,7)+"–"+dn(d1):"Måned "+d1.slice(5,7)+"."+d1.slice(0,4);
[lb,"Åpning "+fP(k.o),"Høy "+fP(k.h),"Lav "+fP(k.l),"Slutt "+fP(k.c),(res==="D"?"Dagsendring ":res==="U"?"Ukeendring ":"Månedsendring ")+(k.p?fPct((k.c/k.p-1)*100):"–")]
.forEach((t,j)=>{const s=document.createElement("span");s.textContent=t;if(j===0)s.className="pcct-d";tip.appendChild(s)})};
const lv=()=>{A(".pcvx",p).forEach(v=>v.hidden=true);vals(p,null);if(ov)ov.textContent=ov.dataset.last||"–";if(tip)tip.hidden=true};
p.pcHv=a=>{a.addEventListener("pointermove",hv);a.addEventListener("pointerdown",hv);a.addEventListener("pointerleave",lv)};A(".pcarea,.pcobv-a",p).forEach(p.pcHv)});
/* verktøytips til høyre for søylen på PC (egen boks i stedet for title) */
A(".pctool",T).forEach(b=>{b.dataset.tip=b.title;b.removeAttribute("title")});
/* utvidet graf: samme kort flyttes inn i et overlegg, så zoom, periode, oppløsning, OBV og tegninger følger med */
const FB=$(".pcfs-b"),FX=$(".pcfs-x"),MA=$(".pcmain"),HE=document.documentElement;let bd=null,ph=null,inr=[],sy=0,rw=0,rh=0,dn0=false;
const fs=on=>{if(on===fsOn())return;pCl();imCl(false);if(on){sy=scrollY;let lv=null;for(let i=N-1;i>=0;i--)if(D.v[i]!=null){lv=D.v[i];break}
$(".pcfs-t").textContent=(T.dataset.tk||"")+(lv==null?"":" \u00b7 "+fP(lv,true)+(cur?"\u00a0"+cur:""));
ph=document.createElement("div");ph.style.height=c.offsetHeight+"px";ph.style.marginBottom=getComputedStyle(c).marginBottom;
bd=document.createElement("div");bd.className="pcfs-bd";c.replaceWith(ph);(c.ownerDocument.querySelector("main")||document.body).appendChild(bd);bd.appendChild(c);
bd.addEventListener("pointerdown",ev=>{dn0=ev.target===bd});bd.addEventListener("click",ev=>{if(dn0&&ev.target===bd)fs(false)});
for(let e=bd;e&&e!==document.body;e=e.parentElement)for(const q of e.parentElement.children)if(q!==e&&!q.inert&&!/^(SCRIPT|STYLE)$/.test(q.tagName)){q.inert=true;inr.push(q)}
c.classList.add("pc-fs");HE.classList.add("pcfs-lock");c.setAttribute("role","dialog");c.setAttribute("aria-modal","true");c.setAttribute("aria-label","Utvidet graf");paint();FX.focus({preventScroll:true})}
else{inr.forEach(q=>q.inert=false);inr=[];c.classList.remove("pc-fs");lim();isave();HE.classList.remove("pcfs-lock");["role","aria-modal","aria-label"].forEach(k=>c.removeAttribute(k));
ph.replaceWith(c);bd.remove();bd=ph=null;scrollTo({top:sy,behavior:"instant"});paint();FB.focus({preventScroll:true})}};
if(FB&&FX){FB.addEventListener("click",ev=>{ev.stopPropagation();fs(true)});FX.addEventListener("click",ev=>{ev.stopPropagation();fs(false)});c.pcFs=fs}
/* faste popovere for (i) og Q: ligger i body, minst 12 px fra alle skjermkanter */
const PQ=".pcgap-i,.pcsp-i,.pcq",cw=()=>HE.clientWidth;let pT=null,pB=null,pin=false;
const pCl=()=>{if(pB)pB.remove();if(pT)pT.classList.remove("is-open");pT=pB=null;pin=false};c.pcPopX=pCl;
const pOp=(q,k)=>{if(pT===q){pin=pin||k;return}pCl();const t=$(".tip",q);if(!t)return;pT=q;pin=k;pB=document.createElement("div");pB.className="pcpopf";pB.setAttribute("role","tooltip");pB.innerHTML=t.innerHTML;document.body.appendChild(pB);q.classList.add("is-open");
const r=q.getBoundingClientRect(),w=pB.offsetWidth,h=pB.offsetHeight,x=r.left<cw()*.3?r.left:r.left+r.width/2-w/2;let y=r.bottom+6;if(y+h>innerHeight-12)y=r.top-h-6;
pB.style.left=cl(x,12,Math.max(12,cw()-w-12))+"px";pB.style.top=cl(y,12,Math.max(12,innerHeight-h-12))+"px"};
c.addEventListener("pointerover",ev=>{const q=ev.pointerType!=="touch"&&ev.target.closest(PQ);if(q)pOp(q,false)});
c.addEventListener("pointerout",ev=>{if(pT&&!pin&&pT.contains(ev.target)&&!pT.contains(ev.relatedTarget))pCl()});
c.addEventListener("focusin",ev=>{const q=ev.target.closest(PQ);if(q&&q.matches(":focus-visible"))pOp(q,false)});c.addEventListener("focusout",ev=>{if(pT&&ev.target===pT)pCl()});
c.addEventListener("click",ev=>{const o=ev.target.closest(".pcoff");if(o){ev.stopPropagation();setInd(o.dataset.off,false);return}const q=ev.target.closest(PQ);if(!q)return;if(pT===q&&pin)pCl();else pOp(q,true)});
document.addEventListener("pointerdown",ev=>{if(pT&&!pT.contains(ev.target)&&!pB.contains(ev.target))pCl()},true);
addEventListener("scroll",ev=>{if(pB&&!pB.contains(ev.target))pCl()},{passive:true,capture:true});
/* indikatormeny: popover på PC og i utvidet graf, bunnskuff på mobil */
const IB=$(".pctog-ind");let im=null,ib_=null;
const rowH=k=>'<div class="pcim-r"><button type="button" role="switch" class="pcim-b" data-k="'+k+'"><i style="background:'+ID[k][1]+'"></i><span class="pcim-t">'+ID[k][0]+'</span><span class="pcim-n"></span><span class="pcim-w"></span></button>'
+(k==="don"?'<span class="pcim-g" role="group" aria-label="Antall dager"><button type="button" data-d="20">20</button><button type="button" data-d="55">55</button></span>':"")+'</div>';
const imUp=()=>{const n=ALL.filter(ac).length;if(IB){$(".pcib-n",IB).textContent=n;IB.setAttribute("aria-label","Indikatorer, "+n+" aktive")}if(!im)return;
A(".pcim-b",im).forEach(b=>{const k=b.dataset.k,w=why(k);b.disabled=!!w;b.setAttribute("aria-checked",ac(k)?"true":"false");$(".pcim-n",b).textContent=w});
A(".pcim-g button",im).forEach(b=>{b.setAttribute("aria-pressed",+b.dataset.d===don?"true":"false");b.disabled=!!why("don")})};
const imPos=()=>{if(!im)return;if(mob()){im.style.left=im.style.top="";return}const r=IB.getBoundingClientRect();im.style.left=cl(r.left,12,Math.max(12,cw()-im.offsetWidth-12))+"px";im.style.top=cl(r.bottom+6,12,Math.max(12,innerHeight-im.offsetHeight-12))+"px"};
const imCl=f=>{if(!im)return;im.remove();ib_.remove();im=ib_=null;IB.setAttribute("aria-expanded","false");if(f)IB.focus({preventScroll:true})};
const imOp=()=>{pCl();ib_=document.createElement("div");ib_.className="pcim-bd";im=document.createElement("div");im.className="pcim";im.setAttribute("role","dialog");im.setAttribute("aria-label","Indikatorer");
im.innerHTML='<div class="pcim-h"><b>Indikatorer</b><button type="button" class="pcim-ok">Ferdig</button></div><div class="pcim-s">Pris-overlegg</div>'+OV.map(rowH).join("")
+'<div class="pcim-s">Volum &amp; underpaneler<small>Maks 2 underpaneler \u00b7 3 i fullskjerm</small></div>'+["vol"].concat(SP).map(rowH).join("")+'<div class="pcim-s">Faktamarkører</div>'+rowH("q")+'<button type="button" class="pcim-rs">Nullstill til standard</button>';
document.body.append(ib_,im);im.addEventListener("click",ev=>{ev.stopPropagation();const b=ev.target.closest("button");if(!b||b.disabled)return;if(b.className==="pcim-ok")imCl(true);else if(b.className==="pcim-rs"){ion=DEF.slice();don=20;oz=null;isave();paint()}
else if(b.dataset.d){don=+b.dataset.d;isave();paint()}else setInd(b.dataset.k,b.getAttribute("aria-checked")!=="true")});
ib_.addEventListener("click",ev=>{ev.stopPropagation();imCl(true)});IB.setAttribute("aria-expanded","true");imUp();imPos();im.setAttribute("tabindex","-1");im.focus({preventScroll:true})};
if(IB){IB.addEventListener("click",ev=>{ev.stopPropagation();im?imCl(true):imOp()});
document.addEventListener("pointerdown",ev=>{if(im&&!im.contains(ev.target)&&!IB.contains(ev.target)&&!ib_.contains(ev.target)){imCl(false);if(ev.target.classList.contains("pcfs-bd"))ev.stopPropagation()}},true);
addEventListener("resize",()=>{pCl();imPos()});addEventListener("scroll",ev=>{if(im&&!im.contains(ev.target))imPos()},{passive:true,capture:true})}
/* Esc: først meny eller popover, deretter tegning, til slutt utvidet graf */
addEventListener("keydown",ev=>{if(ev.key==="Escape"&&(im||pB)){ev.stopPropagation();if(im)imCl(true);else pCl()}
else if((ev.key==="Enter"||ev.key===" ")&&ev.target.classList&&ev.target.classList.contains("pcsp-i")){ev.preventDefault();ev.target.click()}},true);
res=RD[per()]||"D";paint();
/* antall X-merker og Y-avstander følger faktisk størrelse */
if(window.ResizeObserver&&MA){rw=MA.clientWidth;new ResizeObserver(()=>{const w=MA.clientWidth,h=MA.clientHeight;if(!w||(w===rw&&(h===rh||!fsOn())))return;rw=w;rh=h;sch()}).observe(MA)}})()"""

ONL_JS = (
    '(()=>{const c=document.getElementById("kursgraf");if(!c)return;const K="st_chart_onlist_v1";'
    'const g=k=>{try{return localStorage.getItem(k)}catch(e){return null}},st=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};'
    'const B=c.querySelector(".pctog-onl");let on=g(K)!=="0";'
    'const ap=()=>{c.classList.toggle("onl-off",!on);if(B)B.setAttribute("aria-pressed",on?"true":"false")};'
    'if(B)B.addEventListener("click",()=>{on=!on;st(K,on?"1":"0");ap()});'
    'const wire=r=>r.querySelectorAll(".pcent").forEach(x=>x.addEventListener("click",ev=>{ev.stopPropagation();if(c.classList.contains("pcd-active"))return;'
    'const w=x.classList.contains("is-open");c.querySelectorAll(".pcent.is-open").forEach(y=>y.classList.remove("is-open"));if(!w)x.classList.add("is-open")}));wire(c);c.addEventListener("pcview",e=>{if(e.detail)wire(e.detail)});'
    'document.addEventListener("click",()=>c.querySelectorAll(".pcent.is-open").forEach(x=>x.classList.remove("is-open")));'
    'const yfix=()=>{c.querySelectorAll(".pcgrid,.pcobv-g").forEach(gr=>{if(!gr.offsetParent)return;'
    'const P=[...gr.querySelectorAll(".pcy-last,.pcd-pill")].map(e=>e.getBoundingClientRect()).filter(r=>r.height>0).map(r=>r.top+r.height/2);'
    'gr.querySelectorAll(".pcy-tk").forEach(t=>{t.classList.remove("pcy-hid");const r=t.getBoundingClientRect();if(!r.height)return;'
    'const m=r.top+r.height/2;if(P.some(y=>Math.abs(y-m)<14))t.classList.add("pcy-hid")})})};'
    'let q=0;const sch=()=>{if(q)return;q=requestAnimationFrame(()=>{q=0;yfix()})};'
    'try{new MutationObserver(sch).observe(c,{subtree:true,childList:true,attributes:true,attributeFilter:["hidden","style"]})}catch(e){}'
    'window.addEventListener("resize",sch);c.pcYfix=yfix;ap();sch()})()'
)

ONL_CSS = """.onl-off .pcband,.onl-off .pcbd,.onl-off .pcent,.onl-off .pcentl,.onl-off .pcil-band,.onl-off .pcil-inn{display:none}
.pcent{position:absolute;z-index:4;width:12px;height:12px;margin:-6px 0 0 -6px;display:flex;align-items:center;justify-content:center;cursor:default}
.pcent::before{content:"";width:0;height:0;border-left:5px solid transparent;border-right:5px solid transparent;border-bottom:8px solid #60a5fa}
.pcent .tip{display:none;position:absolute;bottom:calc(100% + 4px);left:50%;transform:translateX(-50%);z-index:8;width:max-content;max-width:240px;white-space:normal;padding:4px 8px;border-radius:6px;background:#161b22;border:1px solid #30363d;color:#e6edf3;font-size:12px;line-height:16px}
.pcent-r .tip{left:auto;right:-6px;transform:none}.pcent-l .tip{left:-6px;transform:none}
.pcent:hover .tip,.pcent:focus .tip,.pcent.is-open .tip{display:block}
.pcil-inn-i{font-style:normal;font-size:12px;color:#60a5fa;line-height:1}
.pcy-hid{visibility:hidden}
@media (max-width:767px){.pcent{width:24px;height:24px;margin:-12px 0 0 -12px}}"""

STYLE_CSS = """.pcsty{display:inline-flex;gap:0;border:1px solid rgba(255,255,255,0.10);border-radius:6px;overflow:hidden}
.pcsty-b{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;padding:0;border:0;background:rgba(255,255,255,0.04);color:#cbd5e1;cursor:pointer}
.pcsty-b+.pcsty-b{border-left:1px solid rgba(255,255,255,0.10)}
.pcsty-b[aria-pressed="true"]{background:rgba(59,130,246,0.22);color:#93c5fd}
.pcsty-b:disabled{opacity:.35;cursor:not-allowed}
.pccdl{display:none}.cdl-on .pcarea.has-cdl .pccdl{display:inline}
.cdl-on .pcarea.has-cdl .pcpx,.cdl-on .pcarea.has-cdl .pcpx-gap{display:none}
.pcil-wk{color:#cbd5e1}.pcil-wk[hidden]{display:none}
.pcctip{position:absolute;top:2px;left:4px;z-index:6;display:flex;flex-wrap:wrap;gap:2px 10px;max-width:calc(100% - 8px);padding:3px 8px;border-radius:6px;background:rgba(13,17,23,.92);border:1px solid #30363d;font-size:12px;line-height:16px;color:#e6edf3;font-variant-numeric:tabular-nums;pointer-events:none}
.pcctip[hidden]{display:none}.pcct-d{color:#94a3b8;font-weight:600}
.pcvx{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed rgba(148,163,184,.55);pointer-events:none;z-index:3}.pcvx[hidden]{display:none}
.pcsp{display:none}.pcsp.on{display:block;border-top:1px solid rgba(255,255,255,0.10)}.pcsp:not(.last)>.pcsp-g>.pcx{visibility:hidden;overflow:hidden}
.sp-on .pcgrid{grid-template-rows:var(--ph) 0}.sp-on .pcgrid>.pcx{visibility:hidden;overflow:hidden}
.pcsp-h{display:flex;align-items:center;gap:8px;height:16px;font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap;overflow:hidden;position:relative;z-index:5}
.pcobv-t,.pcsp-t{font-weight:600}.pcobv-tk{display:none}.cmp-on .pcobv-tk{display:inline}
.pcsp-v{font-variant-numeric:tabular-nums}.pcobv-v{color:#c4b5fd;font-variant-numeric:tabular-nums}.pcobv-note{color:#f59e0b;overflow:hidden;text-overflow:ellipsis}
.pcsp-g{display:grid;grid-template-columns:minmax(0,1fr) 60px;grid-template-rows:var(--sh) 0}.pcsp.last .pcsp-g{grid-template-rows:var(--sh) var(--xh)}
.pcsp-a{position:relative;grid-column:1;grid-row:1;min-width:0;height:100%}.pcsp-a>svg{display:block;width:100%;height:100%}
.pcsp-y{grid-column:2;grid-row:1}.pcsp-x{grid-column:1;grid-row:2}.pcsp-g>.pccorner{grid-column:2;grid-row:2}
.pcobv-msg{margin:0;padding:28px 8px 0;font-size:12px;color:#94a3b8}
@media(max-width:767px){.pcsty-b{width:44px;height:44px}.pcsp-g{grid-template-columns:minmax(0,1fr) 50px}}"""

_di = CSS.rindex(DRAW_CSS)
CSS = CSS[:_di] + STYLE_CSS + "\n" + CSS[_di:]

# UxBot 22.12: På lista-bryter, Inn-markør og Y-akse-fiks
CSS = CSS + "\n" + ONL_CSS

# UxBot 22.12: TradingView-layout (oppløsning øverst, verktøysøyle til venstre, periode under X-aksen) og akse-zoom
TV_CSS = """.pcres{display:inline-flex;border:1px solid rgba(255,255,255,0.10);border-radius:6px;overflow:hidden}
.pcres-b{width:28px;height:30px;padding:0;border:0;background:rgba(255,255,255,0.04);color:#cbd5e1;font:inherit;font-size:13px;font-weight:600;cursor:pointer}
.pcres-b+.pcres-b{border-left:1px solid rgba(255,255,255,0.10)}
.pcres-b[aria-pressed=true]{background:rgba(59,130,246,0.22);color:#93c5fd}.pcres-b:disabled{opacity:.35;cursor:not-allowed}
.pcbody{display:flex;align-items:stretch;border-top:1px solid rgba(255,255,255,0.08)}.pcmain{flex:1 1 auto;min-width:0}
.pcbot{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:32px;border-top:1px solid rgba(255,255,255,0.08);padding-left:6px}
.pcbot-r{display:flex;align-items:center;gap:8px;min-width:0}.pcbot .pcs{margin:0;white-space:nowrap}.pcbot .pcs .tip{white-space:normal}
.pcauto{font:inherit;font-size:12px;line-height:16px;padding:3px 9px;border:1px solid rgba(59,130,246,0.5);border-radius:999px;background:rgba(59,130,246,0.10);color:#93c5fd;cursor:pointer}
.pcauto[hidden]{display:none}.pcauto{white-space:nowrap;flex:0 0 auto}
.pctools:has(.pcdelpop:not([hidden])) .pctool::after{display:none}
.pcgrid:not(.pcplot)>.pcy,.pcobv-y.pcy{cursor:ns-resize;touch-action:none}
.pcgrid:not(.pcplot)>.pcx,.pcsp-x{cursor:ew-resize;touch-action:none}
.pcgrid:not(.pcplot)>.pcy:hover,.pcobv-y.pcy:hover,.pcgrid:not(.pcplot)>.pcx:hover,.pcsp-x:hover{background:rgba(255,255,255,0.04)}
.cmp-on .pcsp-x{cursor:default;touch-action:auto}.cmp-on .pcsp-x:hover{background:none}
.pcgrid:not(.pcplot)>.pcarea,.pc:not(.cmp-on) .pcsp-a{cursor:grab;touch-action:pan-y;user-select:none;-webkit-user-select:none}
.pc.x-pan .pcgrid>.pcarea,.pc.x-pan .pcsp-a{cursor:grabbing}
.pc.pcd-active .pcgrid>.pcarea,.pc.pcd-active .pcobv-a{cursor:crosshair;touch-action:none}.pcd-hit,.pcd-anc{touch-action:none}
.pctogs{margin-left:auto}.pcfsw{display:inline-flex;align-items:center;gap:8px;flex:0 0 auto}
.pcfs-b{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;padding:0;border:1px solid rgba(255,255,255,0.10);border-radius:6px;background:rgba(255,255,255,0.04);color:#cbd5e1;cursor:pointer}
.pcfs-b:hover,.pcfs-x:hover{background:rgba(255,255,255,0.10)}.pcfsh{display:none}
.pcsp-y{overflow:hidden}.pcarea>.pcl{overflow:visible}
@media (min-width:768px){.pch{height:auto;min-height:36px}.pch .pctog,.pch .pccmp{height:32px}.pch .pcres,.pch .pcsty{height:32px;box-sizing:border-box}
.pcbot .pcb{height:26px;min-height:26px;font-size:12px}}
@media (min-width:768px) and (hover:hover){.pctool{position:relative}
.pctool[data-tip]:hover::after{content:attr(data-tip);position:absolute;left:41px;top:50%;transform:translateY(-50%);z-index:21;padding:3px 8px;border-radius:6px;background:#161b22;border:1px solid #30363d;color:#e6edf3;font-size:12px;line-height:16px;white-space:nowrap;pointer-events:none}}
@media (max-width:767px){.pcbody{flex-direction:column;border-top:0}.pcres-b{width:44px;height:44px}.pcbot{min-height:44px;padding-left:0}
.pcauto{min-height:44px;min-width:44px;padding:0 6px}.pcbot,.pcbot-r,.pcbot .pcbs{gap:3px}.pcbot .pcs .ri{margin-left:-12px}.pcx{height:28px}
.pcleft{margin-left:auto}.pctogs{order:3;margin-left:0}.pcfsw .pcsep{display:none}.pcfs-b{width:44px;height:44px}}"""

# UxBot 22.12: utvidet graf (overlegg i siden). Grafen fyller resten av høyden; med OBV deles den 75/25.
FS_CSS = """.pcfs-lock,.pcfs-lock body{overflow:hidden!important}.pcfs-lock .tip{z-index:9600}
.pcfs-bd{position:fixed;inset:0;z-index:9500;background:rgba(4,7,15,0.88);-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px)}
.card.pc.pc-fs{position:fixed;inset:12px;z-index:9500;display:flex;flex-direction:column;margin:0;padding:0 10px;max-width:none;overflow:hidden}
.pc-fs>:not(.pcfsh):not(.pch):not(.pchint):not(.pcileg):not(.pcbody){display:none!important}
.pc-fs .pcfsh{display:flex;align-items:center;justify-content:space-between;gap:8px;height:40px;flex:0 0 40px}
.pcfs-t{font-size:14px;line-height:20px;font-variant-numeric:tabular-nums;color:#e6edf3;white-space:nowrap}
.pcfs-x{font:inherit;font-size:13px;line-height:18px;height:30px;padding:0 10px;border:1px solid rgba(255,255,255,0.10);border-radius:6px;background:rgba(255,255,255,0.04);color:#e6edf3;cursor:pointer;white-space:nowrap}
.pc-fs .pcfsw{display:none}.pc-fs .pch{flex:0 0 auto}
.pc-fs .pcbody{flex:1 1 0;min-height:0}.pc-fs .pcmain{display:flex;flex-direction:column;min-height:0}.pc-fs .pcbot{flex:0 0 auto}
.pc-fs .pcp:not([hidden]),.pc-fs .pcv:not([hidden]){display:flex;flex-direction:column;flex:1 1 0;min-height:0}
.pc-fs .pcp>.pcv:not([hidden]),.pc-fs .pcp>.pcgrid{flex:var(--fp) 1 0}.pc-fs .pcv>.pcgrid{flex:1 1 0}
.pc-fs .pcgrid{min-height:0;grid-template-rows:minmax(0,1fr) var(--xh)}.pc-fs.sp-on .pcgrid{grid-template-rows:minmax(0,1fr) 0}
.pc-fs .pcsp.on{display:flex;flex-direction:column;flex:var(--sf) 1 0;min-height:80px}.pc-fs .pcsp.on.last{flex-basis:var(--xh);min-height:calc(80px + var(--xh))}.pc-fs .pcsp-h{flex:0 0 16px}
.pc-fs .pcsp-g{flex:1 1 0;min-height:0;grid-template-rows:minmax(0,1fr) 0}.pc-fs .pcsp.last .pcsp-g{grid-template-rows:minmax(0,1fr) var(--xh)}
@media (min-width:768px){.pc-fs .pcileg{position:absolute;top:12px;right:140px;margin:0}.pc-fs .pchint{position:absolute;top:10px;left:260px}}
@media (max-width:767px){.card.pc.pc-fs{inset:0;width:100%;height:100vh;height:100dvh;border:0;border-radius:0;padding:0 10px env(safe-area-inset-bottom,0px)}
.pc-fs .pcfsh{height:44px;flex-basis:44px}.pcfs-x{width:44px;height:44px;padding:0;font-size:16px}.pcfs-xt,.pc-fs .pct{display:none}
.pc-fs .pcleft{margin-left:0}.pc-fs .pctogs{flex-wrap:nowrap;overflow-x:auto}.pc-fs .pctogs>*{flex:0 0 auto}
.pc-fs.sp-on .pcileg{display:none}}"""

# UxBot 22.12: samlet indikatormeny, live-stripe, underpaneler og Q-merker. Høyder: pris/panel per antall paneler (panel = 16 px etikett + plott)
IND_CSS = """.pc{--ph:360px;--sh:84px;--xh:22px;--fp:1;--sf:1}.pc.sp-1{--ph:320px;--fp:75;--sf:25}.pc.sp-2{--ph:290px;--sh:74px;--fp:60;--sf:20}.pc.sp-3{--ph:290px;--sh:74px;--fp:52;--sf:16}
.pch .pctog-ind{height:30px;min-height:30px}.pctog-ind[aria-expanded=true]{border-color:#58a6ff;color:#93c5fd;background:rgba(88,166,255,.12)}.pcib-c{margin-left:-1px;font-variant-numeric:tabular-nums}
.pcoff{position:relative;flex:0 0 auto;width:16px;height:16px;padding:0;border:0;border-radius:4px;background:none;color:#94a3b8;font:inherit;font-size:14px;line-height:14px;cursor:pointer;pointer-events:auto}.pcoff:hover{color:#e6edf3;background:rgba(255,255,255,0.12)}
.pcis{position:absolute;top:4px;left:4px;z-index:6;display:flex;flex-wrap:wrap;gap:2px 6px;max-width:calc(100% - 8px);font-size:12px;line-height:18px;color:#cbd5e1;font-variant-numeric:tabular-nums;pointer-events:none}
.cdl-on .pcis{top:28px}.pcis-i{display:inline-flex;align-items:center;gap:4px;padding:0 2px 0 5px;border-radius:4px;background:rgba(13,17,23,.66);white-space:nowrap}.pcis-i i,.pcim-b i{width:8px;height:8px;border-radius:50%;flex:0 0 8px}.pcis-i b{font-weight:600;color:#e6edf3}
.pcsp-i{flex:0 0 auto;cursor:pointer;color:#94a3b8;padding:0 2px}.pcsp-i:hover,.pcsp-i:focus,.pcsp-i.is-open{color:#93c5fd}
.pcq{position:absolute;z-index:4;width:18px;height:18px;margin:-9px 0 0 -9px;padding:0;border:1px solid rgba(148,163,184,.55);border-radius:5px;background:#1e293b;color:#cbd5e1;font:inherit;font-size:12px;line-height:16px;font-weight:700;text-align:center;cursor:pointer}.pcq:hover,.pcq.is-open{border-color:#94a3b8;color:#fff}
.pcpopf{position:fixed;z-index:9650;width:max-content;max-width:min(280px,calc(100vw - 24px));box-sizing:border-box;padding:6px 8px;border:1px solid #30363d;border-radius:6px;background:#161b22;color:#e6edf3;font-size:12px;line-height:17px;overflow-wrap:anywhere;box-shadow:0 6px 18px rgba(0,0,0,.45)}
.pcim-bd{display:none}.pcim{position:fixed;z-index:9600;box-sizing:border-box;width:300px;max-height:min(440px,calc(100vh - 24px));overflow-y:auto;overscroll-behavior:contain;padding:6px 0 8px;border:1px solid #334155;border-radius:10px;background:#0f172a;color:#e2e8f0;font-size:13px;line-height:18px;box-shadow:0 12px 32px rgba(0,0,0,.55);outline:0}
.pcim button{font:inherit;color:inherit;cursor:pointer}.pcim-h{display:none}.pcim-s{padding:8px 12px 4px;font-size:12px;line-height:16px;font-weight:600;color:#94a3b8}.pcim-s small{display:block;font-size:12px;font-weight:400}
.pcim-r{display:flex;align-items:center}.pcim-b{flex:1 1 auto;min-width:0;display:flex;align-items:center;gap:8px;min-height:32px;padding:0 12px;border:0;background:none;text-align:left}.pcim-b:hover:not(:disabled){background:rgba(255,255,255,0.05)}
.pcim-t{white-space:nowrap}.pcim-n{margin-left:auto;font-size:12px;line-height:15px;color:#94a3b8;text-align:right}.pcim .pcim-b:disabled{cursor:not-allowed;color:#64748b}
.pcim-w{position:relative;flex:0 0 30px;height:16px;border-radius:8px;background:#334155}.pcim-w::after{content:"";position:absolute;top:2px;left:2px;width:12px;height:12px;border-radius:50%;background:#cbd5e1}.pcim-b[aria-checked=true] .pcim-w{background:#2563eb}.pcim-b[aria-checked=true] .pcim-w::after{left:16px;background:#fff}.pcim-b:disabled .pcim-w{opacity:.4}
.pcim-g{display:inline-flex;flex:0 0 auto;order:-1;margin:0}.pcim-r:has(.pcim-g){position:relative}.pcim-g{position:absolute;right:54px}.pcim-g button{height:24px;min-width:30px;padding:0 6px;border:1px solid #334155;background:none;font-size:12px}.pcim-g button:first-child{border-radius:5px 0 0 5px}.pcim-g button+button{border-left:0;border-radius:0 5px 5px 0}.pcim-g button[aria-pressed=true]{background:rgba(59,130,246,0.22);color:#93c5fd}.pcim-r:has(.pcim-b:disabled) .pcim-g{display:none}
.pcim-rs{display:block;margin:6px 12px 0;padding:4px 0;border:0;background:none;font-size:12px!important;line-height:16px;color:#93c5fd!important;text-decoration:underline}
@media (max-width:767px){.pc{--ph:260px;--sh:68px;--xh:28px}.pc.sp-1{--ph:230px}.pc.sp-2,.pc.sp-3{--ph:210px;--sh:60px}
.pch .pctog-ind{position:relative;width:44px;height:44px;min-height:44px;padding:0;justify-content:center;gap:0}.pcib-t,.pcib-p{display:none}.pcib-c{position:absolute;top:2px;right:4px;margin:0}.pch .pct{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}.pc .pcleft{margin-left:0;gap:5px;flex-wrap:nowrap}.pcib-n{font-size:12px;line-height:14px;font-weight:700}
.pcis,.cdl-on .pcis{top:2px}.pcarea:has(>.pcctip:not([hidden]))>.pcis{visibility:hidden}.pcoff::after{content:"";position:absolute;inset:-12px -8px}.pcsp-i{position:relative}.pcsp-i::after{content:"";position:absolute;inset:-14px -12px}.pcsp-h{overflow:visible}.pcobv-note{max-width:40%}.pcq::before{content:"";position:absolute;inset:-6px -10px}
.pcsp-y .pcy-tk,.pcgrid>.pcy .pcy-tk{right:2px}
.pcim-bd{display:block;position:fixed;inset:0;z-index:9599;background:rgba(4,7,15,0.5);touch-action:none}.pcim{inset:auto 0 0 0;width:100%;max-height:72vh;max-height:72dvh;border-radius:14px 14px 0 0;border-width:1px 0 0;padding:0 0 calc(12px + env(safe-area-inset-bottom,0px));font-size:14px}
.pcim-h{display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:2;height:48px;padding:0 4px 0 16px;background:#0f172a;border-bottom:1px solid #1e293b}.pcim-ok{height:44px;min-width:64px;border:0;background:none;color:#93c5fd!important;font-weight:600!important}
.pcim-s{padding:10px 16px 4px}.pcim-b{min-height:44px;padding:0 16px}.pcim-g{right:58px}.pcim-g button{height:44px;min-width:44px}.pcim-rs{min-height:44px;margin:4px 16px 0}}"""
CSS = CSS + "\n" + TV_CSS + "\n" + FS_CSS + "\n" + IND_CSS
