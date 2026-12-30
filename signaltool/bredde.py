"""Markedsbredde Oslo (UxBot-spec 29.12.2026, Leveranse 1 + Leveranse 3; AnalBot: ren statistikk, ingen signaltekst).

Bredde regnes på vårt eget Oslo-univers (signaltool/oslo_universe.txt) fra ett kursgrunnlag: 5 år Yahoo-kurser
(auto_adjust=True, samme som oslo_recent.pkl) lagret i data/cache/universe/oslo_bredde_5y.pkl og hentet på nytt når siste
bar er eldre enn forventet Oslo-handelsdag. Den gamle oslo.pkl (slutter 25.09.2025) brukes ikke. Likviditetsgulv: snitt dagsomsetning
(sluttkurs × volum) over 10 handelsdager ≥ 5 MNOK. Alle funksjoner feiler mykt: manglende data gir «–».
"""
from __future__ import annotations

import html
import logging
import math
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

E = lambda x: html.escape("" if x is None else str(x))
DASH = "–"
MINUS = "−"
LIQ_FLOOR = 5_000_000.0
LIQ_DAYS = 10
INDEX = "OSEBX.OL"
PERIODS = [("uke", "Uke", 5), ("mnd", "Måned", 21), ("3m", "3M", 63), ("hia", "Hittil i år", None)]
DEFAULT_PERIOD = "mnd"
MIN_52W_DAYS = 200
WIN_52W = 252

_MEMO: dict = {}


# ------------------------------------------------------------------ formatering
def pct(x, d: int = 1, signed: bool = True) -> str:
    if x is None or not _ok(x):
        return DASH
    v = round(float(x) * 100, d)
    s = f"{abs(v):.{d}f}".replace(".", ",")
    if v == 0 or not signed:
        return f"{s} %"
    return ("+" if v > 0 else MINUS) + f"{s} %"


def cls(x) -> str:
    if x is None or not _ok(x):
        return ""
    v = round(float(x) * 100, 1)
    return "up" if v > 0 else ("down" if v < 0 else "")


def price(x) -> str:
    if x is None or not _ok(x):
        return DASH
    return f"{float(x):,.2f}".replace(",", " ").replace(".", ",")


def dm(d) -> str:
    s = str(d or "")[:10]
    return f"{s[8:10]}.{s[5:7]}" if len(s) == 10 else DASH


def _ok(x) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ data
def _cache_dir() -> Path:
    from .config import ROOT
    return Path(ROOT) / "data" / "cache" / "universe"


LONG = "oslo_bredde_5y.pkl"
MIN_LONG_DAYS = 450   # 12 mnd punkter + 200 handelsdager til 200d-snittet på første punkt


def _read_long(p: Path):
    import pandas as pd
    if not p.exists():
        return None
    try:
        d = pd.read_pickle(p)
        return d if isinstance(d, dict) and d else None
    except Exception as ex:
        log.warning("bredde: kan ikke lese %s: %s", p, ex)
        return None


def _valid_last(df):
    """Siste dato med gyldig (Close, Volume), begge ikke-NaN og endelige. None når ingen."""
    import pandas as pd
    try:
        if df is None or not len(df) or "Close" not in df or "Volume" not in df:
            return None
        c = pd.to_numeric(df["Close"], errors="coerce")
        v = pd.to_numeric(df["Volume"], errors="coerce")
        ok = c.notna() & v.notna() & (c.abs() < float("inf")) & (v.abs() < float("inf"))
        if not bool(ok.any()):
            return None
        return pd.Timestamp(df.index[ok.to_numpy()][-1]).date()
    except Exception:
        return None


def _coverage_ok(d, target) -> bool:
    """Sant når OSEBX.OL og minst 50 % av aksjene i d har gyldig (Close, Volume) på target eller senere."""
    ix = _valid_last(d.get(INDEX))
    if ix is None or ix < target:
        return False
    stocks = [t for t in d if t != INDEX]
    if not stocks:
        return False
    n = sum(1 for t in stocks if (_valid_last(d[t]) or date.min) >= target)
    return n * 2 >= len(stocks)


def _long_ok(d) -> bool:
    """Sant når indeksen har minst MIN_LONG_DAYS handelsdager og både OSEBX.OL og minst 50 % av aksjene har siste
    forventede Oslo-handelsdag med gyldig (Close, Volume)."""
    try:
        idx = d.get(INDEX)
        if idx is None or len(idx) < MIN_LONG_DAYS:
            return False
        from .freshness import expected_session
        exp = expected_session(INDEX)
        if exp is None:
            last = _valid_last(idx)
            if last is None or (date.today() - last).days > 5:
                return False
            return _coverage_ok(d, last)
        return _coverage_ok(d, min(exp, date.today()))
    except Exception:
        return False


