"""UxBot/AnalBot 06.12 (B–D): temagrafer på Trender, papirporteføljer (portefolje.html) og «Gått ut siste 30 d».

Ingen nye avhengigheter: inline SVG + litt vanilla JS. Bare faktiske tall fra logs/ og dagshistorikken (yfinance, auto_adjust).
"""
from __future__ import annotations

import csv
import html
import json
import math
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

E = lambda x: html.escape("" if x is None else str(x))
ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
GREY = "#8b98a5"
EXITS = LOGS / "list_exits.csv"

# ---------------------------------------------------------------- felles


def _dm(d) -> str:
    s = str(d or "")[:10]
    return f"{s[8:10]}.{s[5:7]}" if len(s) == 10 else s


def _f(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _read(path: Path) -> list[dict]:
    try:
        with open(path, newline="") as fh:
            return list(csv.DictReader(fh))
    except FileNotFoundError:
        return []


def _nb(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}".replace(".", ",").replace("-", "−")


def _kr(v: float) -> str:
    return f"{v:,.0f}".replace(",", "\u00a0") + " kr"


# Børsfri dager som kan treffe 20-dagershorisonten (utganger fra 11.11.2026). Sjekket 06.12.2026:
#   Oslo: Euronext 2026 Holiday Calendar (connect2.euronext.com, IF251107CADE) – stengt 24., 25. og 31.12.2026; 1.1.2027 nyttårsdag.
#   USA: nyse.com/trade/hours-calendars – 26.11.2026 (Thanksgiving), 25.12.2026, 1.1.2027, 18.1.2027 (MLK), 15.2.2027.
#   Øvrige europeiske børser (.DE/.ST/.CO/.L): 24., 25., 31.12 og 1.1 brukes som tilnærming.
# 30.12.2026: hele 2027 for Oslo og USA fra samme kalender som papirbøkene (handelskalender.py). Oslo sjekket mot
#   Euronext 2027 Holiday Calendar (euronext.com/en/trading/trading-hours-holidays). Øvrige europeiske børser (.DE/.ST/.CO/.L)
#   er fortsatt en tilnærming: 26.03 og 29.03 (langfredag og 2. påskedag) samt 24.12 og 31.12 som i 2026.
HOLIDAYS = {
    "OL": {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01",
           "2027-03-25", "2027-03-26", "2027-03-29", "2027-05-06", "2027-05-17", "2027-12-24", "2027-12-31"},
    "US": {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15",
           "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"},
    "EU": {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01",
           "2027-03-26", "2027-03-29", "2027-12-24", "2027-12-31"},
}


def _cal(ticker: str) -> set:
    if ticker.endswith(".OL"):
        return HOLIDAYS["OL"]
    return HOLIDAYS["US"] if "." not in ticker else HOLIDAYS["EU"]


def add_bdays(d: date, n: int, ticker: str = "") -> date:
    """n handelsdager etter d (man–fre minus børsfri dager for tickerens børs)."""
    hol = _cal(ticker) if ticker else set()
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in hol:
            n -= 1
    return d


def bdays_between(a: date, b: date) -> int:
    """Handelsdager (man–fre) i (a, b]."""
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        n += d.weekday() < 5 and d.isoformat() not in HOLIDAYS["OL"]
    return n


# ---------------------------------------------------------------- B: temagrafer
TEMA_N = 60          # punkter (dag 0 … dag 59)
TEMA_MIN_N = 5
TEMA_FLAG = 0.40     # |dagsutslag| ≥ 40 % uten bekreftelse fra annen kilde → FLAG
TEMA_NOTE = "Likevektet sluttkurs, 60 d, n={n} · per {per} · ikke et signal"


def tema_members() -> list[tuple[str, str, list[str]]]:
    """Faste medlemslister (themes.THEMES, fast rekkefølge): (key, navn, tickere). Ikke nyhetsmatchingen."""
    from .themes import THEMES
    return [(t.key, t.name, list(t.all_tickers)) for t in THEMES]


def fetch_tema_closes(members) -> dict:
    """Justert sluttkurs fra dagshistorikken (samme nedlasting som categories: _download_close, auto_adjust=True)."""
    from .categories import _download_close
    return _download_close(sorted({t for _, _, ts in members for t in ts}), period="6mo")


def tema_series(closes: dict, members, n: int = TEMA_N, confirmed: set | None = None) -> list[dict]:
    """Én post per tema i fast rekkefølge.

    Datoaksen: de siste n datoene der mer enn halvparten av medlemmene har sluttkurs (helligdager på én børs
    fjerner ikke hele temaet). Lista fryses på dag 0 (første dato). En aksje som mangler kurs én av dagene tas
    ut av hele grafen. n < 5: ingen graf. |dagsutslag| ≥ 40 % uten bekreftelse (confirmed) → FLAG, ingen graf.
    """
    confirmed = confirmed or set()
    out = []
    for key, name, tickers in members:
        ser = {}
        for t in tickers:
            s = closes.get(t)
            if s is None or not len(s):
                continue
            ser[t] = {str(i)[:10]: _f(v) for i, v in s.items() if _f(v) is not None and _f(v) > 0}
        cnt: dict[str, int] = {}
        for m in ser.values():
            for d in m:
                cnt[d] = cnt.get(d, 0) + 1
        axis = sorted(d for d, c in cnt.items() if c * 2 > len(tickers))[-n:]
        rec = {"key": key, "navn": name, "medlemmer": tickers, "datoer": axis, "dag0": axis[0] if axis else None,
               "per": axis[-1] if axis else None, "brukt": [], "uten_kurs": [], "flagg": [], "status": "ok", "indeks": []}
        if len(axis) < n:
            rec["status"] = "for_kort"
        for t in tickers:
            m = ser.get(t) or {}
            (rec["brukt"] if axis and all(d in m for d in axis) else rec["uten_kurs"]).append(t)
        rec["n"] = len(rec["brukt"])
        for t in rec["brukt"]:
            v = [ser[t][d] for d in axis]
            for i in range(1, len(v)):
                r = v[i] / v[i - 1] - 1
                if abs(r) >= TEMA_FLAG and (t, axis[i]) not in confirmed:
                    rec["flagg"].append({"ticker": t, "dato": axis[i], "utslag_pct": round(100 * r, 1)})
        if rec["status"] == "ok" and rec["n"] < TEMA_MIN_N:
            rec["status"] = "n_under_5"
        if rec["status"] == "ok" and rec["flagg"]:
            rec["status"] = "FLAG"
        if rec["status"] == "ok":
            base = {t: ser[t][axis[0]] for t in rec["brukt"]}
            rec["indeks"] = [round(100 * sum(ser[t][d] / base[t] for t in rec["brukt"]) / rec["n"], 3) for d in axis]
        out.append(rec)
    return out


def _poly(vals, w=1000.0, h=100.0, pad=4.0, lo=None, hi=None):
    lo = min(vals) if lo is None else lo
    hi = max(vals) if hi is None else hi
    if hi <= lo:
        lo, hi = lo - 1, hi + 1
    k = len(vals)
    return " ".join(f"{(w * i / (k - 1) if k > 1 else w / 2):.1f},{(h - pad - (h - 2 * pad) * (v - lo) / (hi - lo)):.1f}"
                    for i, v in enumerate(vals))


def tema_html(recs: list[dict]) -> str:
    cards = []
    for r in recs:
        head = f'<h3 class="tgt-h">{E(r["navn"])}</h3>'
        if r["status"] == "ok":
            v = r["indeks"]
            lo, hi = min(v + [100.0]), max(v + [100.0])
            y100 = 96 - 92 * (100 - lo) / (hi - lo) if hi > lo else 50
            svg = (f'<svg class="tgt-svg" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true" fill="none" stroke="{GREY}">'
                   f'<line x1="0" x2="1000" y1="{y100:.1f}" y2="{y100:.1f}" stroke-dasharray="2 4" stroke-width="1" vector-effect="non-scaling-stroke"/>'
                   f'<polyline points="{_poly(v, lo=lo, hi=hi)}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>')
            last = v[-1]
            body = (f'<div class="tgt-plot" role="img" aria-label="{E(r["navn"])}: {_nb(last)} (start 100)">{svg}'
                    f'<span class="tgt-v">{_nb(last)}</span></div>'
                    f'<p class="tgt-note">{E(TEMA_NOTE.format(n=r["n"], per=_dm(r["per"])))}</p>')
        elif r["status"] == "FLAG":
            fl = ", ".join(f'{f["ticker"]} {_dm(f["dato"])} ({_nb(f["utslag_pct"], 0)} %)' for f in r["flagg"])
            body = f'<p class="tgt-miss">FLAG: dagsutslag ≥ 40 % uten bekreftelse ({E(fl)}). Ingen graf.</p>'
        elif r["status"] == "n_under_5":
            body = f'<p class="tgt-miss">n={r["n"]} med kurs alle {TEMA_N} dager (under 5). Ingen graf.</p>'
        else:
            body = f'<p class="tgt-miss">Under {TEMA_N} dager med kurs. Ingen graf.</p>'
        cards.append(f'<figure class="tgt tgt-{E(r["status"])}" data-tema="{E(r["key"])}">{head}{body}</figure>')
    return ('<section class="tgt-wrap" aria-label="Temagrafer"><h2 class="tgt-t">Temaer (faste lister)</h2>'
            f'<div class="tgt-grid">{"".join(cards)}</div></section>')


# ---------------------------------------------------------------- C: papirporteføljer
PF_START = "2026-10-29"
PF_BOOKS = (("hoy_risiko_v1", "Høy risiko", "solid"), ("kontroll_tilfeldig_v1", "Kontroll (tilfeldig)", "dash"))
PF_CMP = "Sammenligning (OSEBX/S&P vektet som porteføljen)"
PF_CMP_SHORT = "Sammenligning"
PF_LABEL = {"hoy_risiko_v1": "Høy risiko", "kontroll_tilfeldig_v1": "Kontroll: tilfeldige kjøp", "indeks": PF_CMP, "rules_v1": "Signal-boka"}
PF_SHORT = {"hoy_risiko_v1": "Høy risiko", "kontroll_tilfeldig_v1": "Kontroll: tilfeldige kjøp", "indeks": PF_CMP_SHORT, "rules_v1": "Signal-boka"}
PF_TECH = {"hoy_risiko_v1": "hoy_risiko_v1", "kontroll_tilfeldig_v1": "kontroll_tilfeldig_v1", "indeks": "bench_index", "rules_v1": "rules_v1"}
PF_DASH = {"solid": "", "dash": ' stroke-dasharray="7 5"', "dot": ' stroke-dasharray="1.5 4"'}
PF_INK = {"solid": "#60a5fa", "dash": "#c084fc", "dot": "#94a3b8"}   # UxBot 14.12: ingen rød/grønn på linjene
PF_BASE = 1_000_000.0   # startverdi (kr); grå stiplet grunnlinje, % = NAV/1 000 000 − 1
PF_UP, PF_DN, PF_ZERO = "#4ade80", "#f87171", "#94a3b8"
PF_NOTE = ("Papirporteføljer, ikke ekte penger. {nd} handelsdager, ingen test av om reglene treffer. Kontroll = tilfeldige kjøp. "
           "Etter kurtasje/spread 0,2 % per vei (0,5 % illikvide). Sluttkurs per {per} · kjørt {kj}")


def pct_signed(v) -> tuple[str, str]:
    """(tekst, klasse): fortegn alltid (+/−), 0,0 % og «–» er grå. Avrundet til én desimal før fortegnet velges."""
    if v is None:
        return "–", "pf6-z"
    r = Decimal(str(float(v))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if r == 0:
        return "0,0\u00a0%", "pf6-z"
    return f"{r:+.1f}".replace(".", ",").replace("-", "\u2212") + "\u00a0%", ("pf6-up" if r > 0 else "pf6-dn")


def _change_pct(value, base) -> float:
    """Rå prosentendring regnet desimalt fra loggverdiene, uten binærstøy eller mellomavrunding."""
    x, b = Decimal(str(float(value))), Decimal(str(float(base)))
    return float((x - b) * 100 / b)


def pct_of_kr(kr) -> float | None:
    """% fra NAV-raden: NAV/1 000 000 − 1 (i prosent)."""
    return None if kr is None else _change_pct(kr, PF_BASE)


def kr_mill(v: float) -> str:
    """Aksemerke: «1,04 mill.»"""
    return f"{v / 1e6:.2f}".replace(".", ",") + " mill."


def kr_axis(lo: float, hi: float) -> list[float]:
    """4 merker med jevn avstand (10 000 / 20 000 / 50 000 … kr, avrundet nedover) som dekker lo…hi; to desimaler i «mill.» skiller alle merker."""
    for step in (10_000, 20_000, 50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000):
        t0 = math.floor(lo / step) * step
        if t0 + 3 * step >= hi:
            return [float(t0 + i * step) for i in range(4)]
    step = 5_000_000
    t0 = math.floor(lo / step) * step
    return [float(t0 + i * step) for i in range(4)]


def _nav(book: str, logs: Path) -> list[dict]:
    p = logs / ("portfolio_nav.csv" if book == "rules_v1" else f"portfolio_{book}_nav.csv")
    return [r for r in _read(p) if (r.get("rules_version") or book) == book and r.get("date")]


def _fills(book: str, logs: Path, start: str = PF_START) -> int:
    """Utførte kjøp og salg (event=fill) fra og med start (samme periode som grafen)."""
    p = logs / ("portfolio_trades.csv" if book == "rules_v1" else f"portfolio_{book}_trades.csv")
    return sum(1 for r in _read(p) if r.get("event") == "fill"
               and (r.get("price_date") or r.get("run_date") or "") >= start)


def _norm(rows: list[dict], col: str, start: str) -> list[tuple[str, float, float]]:
    rows = [r for r in rows if r["date"] >= start and _f(r.get(col)) is not None]
    if not rows or rows[0]["date"] != start:
        return []
    b = _f(rows[0][col])
    return [(r["date"], round(100 * _f(r[col]) / b, 4), _f(r[col])) for r in rows]


def _closes_px(logs: Path) -> dict[str, dict[str, float]]:
    """ticker -> price_date -> sluttkurs (closes-loggen + backfill; eksisterende rader vinner)."""
    from . import portfolio as P
    return P.close_map(logs / "portfolio_closes.csv")


def _usdnok_on(logs: Path) -> dict[str, float]:
    """USDNOK per dato = Norges Banks offisielle kurs (fx_forrige på norske helligdager). Uten lagret serie (stub-logger): NAV-radens usdnok, deretter fyllingens fx."""
    from . import portfolio as P
    daily = P.fx_series(P.fx_rates(logs))[0]
    if daily:
        return daily
    out: dict[str, float] = {}
    for name in ("portfolio_hoy_risiko_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"):
        for r in _read(logs / name):
            u = _f(r.get("usdnok"))
            if u and r.get("date"):
                out[r["date"]] = u
    for key, *_ in PF_BOOKS:
        for r in _read(logs / f"portfolio_{key}_trades.csv"):
            if r.get("event") == "fill" and (r.get("currency") or "") == "USD":
                u, d = _f(r.get("fx")), r.get("price_date")
                if u and d:
                    out[d] = u
    return out


def _can_mark(trades: list[dict]) -> bool:
    return any(r.get("event") == "fill" and r.get("ticker") and _f(r.get("shares")) for r in trades)


def marked_rows(book: str, logs: Path, start: str = PF_START,
                closes: dict | None = None, fxmap: dict | None = None) -> list[dict] | None:
    """NAV-rader merket med sluttkursen for raddatoen. Mangler kurs for en åpen posisjon: datoen utelates (ikke diktes opp).
    None når loggen ikke har nok fyllinger til å bygge posisjoner (f.eks. stub i tester)."""
    trades = _nav_trades(book, logs)
    if not _can_mark(trades):
        return None
    from . import portfolio as P
    corr = P.load_corrections(logs / "portfolio_corrections.csv")
    closes = _closes_px(logs) if closes is None else closes
    fxmap = _usdnok_on(logs) if fxmap is None else fxmap
    daily_fx = bool(P.fx_rates(logs))
    dates = sorted({d for m in closes.values() for d in m if d >= start})
    rows = [{"dato": start, "nav": float(P.RULES["start_nok"]), "cash": float(P.RULES["start_nok"]), "pos": []}]
    fills_all = [t for t in trades if t.get("event") == "fill"]
    for D in dates:
        fills = [t for t in fills_all if start <= (t.get("price_date") or "") <= D]
        st = P.state(fills, corr)
        pos, nav = [], st["cash"]
        missing = False
        for t, p in st["open"].items():
            c = (closes.get(t) or {}).get(D)
            if c is None:
                missing = True
                break
            if (p.get("currency") or "NOK") != "USD":
                fx = 1.0
            elif daily_fx:
                fx = fxmap.get(D)                       # NOK=X-sluttkurs for D, ingen erstatning
            else:
                fx = fxmap.get(D) or _f(p.get("fx")) or 1.0
            if fx is None:
                missing = True
                break
            nok = p["shares"] * c * fx
            nav += nok
            pos.append({"ticker": t, "shares": p["shares"], "close": c, "price_date": D, "fx": fx, "nok": nok})
        if missing:
            continue
        rows.append({"dato": D, "nav": round(nav, 2), "cash": st["cash"], "pos": pos})
    return rows


def _nav_trades(book: str, logs: Path) -> list[dict]:
    p = logs / ("portfolio_trades.csv" if book == "rules_v1" else f"portfolio_{book}_trades.csv")
    return _read(p)


def _serie_from_marked(rows: list[dict], start: str) -> list[tuple[str, float, float]]:
    rows = [r for r in rows if r["dato"] >= start and r.get("nav") is not None]
    if not rows or rows[0]["dato"] != start:
        return []
    b = rows[0]["nav"]
    return [(r["dato"], round(100 * r["nav"] / b, 4), r["nav"]) for r in rows]


def _cut(pairs: list[tuple[str, float, float]], end: str) -> list[tuple[str, float, float]]:
    return [p for p in pairs if p[0] <= end]


def max_fall(vals: list[float]) -> float:
    """Største fall fra topp (prosent, ≤ 0) på den normaliserte serien."""
    top, worst = -math.inf, 0.0
    for v in vals:
        top = max(top, v)
        worst = min(worst, _change_pct(v, top))
    return worst


def portfolio_data(logs: Path = LOGS, start: str = PF_START) -> dict:
    """Papirporteføljer til siden. Leser `nav` rett fra loggen (ingen egen omregning).
    Graf og tabell kuttes på siste dato der alle bøker har komplett nav (ikke tom)."""
    from . import portfolio as P
    closes, fxmap = _closes_px(logs), _usdnok_on(logs)
    daily_fx = bool(P.fx_rates(logs))
    corr = P.load_corrections(logs / "portfolio_corrections.csv")

    def complete(rows):
        return [r for r in rows if r["date"] >= start and P._f(r.get("nav")) is not None]

    raws = {key: _nav(key, logs) for key, *_ in PF_BOOKS}
    raws["rules_v1"] = _nav("rules_v1", logs)
    complete_sets = []
    for key, *_ in PF_BOOKS:
        c = complete(raws[key])
        if c:
            complete_sets.append({r["date"] for r in c})
    common = set.intersection(*complete_sets) if complete_sets else set()
    end = max(common) if common else None
    if not end:
        # stub-logger uten komplett overlapping: siste rad med nav (tester)
        dates = [r["date"] for rows in raws.values() for r in complete(rows)]
        end = max(dates) if dates else None

    tdays = trading_days(start, end) if end else []

    def gaps_of(dates) -> list[str]:
        """Åpne handelsdager (start…end) uten punkt i serien. Ingen rett linje over slike hull; «Største fall» vises som «–»."""
        have = set(dates)
        return [d for d in tdays if d not in have] if have else []

    def fall_of(vals, gaps):
        return None if gaps else (max_fall(vals) if vals else None)

    def pack(s, last_nav, last_open, handler, kilde, style):
        if end:
            s = _cut(s, end)
        last = s[-1] if s else None
        gaps = gaps_of([d for d, _, _ in s])
        return {"stil": style, "serie": [{"dato": d, "norm": v, "nav_kr": kr} for d, v, kr in s],
                "slutt_norm": last[1] if last else None, "siden_start_pct": _change_pct(last[2], s[0][2]) if last else None,
                "storste_fall_pct": fall_of([kr for _, _, kr in s], gaps), "hull": gaps,
                "fall_mangler": ", ".join(_dm(d) for d in gaps),
                "verdi_kr": last[2] if last else last_nav, "apne": last_open,
                "handler": handler, "kilde": kilde}

    books = {}
    nav_rader = {}
    siste = {}
    for key, _, style in PF_BOOKS:
        raw = raws[key]
        s = _norm(raw, "nav", start)
        last_row = next((r for r in reversed(complete(raw)) if not end or r["date"] <= end), None)
        last_open = int(P._f(last_row.get("n_open")) or 0) if last_row else None
        last_nav = P._f(last_row["nav"]) if last_row else None
        # posisjoner på siste komplette dato (til tester, ikke en annen NAV)
        pos = []
        trades = _nav_trades(key, logs)
        if end and _can_mark(trades):
            st = P.state(P.fills_to(trades, end, start), corr)
            fx = last_row and P._f(last_row.get("usdnok"))
            _, pos, missing = P.mark_on(st, closes, end, fx, fxmap=fxmap, strict_fx=daily_fx)
            if missing:
                pos = []
        # nav_rader: komplette loggrader til og med end, med posisjoner for identitetstest
        rows_out = []
        for r in complete(raw):
            if end and r["date"] > end:
                break
            if r["date"] < start:
                continue
            st = P.state(P.fills_to(trades, r["date"], start), corr) if _can_mark(trades) else {"cash": P._f(r.get("cash")) or 0, "open": {}}
            usd = P._f(r.get("usdnok"))
            _n, ppos, miss = P.mark_on(st, closes, r["date"], usd, fxmap=fxmap, strict_fx=daily_fx) if st.get("open") is not None and _can_mark(trades) else (P._f(r["nav"]), [], [])
            if miss:
                ppos = []
            # start-rad uten fyllinger: tom pos, cash/nav fra loggen
            if r["date"] == start and not ppos:
                ppos = []
                st = {"cash": P._f(r.get("cash")) or 0}
            rows_out.append({"dato": r["date"], "nav": P._f(r["nav"]), "cash": P._f(r.get("cash")), "pos": ppos})
        nav_rader[key] = rows_out
        siste[key] = pos
        books[key] = pack(s, last_nav, last_open if last_open is not None else (len(pos) if pos else None),
                          _fills(key, logs, start),
                          f"logs/portfolio_{key}_nav.csv (nav), _trades.csv (event=fill)",
                          style)
    hb = raws["hoy_risiko_v1"]
    # bench bare på rader med komplett nav (tom nav beholder gammel bench og skal ikke inn i serien)
    hb_ok = complete(hb)
    kb_ok = complete(raws["kontroll_tilfeldig_v1"])
    bi = _cut(_norm(hb_ok, "bench_index", start), end) if end else _norm(hb_ok, "bench_index", start)
    kb = _cut(_norm(kb_ok, "bench_index", start), end) if end else _norm(kb_ok, "bench_index", start)
    igaps = gaps_of([d for d, _, _ in bi])
    kgaps = gaps_of([d for d, _, _ in kb])
    idx = {"stil": "dot", "serie": [{"dato": d, "norm": v, "nav_kr": round(raw * 10_000, 2)} for d, v, raw in bi],   # Sammenligning i kr = bench_index × 10 000 fra samme dags rad
           "slutt_norm": bi[-1][1] if bi else None,
           "siden_start_pct": _change_pct(bi[-1][2], bi[0][2]) if bi else None,
           "storste_fall_pct": fall_of([raw for _, _, raw in bi], igaps), "hull": igaps,
           "fall_mangler": ", ".join(_dm(d) for d in igaps),
           "kilde": "bench_index i logs/portfolio_hoy_risiko_v1_nav.csv, renormalisert til 100 på 29.10",
           "kontroll_bench_index": [{"dato": d, "norm": v, "nav_kr": round(raw * 10_000, 2)} for d, v, raw in kb],
           "kontroll": {"siden_start_pct": pct_of_kr(float(Decimal(str(kb[-1][2])) * 10_000)) if kb else None,
                        "storste_fall_pct": fall_of([raw for _, _, raw in kb], kgaps), "hull": kgaps,
                        "fall_mangler": ", ".join(_dm(d) for d in kgaps)}}   # Indeks (Kontroll) i kr = Kontrolls egen bench_index × 10 000
    rr = raws["rules_v1"]
    rs = _cut(_norm(rr, "nav", start), end) if end else _norm(rr, "nav", start)
    rlast = next((r for r in reversed(rr) if P._f(r.get("nav")) is not None and (r.get("date") or "") <= (end or "9999")), rr[-1] if rr else None)
    rules = {"handler": _fills("rules_v1", logs, start), "verdi_kr": P._f(rlast["nav"]) if rlast else None,
             "apne": int(P._f(rlast.get("n_open")) or 0) if rlast else None,
             "siden_start_pct": _change_pct(rs[-1][2], rs[0][2]) if rs else None,
             "storste_fall_pct": max_fall([kr for _, _, kr in rs]) if rs else None, "kilde": "logs/portfolio_nav.csv (rules_v1)"}
    nd = bdays_between(date.fromisoformat(start), date.fromisoformat(end)) if end else None
    n_close = len({d for d in common if start <= d <= (end or "")}) if end else 0
    return {"start": start, "sluttkurs_per": end, "handelsdager": nd, "sluttkurser": n_close, "bøker": books, "indeks": idx, "rules_v1": rules,
            "nav_rader": nav_rader, "siste_merker": siste, "handelsdager_liste": tdays}


def trading_days(d0: str, d1: str) -> list[str]:
    """Hverdager d0…d1 der minst én av børsene (NYSE/Nasdaq, Oslo Børs) holdt åpent (hardkodet kalender, handelskalender.py)."""
    from . import handelskalender as HK
    x, out = date.fromisoformat(d0), []
    while x.isoformat() <= d1:
        if any(HK.open_day(ex, x.isoformat()) for ex in ("US", "OSLO")):
            out.append(x.isoformat())
        x += timedelta(days=1)
    return out


def _segments(series: list[dict], tdays: list[str] | None) -> list[list[dict]]:
    """Del serien i sammenhengende løp av åpne handelsdager. Et hull (åpen handelsdag uten punkt) avbryter linjen."""
    if not tdays:
        return [series] if series else []
    pos = {d: i for i, d in enumerate(tdays)}
    out, cur, prev = [], [], None
    for p in series:
        i = pos.get(p["dato"])
        if cur and prev is not None and i is not None and i != prev + 1:
            out.append(cur)
            cur = []
        cur.append(p)
        prev = i
    if cur:
        out.append(cur)
    return out


def _ticks(dates: list[str], k: int) -> list[str]:
    if len(dates) <= k:
        return dates
    return [dates[round(i * (len(dates) - 1) / (k - 1))] for i in range(k)]


IDX_LABEL = {"indeks": "Høy risiko indeks", "indeks_kontroll": "Kontroll indeks"}
IDX_INK = {"indeks": "#60a5fa", "indeks_kontroll": "#c084fc"}


def _idx_lines(pd_: dict) -> list:
    """To tynne prikkede indekslinjer, én per bok fra bokas egen bench_index (samme dags rad, × 10 000)."""
    out = []
    hr = [p for p in pd_["indeks"]["serie"] if p.get("nav_kr") is not None]
    if hr:
        out.append(("indeks", {"stil": "dot", "serie": hr}))
    kb = [p for p in pd_["indeks"].get("kontroll_bench_index", []) if p.get("nav_kr") is not None]
    if kb:
        out.append(("indeks_kontroll", {"stil": "dot", "serie": kb}))
    return out


def _is_idx(k: str) -> bool:
    return k in IDX_LABEL


def _line_ink(k: str, b: dict) -> str:
    return IDX_INK[k] if _is_idx(k) else PF_INK[b["stil"]]


def _line_name(k: str) -> str:
    return IDX_LABEL.get(k) or PF_LABEL.get(k, k)


def portfolio_svg(pd_: dict) -> str:
    lines = [(k, b) for k, b in pd_["bøker"].items() if b["serie"]] + _idx_lines(pd_)
    if not lines:
        return '<p class="pf6-miss">Ingen NAV-serie fra 29.10.</p>'
    dates = sorted({p["dato"] for _, b in lines for p in b["serie"]})
    d0, d1 = date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
    span = max(1, (d1 - d0).days)
    X = lambda d: 1000 * (date.fromisoformat(d) - d0).days / span
    kvals = [p["nav_kr"] for _, b in lines for p in b["serie"] if p.get("nav_kr") is not None] + [PF_BASE]
    ticks = kr_axis(min(kvals), max(kvals))
    stp = ticks[1] - ticks[0]
    lo, hi = ticks[0] - stp / 4, ticks[-1] + stp / 4
    Y = lambda v: 100 - 100 * (v - lo) / (hi - lo)
    inner = "".join(f'<line class="pf6-grid" x1="0" x2="1000" y1="{Y(g):.2f}" y2="{Y(g):.2f}" stroke="#2a3441" stroke-width="1" vector-effect="non-scaling-stroke"/>' for g in ticks)
    inner += (f'<line class="pf6-base" x1="0" x2="1000" y1="{Y(PF_BASE):.2f}" y2="{Y(PF_BASE):.2f}" stroke="#64748b" stroke-width="1" '
              'stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>')
    ends = []
    for k, b in lines:
        ser = [p for p in b["serie"] if p.get("nav_kr") is not None]      # tom NAV: ingen punkt (linjen brytes, aldri tegnet gjennom)
        for seg in _segments(ser, pd_.get("handelsdager_liste")):
            pts = " ".join(f'{X(p["dato"]):.1f},{Y(p["nav_kr"]):.2f}' for p in seg)
            inner += (f'<polyline class="pf6-l" data-k="{E(k)}" points="{pts}" stroke="{_line_ink(k, b)}" stroke-width="{1.5 if _is_idx(k) else 2.5}"'
                      f'{PF_DASH[b["stil"]]}{" stroke-opacity=\"0.6\"" if _is_idx(k) else ""} fill="none" vector-effect="non-scaling-stroke"/>')
        if ser:
            ends.append([Y(ser[-1]["nav_kr"]), k, ser[-1]["nav_kr"], _line_ink(k, b)])
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 10)
    labs = "".join(f'<span class="pf6-y" style="top:{Y(g):.2f}%">{kr_mill(g)}</span>' for g in ticks)
    def xtick(n, d, i, tot):
        first = " pf6-x-first" if i == 0 else ""
        return f'<span class="pf6-x pf6-x{n}{first}" style="left:{X(d) / 10:.2f}%">{_dm(d)}</span>'
    # aksemerker og pekerdata bare på datoer som er komplette for alle linjer (rader med tom NAV hoppes over)
    axis = [d for d in dates if all(any(p["dato"] == d for p in b["serie"]) for _, b in lines)] or dates
    t4, t6 = _ticks(axis, 4), _ticks(axis, 6)
    labs += "".join(xtick(4, d, i, 4) for i, d in enumerate(t4))
    labs += "".join(xtick(6, d, i, 6) for i, d in enumerate(t6))
    def end_lab(y, k, kr, stil):
        t, c = pct_signed(pct_of_kr(kr))
        return (f'<span class="pf6-end{" pf6-end-ix" if _is_idx(k) else ""}" style="top:{y:.1f}%" title="{E(_line_name(k))}">'
                f'<i class="pf6-dot" style="background:{stil}"></i><b class="{c}">{t}</b></span>')
    ends_html = "".join(end_lab(*e) for e in ends)
    def at(b, d, f):
        return next((p.get(f) for p in b["serie"] if p["dato"] == d), None)
    data = {"x": [X(d) / 10 for d in axis], "d": [_dm(d) for d in axis],
            "l": [{"k": k, "n": _line_name(k),
                   "kr": [at(b, d, "nav_kr") for d in axis],
                   "p": [pct_of_kr(at(b, d, "nav_kr")) for d in axis]} for k, b in lines]}
    svg = (f'<svg class="pf6-svg" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">{inner}</svg>')
    return (f'<div class="pf6-chart"><div class="pf6-plot" role="img" aria-label="Verdi i kr fra 29.10 (start 1 000 000 kr)" data-pf=\'{E(json.dumps(data, separators=(",", ":")))}\'>'
            f'{svg}{labs}<div class="pf6-vl" hidden></div><div class="pf6-box" hidden></div></div>'
            f'<div class="pf6-ends">{ends_html}</div></div>')


def _leg_sw(kind: str, ink: str | None = None) -> str:
    dash = {"solid": "", "dash": ' stroke-dasharray="7 5"', "dot": ' stroke-dasharray="1.5 4"'}[kind]
    ink = ink or PF_INK[kind]
    w = 1.5 if ink and kind == "dot" else 2.5
    cls = "dot pf6-sw-ix" if kind == "dot" else kind
    return (f'<svg class="pf6-sw pf6-sw-{cls}" width="24" height="8" aria-hidden="true" overflow="hidden">'
            f'<line x1="2" y1="4" x2="22" y2="4" stroke="{ink}" stroke-width="{w}"{" stroke-opacity=\"0.6\"" if kind == "dot" else ""}{dash}/></svg>')


def _navn_html(key: str) -> str:
    """Fullt navn som standard (1280); kortform med fullt navn i title vises bare ved 390."""
    full, short = E(PF_LABEL[key]), E(PF_SHORT[key])
    if full == short:
        return full
    return (f'<span class="pf6-ln-full">{full}</span>'
            f'<span class="pf6-ln-short" title="{full}">{short}</span>')


def pf_legend(pd_: dict | None = None) -> str:
    """Forklaringsrad over grafen: «● Høy risiko +1,2 %» (% fra samme NAV-rad som grafen, sist komplette dato), pluss de to indekslinjene."""
    items = [("hoy_risiko_v1", "solid", pd_["bøker"].get("hoy_risiko_v1") if pd_ else None, PF_LABEL["hoy_risiko_v1"], None),
             ("kontroll_tilfeldig_v1", "dash", pd_["bøker"].get("kontroll_tilfeldig_v1") if pd_ else None, PF_LABEL["kontroll_tilfeldig_v1"], None)]
    for k, b in (_idx_lines(pd_) if pd_ else [("indeks", {}), ("indeks_kontroll", {})]):
        items.append((k, "dot", b, IDX_LABEL[k], IDX_INK[k]))

    def pct_html(b):
        ser = [p for p in (b or {}).get("serie", []) if p.get("nav_kr") is not None]
        if not ser:
            return ""
        t, c = pct_signed(pct_of_kr(ser[-1]["nav_kr"]))
        return f' <b class="pf6-lp {c}">{t}</b>'
    books_li, idx_li = [], []
    for n, k, b, lab, ink in items:
        col = ink or PF_INK[k]
        (idx_li if ink else books_li).append(f'<li style="--c:{col}">{_leg_sw(k, ink)}<span>{E(lab)}</span>{pct_html(b)}</li>')
    return (f'<div class="pf6-legw"><ul class="pf6-leg pf6-leg-b" aria-label="Forklaring porteføljer">{"".join(books_li)}</ul>'
            f'<ul class="pf6-leg pf6-leg-i" aria-label="Forklaring indekser">{"".join(idx_li)}</ul></div>')


def portfolio_html(pd_: dict, kjort: str, links: dict | None = None) -> str:
    """links = {bok: detaljside} (portfolio_detail.write); bare sider som finnes lenkes."""
    def pc(v, col=True):
        t, c = pct_signed(v)
        return f'<span class="{c}">{t}</span>' if col else t

    def fall_td(fall, mangler):
        if mangler and fall is None:
            return f'<td title="Mangler sluttkurs {E(mangler)}">–</td>'
        return f'<td>{pc(fall)}</td>'

    def row(key, verdi, siden, fall, apne, handler, extra_cls="", mangler=""):
        lab, tech = PF_LABEL[key], PF_TECH[key]
        ap = "–" if apne is None else apne
        title = E(tech) + ("" if apne is None else f" · Åpne: {apne}")
        if key == "rules_v1" and not handler:
            h = ('<span class="pf6-ln-full">0 handler ennå</span>'
                 '<span class="pf6-ln-short" title="0 handler ennå">0</span>')
        else:
            h = handler if handler is not None else "–"
        v = "–" if verdi is None else _kr(verdi)
        vt = f' title="{_kr(verdi)}"' if verdi is not None else ""
        navn = f'<a class="pf6-dl" href="{E(links[key])}">{E(lab)} ›</a>' if (links or {}).get(key) else _navn_html(key) if key == "indeks" else E(lab)
        return (f'<tr class="{extra_cls}" title="{title}"><td title="{E(tech)}">{navn}</td><td{vt}>{v}</td>'
                f'<td>{pc(siden)}</td>{fall_td(fall, mangler)}<td class="pf6-ap">{ap}</td><td>{h}</td></tr>')

    rows = []
    for k, b in pd_["bøker"].items():
        rows.append(row(k, b["verdi_kr"], b["siden_start_pct"], b["storste_fall_pct"], b["apne"], b["handler"], mangler=b.get("fall_mangler", "")))
    ix = pd_["indeks"]
    # 14.12: to indeksrader, én per bok fra bokas egen bench_index (samme tekst som legenden)
    kx = ix.get("kontroll")

    def irow(label, siden, fall, mangler, tech):
        return (f'<tr class="pf6-ix" title="{E(tech)}"><td title="{E(tech)}">{E(label)}</td><td>–</td>'
                f'<td>{pc(siden)}</td>{fall_td(fall, mangler)}<td class="pf6-ap">–</td><td>–</td></tr>')
    rows.append(irow(IDX_LABEL["indeks"], ix["siden_start_pct"], ix["storste_fall_pct"], ix.get("fall_mangler", ""), "bench_index hoy_risiko_v1"))
    if kx is not None:
        rows.append(irow(IDX_LABEL["indeks_kontroll"], kx["siden_start_pct"], kx["storste_fall_pct"], kx.get("fall_mangler", ""), "bench_index kontroll_tilfeldig_v1"))
    r = pd_["rules_v1"]
    rows.append(row("rules_v1", r["verdi_kr"], r["siden_start_pct"], r["storste_fall_pct"], r["apne"], r["handler"]))
    note = PF_NOTE.format(nd=pd_["handelsdager"] if pd_["handelsdager"] is not None else "~30",
                          per=_dm(pd_["sluttkurs_per"]), kj=E(kjort))
    nd_txt = f'{pd_["handelsdager"] if pd_["handelsdager"] is not None else "~30"} handelsdager'
    nd_tip = f'{_dm(pd_["start"])}–{_dm(pd_["sluttkurs_per"])}, {pd_.get("sluttkurser", "")} sluttkurser inkl. startdag'
    note_html = E(note).replace(nd_txt, f'<span class="pf6-nd" title="{E(nd_tip)}">{nd_txt}</span>', 1)   # datoene og antallet fra dataene
    rules_note = f'Signal-boka: {r["handler"]} handler siden {_dm(pd_["start"])}'
    return (f'<section class="pf6" aria-label="Signal-boka"><h1>Signal-boka</h1>'
            f'<figure class="pf6-fig">{pf_legend(pd_)}{portfolio_svg(pd_)}</figure>'
            f'<p class="pf6-note">{note_html}</p><p class="pf6-note pf6-rn">{E(rules_note)}</p>'
            '<div class="pf6-tw"><table class="pf6-t"><thead><tr><th>Portefølje</th><th>Verdi</th><th>Siden start</th>'
            f'<th>Største fall</th><th class="pf6-ap">Åpne</th><th>Handler</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>')


PF_JS = r"""<script>(()=>{const p=document.querySelector('.pf6-plot');if(!p)return;let D;try{D=JSON.parse(p.dataset.pf)}catch(e){return}
const vl=p.querySelector('.pf6-vl'),bx=p.querySelector('.pf6-box');const pc=v=>{if(v==null)return'–';const r=Math.sign(v)*Math.round(Math.abs(v)*10)/10;return r===0?'0,0\u00a0%':(r>0?'+':'\u2212')+Math.abs(r).toFixed(1).replace('.',',')+'\u00a0%'};
const kr=v=>v==null?'':Math.round(v).toLocaleString('nb-NO')+' kr';
function show(cx){const r=p.getBoundingClientRect();const x=100*(cx-r.left)/r.width;let i=0,b=1e9;D.x.forEach((v,j)=>{const d=Math.abs(v-x);if(d<b){b=d;i=j}});
vl.hidden=false;vl.style.left=D.x[i]+'%';bx.hidden=false;bx.innerHTML='<b>'+D.d[i]+'</b>'+D.l.map(l=>'<span>'+(l.n||l.k)+': '+(l.kr[i]==null?'–':kr(l.kr[i])+' ('+pc(l.p[i])+')')+'</span>').join('');
bx.style.left=(D.x[i]>55?'auto':'calc('+D.x[i]+'% + 8px)');bx.style.right=(D.x[i]>55?'calc('+(100-D.x[i])+'% + 8px)':'auto')}
p.addEventListener('pointermove',e=>{if(e.pointerType==='mouse')show(e.clientX)});p.addEventListener('click',e=>show(e.clientX));
p.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse'){vl.hidden=true;bx.hidden=true}});
const hide=()=>{vl.hidden=true;bx.hidden=true};
document.addEventListener('click',e=>{if(!e.target.closest||!e.target.closest('.pf6-plot'))hide()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')hide()})})();</script>"""


# ---------------------------------------------------------------- D: ut-brikker og «Gått ut siste 30 d»
def chip_text(row: dict | None) -> str:
    """UxBot 06.12: andre linje på ut-brikken. Andre koder: dagens godkjente tekst (ov_changes.reason_text)."""
    from .ov_changes import reason_text
    if not row:
        return ""
    c = (row.get("code") or "").strip()
    o, n = _f(row.get("old_score")), _f(row.get("new_score"))
    if c == "out_of_top60" and o is not None and n is not None:
        return "skjøvet ut av andre" if n >= o else "lavere poeng"
    if c == "below_threshold":
        return "signal borte"
    return reason_text(row)


HORIZON = 20


def exits_30d(today: str, path: Path | None = None) -> list[dict]:
    t = date.fromisoformat(today)
    out = []
    for r in _read(path or EXITS):
        try:
            d = date.fromisoformat(r["date"])
        except (KeyError, ValueError):
            continue
        if t - timedelta(days=30) < d <= t:
            close = add_bdays(d, HORIZON, r.get("ticker") or "")
            out.append({"dato": r["date"], "ticker": r["ticker"], "kode": r.get("code") or "", "arsak": chip_text(r) or "grunn ikke logget",
                        "horisont_lukket": close.isoformat(), "venter": close > t})
    out.sort(key=lambda x: (x["dato"], x["ticker"]), reverse=True)
    return out


def exits_html(rows: list[dict], today: str, pages: set | None = None, fe_map: dict | None = None) -> str:
    import re as _re

    def tk(t):
        if pages is None or t in pages:
            return f'<a href="ticker/{E(_re.sub(r"[^A-Za-z0-9_-]", "_", t))}.html">{E(t)}</a>'
        return E(t)
    from . import first_entry as FE
    _fe = fe_map if fe_map is not None else FE.compute_all()
    body = "".join(f'<tr><td>{tk(r["ticker"])}</td><td>{E(r["arsak"])}</td><td>{_dm(r["dato"])}</td>'
                   f'{FE.cell_html(_fe.get(r["ticker"]), mode="tickere")}'
                   f'<td class="go-k">{("venter til " + _dm(r["horisont_lukket"])) if r["venter"] else "–"}</td></tr>' for r in rows)
    return (f'<section class="go6"><h1>Gått ut siste 30 d</h1><p class="go6-n">Fra logs/list_exits.csv, {len(rows)} utganger til og med {_dm(today)}. '
            f'Kurs vises først når 20-dagershorisonten er lukket (20 handelsdager etter utgang).</p>'
            '<div class="go6-tw"><table class="go6-t"><thead><tr><th>Ticker</th><th>Årsak</th><th>Dato</th><th class="num">Siden 1. opptak</th><th>Kurs</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div><p class="fe-note">{E(FE.FOOTNOTE)}</p></section>')


EXITS_LINK = '<a class="chg-out" href="gatt-ut.html">Gått ut siste 30 d ›</a>'
PF_LINK = '<a class="pf6-link" href="portefolje.html">Papirporteføljer ›</a>'

CSS = f"""
/* UxBot 06.12 (B): temagrafer */
.tgt-wrap{{margin:0 0 16px}}.tgt-t{{font-size:15px;line-height:20px;margin:0 0 8px}}
.tgt-grid{{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}}
.tgt{{margin:0;border:1px solid #3b4757;border-radius:8px;padding:6px 8px;background:#111821;min-width:0}}
h3.tgt-h,.tgt-h{{margin:0 0 4px;font-size:16px!important;line-height:20px!important;font-weight:600;color:#cbd5e1;white-space:normal;overflow:hidden;text-overflow:clip;max-height:40px;hyphens:none;-webkit-hyphens:none;overflow-wrap:normal;word-break:normal}}
.tgt-plot{{position:relative;height:64px;margin-right:44px}}.tgt-svg{{position:absolute;inset:0;width:100%;height:100%;overflow:visible}}
.tgt-v{{position:absolute;right:-44px;top:50%;transform:translateY(-50%);font-size:12px;line-height:16px;color:{GREY}}}
.tgt-note,.tgt-miss{{margin:4px 0 0;font-size:12px;line-height:16px;color:{GREY}}}
@media(min-width:769px){{.tgt-grid{{grid-template-columns:repeat(3,minmax(0,1fr))}}.tgt-plot{{height:96px}}}}
/* UxBot 06.12 (C): papirporteføljer */
a.pf6-link,a.chg-out{{display:flex;align-items:center;min-height:44px;box-sizing:border-box;padding:0 12px;font-size:14px;line-height:20px;color:#cbd5e1;text-decoration:none;border:1px solid #3b4757;border-radius:6px;background:#111821;margin:8px 0}}
a.chg-out{{margin:-4px 0 8px}}
.pf6{{max-width:840px}}.pf6-fig{{margin:8px 0 0;max-width:840px}}
.pf6-leg,.pf6-leg li{{list-style:none;list-style-type:none}}
.pf6-leg li::marker{{content:none;display:none}}
.pf6-leg{{display:flex;flex-wrap:wrap;gap:4px 16px;margin:0 0 8px;padding:0;font-size:13px;line-height:18px;color:#cbd5e1}}
.pf6-leg li{{display:flex;align-items:center;gap:8px;min-height:32px;white-space:nowrap;hyphens:none;-webkit-hyphens:none}}.pf6-ln-short{{display:none}}
.pf6-sw{{display:block;flex:0 0 24px;overflow:hidden}}
polyline.pf6-l,.pf6-grid,.pf6-sw line{{stroke-linecap:butt;stroke-linejoin:miter}}
.pf6-chart{{display:flex;align-items:stretch;min-width:0}}
.pf6-plot{{position:relative;height:200px;margin:0 0 18px 56px;flex:1 1 auto;min-width:0;touch-action:pan-y;cursor:crosshair}}
.pf6-svg{{position:absolute;inset:0;width:100%;height:100%;overflow:hidden}}
.pf6-y{{position:absolute;left:-56px;width:50px;text-align:right;transform:translateY(-50%);font-size:12px;line-height:14px;color:{GREY};white-space:nowrap}}
.pf6-x{{position:absolute;top:calc(100% + 3px);transform:translateX(-50%);font-size:12px;line-height:14px;color:{GREY};white-space:nowrap}}
.pf6-x-first{{transform:none;left:16px!important}}   /* første merke minst 16 px fra kanten */
.pf6-x6{{display:none}}
.pf6-ends{{display:none}}
.pf6-end{{position:absolute;left:0;transform:translateY(-50%);display:flex;align-items:center;white-space:nowrap}}.pf6-end b{{font-size:13px;line-height:18px;font-weight:700}}.pf6-end.pf6-end-ix b{{font-size:12px;font-weight:400}}
.pf6-legw{{display:flex;flex-wrap:wrap;gap:0 16px}}
.pf6-dot{{display:inline-block;flex:0 0 8px;width:8px;height:8px;border-radius:50%;margin-right:6px}}.pf6-leg li::before{{content:'';flex:0 0 8px;width:8px;height:8px;border-radius:50%;background:var(--c)}}
.pf6-lp{{font-size:13px;line-height:18px;font-weight:700}}
.pf6-dl{{display:inline-flex;align-items:center}}@media(max-width:768px){{.pf6-dl{{min-height:44px;min-width:44px}}.pf6-t tr:has(.pf6-dl) td{{vertical-align:middle}}}}.pf6-t td[title^="Mangler"]{{color:#94a3b8}}.pf6-up{{color:#4ade80}}.pf6-dn{{color:#f87171}}.pf6-z{{color:#94a3b8}}
.pf6-vl{{position:absolute;top:0;bottom:0;width:0;border-left:1px solid {GREY};pointer-events:none}}
.pf6-box{{position:absolute;top:4px;z-index:2;flex-direction:column;gap:2px;padding:6px 8px;border:1px solid #3b4757;border-radius:6px;background:#1c2430;font-size:12px;line-height:16px;color:#e6edf3;white-space:nowrap}}
.pf6-box:not([hidden]){{display:flex}}
.pf6-box[hidden]{{display:none!important}}
.pf6-note{{margin:4px 0 0;font-size:13px;line-height:18px;color:#94a3b8;max-width:840px}}
.pf6-tw{{overflow-x:auto;max-width:840px;margin-top:8px}}.pf6-t{{width:100%;border-collapse:collapse;font-size:13px}}
.pf6-t th,.pf6-t td{{min-height:44px;height:auto;box-sizing:border-box;padding:4px 6px;text-align:right;white-space:nowrap;border-bottom:1px solid #2a3441}}
.pf6-t th:first-child,.pf6-t td:first-child{{text-align:left;white-space:normal;hyphens:none;-webkit-hyphens:none;overflow-wrap:normal;word-break:normal;line-height:16px;max-height:32px;text-overflow:clip}}
@media(max-width:768px){{.pf6-plot{{margin-right:16px}}.pf6-t{{font-size:12px}}.pf6-t th,.pf6-t td{{padding:4px 3px;white-space:normal;line-height:16px;hyphens:none;-webkit-hyphens:none;overflow-wrap:normal;word-break:normal}}.pf6-tw{{margin-left:-16px;margin-right:-16px;width:calc(100% + 32px);max-width:none;overflow-x:hidden}}.pf6-t{{table-layout:fixed;width:100%}}.pf6-t th.pf6-ap,.pf6-t td.pf6-ap{{width:0;padding:0;border:0}}.pf6-t th:first-child,.pf6-t td:first-child{{width:170px;max-width:170px;overflow:visible;text-overflow:clip}}.pf6-t th:nth-child(2),.pf6-t td:nth-child(2){{width:76px;white-space:nowrap}}.pf6-t th:nth-child(3),.pf6-t td:nth-child(3){{width:43px}}.pf6-t th:nth-child(4),.pf6-t td:nth-child(4){{width:48px}}.pf6-t th:last-child,.pf6-t td:last-child{{width:53px;white-space:normal}}.pf6-t th:first-child,.pf6-t td:first-child{{padding-left:16px}}.pf6-t th:last-child,.pf6-t td:last-child{{padding-right:16px}}   /* 14.12: tabellen går kant i kant ved 390, teksten minst 16 px fra kanten */
.pf6-t th.pf6-ap,.pf6-t th:nth-child(5),.pf6-t td.pf6-ap{{display:none}}
.pf6-ln-full{{display:none}}.pf6-ln-short{{display:inline}}.pf6-leg{{gap:0 12px;flex-wrap:wrap}}.pf6-leg li{{gap:4px;min-height:20px;height:20px}}
.pf6-legw{{display:block}}.pf6-leg-i{{margin-top:0}}.pf6-leg-i{{gap:0 6px}}.pf6-leg-i li{{gap:3px}}.pf6-leg-i .pf6-sw{{flex-basis:18px;width:18px}}
body.pg-other .tb-h a{{display:inline-flex;align-items:center;min-height:44px;box-sizing:border-box;padding:0 8px}}
.pf-h1 a[href="#regler"],footer a[href*="treffrate"]{{display:inline-flex;align-items:center;min-height:44px;box-sizing:border-box;padding:0 8px}}
}}
@media(min-width:769px){{.pf6-plot{{height:320px;margin-left:72px}}.pf6-legw .pf6-leg li{{min-height:32px}}.pf6-y{{left:-72px;width:66px}}.pf6-lp{{display:none}}.pf6-x4{{display:none}}.pf6-x6{{display:block}}
.pf6-ends{{display:block;position:relative;flex:0 0 118px;margin-left:14px;margin-bottom:18px}}  /* navn utenfor plottet, ≥ 14 px */
.tb-h a[href^="#regler"],footer a[href*="treffrate"]{{display:inline-flex;align-items:center;min-height:24px;box-sizing:border-box;padding:3px 8px;margin-top:-3px;margin-bottom:-3px}}
}}
.tb-k .s{{font-size:12px!important;line-height:16px!important}}   /* portefolje.html: ingen tekst under 12 px */
/* UxBot 06.12 (D): ut-brikker og Gått ut-lista */
.ov-chg .chg-why{{font-size:12px!important;line-height:16px!important}}
.go6-n{{font-size:13px;line-height:18px;color:#94a3b8}}.go6-t{{width:100%;border-collapse:collapse;font-size:14px}}
.go6-t th,.go6-t td{{height:44px;box-sizing:border-box;padding:0 6px;text-align:left;vertical-align:middle;border-bottom:1px solid #2a3441}}
.go6-t td a{{display:inline-flex;align-items:center;min-height:44px}}.go6-t .go-k{{color:#94a3b8;white-space:nowrap}}
"""
