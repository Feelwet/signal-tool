"""Portefølje-detaljside (UxBot 22.12, AnalBots gating 22.12): portefoljer/<navn>.html, lenket fra portefolje.html.

Alt leses fra de eksisterende loggene (NAV-rader, fyllinger, rettelser, sluttkurser, Norges Bank-kurs); ingenting fylles inn:
- Avkastning = NAV mot startverdi (netto etter kostnad per side og valuta). Start- og oppstartsdag: «–».
- Treffrate og snitt gevinst/tap vises først fra 10 lukkede handler i perioden.
- Største fall: «–» når en handelsdag mangler NAV i perioden (samme regel som tabellen på portefolje.html).
- Dagsavkastning = NAV_t / NAV_(t−1) − 1, bare når forrige handelsdag også har NAV. Kuttes på siste komplette sluttkursdato.
- Bidrag per aksje i prosentpoeng av NAV ved periodens start; summen er lik endringen i NAV (±1 kr), ellers vises ikke bidragene."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import gs_index as GS
from . import handelskalender as HK
from . import portfolio as P
from . import portfolio_books as B
from . import testbooks_page as TB
from .config import LOGS
from .graf0612 import _closes_px, _segments, _usdnok_on, max_fall, pct_signed, portfolio_data, trading_days
from .paperbook_history import _px as px_txt, translate_buy_reason

log = logging.getLogger(__name__)
E = lambda x: escape("" if x is None else str(x))
DIR = "portefoljer"
BOOKS = (("rules_v1", "signal-boka", "Signal-boka"), ("signal_stoploss_v1", "signal-boka-stop-loss", "Med stop loss"),
         ("hoy_risiko_v1", "hoy-risiko", "Høy risiko"), ("kontroll_tilfeldig_v1", "kontroll", "Kontroll"),
         ("hypotese1_v1", "hypotese-1", "Hypotese 1"))
SHARED_END = ("hoy_risiko_v1", "kontroll_tilfeldig_v1")   # samme sluttdato som graf og tabell på portefolje.html
PERIODS = (("alle", "Alle", None), ("6m", "6M", 6), ("3m", "3M", 3), ("1m", "1M", 1))
MIN_CLOSED_KPI = 10
MIN_DAYS_FALL = 20
START = float(P.RULES["start_nok"])
NB = "\u00a0"
MND = ("jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des")
_f = P._f


# ------------------------------------------------------------------ format
def _dmy(d) -> str:
    s = str(d or "")
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if len(s) >= 10 else "–"


def _dm(d) -> str:
    return _dmy(d)[:5]


def _dec(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", NB).replace(".", ",").replace("-", "\u2212")


def signed(v: float | None, unit: str = "%", d: int = 1) -> tuple[str, str]:
    """(tekst, klasse) med ekte minus og fortegn etter avrunding. None: «–».
    Én desimal i prosent bruker samme regel som porteføljetabellen (pct_signed: Decimal, ROUND_HALF_UP)."""
    if v is None:
        return "–", ""
    if d == 1 and unit == "%":
        t, c = pct_signed(v)
        return t, {"pf6-up": "up", "pf6-dn": "down"}.get(c, "")
    r = round(float(v), d)
    if r == 0:
        return f"{_dec(0.0, d)}{NB}{unit}", ""
    return f"{'+' if r > 0 else ''}{_dec(r, d)}{NB}{unit}", ("up" if r > 0 else "down")


def _kr(v: float | None) -> str:
    return "–" if v is None else f"{_dec(v, 0)}{NB}kr"


def _days_kpi(v: float) -> str:
    a, u = _days(v).split(NB)
    return f"{a} <small>{u}</small>"


def _days(v: float) -> str:
    n = f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{n}{NB}{'handelsdag' if n == '1' else 'handelsdager'}"


# ------------------------------------------------------------------ data
def months_back(d: str, n: int) -> str:
    x = date.fromisoformat(d)
    m = x.year * 12 + x.month - 1 - n
    y, m = divmod(m, 12)
    last = (date(y + (m == 11), (m + 1) % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m + 1, min(x.day, last)).isoformat()


def hold_days(ticker: str, d0: str, d1: str) -> int:
    """Åpne børsdager etter innkjøpsdagen til og med salgsdagen (eller siste sluttkurs)."""
    ex, x, end, n = HK.exchange(ticker), date.fromisoformat(d0[:10]), date.fromisoformat(d1[:10]), 0
    while x < end:
        x += timedelta(days=1)
        n += HK.open_day(ex, x.isoformat())
    return n


def _correct(rows: list[dict], corr: dict) -> list[dict]:
    out = []
    for r in rows:
        k = corr.get((r.get("rules_version"), r.get("order_id"), r.get("event"))) if corr else None
        out.append({**r, **{f: str(v) for f, v in k.items()}} if k else r)
    return out


def round_trips(book: str, fills: list[dict], end: str, marks: dict) -> list[dict]:
    """Én rad per kjøp: åpen posisjon eller lukket handel. Avkastning i NOK inkl. kostnader og valuta (som på portefolje.html)."""
    opn, out = {}, []
    for r in fills:
        t = r["ticker"]
        v, c = _f(r.get("nok_value")) or 0.0, _f(r.get("cost_nok")) or 0.0
        ex = {"date": r["price_date"], "shares": _f(r.get("shares")), "price": _f(r.get("price")), "kr": v, "cost": c}
        note = (r.get("ai_note") or r.get("postmortem") or "").strip()
        if r["side"] == "buy":
            tr = {"ticker": t, "currency": r.get("currency") or "NOK", "buy": ex, "sell": None, "base": v + c, "pct": None, "pnl": None,
                  "exit_reason": None, "why": translate_buy_reason(book, r), "note": note, "last": None, "days": None}
            opn[t] = tr
            out.append(tr)
        elif t in opn:
            tr = opn.pop(t)
            pnl = _f(r.get("pnl_nok"))
            tr.update(sell=ex, pnl=pnl, pct=100 * pnl / tr["base"] if pnl is not None and tr["base"] else None,
                      exit_reason=B.exit_reason(r.get("reason"), r.get("exit_reason")), note=note or tr["note"],
                      days=hold_days(t, tr["buy"]["date"], ex["date"]))
    for t, tr in opn.items():
        m = marks.get(t)
        tr["days"] = hold_days(t, tr["buy"]["date"], end)
        if m:
            tr.update(last=m["close"], pct=100 * (m["nok"] / tr["base"] - 1) if tr["base"] else None, pnl=m["nok"] - tr["base"])
    out.sort(key=lambda x: (x["sell"] is None, (x["sell"] or x["buy"])["date"], x["ticker"]), reverse=True)
    return out


def contributions(fills: list[dict], d0: str, end: str, v0: dict, v1: dict, nav0: float, dnav: float) -> list[dict] | None:
    """Bidrag per aksje i prosentpoeng av NAV ved periodens start. v0/v1 = {ticker: verdi i kr} ved start og slutt."""
    pnl = {t: v1.get(t, 0.0) - v0.get(t, 0.0) for t in {*v0, *v1}}
    for r in fills:
        if d0 < r["price_date"] <= end:
            v, c = _f(r.get("nok_value")) or 0.0, _f(r.get("cost_nok")) or 0.0
            pnl[r["ticker"]] = pnl.get(r["ticker"], 0.0) + (-(v + c) if r["side"] == "buy" else v - c)
    if abs(sum(pnl.values()) - dnav) > 1.0:
        log.warning("bidrag %s–%s: sum %.2f kr er ikke lik NAV-endringen %.2f kr – vises ikke", d0, end, sum(pnl.values()), dnav)
        return None
    return sorted(({"ticker": t, "pp": 100 * k / nav0, "open": t in v1} for t, k in pnl.items()), key=lambda x: (-x["pp"], x["ticker"]))


def top_bottom(con: list[dict], n: int = 5) -> tuple[list[dict], list[dict]]:
    """Topp n strengt > 0 og bunn n strengt < 0 (verst først). En aksje kan aldri stå i begge."""
    return [c for c in con if c["pp"] > 0][:n], sorted((c for c in con if c["pp"] < 0), key=lambda c: (c["pp"], c["ticker"]))[:n]


def daily_returns(rows: list[dict], days: list[str]) -> list[dict]:
    """Dagsavkastning per handelsdag. Mangler NAV for dagen eller forrige handelsdag: r=None (ingen flerdagersendring som dagstall)."""
    nav = {r["date"]: r["nav"] for r in rows}
    return [{"d": d, "nav": nav.get(d), "r": 100 * (nav[d] / nav[p] - 1) if d in nav and p in nav else None}
            for p, d in zip(days, days[1:])]


def shade(r: float | None) -> str:
    """Rute i dagskartet: 3 grønne, 3 røde, grå for 0,0 %, «m» når tallet mangler. Symmetrisk skala klippet på ±3 %."""
    if r is None:
        return "m"
    if round(r, 1) == 0:
        return "z"
    a = min(abs(r), 3.0)
    return ("p" if r > 0 else "n") + ("1" if a <= 1 else "2" if a <= 2 else "3")


def closed_stats(trips: list[dict]) -> dict:
    done = [t for t in trips if t["sell"] and t["pct"] is not None]
    w, l = [t["pct"] for t in done if t["pct"] > 0], [t["pct"] for t in done if t["pct"] <= 0]
    s = sorted(done, key=lambda t: (t["pct"], t["ticker"]))
    n = len(done)
    return {"n": n, "won": len(w), "lost": len(l), "hit": 100 * len(w) / n if n else None,
            "gain": sum(w) / len(w) if w else None, "loss": sum(l) / len(l) if l else None,
            "days": sum(t["days"] for t in done) / n if n else None,
            "best": s[-1] if n >= 2 else None, "worst": s[0] if n >= 2 else None}


def _gs_pct(gs: list[dict], d0: str, d1: str) -> float | None:
    """GS-indeksen for perioden, først fra 60 loggede handelsdager og bare når loggen har begge datoene."""
    if len(gs) < GS.MIN_DAYS_PUBLIC:
        return None
    m = {r["date"]: _f(r.get("gs_index")) for r in gs}
    a, b = m.get(d0), m.get(d1)
    return 100 * (b / a - 1) if a and b else None


def model(book: str, logs: Path = LOGS, shared_end: str | None = None, closes: dict | None = None, fxmap: dict | None = None,
          gs: list[dict] | None = None) -> dict:
    tp, np_ = (logs / P.TRADES.name, logs / P.NAV.name) if book == "rules_v1" else B.paths(book, logs)
    raw = [r for r in P._read(np_) if r.get("date")]
    trades, corr = P._read(tp), P.load_corrections(logs / P.CORR.name)
    ok = [r for r in raw if P.complete_row(r)]
    end = (shared_end if book in SHARED_END else None) or (ok[-1]["date"] if ok else None)
    ok = [r for r in ok if r["date"] <= end] if end else []
    fills = P.fills_to(trades, end) if end else []
    out = {"book": book, "end": end, "start": raw[0]["date"] if raw else None, "has_fills": bool(fills), "trips": [], "periods": {},
           "n_closed": 0, "pending": len(P.state(trades)["pending"])}
    if not fills:
        return out
    closes = _closes_px(logs) if closes is None else closes
    fxmap = _usdnok_on(logs) if fxmap is None else fxmap
    strict = bool(P.fx_rates(logs))

    def marks(d: str, usd) -> dict | None:
        st = P.state(P.fills_to(trades, d), corr)
        _n, pos, miss = P.mark_on(st, closes, d, usd, fxmap=fxmap, strict_fx=strict)
        return None if miss else {p["ticker"]: p for p in pos}

    cf = _correct(fills, corr)
    m1 = marks(end, _f(ok[-1].get("usdnok")))
    trips = round_trips(book, cf, end, m1 or {})
    out.update(trips=trips, n_closed=sum(1 for t in trips if t["sell"]))
    rows = [{"date": r["date"], "nav": _f(r["nav"]), "bench": _f(r.get("bench_index")), "usd": _f(r.get("usdnok"))} for r in ok]
    if rows[0]["date"] != out["start"]:       # første rad venter på sluttkurs: startpunktet er den fiktive startkontoen
        rows.insert(0, {"date": out["start"], "nav": START, "bench": 100.0, "usd": None})
    for key, _lab, n in PERIODS:
        lim = months_back(end, n) if n else rows[0]["date"]
        i0 = max([i for i, r in enumerate(rows) if r["date"] <= lim], default=0)
        w = rows[i0:]
        a, z = w[0], w[-1]
        days = trading_days(a["date"], end)
        have = {r["date"] for r in w}
        gaps = [d for d in days if d not in have]
        v0 = {} if i0 == 0 else marks(a["date"], a["usd"])
        con = None
        if m1 is not None and v0 is not None and len(w) > 1:
            con = contributions(cf, a["date"] if i0 else "", end, {t: p["nok"] for t, p in v0.items()}, {t: p["nok"] for t, p in m1.items()},
                                a["nav"], z["nav"] - a["nav"])
        tr = [t for t in trips if not t["sell"] or i0 == 0 or t["sell"]["date"] > a["date"]]
        for t in tr:
            t.setdefault("periods", []).append(key)
        two = len(w) > 1
        out["periods"][key] = {
            "from": a["date"], "days": days, "n_days": len(days) - 1, "gaps": gaps,
            "ret": 100 * (z["nav"] / a["nav"] - 1) if two else None,
            "bench": 100 * (z["bench"] / a["bench"] - 1) if two and z["bench"] and a["bench"] else None,
            "gs": _gs_pct(gs if gs is not None else [], a["date"], end) if two else None,
            "fall": max_fall([r["nav"] for r in w]) if two and not gaps else None,
            "series": [{"dato": r["date"], "p": 100 * (r["nav"] / a["nav"] - 1),
                        "b": 100 * (r["bench"] / a["bench"] - 1) if r["bench"] and a["bench"] else None} for r in w],
            "daily": daily_returns(w, days), "closed": closed_stats(tr), "contrib": con}
    return out


# ------------------------------------------------------------------ HTML: nøkkeltall
def _kpi(label: str, val: str, cls: str, subs: list[str]) -> str:
    return (f'<div class="pd-kpi"><div class="pd-kl">{E(label)}</div><div class="pd-kv{" " + cls if cls else ""}">{val}</div>'
            + "".join(f'<div class="pd-ks">{E(s)}</div>' for s in subs if s) + "</div>")


def kpis_html(p: dict | None) -> str:
    """Fem kort. p = None: porteføljen har ingen handler ennå."""
    if p is None:
        none = ["Ingen handler ennå"]
        return ('<div class="pd-kpis">' + "".join(_kpi(x, "–", "", none) for x in
                ("Total avkastning", "Treffrate lukkede", "Snitt gevinst / tap", "Maks fall", "Snitt holdetid")) + "</div>")
    c = p["closed"]
    n = c["n"]
    few = f'n < {MIN_CLOSED_KPI}'
    t, k = signed(p["ret"])
    sub = [f"vs. OSEBX/S&P 500 {signed(p['bench'])[0]}" if p["ret"] is not None else "Oppstartsdag"]
    if p["gs"] is not None:
        sub.append(f"GS-indeksen {signed(p['gs'])[0]}")
    out = [_kpi("Total avkastning", t, k, sub)]
    wl = f'{c["won"]} vunnet · {c["lost"]} tapt'
    out.append(_kpi("Treffrate lukkede", f'{_dec(c["hit"], 0)}{NB}%', "", [wl]) if n >= MIN_CLOSED_KPI
               else _kpi("Treffrate lukkede", "–", "", [f"{wl} ({few})"]))
    if n >= MIN_CLOSED_KPI:
        (g, gc), (l, lc) = signed(c["gain"]), signed(c["loss"])
        out.append(_kpi("Snitt gevinst / tap", f'<span class="{gc}">{g}</span> / <span class="{lc}">{l}</span>', "", [f"{n} lukkede handler"]))
    else:
        out.append(_kpi("Snitt gevinst / tap", "–", "", [f"{n} lukkede handler ({few})"]))
    fs = []
    if p["gaps"] and p["ret"] is not None:
        g = p["gaps"]
        fs.append("Mangler sluttkurs " + ", ".join(_dm(d) for d in g[:4]) + (f" og {len(g) - 4} til" if len(g) > 4 else ""))
    if p["n_days"] < MIN_DAYS_FALL:
        fs.append(f"< {MIN_DAYS_FALL} handelsdager")
    ft, fc = signed(p["fall"])
    out.append(_kpi("Maks fall", ft, fc, fs or ["Fra topp til bunn, daglig sluttkurs"]))
    hs = []
    if c["best"]:
        hs = [f'Beste {c["best"]["ticker"]} {signed(c["best"]["pct"])[0]}', f'Verste {c["worst"]["ticker"]} {signed(c["worst"]["pct"])[0]}']
    elif not n:
        hs = ["Ingen lukkede handler"]
    out.append(_kpi("Snitt holdetid", _days_kpi(c["days"]) if n else "–", "", hs))
    return f'<div class="pd-kpis">{"".join(out)}</div>'


# ------------------------------------------------------------------ HTML: grafer
def _axis(lo: float, hi: float) -> list[float]:
    for st in (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500):
        a = int(lo // st)
        b = -int(-hi // st)
        if b - a <= 5:
            return [i * st for i in range(a, max(b, a + 1) + 1)]
    return [lo, hi]


def curve_html(p: dict, name: str) -> str:
    """Kumulativ avkastning fra 0 % ved periodens start, mot referanseindeksen. Hull i loggen bryter linjen."""
    s = p["series"]
    if len(s) < 2:
        return '<p class="pd-none">Vises fra andre handelsdag.</p>'
    vals = [v for r in s for v in (r["p"], r["b"]) if v is not None] + [0.0]
    tk = _axis(min(vals), max(vals))
    lo, hi = tk[0], tk[-1]
    d0 = date.fromisoformat(s[0]["dato"])
    span = max(1, (date.fromisoformat(s[-1]["dato"]) - d0).days)
    X = lambda d: 1000 * (date.fromisoformat(d) - d0).days / span
    Y = lambda v: 100 - 100 * (v - lo) / (hi - lo)
    g = "".join(f'<line x1="0" x2="1000" y1="{Y(v):.2f}" y2="{Y(v):.2f}" stroke="{"#64748b" if v == 0 else "#2a3441"}"'
                f'{" stroke-dasharray=\"4 4\"" if v == 0 else ""} vector-effect="non-scaling-stroke"/>' for v in tk)
    for k, ink, w, dash in (("b", "#94a3b8", 1.5, ' stroke-dasharray="2 4"'), ("p", "#60a5fa", 2.5, "")):
        for seg in _segments([r for r in s if r[k] is not None], p["days"]):
            pts = [f'{X(r["dato"]):.1f},{Y(r[k]):.2f}' for r in seg]
            one = len(pts) == 1   # enkeltdag mellom hull: synlig punkt
            g += (f'<polyline class="pd-l-{k}" points="{" ".join(pts * (2 if one else 1))}" fill="none" stroke="{ink}" stroke-width="{2 * w if one else w}" stroke-linecap="round"'
                  f'{dash} vector-effect="non-scaling-stroke"/>')
    labs = "".join(f'<span class="pd-y" style="top:{Y(v):.2f}%">{_dec(v, 0 if tk[1] - tk[0] >= 1 else 1)}{NB}%</span>' for v in tk)
    ds = [s[0]["dato"], s[len(s) // 2]["dato"], s[-1]["dato"]] if len(s) > 4 else [s[0]["dato"], s[-1]["dato"]]
    xs = "".join(f'<span class="pd-ax{" f" if i == 0 else " l" if i == len(ds) - 1 else ""}" style="left:{X(d) / 10:.1f}%">{_dm(d)}</span>'
                 for i, d in enumerate(ds))
    a, b = signed(s[-1]["p"]), signed(s[-1]["b"])
    return (f'<div class="pd-leg"><span><i class="pd-sw"></i>{E(name)} <b class="{a[1]}">{a[0]}</b></span>'
            f'<span><i class="pd-sw ix"></i>OSEBX/S&amp;P 500 <b class="{b[1]}">{b[0]}</b></span></div>'
            f'<div class="pd-plot" role="img" aria-label="Kumulativ avkastning {_dmy(s[0]["dato"])} til {_dmy(s[-1]["dato"])}: {E(name)} {a[0]}, indeks {b[0]}">'
            f'<svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">{g}</svg>{labs}{xs}</div>')


def heat_html(p: dict) -> str:
    """Daglig avkastnings-kart: rader man–fre, én kolonne per uke, månedsnavn over første uke i måneden."""
    dd = p["daily"]
    if not dd:
        return '<p class="pd-none">Vises fra andre handelsdag.</p>'
    mon = lambda d: date.fromisoformat(d) - timedelta(days=date.fromisoformat(d).weekday())
    w0 = mon(dd[0]["d"])
    col = lambda d: (mon(d) - w0).days // 7
    weeks = col(dd[-1]["d"]) + 1
    first = {}                                # måned -> første ukekolonne
    for x in dd:
        first.setdefault(x["d"][:7], col(x["d"]))
    ms = list(first.items())                  # navnet trenger to kolonner: en avkortet første måned viker for den neste
    heads = [f'<span class="pd-hm" style="grid-column:{c + 2}/span 2;grid-row:1">{MND[int(m[5:]) - 1]}</span>'
             for (m, c), nxt in zip(ms, [*(c for _, c in ms[1:]), 10**6]) if nxt - c >= 2]
    days = "".join(f'<span class="pd-hd" style="grid-row:{i + 2};grid-column:1">{n}</span>' for i, n in enumerate(("Man", "Tir", "Ons", "Tor", "Fre")))
    cells = "".join(
        f'<i class="pd-c {shade(x["r"])}" style="grid-column:{col(x["d"]) + 2};grid-row:{date.fromisoformat(x["d"]).weekday() + 2}" '
        f'data-t="{E(tip_text(x))}"></i>' for x in dd)
    lg = "".join(f'<span><i class="pd-c {c}"></i>{t}</span>' for c, t in (("n3", f"\u22123{NB}%"), ("z", f"0{NB}%"), ("p3", f"+3{NB}%")))
    miss = '<span><i class="pd-c m"></i>mangler</span>' if any(x["r"] is None for x in dd) else ""
    return (f'<div class="pd-hw"><div class="pd-heat" tabindex="0" role="group" aria-label="Daglig avkastning, {len(dd)} handelsdager. Bruk piltastene." '
            f'style="--w:{weeks}">{"".join(heads)}{days}{cells}</div></div><div class="pd-hl">{lg}{miss}</div>')


def tip_text(x: dict) -> str:
    if x["r"] is None:
        return f'{_dmy(x["d"])}: – ' + ("(mangler sluttkurs)" if x["nav"] is None else "(forrige handelsdag mangler)")
    return f'{_dmy(x["d"])}: {signed(x["r"], d=2)[0]} · verdi {_kr(x["nav"])}'


def ticker_href(t: str, pages: set | None) -> str | None:
    s = re.sub(r"[^A-Za-z0-9_-]", "_", t)
    return f"../ticker/{s}.html" if pages is None or s in pages else None


def contrib_html(p: dict, pages: set | None) -> str:
    con = p["contrib"]
    if con is None:
        return '<p class="pd-none">Vises når alle posisjonene har sluttkurs ved start og slutt av perioden.</p>'
    top, bot = top_bottom(con)
    mx = max((abs(c["pp"]) for c in top + bot), default=1)

    def rows(xs, cls):
        out = []
        for c in xs:
            h = ticker_href(c["ticker"], pages)
            inner = (f'<span class="pd-bt">{E(c["ticker"])}{"<em>åpen</em>" if c["open"] else ""}</span>'
                     f'<span class="pd-bb"><i class="{cls}" style="width:{100 * abs(c["pp"]) / mx:.1f}%"></i></span>'
                     f'<span class="pd-bv {cls}">{signed(c["pp"], "pp", 2)[0]}</span>')
            out.append(f'<a class="pd-b" href="{E(h)}">{inner}</a>' if h else f'<div class="pd-b">{inner}</div>')
        return "".join(out) or '<p class="pd-none">Ingen.</p>'
    return f'<h3>Topp 5</h3>{rows(top, "up")}<h3>Bunn 5</h3>{rows(bot, "down")}'


# ------------------------------------------------------------------ HTML: tabell
def _num_csv(v, d=2) -> str:
    return "" if v is None else f"{v:.{d}f}".replace(".", ",")


def csv_row(t: dict) -> list[str]:
    s = t["sell"]
    return ["Lukket" if s else "Åpen", t["ticker"], t["buy"]["date"], s["date"] if s else "", _num_csv(t["buy"]["price"], 4),
            _num_csv(s["price"] if s else t["last"], 4), t["currency"], _num_csv(t["pct"]), str(t["days"]),
            B.EXIT_LABELS[t["exit_reason"]] if s else "", t["why"]]


CSV_HEAD = ["Status", "Ticker", "Inn-dato", "Ut-dato", "Inn-kurs", "Ut-/siste kurs", "Valuta", "Avkastning %", "Holdetid (handelsdager)", "Utgangsårsak", "Grunn"]


def _exec_row(lab: str, x: dict, cur: str, extra: str = "") -> str:
    sh = "–" if x["shares"] is None else _dec(x["shares"], 2)
    return (f'<li><b>{lab}</b> {_dmy(x["date"])} · {sh}{NB}stk à {E(px_txt(x["price"], cur))}'
            f'<span>{_kr(x["kr"])} · kostnad {_kr(x["cost"])}{extra}</span></li>')


def table_html(m: dict, pages: set | None) -> str:
    body = []
    for i, t in enumerate(m["trips"]):
        s, cur = t["sell"], t["currency"]
        pt, pc = signed(t["pct"])
        lab = B.EXIT_LABELS[t["exit_reason"]] if s else None
        h = ticker_href(t["ticker"], pages)
        st = (f'<span class="pd-st">Lukket</span> {_dmy(s["date"])}' if s else f'<span class="pd-st on">Åpen</span> fra {_dmy(t["buy"]["date"])}')
        q = f'{t["ticker"]} {t["why"]} {lab or ""}'.lower()
        body.append(
            f'<tbody class="pd-t" data-s="{"lukket" if s else "apen"}" data-p="{" ".join(t["periods"])}" data-q="{E(q)}" '
            f'data-c="{E(json.dumps(csv_row(t), ensure_ascii=False))}"><tr class="pd-r">'
            f'<td class="c-st">{st}</td>'
            f'<td class="c-tk"><button type="button" class="pd-x" aria-expanded="false" aria-controls="pd-d{i}" aria-label="Vis detaljer for {E(t["ticker"])}">'
            f'<b>{E(t["ticker"])}</b><span aria-hidden="true">▾</span></button></td>'
            f'<td class="c-in r">{E(px_txt(t["buy"]["price"], cur))}</td><td class="c-ut r">{E(px_txt(s["price"] if s else t["last"], cur))}</td>'
            f'<td class="c-pc r {pc}">{pt}</td><td class="c-ho r">{_days(t["days"])}</td>'
            f'<td class="c-ar">{f"<span class=\"pd-pill\">{E(lab)}</span>" if lab else "–"}</td><td class="c-gr">{E(t["why"])}</td></tr>'
            f'<tr class="pd-d" id="pd-d{i}" hidden><td colspan="8"><div class="pd-dg"><section><h3>Etteranalyse (AI)</h3>'
            f'<p>{E(t["note"]) if t["note"] else "Ingen etteranalyse logget ennå"}</p></section>'
            f'<section><h3>Utførelser</h3><ul>{_exec_row("KJØP", t["buy"], cur)}'
            + (_exec_row("SALG", s, cur, f' · resultat {_kr(t["pnl"])}') if s else "")
            + f'</ul>{f"<a class=\"pd-go\" href=\"{E(h)}\">Åpne graf →</a>" if h else ""}</section></div></td></tr></tbody>')
    n = len(m["trips"])
    seg = "".join(f'<button type="button" data-s="{k}" aria-pressed="{"true" if k == "alle" else "false"}">{lab}</button>'
                  for k, lab in (("alle", "Alle"), ("apen", "Åpne"), ("lukket", "Lukkede")))
    head = "".join(f'<th{c}>{E(x)}</th>' for x, c in (
        ("Dato/Status", ""), ("Ticker", ""), ("Inn-kurs", ' class="r"'), ("Ut-/siste kurs", ' class="r"'), ("Avkastning (%)", ' class="r"'),
        ("Holdetid", ' class="r"'), ("Utgangsårsak", ""), ("Grunn", "")))
    empty = "Ingen handler ennå." if not n else "Ingen handler passer filteret."
    return (f'<section class="card nofold pd-tab" aria-label="Handler"><div class="pd-tf"><h2>Handler <span class="pd-n">{n}</span></h2>'
            f'<div class="pd-seg pd-fs" role="group" aria-label="Status">{seg}</div>'
            '<input type="search" class="pd-q" placeholder="Søk ticker eller grunn…" aria-label="Søk ticker eller grunn"></div>'
            f'<table class="pd-tb"{"" if n else " hidden"}><thead><tr>{head}</tr></thead>{"".join(body)}</table><p class="pd-none pd-empty"{" hidden" if n else ""}>{empty}</p></section>')


# ------------------------------------------------------------------ siden
def page_html(m: dict, pages: set | None = None, links: dict | None = None) -> str:
    book = m["book"]
    slug, short = next((s, n) for k, s, n in BOOKS if k == book)
    title = TB.BOOK_TITLES[book]
    ok = bool(m["has_fills"])
    pick = "".join(f'<a href="{s}.html"{" aria-current=\"page\"" if k == book else ""}>{E(n)}</a>' for k, s, n in BOOKS if links is None or k in links or k == book)
    seg = "".join(f'<button type="button" data-p="{k}" aria-pressed="{"true" if k == "alle" else "false"}">{lab}</button>' for k, lab, _ in PERIODS)
    rid = "regler" if book == "rules_v1" else f"regler-{book}"
    head = (f'<header class="pd-h"><a class="pd-back" href="../portefolje.html">← Signal-boka</a>'
            f'<div class="pd-ti"><h1>{E(title)}</h1><p>{E(TB.BOOK_SUBTITLES[book])} · <a href="../portefolje.html#{E(rid)}">Regler</a></p></div>'
            f'<div class="pd-seg pd-per" role="group" aria-label="Periode">{seg}</div>'
            f'<button type="button" class="pd-csv" data-f="{E(slug)}"{"" if ok else " disabled"}>Eksporter CSV</button></header>'
            f'<nav class="pd-pick" aria-label="Velg portefølje">{pick}</nav>')
    if ok:
        pan = []
        for k, _l, _n in PERIODS:
            p = m["periods"][k]
            pan.append(f'<div class="pd-pan" data-p="{k}"{"" if k == "alle" else " hidden"}>'
                       f'<p class="pd-span">{_dmy(p["from"])}–{_dmy(m["end"])}</p>{kpis_html(p)}<div class="pd-viz">'
                       f'<section class="card nofold"><h2>Kumulativ avkastning</h2>{curve_html(p, short)}</section>'
                       f'<section class="card nofold"><h2>Daglig avkastning</h2>{heat_html(p)}</section>'
                       f'<section class="card nofold"><h2>Per aksje: bidrag</h2>{contrib_html(p, pages)}</section></div></div>')
        body = "".join(pan)
    else:
        w = f' {m["pending"]} ordre venter på sluttkurs.' if m["pending"] else ""
        body = f'{kpis_html(None)}<p class="card pd-none">Porteføljen har ingen gjennomførte handler ennå.{w} Grafer og handler vises her når det første kjøpet er utført.</p>'
    few = "" if m["n_closed"] >= TB.MIN_CLOSED else f'{m["n_closed"]} av {TB.MIN_CLOSED} lukkede handler, resultater sier ingenting før {TB.MIN_CLOSED} lukkede. '
    foot = (f'<p class="pd-foot">{few}Fiktive penger, ikke investeringsråd. Avkastning er i NOK etter 0,2{NB}% kostnad per side (0,5{NB}% for lite omsatte aksjer) og valuta. '
            f'Indeksen er OSEBX og S&amp;P 500 vektet etter beholdningen. Åpne posisjoner er verdsatt til siste bekreftede sluttkurs{" " + _dmy(m["end"]) if ok else ""}. '
            'Perioden gjelder lukkede handler med salg i perioden; åpne posisjoner vises alltid.</p>')
    return (f'<style>{CSS}</style><div class="pd">{head}{body}{table_html(m, pages) if ok else ""}{foot}'
            f'<div class="pd-pop" role="status" hidden></div></div>{JS if ok else ""}')


def write(site: Path, page, snap: dict | None, pfd: dict | None = None, pages: set | None = None, logs: Path = LOGS) -> dict:
    """Skriv én side per portefølje. Returnerer {bok: relativ lenke} for sidene som faktisk ble skrevet (bare de lenkes)."""
    pfd = portfolio_data(logs) if pfd is None else pfd
    closes, fxmap, gs = _closes_px(logs), _usdnok_on(logs), GS.read(logs / GS.OUT.name)
    models = {}
    for k, s, _n in BOOKS:
        try:
            models[k] = (s, model(k, logs, pfd.get("sluttkurs_per"), closes, fxmap, gs))
        except Exception:
            log.exception("porteføljeside %s kunne ikke bygges", k)
    (site / DIR).mkdir(parents=True, exist_ok=True)
    out = {}
    for k, (s, m) in models.items():
        (site / DIR / f"{s}.html").write_text(page(f"Portefølje: {TB.BOOK_TITLES[k]}", page_html(m, pages, models), 1, snap))
        out[k] = f"{DIR}/{s}.html"
    return out


CSS = """
.pd{font-size:14px;line-height:20px;color:#e6edf3}.pd h1,.pd h2,.pd h3,.pd p,.pd ul{margin:0}.pd .up{color:#4ade80}.pd .down{color:#f87171}
.pd [hidden]{display:none!important}
.pd-h{display:flex;align-items:center;gap:8px 16px;min-height:56px}.pd-ti{flex:1;min-width:0}.pd h1{font-size:20px;line-height:26px}
.pd-ti p,.pd-span,.pd-foot,.pd-none{font-size:12px;line-height:18px;color:#94a3b8}
.pd-back{white-space:nowrap;text-decoration:none}
.pd-seg{display:inline-flex;border:1px solid #3b4757;border-radius:8px;overflow:hidden;background:#111821}
.pd-seg button,.pd-csv{font:inherit;font-size:13px;line-height:18px;padding:5px 10px;border:0;background:none;color:#cbd5e1;cursor:pointer;white-space:nowrap}
.pd-seg button[aria-pressed=true]{background:#263445;color:#fff;font-weight:600}
.pd-csv{border:1px solid #3b4757;border-radius:8px;background:#111821}.pd-csv:hover{border-color:#60a5fa}.pd-csv:disabled{opacity:.5;cursor:default}
.pd-pick{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 12px}
.pd-pick a{display:inline-flex;align-items:center;min-height:30px;box-sizing:border-box;padding:0 12px;border:1px solid #3b4757;border-radius:999px;font-size:13px;color:#cbd5e1;text-decoration:none}
.pd-pick a[aria-current]{border-color:#60a5fa;background:rgba(96,165,250,.14);color:#fff;font-weight:600}
.pd :is(a,button,input,.pd-heat):focus-visible{outline:2px solid #60a5fa;outline-offset:2px}
.pd-kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:6px 0 12px}
.pd-kpi{background:#1c2430;border:1px solid #2f3a49;border-radius:10px;padding:10px 12px;min-width:0}
.pd-kl,.pd-ks{font-size:12px;line-height:17px;color:#94a3b8;overflow-wrap:anywhere}.pd-kv{font-size:20px;line-height:28px;font-weight:700;font-variant-numeric:tabular-nums}.pd-kv small{font-size:13px;font-weight:600}
.pd-viz{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr) minmax(0,1fr);gap:10px;margin:0 0 12px}
.pd-viz .card,.pd-tab{margin:0;padding:12px;min-width:0;box-sizing:border-box}.pd h2{font-size:15px;line-height:20px;margin:0 0 8px}
.pd h3{font-size:12px;line-height:18px;color:#94a3b8;font-weight:600}
.pd-leg{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:12px;line-height:18px;color:#cbd5e1}
.pd-sw{display:inline-block;width:16px;border-top:2.5px solid #60a5fa;margin-right:6px;vertical-align:middle}.pd-sw.ix{border-top:2px dotted #94a3b8}
.pd-plot{position:relative;height:200px;margin:12px 48px 22px 0}.pd-plot svg{width:100%;height:100%;display:block;overflow:visible}
.pd-y,.pd-ax{position:absolute;font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap;font-variant-numeric:tabular-nums}
.pd-y{left:calc(100% + 6px);transform:translateY(-50%)}.pd-ax{top:calc(100% + 6px);transform:translateX(-50%)}.pd-ax.f{transform:none}.pd-ax.l{transform:translateX(-100%)}
.pd-hw{overflow-x:auto;padding:2px}.pd-heat{--c:14px;display:grid;grid-template-columns:30px repeat(var(--w),var(--c));grid-template-rows:18px repeat(5,var(--c));gap:4px;width:max-content;min-width:44px;cursor:pointer}
.pd-hm,.pd-hd{font-size:12px;line-height:14px;color:#94a3b8}.pd-c{display:inline-block;width:14px;height:14px;border-radius:3px;box-sizing:border-box}.pd-heat .pd-c{width:var(--c);height:var(--c)}
.pd-c.z{background:#475569}.pd-c.m{border:1px dashed #64748b}.pd-c.p1{background:#14532d}.pd-c.p2{background:#16a34a}.pd-c.p3{background:#4ade80}
.pd-c.n1{background:#7f1d1d}.pd-c.n2{background:#c81e1e}.pd-c.n3{background:#f87171}.pd-c.on{outline:2px solid #fff;outline-offset:1px}
.pd-hl{display:flex;flex-wrap:wrap;gap:4px 14px;margin-top:10px;font-size:12px;line-height:18px;color:#94a3b8}.pd-hl span{display:inline-flex;align-items:center;gap:5px}
.pd-pop{position:fixed;z-index:9500;max-width:260px;padding:6px 10px;border:1px solid #3b4757;border-radius:8px;background:#0f172a;font-size:12px;line-height:18px;pointer-events:none}
.pd-b{display:grid;grid-template-columns:minmax(0,104px) minmax(0,1fr) 68px;gap:8px;align-items:center;min-height:24px;font-size:12px;color:#e6edf3;text-decoration:none}
a.pd-b:hover{background:rgba(148,163,184,.1)}.pd-bt{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.pd-bt em{font-style:normal;color:#94a3b8;margin-left:5px}
.pd-bb i{display:block;height:10px;border-radius:2px;background:#4ade80}.pd-bb i.down{background:#f87171}.pd-bv{text-align:right;font-variant-numeric:tabular-nums}
.pd-tf{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;margin:0 0 8px}.pd-tf h2{margin:0}.pd-n{color:#94a3b8;font-weight:400}
.pd-q{font:inherit;font-size:13px;flex:0 1 240px;margin-left:auto;padding:5px 10px;border:1px solid #3b4757;border-radius:8px;background:#111821;color:#e6edf3;box-sizing:border-box}
.pd-tb{width:100%;border-collapse:collapse;font-size:13px;line-height:18px}.pd-tb th{padding:6px 8px;text-align:left;font-size:12px;color:#94a3b8;font-weight:600;border-bottom:1px solid #3b4757;white-space:nowrap}
.pd-tb td{padding:6px 8px;border:0;vertical-align:middle}.pd-tb .r{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.pd-t{border-bottom:1px solid #2a3441}.pd-r{cursor:pointer}.pd-r:hover td{background:rgba(148,163,184,.07)}.pd-tb .c-st{white-space:nowrap}.pd-tb .c-pc{font-weight:600}
.pd-tb .c-st,.pd-tb .c-gr{color:#cbd5e1}.pd-st{display:inline-block;min-width:46px;color:#94a3b8}.pd-st.on{color:#93c5fd}
.pd-x{font:inherit;display:inline-flex;align-items:center;gap:6px;padding:4px 0;border:0;background:none;color:#e6edf3;cursor:pointer;white-space:nowrap}.pd-x span{color:#94a3b8}.pd-x[aria-expanded=true] span{transform:rotate(180deg)}
.pd-pill{display:inline-block;padding:1px 8px;border:1px solid #3b4757;border-radius:999px;background:rgba(148,163,184,.12);color:#cbd5e1;font-size:12px;line-height:16px;white-space:nowrap}
.pd-dg{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px;padding:4px 0 10px}.pd-dg p{color:#cbd5e1;overflow-wrap:anywhere}.pd-dg ul{list-style:none;padding:0}
.pd-dg li{padding:2px 0 6px}.pd-dg li span{display:block;font-size:12px;color:#94a3b8}.pd-go{display:inline-flex;align-items:center;min-height:30px}
.pd-foot{margin:12px 0!important}
@media(max-width:1000px){.pd-h{flex-wrap:wrap}.pd-ti{flex-basis:60%}}
@media(max-width:768px){
.pd-h{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 8px}.pd-back{grid-column:1/-1;display:inline-flex;align-items:center;min-height:44px;justify-self:start}.pd-ti{grid-column:1/-1}
.pd-ti p a{display:inline-flex;align-items:center;min-height:44px;min-width:44px;margin:-13px 0}
.pd-per{justify-self:start}.pd-r:hover td{background:none}.pd-seg button,.pd-csv{min-height:44px;min-width:44px;padding:0 11px}.pd-pick a{min-height:44px;min-width:44px;justify-content:center}.pd-pick{margin-top:10px}
.pd-kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.pd-kpi:first-child{grid-column:1/-1}.pd-kpi{padding:8px 10px}.pd-kv{font-size:18px}
.pd-viz{grid-template-columns:minmax(0,1fr)}.pd-heat{--c:12px}.pd-b{min-height:44px;font-size:13px}
.pd-q{flex:1 1 100%;margin:0;min-height:44px;font-size:16px}
.pd-tb,.pd-tb tbody,.pd-tb td{display:block}.pd-tb thead{display:none}
.pd-r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 10px;padding:4px 0 10px}.pd-tb .pd-r td{padding:0}
.pd-tb .c-tk{grid-area:1/1}.pd-tb .c-pc{grid-area:1/2;align-self:center;font-size:15px}.pd-x{min-height:44px;min-width:44px;font-size:15px}
.pd-tb .c-st{grid-area:2/1}.pd-tb .c-ho{grid-area:2/2}.pd-tb .c-in{grid-area:3/1;text-align:left;color:#94a3b8}.pd-tb .c-ut{grid-area:3/2;color:#94a3b8}
.pd-tb .c-in::before{content:"Inn "}.pd-tb .c-ut::before{content:"Siste "}.pd-t[data-s=lukket] .c-ut::before{content:"Ut "}
.pd-tb .c-gr{grid-area:4/1/5/3;font-size:12px;padding-top:2px!important}.pd-tb .c-ar{grid-area:5/1/6/3;padding-top:4px!important}.pd-t[data-s=apen] .c-ar{display:none}
.pd-tb .pd-d,.pd-tb .pd-d td{display:block;padding:0}.pd-dg{grid-template-columns:minmax(0,1fr);gap:8px}.pd-go{min-height:44px}
}
"""

JS = r"""<script>(()=>{const R=document.querySelector('.pd');if(!R)return;const $=(q,e=R)=>[...e.querySelectorAll(q)],T=$('.pd-t'),Q=R.querySelector('.pd-q'),pop=R.querySelector('.pd-pop');
let per='alle',st='alle';
const press=(b,s)=>$(s+' button').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));
function filt(){const q=Q.value.trim().toLowerCase();let n=0;T.forEach(t=>{const ok=t.dataset.p.split(' ').includes(per)&&(st==='alle'||t.dataset.s===st)&&(!q||t.dataset.q.includes(q));t.hidden=!ok;n+=ok});
R.querySelector('.pd-n').textContent=n;R.querySelector('.pd-tb').hidden=!n;const e=R.querySelector('.pd-empty');e.hidden=n>0;R.querySelector('.pd-csv').disabled=!n}
const end=()=>$('.pd-hw').forEach(e=>{e.scrollLeft=e.scrollWidth});
$('.pd-per button').forEach(b=>b.addEventListener('click',()=>{per=b.dataset.p;press(b,'.pd-per');$('.pd-pan').forEach(p=>{p.hidden=p.dataset.p!==per});hide();end();filt()}));
$('.pd-fs button').forEach(b=>b.addEventListener('click',()=>{st=b.dataset.s;press(b,'.pd-fs');filt()}));Q.addEventListener('input',filt);
$('.pd-r').forEach(r=>r.addEventListener('click',e=>{if(e.target.closest('a'))return;const b=r.querySelector('.pd-x'),o=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',o);r.nextElementSibling.hidden=!o}));
let cur=null;function hide(){pop.hidden=true;if(cur)cur.classList.remove('on');cur=null}
function show(c){if(cur)cur.classList.remove('on');cur=c;c.classList.add('on');pop.textContent=c.dataset.t;pop.hidden=false;const r=c.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;
pop.style.left=Math.max(8,Math.min(innerWidth-w-8,r.left+r.width/2-w/2))+'px';pop.style.top=(r.top-h-8<8?r.bottom+8:r.top-h-8)+'px'}
$('.pd-heat').forEach(h=>{const cs=$('.pd-c',h);
const near=e=>{let b=null,m=625;cs.forEach(c=>{const r=c.getBoundingClientRect(),d=(r.left+r.width/2-e.clientX)**2+(r.top+r.height/2-e.clientY)**2;if(d<m){m=d;b=c}});return b};
h.addEventListener('pointermove',e=>{if(e.pointerType!=='mouse')return;const c=near(e);c?show(c):hide()});h.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse')hide()});
h.addEventListener('click',e=>{const c=near(e);c?show(c):hide()});h.addEventListener('blur',hide);
h.addEventListener('keydown',e=>{const d={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[e.key];if(!d)return;e.preventDefault();const i=cur?cs.indexOf(cur)+d:cs.length-1;const c=cs[Math.max(0,Math.min(cs.length-1,i))];c.scrollIntoView({block:'nearest',inline:'nearest'});show(c)})});
document.addEventListener('click',e=>{if(!e.target.closest('.pd-heat'))hide()});document.addEventListener('keydown',e=>{if(e.key==='Escape')hide()});addEventListener('scroll',hide,{passive:true});
R.querySelector('.pd-csv').addEventListener('click',e=>{const q=v=>/[";\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v,rows=[__HEAD__,...T.filter(t=>!t.hidden).map(t=>JSON.parse(t.dataset.c))];
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\uFEFF'+rows.map(r=>r.map(q).join(';')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));a.download=e.currentTarget.dataset.f+'_'+per+'.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000)});
end()})()</script>""".replace("__HEAD__", json.dumps(CSV_HEAD, ensure_ascii=False))