def _drop_trailing_no_volume(df):
    """Fjern avsluttende rader uten gyldig Volume (f.eks. sluttkurs fra metadata uten volum). Historikk midt i beholdes."""
    import pandas as pd
    if df is None or not len(df):
        return df
    if "Volume" not in df:
        return df.iloc[0:0]
    v = pd.to_numeric(df["Volume"], errors="coerce")
    n = len(df)
    while n > 0 and not (pd.notna(v.iloc[n - 1]) and abs(float(v.iloc[n - 1])) < float("inf")):
        n -= 1
    return df.iloc[:n]


def _download_long(p: Path):
    """5 år Yahoo-kurser for Oslo-universet (auto_adjust=True). None ved feil."""
    import pandas as pd
    tick = universe()
    if INDEX not in tick:
        tick = tick + [INDEX]
    try:
        from . import http as _http
        d = _http.yf_download(tick, period="5y", progress=False, auto_adjust=True, group_by="ticker", threads=True)
    except Exception as ex:
        log.warning("bredde: nedlasting av 5 år kurser feilet: %s", ex)
        return None
    out = {}
    for t in tick:
        try:
            df = d[t][[c for c in ("Close", "Volume", "High") if c in d[t]]].dropna(subset=["Close"])
            if len(df) > 60:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                out[t] = df
        except (KeyError, TypeError):
            pass
    if not out:
        return None
    # Morgen-lag på .OL-aksjene: hent på nytt med eksplisitt start/slutt. max_meta=0: ingen sluttkurs fra metadata,
    # fordi den mangler volum. Avsluttende rader uten volum fjernes, slik at bare dager med både kurs og volum teller.
    try:
        from .freshness import repair_lagging
        repair_lagging(out, max_meta=0, scope="bredde")
    except Exception as ex:
        log.warning("bredde: reparasjon av etterslepende kurser feilet: %s", ex)
    for t in list(out):
        out[t] = _drop_trailing_no_volume(out[t])
        if out[t] is None or not len(out[t]):
            del out[t]
    if not out:
        return None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        pd.to_pickle(out, tmp)
        tmp.replace(p)
    except Exception as ex:
        log.warning("bredde: kunne ikke lagre %s: %s", p, ex)
    return out


def load_frames() -> dict:
    """{ticker: DataFrame(Close, Volume)} fra ett kursgrunnlag: oslo_bredde_5y.pkl (5 år, auto_adjust=True).
    Hentes på nytt når fila mangler, er for kort eller er eldre enn forventet Oslo-handelsdag. Ingen sammenslåing
    med oslo.pkl eller oslo_recent.pkl. Feiler nedlastingen, brukes den lagrede fila hvis den finnes."""
    import os
    import pandas as pd
    if "frames" in _MEMO:
        return _MEMO["frames"]
    p = _cache_dir() / LONG
    d = _read_long(p)
    if (d is None or not _long_ok(d)) and not os.environ.get("PYTEST_CURRENT_TEST"):
        nd = _download_long(p)
        if nd:
            d = nd
    out: dict = {}
    for t, df in (d or {}).items():
        if df is None or not len(df) or "Close" not in df:
            continue
        x = pd.DataFrame({"Close": pd.to_numeric(df["Close"], errors="coerce")})
        x["Volume"] = pd.to_numeric(df["Volume"], errors="coerce") if "Volume" in df else float("nan")
        x.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        x = x[~x.index.duplicated(keep="last")].sort_index().dropna(subset=["Close"])
        x = x[x["Close"] > 0]
        if len(x):
            out[str(t)] = x
    _MEMO["frames"] = out
    return out


def universe() -> list[str]:
    from .oslo_flags import universe_tickers
    return [t for t in universe_tickers() if t != INDEX]


def _sector_of(t: str) -> str | None:
    try:
        from . import sectors as SEC
        k = SEC.key_for(t)
        return SEC.SECTORS[k].get("name") if k else None
    except Exception:
        return None


# ------------------------------------------------------------------ beregning
def _panel(frames: dict, tickers: list[str], max_date=None):
    import pandas as pd
    idx = frames.get(INDEX)
    if idx is None or len(idx) < 30:
        return None
    cal = pd.DatetimeIndex(idx.index)
    # Uferdig intradag-bar: kutt alt etter siste ferdige handelsdag (max_date i tester, ellers expected_session).
    cut = None
    if max_date is not None:
        cut = pd.Timestamp(max_date).normalize()
    else:
        try:
            from .freshness import expected_session
            exp = expected_session(INDEX)
            cut = pd.Timestamp(exp) if exp is not None else None
        except Exception as ex:
            log.warning("bredde: forventet handelsdag ukjent: %s", ex)
            cut = None
    if cut is not None:
        cal = cal[cal.normalize() <= cut]
    if len(cal) < 30:
        return None
    closes = pd.DataFrame({t: frames[t]["Close"] for t in tickers if t in frames}).reindex(cal)
    vols = pd.DataFrame({t: frames[t]["Volume"] for t in tickers if t in frames}).reindex(cal)
    turn = (closes * vols).rolling(LIQ_DAYS, min_periods=LIQ_DAYS).mean()
    # aksjer som ikke har handlet på dagen: behold siste kurs inntil 5 handelsdager (ellers NaN)
    filled = closes.ffill(limit=5)
    sma50 = filled.rolling(50, min_periods=50).mean()
    sma200 = filled.rolling(200, min_periods=200).mean()
    liq = (turn >= LIQ_FLOOR) & filled.notna()
    # Felles sluttdato: trim bare avsluttende dato(er) der færre enn 50 % av universet har gyldig (Close, Volume).
    # Historiske datoer midt i serien trimmes aldri.
    uni = [t for t in dict.fromkeys(tickers) if t != INDEX]
    if uni and len(cal):
        vc = closes.reindex(columns=uni)
        vv = vols.reindex(columns=uni)
        share = (vc.notna() & vv.notna()).sum(axis=1) / len(uni)
        keep = len(cal)
        while keep > 0 and float(share.iloc[keep - 1]) < 0.5:
            keep -= 1
        if keep < len(cal):
            log.warning("bredde: siste dato %s trimmet tilbake fra %s til %s (færre enn 50 %% av %d aksjer har kurs og volum)",
                        INDEX, cal[-1].date(), cal[keep - 1].date() if keep else "–", len(uni))
        if keep < 30:
            return None
        if keep < len(cal):
            cal = cal[:keep]
            closes, vols, turn, filled = closes.iloc[:keep], vols.iloc[:keep], turn.iloc[:keep], filled.iloc[:keep]
            sma50, sma200, liq = sma50.iloc[:keep], sma200.iloc[:keep], liq.iloc[:keep]
    idx_close = idx["Close"].reindex(cal)
    return {"cal": cal, "idx": idx_close, "c": filled, "turn": turn, "sma50": sma50, "sma200": sma200, "liq": liq}


def _start_pos(cal, end_i: int, key: str, n: int | None) -> int | None:
    if n is not None:
        s = end_i - n
        return s if s >= 0 else None
    y = cal[end_i].year
    prev = [i for i in range(end_i) if cal[i].year < y]
    return prev[-1] if prev else None


def _period_stats(P, end_i: int, key: str, n: int | None) -> dict:
    import numpy as np
    cal = P["cal"]
    s = _start_pos(cal, end_i, key, n)
    res = {"key": key, "start": None if s is None else str(cal[s].date()), "end": str(cal[end_i].date())}
    liq = P["liq"].iloc[end_i]
    names = [t for t in liq.index if bool(liq[t])]
    if s is None:
        names = []
    rets = {}
    if s is not None:
        c0, c1 = P["c"].iloc[s], P["c"].iloc[end_i]
        for t in names:
            if _ok(c0[t]) and _ok(c1[t]) and c0[t] > 0:
                rets[t] = float(c1[t] / c0[t] - 1)
    N = len(rets)
    res["N"] = N
    res["rets"] = rets
    res["median"] = float(np.median(list(rets.values()))) if N else None
    res["plus"] = sum(1 for v in rets.values() if v > 0) if N else None
    ix = P["idx"]
    res["index"] = float(ix.iloc[end_i] / ix.iloc[s] - 1) if (s is not None and _ok(ix.iloc[s]) and _ok(ix.iloc[end_i])) else None
    for lab, col in (("50", "sma50"), ("200", "sma200")):
        sm = P[col].iloc[end_i]
        c1 = P["c"].iloc[end_i]
        el = [t for t in rets if _ok(sm[t])]
        res[f"n{lab}"] = len(el)
        res[f"over{lab}"] = sum(1 for t in el if c1[t] > sm[t]) if el else None
    return res


def _sectors(rets: dict) -> list[dict]:
    import numpy as np
    groups: dict[str, list[float]] = {}
    for t, r in rets.items():
        groups.setdefault(_sector_of(t) or "Andre", []).append(r)
    rows, andre = [], []
    for name, vals in groups.items():
        if name == "Andre" or len(vals) < 3:
            andre += vals
        else:
            rows.append({"name": name, "vals": vals})
    if andre:
        rows.append({"name": "Andre", "vals": andre})
    out = []
    for r in rows:
        v = r["vals"]
        out.append({"name": r["name"], "n": len(v), "median": float(np.median(v)),
                    "plus": sum(1 for x in v if x > 0)})
    out.sort(key=lambda r: (r["name"] == "Andre", -r["median"]))
    return out


def _month_ends(cal) -> list[int]:
    out = []
    for i in range(len(cal) - 1):
        if (cal[i].year, cal[i].month) != (cal[i + 1].year, cal[i + 1].month):
            out.append(i)
    out.append(len(cal) - 1)
    return out


def compute(frames: dict | None = None, tickers: list[str] | None = None, max_date=None) -> dict | None:
    frames = load_frames() if frames is None else frames
    tickers = universe() if tickers is None else tickers
    P = _panel(frames, tickers, max_date=max_date)
    if P is None:
        return None
    cal = P["cal"]
    end_i = len(cal) - 1
    periods = {}
    for key, lab, n in PERIODS:
        st = _period_stats(P, end_i, key, n)
        st["label"] = lab
        st["sectors"] = _sectors(st.pop("rets"))
        periods[key] = st
    # månedlige stolper: siste 12 kalendermåneder (siste kan være ufullstendig)
    me = _month_ends(cal)
    months = []
    for a, b in zip(me[:-1], me[1:]):
        st = _period_stats_between(P, a, b)
        months.append(st)
    months = months[-12:]
    # andel over 200d ved hver månedsslutt siste 12 mnd + siste dag
    pts = me[-13:]
    if pts[-1] != end_i:
        pts = pts + [end_i]
    line = []
    for i in pts[-13:]:
        liq = P["liq"].iloc[i]
        sm = P["sma200"].iloc[i]
        c = P["c"].iloc[i]
        el = [t for t in liq.index if bool(liq[t]) and _ok(sm[t])]
        share = (sum(1 for t in el if c[t] > sm[t]) / len(el)) if el else None
        line.append({"date": str(cal[i].date()), "share": share, "n": len(el)})
    if not periods.get(DEFAULT_PERIOD, {}).get("N"):
        log.warning("bredde: N == 0 likvide aksjer på %s", cal[end_i].date())
    return {"asof": str(cal[end_i].date()), "periods": periods, "months": months, "line200": line}


def _period_stats_between(P, a: int, b: int) -> dict:
    import numpy as np
    cal = P["cal"]
    liq = P["liq"].iloc[b]
    c0, c1 = P["c"].iloc[a], P["c"].iloc[b]
    rets = [float(c1[t] / c0[t] - 1) for t in liq.index if bool(liq[t]) and _ok(c0[t]) and _ok(c1[t]) and c0[t] > 0]
    ix = P["idx"]
    return {"label": f"{cal[b].month:02d}.{str(cal[b].year)[2:]}", "end": str(cal[b].date()),
            "partial": b == len(cal) - 1 and (b + 1 >= len(cal)),
            "index": float(ix.iloc[b] / ix.iloc[a] - 1) if _ok(ix.iloc[a]) and _ok(ix.iloc[b]) else None,
            "median": float(np.median(rets)) if rets else None, "N": len(rets)}


def safe_compute() -> dict | None:
    if "data" in _MEMO:
        return _MEMO["data"]
    try:
        d = compute()
    except Exception as ex:
        log.warning("bredde: beregning feilet: %s", ex)
        d = None
    _MEMO["data"] = d
    return d


# ------------------------------------------------------------------ 52 uker (Leveranse 3)
def pos_52w(series) -> dict | None:
    """Posisjon i 52-ukers spenn fra splittjusterte sluttkurser [(dato, close)]. None når < 200 handelsdager."""
    vals = []
    for row in series or []:
        try:
            v = row[1]
        except Exception:
            continue
        if v is not None and _ok(v) and float(v) > 0:
            vals.append(float(v))
    if len(vals) < MIN_52W_DAYS:
        return None
    w = vals[-WIN_52W:]
    lo, hi, last = min(w), max(w), w[-1]
    if hi <= lo:
        return None
    return {"pct": (last - lo) / (hi - lo) * 100, "lo": lo, "hi": hi, "last": last, "n": len(vals)}


def pos_52w_html(series) -> str:
    try:
        d = pos_52w(series)
    except Exception as ex:
        log.warning("52u: %s", ex)
        d = None
    if not d:
        return (f'<div class="w52" aria-label="52-ukersposisjon"><span class="w52-l">52-ukersposisjon</span>'
                f'<span class="w52-t">{DASH}</span></div>')
    p = max(0.0, min(100.0, d["pct"]))
    txt = (f'{p:.0f} % av 52u-spennet · bunn {price(d["lo"])} · topp {price(d["hi"])}')
    return (f'<div class="w52" aria-label="52-ukersposisjon"><span class="w52-l">52-ukersposisjon</span>'
            f'<span class="w52-track" aria-hidden="true"><span class="w52-dot" style="left:{p:.1f}%"></span></span>'
            f'<span class="w52-t">{E(txt)}</span></div>')


W52_CSS = """
.w52{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:-2px 0 10px;font-size:12px;line-height:16px;color:#cbd5e1}
.w52-l{color:#94a3b8;font-size:12px}
.w52-track{position:relative;flex:0 0 160px;height:6px;border-radius:3px;background:#334155;margin:5px 4px}
.w52-dot{position:absolute;top:50%;width:12px;height:12px;border-radius:50%;background:#e6edf3;border:2px solid #0d1117;transform:translate(-50%,-50%);box-sizing:border-box}
.w52-t{font-size:13px;color:#e6edf3;font-variant-numeric:tabular-nums}
@media(max-width:599px){.w52-track{flex-basis:120px}}
"""


# ------------------------------------------------------------------ HTML: bredde.html
def _kpi_cards(p: dict) -> str:
    N = p.get("N") or 0
    ix, md = p.get("index"), p.get("median")
    c1 = (f'<div class="br-kpi"><span class="br-l">OSEBX vs. medianaksje</span>'
          f'<span class="br-v"><span class="{cls(ix)}">{pct(ix)}</span> / <span class="{cls(md)}">{pct(md)}</span></span>'
          f'<span class="br-s">indeks / median</span></div>')
    pl = p.get("plus")
    if N and pl is not None:
        share = pl / N
        c2 = (f'<div class="br-kpi"><span class="br-l">Aksjer i pluss</span><span class="br-v">{pl} av {N}</span>'
              f'<span class="br-s">{share * 100:.0f} %</span>'
              f'<span class="br-bar" aria-hidden="true"><span class="br-bg" style="width:{share * 100:.1f}%"></span></span></div>')
    else:
        c2 = f'<div class="br-kpi"><span class="br-l">Aksjer i pluss</span><span class="br-v">{DASH}</span><span class="br-s">{DASH}</span></div>'
    cards = [c1, c2]
    for lab in ("50", "200"):
        ov, n = p.get(f"over{lab}"), p.get(f"n{lab}") or 0
        v = f"{ov / n * 100:.0f} %" if (ov is not None and n) else DASH
        s = f"{ov} av {n}" if (ov is not None and n) else DASH
        cards.append(f'<div class="br-kpi"><span class="br-l">Over {lab}d snitt</span><span class="br-v">{v}</span><span class="br-s">{s}</span></div>')
    return f'<section class="br-kpis" aria-label="Nøkkeltall markedsbredde">{''.join(cards)}</section>'


def _sector_table(p: dict) -> str:
    rows = p.get("sectors") or []
    if not rows:
        return f'<p class="br-na">{DASH}</p>'
    trs = []
    for r in rows:
        sh = r["plus"] / r["n"] if r["n"] else 0
        trs.append(
            f'<tr><td>{E(r["name"])} <span class="br-n">({r["n"]})</span></td>'
            f'<td class="num {cls(r["median"])}">{pct(r["median"])}</td>'
            f'<td class="num br-pl"><span>{r["plus"]} av {r["n"]} · {sh * 100:.0f} %</span>'
            f'<span class="br-sbar" aria-hidden="true"><span style="width:{sh * 100:.1f}%"></span></span></td></tr>')
    return ('<div class="br-tw"><table class="br-tab"><thead><tr><th>Sektor (n)</th><th class="num">Median</th>'
            '<th class="num">Andel i pluss</th></tr></thead><tbody>' + "".join(trs) + "</tbody></table></div>")


def _axis_label(kind: str, frac: float, text: str, extra: str = "") -> str:
    pos = f"top:{frac * 100:.3f}%" if kind == "y" else f"left:{frac * 100:.3f}%"
    return f'<span class="br-{kind}lab{extra}" style="{pos}">{E(text)}</span>'


def _wrap_chart(out: list[str], labels: list[str], L_: float, W: int, R_: float, T_: float, H: int, B_: float) -> str:
    svg = "".join(out) + "</svg>"
    # Beskjær SVG til selve plotteflaten; aksene tegnes som HTML med fast skriftstørrelse
    import re
    svg = re.sub(r'viewBox="[^"]+"', f'viewBox="{L_:g} {T_:g} {W - L_ - R_:g} {H - T_ - B_:g}" preserveAspectRatio="none"', svg, count=1)
    return f'<div class="br-plot"><div class="br-area">{svg}{"".join(labels)}</div></div>'


def _bars_svg(months: list[dict]) -> str:
    W, H = 640, 260
    L_, R_, T_, B_ = 44, 8, 12, 30
    vals = [v for m in months for v in (m.get("index"), m.get("median")) if v is not None]
    if not months or not vals:
        return f'<p class="br-na">{DASH}</p>'
    lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
    pad = (hi - lo) * 0.1 or 0.01
    lo, hi = lo - pad, hi + pad
    pw, ph = W - L_ - R_, H - T_ - B_
    fy = lambda v: T_ + (hi - v) / (hi - lo) * ph
    gw = pw / len(months)
    bw = min(16.0, gw * 0.36)
    labels: list[str] = []
    out = [f'<svg class="br-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Indeks mot median, per måned">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = fy(v)
        out.append(f'<line x1="{L_}" x2="{W - R_}" y1="{y:.1f}" y2="{y:.1f}" stroke="#26303d"/>')
        labels.append(_axis_label("y", (y - T_) / ph, pct(v, 0)))
    y0 = fy(0)
    out.append(f'<line x1="{L_}" x2="{W - R_}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="#64748b"/>')
    for i, m in enumerate(months):
        cx = L_ + gw * i + gw / 2
        tip = f'{m["label"]}: OSEBX {pct(m.get("index"))} · median {pct(m.get("median"))} · N {m.get("N", 0)}'
        for j, (key, col) in enumerate((("index", "#60a5fa"), ("median", "#94a3b8"))):
            v = m.get(key)
            if v is None:
                continue
            x = cx + (j - 1) * bw - 1 if j == 0 else cx + 1
            y = min(fy(v), y0)
            h = abs(fy(v) - y0)
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h, 0.5):.1f}" fill="{col}"/>')
        out.append(f'<rect class="br-hit" x="{L_ + gw * i:.1f}" y="{T_}" width="{gw:.1f}" height="{ph}" fill="transparent" tabindex="0" data-tip="{E(tip)}"/>')
        hide = " br-skip" if i % 2 != (len(months) - 1) % 2 else ""
        labels.append(_axis_label("x", (cx - L_) / pw, m["label"], hide))
    return _wrap_chart(out, labels, L_, W, R_, T_, H, B_)


def _line_svg(pts: list[dict]) -> str:
    W, H = 440, 260
    L_, R_, T_, B_ = 40, 10, 12, 30
    good = [p for p in pts if p.get("share") is not None]
    if len(good) < 2:
        return f'<p class="br-na">{DASH}</p>'
    pw, ph = W - L_ - R_, H - T_ - B_
    fy = lambda v: T_ + (1 - v) * ph
    n = len(pts)
    fx = lambda i: L_ + (pw * i / (n - 1) if n > 1 else 0)
    labels: list[str] = []
    out = [f'<svg class="br-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Andel over 200d snitt">']
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        y = fy(v)
        dash = ' stroke-dasharray="5 4"' if v == 0.5 else ""
        out.append(f'<line x1="{L_}" x2="{W - R_}" y1="{y:.1f}" y2="{y:.1f}" stroke="{"#94a3b8" if v == 0.5 else "#26303d"}"{dash}/>')
        labels.append(_axis_label("y", (y - T_) / ph, f"{v * 100:.0f} %"))
    seg, segs = [], []
    for i, p in enumerate(pts):
        if p.get("share") is None:
            if seg:
                segs.append(seg)
            seg = []
            continue
        seg.append(f'{fx(i):.1f},{fy(p["share"]):.1f}')
    if seg:
        segs.append(seg)
    for s in segs:
        out.append(f'<polyline points="{" ".join(s)}" fill="none" stroke="#60a5fa" stroke-width="2" vector-effect="non-scaling-stroke"/>')
    for i, p in enumerate(pts):
        lab = dm(p["date"])
        if p.get("share") is not None:
            out.append(f'<circle cx="{fx(i):.1f}" cy="{fy(p["share"]):.1f}" r="3" fill="#60a5fa"/>')
        tip = f'{lab}: {DASH if p.get("share") is None else f"{p["share"] * 100:.0f} %"} over 200d snitt · n {p.get("n", 0)}'
        out.append(f'<circle class="br-hit" cx="{fx(i):.1f}" cy="{T_ + ph / 2:.1f}" r="{max(8, pw / n / 2):.1f}" fill="transparent" tabindex="0" data-tip="{E(tip)}"/>')
        if i % 2 == (n - 1) % 2:
            d = str(p["date"])
            edge = " br-first" if i == 0 else (" br-last" if i == n - 1 else "")
            if i == n - 3:
                edge += " br-nearlast"
            elif i != 0 and i < n - 1 and (i // 2) % 2 == 1:
                edge += " br-line2"
            labels.append(_axis_label("x", (fx(i) - L_) / pw, f"{d[5:7]}.{d[2:4]}", edge))
    return _wrap_chart(out, labels, L_, W, R_, T_, H, B_)


CSS = """
.br-top{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 12px}
.br-top h1{margin:0;font-size:24px;line-height:1.2}
.br-tag{color:#cbd5e1;font-size:13px;margin:4px 0 0}
.br-meta{color:#cbd5e1;font-size:12px;line-height:16px;margin:0;text-align:right}
.br-pills{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.br-pill{min-height:36px;padding:4px 14px;border-radius:18px;border:1px solid #3b4757;background:#1c2430;color:#cbd5e1;font:inherit;font-size:13px;cursor:pointer}
.br-pill.on{background:#1f3a5f;border-color:#60a5fa;color:#fff}
.br-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0 0 14px}
.br-kpi{box-sizing:border-box;max-height:96px;min-height:84px;background:#1c2430;border:1px solid #3b4757;border-radius:10px;padding:8px 12px;display:flex;flex-direction:column;gap:2px;min-width:0}
.br-l{font-size:12px;line-height:16px;color:#cbd5e1}
.br-v{font-size:20px;line-height:26px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.br-s{font-size:12px;line-height:16px;color:#cbd5e1}
.br-bar{display:block;height:4px;border-radius:2px;background:#f87171;overflow:hidden;margin-top:3px}
.br-bg{display:block;height:4px;background:#4ade80}
.br-row2{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:12px;margin:0 0 14px}
.br-card{background:#1c2430;border:1px solid #3b4757;border-radius:10px;padding:12px;min-width:0}
.br-card h2{margin:0 0 6px;font-size:16px;line-height:22px}
.br-svg{display:block;width:100%;height:100%;overflow:visible}
.br-plot{position:relative;height:260px;padding:8px 18px 24px 46px;box-sizing:border-box;container-type:inline-size}
.br-area{position:relative;width:100%;height:100%}
.br-ylab{position:absolute;right:calc(100% + 6px);transform:translateY(-50%);font-size:12px;line-height:14px;color:#cbd5e1;white-space:nowrap}
.br-xlab{position:absolute;top:calc(100% + 6px);transform:translateX(-50%);font-size:12px;line-height:14px;color:#cbd5e1;white-space:nowrap}
.br-xlab.br-first{transform:none}
.br-xlab.br-last{transform:translateX(-65%)}
@container(max-width:480px){.br-plot .br-xlab.br-skip,.br-xlab.br-skip{display:none}}
@container(max-width:280px){.br-xlab.br-nearlast{display:none}}
@container(max-width:240px){.br-xlab.br-line2{display:none}}
.br-ax{fill:#cbd5e1;font-size:12px}
.br-hit{cursor:pointer;outline:none}
.br-leg{display:flex;gap:14px;font-size:12px;color:#cbd5e1;margin:4px 0 0}
.br-leg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
.br-tw{overflow:visible}
.br-tab{width:100%;border-collapse:collapse;font-size:13px}
.br-tab th,.br-tab td{padding:6px 8px;border-bottom:1px solid #2a3441;text-align:left}
.br-tab .num{text-align:right;font-variant-numeric:tabular-nums}
.br-n{color:#94a3b8}
.br-pl span:first-child{white-space:nowrap}
.br-sbar{display:inline-block;width:60px;height:6px;border-radius:3px;background:#334155;margin-left:6px;vertical-align:middle;overflow:hidden}
.br-sbar span{display:block;height:6px;background:#94a3b8}
.br-foot{font-size:12px;line-height:17px;color:#94a3b8;margin:12px 0 0}
.br-tip{position:fixed;z-index:1000;box-sizing:border-box;max-width:min(280px,calc(100vw - 24px));padding:8px 10px;background:#1c2330;color:#e6edf3;border:1px solid #60a5fa;border-radius:6px;font-size:13px;line-height:18px;pointer-events:none}
.br-tip[hidden]{display:none}
.br-na{color:#cbd5e1}
@media(max-width:699px){
.br-kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.br-kpi{padding:8px 10px}
.br-v{font-size:18px;line-height:24px}
.br-row2{grid-template-columns:minmax(0,1fr)}
.br-plot{height:220px;padding-right:8px}
.br-xlab.br-skip{display:none}
.br-pill{min-height:44px;min-width:44px}
.br-meta{text-align:left}
.br-tab{font-size:12px}
.br-tab th,.br-tab td{padding:6px 4px}
.br-sbar{width:40px;margin-left:4px}
}
"""

JS = """<script>(()=>{const d=document;
const pills=[...d.querySelectorAll('.br-pill[data-p]')];
const show=k=>{pills.forEach(b=>{const on=b.dataset.p===k;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on?'true':'false')});
d.querySelectorAll('[data-bp]').forEach(x=>{x.hidden=x.dataset.bp!==k})};
pills.forEach(b=>b.addEventListener('click',()=>show(b.dataset.p)));
let tip=d.getElementById('br-tip');
if(!tip){tip=d.createElement('div');tip.id='br-tip';tip.className='br-tip';tip.hidden=true;d.body.appendChild(tip)}
const M=12;
const place=(x,y)=>{tip.hidden=false;const w=tip.offsetWidth,h=tip.offsetHeight;let L=x+M,T=y+M;
if(L+w>innerWidth-M)L=x-w-M;if(T+h>innerHeight-M)T=y-h-M;
L=Math.max(M,Math.min(L,innerWidth-w-M));T=Math.max(M,Math.min(T,innerHeight-h-M));tip.style.left=L+'px';tip.style.top=T+'px'};
const open=(el,x,y)=>{tip.textContent=el.dataset.tip;const r=el.getBoundingClientRect();place(x==null?r.left+r.width/2:x,y==null?r.top:y)};
d.querySelectorAll('.br-hit').forEach(el=>{
el.addEventListener('mouseenter',e=>open(el,e.clientX,e.clientY));
el.addEventListener('mousemove',e=>open(el,e.clientX,e.clientY));
el.addEventListener('mouseleave',()=>{tip.hidden=true});
el.addEventListener('focus',()=>open(el));el.addEventListener('blur',()=>{tip.hidden=true});
el.addEventListener('click',e=>{e.stopPropagation();open(el,e.clientX,e.clientY)});});
d.addEventListener('click',()=>{tip.hidden=true});
addEventListener('scroll',()=>{tip.hidden=true},{passive:true});
})();</script>"""


def page_body(data: dict | None = None) -> str:
    d = safe_compute() if data is None else data
    head_meta = ""
    if d:
        N = (d["periods"].get(DEFAULT_PERIOD) or {}).get("N") or 0
        head_meta = f"{N} likvide aksjer · ≥ 5 MNOK snitt dagsomsetning (10d) · sluttkurs {dm(d['asof'])}"
    else:
        head_meta = f"{DASH} likvide aksjer · ≥ 5 MNOK snitt dagsomsetning (10d) · sluttkurs {DASH}"
    top = ('<div class="br-top"><div><h1>Markedsbredde · Oslo Børs</h1>'
           '<p class="br-tag">Følger hele børsen indeksen, eller bare de største? Ren statistikk, ikke signal.</p></div>'
           f'<p class="br-meta">{E(head_meta)}</p></div>')
    if not d:
        return (f'<style>{CSS}</style><div class="br-page">{top}<p class="br-na">{DASH} Kursdata for Oslo-universet mangler i denne byggingen.</p>'
                f'<p class="br-foot">Ikke kjøpsråd. Ingen signaltekst. <a href="metode.html">Metode</a></p></div>')
    pills = '<div class="br-pills" role="group" aria-label="Periode">' + "".join(
        f'<button type="button" class="br-pill{" on" if k == DEFAULT_PERIOD else ""}" data-p="{k}" aria-pressed="{"true" if k == DEFAULT_PERIOD else "false"}">{E(lab)}</button>'
        for k, lab, _ in PERIODS) + "</div>"
    kpis = "".join(
        f'<div data-bp="{k}"{'' if k == DEFAULT_PERIOD else ' hidden'}>{_kpi_cards(d["periods"][k])}</div>'
        for k, _, _ in PERIODS)
    secs = "".join(
        f'<div data-bp="{k}"{'' if k == DEFAULT_PERIOD else ' hidden'}>{_sector_table(d["periods"][k])}</div>'
        for k, _, _ in PERIODS)
    charts = (
        '<div class="br-row2">'
        '<div class="br-card"><h2>Indeks mot median, per måned</h2>' + _bars_svg(d["months"]) +
        '<p class="br-leg"><span><i style="background:#60a5fa"></i>OSEBX</span><span><i style="background:#94a3b8"></i>Medianaksje</span></p></div>'
        '<div class="br-card"><h2>Andel over 200d snitt</h2>' + _line_svg(d["line200"]) + '</div></div>')
    foot = (f'<p class="br-foot">Datagrunnlag: sluttkurser og volum for Oslo-universet (Yahoo Finance), {len(universe())} aksjer i universet, '
            f'siste sluttkurs {dm(d["asof"])}. Likviditetsgulv: snitt dagsomsetning (sluttkurs × volum) siste 10 handelsdager ≥ 5 MNOK. '
            'N = antall likvide aksjer med kurs ved periodens start og slutt. Sektorer med n &lt; 3 er samlet i «Andre». '
            'Siste måned i grafen kan være ufullstendig. Ikke kjøpsråd. Ingen signaltekst. <a href="metode.html">Metode</a></p>')
    return (f'<style>{CSS}</style><div class="br-page">{top}{pills}{kpis}{charts}'
            f'<div class="br-card"><h2>Sektorer</h2>{secs}</div>{foot}</div>{JS}')


# ------------------------------------------------------------------ HTML: kort på index.html
INDEX_CSS = """<style>
.ov2 a.pulse-bredde{display:inline-flex;flex-direction:column;justify-content:center;box-sizing:border-box;min-height:0;margin:-6px 0;padding:0 6px;border-radius:8px;border:1px solid rgba(148,163,184,0.22);background:rgba(15,21,36,0.72);color:#cbd5e1!important;text-decoration:none!important;font-size:12px;line-height:12px;white-space:nowrap}
.ov2 a.pulse-bredde strong{color:#fff;font-weight:600}
@media(max-width:768px){}
.ov2 a.pulse-bredde .pb-s{color:#94a3b8;font-size:12px;line-height:12px}
@media(max-width:768px){.ov2 .pulse{position:relative}.ov2 a.pulse-bredde{position:absolute;right:8px;top:28px;margin:0;width:112px;white-space:normal;align-items:flex-start}.ov2 a.pulse-bredde::after{content:"";position:absolute;left:0;right:0;top:50%;height:44px;transform:translateY(-50%)}}
</style>"""


def index_card_html(data: dict | None = None) -> str:
    try:
        d = safe_compute() if data is None else data
        p = (d or {}).get("periods", {}).get(DEFAULT_PERIOD) or {}
        N, pl = p.get("N") or 0, p.get("plus")
        v = f"{pl / N * 100:.0f} % i pluss" if (N and pl is not None) else DASH
        sub = f'median {pct(p.get("median"))} · OSEBX {pct(p.get("index"))}' if N else DASH
    except Exception as ex:
        log.warning("bredde-kort: %s", ex)
        v, sub = DASH, DASH
    return (INDEX_CSS + f'<a class="pulse-bredde" href="bredde.html"><span>Bredde Oslo · <strong>{E(v)}</strong></span>'
            f'<span class="pb-s">{E(sub)}</span></a>')
