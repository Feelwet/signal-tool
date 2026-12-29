"""«Signal-boka»: papirkonto etter fryste regler (portfolio_rules.py).

Logg (append-only, rules_version på hver rad):
  logs/portfolio_trades.csv – event=order skrives når signalet kommer (uten kurs); event=fill legges til ved neste
                              kjøring med sluttkursen dagen etter; event=cancel hvis ordren aldri får kurs.
  logs/portfolio_nav.csv    – én rad per kjøring: kontoverdi, kontanter, referanseindeks (OSEBX/S&P 500 vektet etter beholdning).
All tilstand rekonstrueres fra loggene. Avkastning vises ikke før 30 lukkede handler."""
from __future__ import annotations

import csv, json, logging
from datetime import date
from pathlib import Path

import numpy as np

from .config import LOGS
from .portfolio_rules import RULES, RULES_VERSION

log = logging.getLogger(__name__)
TRADES = LOGS / "portfolio_trades.csv"
NAV = LOGS / "portfolio_nav.csv"
NAV_FLAGS = LOGS / "portfolio_nav_flags.csv"
FLAG_COLS = ["date", "book", "kind", "tickers", "n_open", "nav_v0"]
T_COLS = ["rules_version", "event", "order_id", "run_date", "signal_date", "ticker", "side", "reason", "price_date", "price",
          "currency", "fx", "shares", "nok_value", "cost_nok", "fx_effect_nok", "pnl_nok"]
N_COLS = ["rules_version", "date", "nav", "nav_v0", "cash", "n_open", "usdnok", "osebx", "spx", "w_ose", "w_us", "bench_index",
          "usdnok_v0", "kilde", "fx_kilde"]
# usdnok = Norges Banks offisielle USD/NOK for raddatoen (logs/portfolio_fx_norgesbank.csv); fx_kilde = norges_bank, eller fx_forrige når
# Norges Bank ikke publiserte for datoen (forrige publiserte kurs). usdnok_v0 = kjøretidskursen som sto der før 07.12.
# kilde = «utledet» for dager uten kjøring.


def is_us(t: str) -> bool:
    return "." not in t and not t.startswith("^") and "=" not in t


# AnalBot 02.11: handelsvaluta etter børssuffiks. Før 02.11 ble alt som ikke var USD regnet som NOK (NKT.CO er i DKK).
CCY_SUFFIX = {".CO": "DKK", ".ST": "SEK", ".HE": "EUR"}
FX_TICKERS = {"DKK": "DKKNOK=X", "SEK": "SEKNOK=X", "EUR": "EURNOK=X"}


def ccy(t: str) -> str:
    if is_us(t):
        return "USD"
    for suf, c in CCY_SUFFIX.items():
        if t.endswith(suf):
            return c
    return "NOK"


def _rate(cur: str, usdnok, fx: dict | None):
    """NOK per enhet valuta. None = ukjent (ingen fylling; verdi 0 og logget)."""
    if cur == "NOK":
        return 1.0
    if cur == "USD":
        return usdnok or None
    return (fx or {}).get(cur) or None


CORR = LOGS / "portfolio_corrections.csv"
NAV_V0_UNTIL = "2026-12-08"   # rader fra og med denne datoen får ikke nav_v0


# AnalBot 07.12 (variant A): fylldato for en ordre = første åpne børsdag (tickerens børs) etter ordrens price_date
# (sluttkursen ordren ble lagt på). En NAV-rad er «endelig» bare når alle ordrer med fylldato til og med raddatoen er fylt
# (eller kansellert). Ellers er raden ventende og kan fylles/regnes på nytt ved neste kjøring.
def next_open_day(ex: str | None, d: str) -> str:
    from datetime import date as _date, timedelta as _td
    from . import handelskalender as HK
    x = _date.fromisoformat(str(d)[:10]) + _td(days=1)
    while not HK.open_day(ex, x.isoformat()):
        x += _td(days=1)
    return x.isoformat()


def order_fill_date(o: dict) -> str:
    """Planlagt fylldato for en ordrerad (event=order)."""
    base = o.get("price_date") or o.get("signal_date") or o.get("run_date") or ""
    return next_open_day(exchange_of(o.get("ticker", "")), base) if base else ""


def exchange_of(t: str) -> str | None:
    from . import handelskalender as HK
    return HK.exchange(t)


def unfilled_orders(trades: list[dict]) -> list[dict]:
    """Ordrerader uten fill/cancel."""
    done = {r.get("order_id") for r in trades if r.get("event") in ("fill", "cancel")}
    return [r for r in trades if r.get("event") == "order" and r.get("order_id") not in done]


def due_unfilled(trades: list[dict], D: str, closes: dict | None = None) -> list[dict]:
    """Ufylte ordrer med fylldato til og med D.
    Med `closes` (close_map) utelates KJØPSordrer uten noen sluttkurs nyere enn ordrens kursdato i loggene: tickeren er ute av snapshotet
    (f.eks. rødt flagg), motoren har ingen kurs og kansellerer ordren etter order_expiry_runs («ingen kurs», regelen er uendret).
    Salgsordrer utelates aldri (salg kanselleres ikke)."""
    out = [o for o in unfilled_orders(trades) if (order_fill_date(o) or "9999") <= D]
    if closes is not None:
        out = [o for o in out if o.get("side") != "buy"
               or any(d > (o.get("price_date") or "") for d in (closes.get(o["ticker"]) or {}))]
    return out


def pending_nav_dates(nav_rows: list[dict], trades: list[dict], as_of: str | None = None) -> set[str]:
    """Raddatoer som er ventende: tom nav, (nytt format) manglende kurs/bench, eller ufylt ordre med fylldato <= raddato."""
    out = set()
    for r in nav_rows:
        D = r.get("date") or ""
        if not D or (as_of and D > as_of):
            continue
        if not complete_row(r) or due_unfilled(trades, D):
            out.add(D)
    return out


K_COLS = ["date", "book_id", "order_id", "event", "ticker", "kind", "logged", "corrected", "fx", "fx_date", "note"]


def load_corrections(path: Path = CORR) -> dict:
    """{(book_id, order_id, event): {felt: korrigert verdi}} for kind=valuta. Handelsradene endres aldri; korreksjonene legges på."""
    out = {}
    for r in _read(path):
        if r.get("kind") == "valuta" and r.get("corrected"):
            try:
                out[(r["book_id"], r["order_id"], r["event"])] = json.loads(r["corrected"])
            except ValueError:
                pass
    return out


def _read(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="") as f:
        return list(csv.DictReader(f))


def _append(p: Path, cols: list[str], rows: list[dict]) -> None:
    """Bare tillegg – eksisterende rader røres aldri."""
    if not rows:
        return
    new = not p.exists() or p.stat().st_size == 0
    with p.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")   # kolonner som ikke står i filens header (fx_kilde i gamle filer) droppes
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def complete_row(r: dict) -> bool:
    """Komplett rad = nav utfylt. I filer med fx_kilde-kolonnen (fra 07.12) kreves også sluttkurs for begge indeksene, bench_index og
    Norges Bank-kurs: en rad der noe av dette mangler (ventende sluttkurs/kurs) er ikke komplett og vises aldri."""
    if _f(r.get("nav")) is None:
        return False
    if "fx_kilde" in r:
        return all(_f(r.get(k)) is not None for k in ("usdnok", "osebx", "spx", "bench_index"))
    return True


def last_complete(navs: list[dict]) -> dict | None:
    """Siste komplette rad (tom nav, eller i nytt format manglende sluttkurs/Norges Bank-kurs = ufullstendig merking)."""
    return next((r for r in reversed(navs) if complete_row(r)), None)


def state(trades: list[dict], corr: dict | None = None) -> dict:
    """Kontanter, åpne posisjoner, ventende ordre og lukkede handler fra loggen. `corr` = korreksjoner (load_corrections)."""
    from .portfolio_books import exit_reason
    cash, opn, pend, closed = RULES["start_nok"], {}, {}, []
    for r in trades:
        k = corr.get((r.get("rules_version"), r.get("order_id"), r.get("event"))) if corr else None
        if k:
            r = {**r, **{f: str(v) for f, v in k.items()}}
        ev, oid, t = r["event"], r["order_id"], r["ticker"]
        if ev == "order":
            pend[oid] = r
        elif ev == "cancel":
            pend.pop(oid, None)
        elif ev == "fill":
            pend.pop(oid, None)
            v, c = _f(r["nok_value"]) or 0.0, _f(r["cost_nok"]) or 0.0
            if r["side"] == "buy":
                cash -= v + c
                opn[t] = {"ticker": t, "shares": _f(r["shares"]), "price": _f(r["price"]), "fx": _f(r["fx"]) or 1.0,
                          "nok_cost": v + c, "date": r["price_date"], "currency": r["currency"]}
            else:
                cash += v - c
                p = opn.pop(t, None)
                closed.append({"ticker": t, "pnl_nok": _f(r["pnl_nok"]), "fx_effect_nok": _f(r["fx_effect_nok"]),
                               "entry": p["date"] if p else None, "exit": r["price_date"], "reason": r["reason"],
                               "exit_reason": exit_reason(r["reason"], r.get("exit_reason"))})
    return {"cash": cash, "open": opn, "pending": pend, "closed": closed}


NB_FILL_FROM = "2026-12-04"   # AnalBot-FLAG 14.12: USD-fyll fra og med denne kursdatoen bruker Norges Banks kurs for price_date


def nb_bank_day(d: str) -> bool:
    """Norsk bankdag: hverdag som ikke er norsk helligdag, og ikke julaften (Norges Bank publiserer ikke valutakurser på julaften).
    Påske: skjærtorsdag, langfredag, 2. påskedag; Kristi himmelfartsdag (+39) og 2. pinsedag (+50)."""
    from datetime import date, timedelta
    x = date.fromisoformat(d)
    if x.weekday() >= 5 or (x.month, x.day) in ((1, 1), (5, 1), (5, 17), (12, 24), (12, 25), (12, 26)):
        return False
    y = x.year                                   # påskedag (anonym gregoriansk algoritme)
    a, b, c = y % 19, y // 100, y % 100
    dd, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - dd - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    easter = date(y, month, day)
    return x not in {easter + timedelta(days=n) for n in (-3, -2, 1, 39, 50)}


def fill_fx(cur: str, pdt: str | None, usdnok, fx: dict | None, nb: dict | None):
    """Kurs et fyll regnes i. USD: Norges Banks USD/NOK for fyllets price_date. `nb` = None: gammel regel (kjøretidskursen; kall uten `hist`,
    eldre tester). `nb` satt men uten kurs for datoen: norsk helligdag/dag uten NB-kurs (price_date ikke norsk bankdag, eller datoen ligger før en
    senere publisert kurs) -> NBs siste publiserte kurs før price_date (fx_forrige). Er price_date en vanlig bankdag og kursen bare ikke publisert
    ennå: None = fyllet venter, aldri kjøretidskursen. Andre valutaer: kjøretidskursen som før."""
    return fill_fx_source(cur, pdt, usdnok, fx, nb)[0]


def fill_fx_source(cur: str, pdt: str | None, usdnok, fx: dict | None, nb: dict | None) -> tuple:
    """(kurs, fx_kilde). fx_kilde for USD-fyll med NB: «NB» eller «NB_forrige:<dato>»; ellers «»."""
    if cur == "USD" and nb is not None:
        if not pdt:
            return None, ""
        if pdt in nb:
            return nb[pdt], "NB"
        prev = [d for d in nb if d < pdt]
        if prev and (not nb_bank_day(pdt) or pdt < max(nb)):
            return nb[max(prev)], f"NB_forrige:{max(prev)}"
        return None, ""
    return _rate(cur, usdnok, fx), ""


FXK_COL = "fx_kilde"          # ny kolonne i trades (AnalBot 14.12): USD-fyll fra 04.12 = NB eller NB_forrige:<dato>; ellers tom
FXK_FROM = NB_FILL_FROM


def trades_cols(path: Path, cols: list[str]) -> list[str]:
    """Kolonnene en trades-fil skrives med: filens egen header (linjeskift og rekkefølge bevart), ellers `cols` + fx_kilde for nye filer."""
    path = Path(path)
    if path.exists() and path.stat().st_size:
        head = path.open(newline="").readline().rstrip("\r\n").split(",")
        return head if head and head[0] else list(cols)
    return list(cols) + ([FXK_COL] if FXK_COL not in cols else [])


def _cost_rate(illiquid: bool) -> float:
    return RULES["cost_each_way_illiquid"] if illiquid else RULES["cost_each_way"]


def _px(e: dict | None):
    st = (e or {}).get("stats") or {}
    return _f(st.get("close")), st.get("last_date")


# AnalBot 02.11 (alle bøker): sluttkurs hentes for alle åpne posisjoner, også de som har falt ut av lista. Verdsetting til innkurs
# er ikke lov. Mangler kurs: siste markedskurs fra closes-loggen (aldri innkursen); finnes ingen, teller posisjonen 0 og dagen
# logges i price_missing. Posisjonen merkes «uten kurs» og selges første dag det finnes kurs, til den kursen. Salg kanselleres aldri.
CLOSES = LOGS / "portfolio_closes.csv"
C_COLS = ["date", "ticker", "close", "price_date", "source"]
MISSING = LOGS / "portfolio_price_missing.csv"
M_COLS = ["date", "book_id", "ticker", "status", "valued_at", "valued_from"]
NO_PRICE = "uten kurs"


def last_closes(path: Path = CLOSES) -> dict:
    """Siste loggede markedskurs per ticker: {ticker: (close, price_date)}. Bare markedskurser, aldri fill-/innkurs."""
    out = {}
    for r in sorted(_read(path), key=lambda r: (r["price_date"] or "", r["date"] or "")):
        c = _f(r["close"])
        if c:
            out[r["ticker"]] = (c, r["price_date"])
    return out


BACKFILL = "portfolio_closes_backfill.csv"
BF_COLS = ["date", "ticker", "close", "price_date", "source", "ref_date", "replaces"]
REPLACE_SRC = "yahoo_close_0712"   # erstatter en intradag-/øyeblikkskurs i closes-loggen (originalen står uendret + i logs/archive); `replaces` = gammel kurs
FX_SYM = "NOK=X"          # Yahoo-FX: bare historikk fra forrige runde (backfill-filen); brukes ikke lenger til NAV
FX_FILE = "portfolio_fx_norgesbank.csv"
FX_COLS = ["date", "usdnok", "source", "series", "fetched"]
# Hverdager uten kjøring (nattkjøringen feilet; se avviksloggen). NAV utledes for dem fra fyllingene (price_date) og sluttkurser:
# kilde=utledet i NAV-loggene (hoy_risiko_v1 og kontroll_tilfeldig_v1). Ingen signaler, ordre eller fyllinger fylles inn.
DERIVE_DAYS = ("2026-11-12", "2026-11-13", "2026-11-16", "2026-11-19", "2026-11-20")


def close_map(path: Path = CLOSES, by: dict | None = None, backfill: bool = True) -> dict:
    """ticker -> price_date -> sluttkurs. Bare rader med price_date; ingen framskriving av gammel kurs.
    Valgfri `by` (snapshot) legger til close der stats.last_date er satt.
    Backfill (logs/portfolio_closes_backfill.csv ved siden av closes-filen) fyller bare hull: eksisterende rader vinner."""
    out = {}
    for r in _read(path):
        c, tk, d = _f(r.get("close")), r.get("ticker"), r.get("price_date")
        if c and tk and d:
            out.setdefault(tk, {})[d] = c
    for tk, e in (by or {}).items():
        px, pdt = _px(e)
        if px and pdt:
            out.setdefault(tk, {})[pdt] = px
    bf = Path(path).parent / BACKFILL
    if backfill and bf.exists():
        for r in _read(bf):
            c, tk, d = _f(r.get("close")), r.get("ticker"), r.get("price_date")
            if c and tk and d:
                if r.get("source") == REPLACE_SRC:
                    out.setdefault(tk, {})[d] = c       # eneste backfill-art som overstyrer en eksisterende rad
                else:
                    out.setdefault(tk, {}).setdefault(d, c)
    return out


def resolve_close(closes: dict, t: str, D: str) -> tuple[float | None, str | None, str | None]:
    """(kurs, art, kursdato) for ticker t på raddato D. art: «bar» (sluttkurs for D) eller «market_closed» (børsen stengt D:
    forrige åpne dags sluttkurs, bare når den finnes). Ellers (None, None, None) – ingen eldre kurs, ingen dikting."""
    from . import handelskalender as HK
    m = closes.get(t) or {}
    if D in m:
        return m[D], "bar", D
    ex = HK.exchange(t)
    if HK.closed_reason(ex, D):
        pdy = HK.prev_open_day(ex, D)
        if pdy in m:
            return m[pdy], "market_closed", pdy
    return None, None, None


def bench_on(closes: dict, D: str) -> dict:
    """OSEBX.OL og ^GSPC for raddato D (sluttkurs for D, eller market_closed). Mangler: None (tomt felt)."""
    o, _, _ = resolve_close(closes, "OSEBX.OL", D)
    s, _, _ = resolve_close(closes, "^GSPC", D)
    return {"osebx": o, "spx": s}


def fx_rates(logs: Path) -> dict:
    """Lagrede Norges Bank USD/NOK-kurser {dato: kurs} (logs/portfolio_fx_norgesbank.csv)."""
    return {r["date"]: _f(r.get("usdnok")) for r in _read(Path(logs) / FX_FILE) if r.get("date") and _f(r.get("usdnok"))}


def fx_lookup(rates: dict, D: str) -> tuple[float | None, str | None]:
    """(kurs, fx_kilde) for D: Norges Banks kurs for D (norges_bank), ellers forrige publiserte kurs når D ligger inne i serien
    (norsk helligdag; fx_forrige). D etter siste publiserte kurs: ingen kurs (None) – venter, ingen gjetning."""
    if D in rates:
        return rates[D], "norges_bank"
    if rates and D < max(rates):
        prev = [d for d in rates if d < D]
        if prev:
            return rates[max(prev)], "fx_forrige"
    return None, None


def fx_series(rates: dict) -> tuple[dict, dict]:
    """({hverdag: kurs}, {hverdag: fx_kilde}) fra første til siste publiserte dato (helg uten rad)."""
    from datetime import date, timedelta
    if not rates:
        return {}, {}
    x, end, r, k = date.fromisoformat(min(rates)), date.fromisoformat(max(rates)), {}, {}
    while x <= end:
        if x.weekday() < 5:
            v, kind = fx_lookup(rates, x.isoformat())
            if v is not None:
                r[x.isoformat()], k[x.isoformat()] = v, kind
        x += timedelta(days=1)
    return r, k


def usdnok_on(logs: Path) -> dict:
    """USDNOK per sluttkursdato = Norges Banks offisielle kurs (forrige publiserte kurs på norske helligdager: fx_forrige). Finnes ingen
    lagret serie (stub-logger i tester): gammel regel, nav-radens usdnok overskrevet av USD-fyllingens fx på samme price_date."""
    daily = fx_series(fx_rates(logs))[0]
    if daily:
        return daily
    out = {}
    for name in ("portfolio_signal_stoploss_v1_nav.csv", "portfolio_hypotese1_v1_nav.csv", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"):
        for r in _read(logs / name):
            u = _f(r.get("usdnok"))
            if u and r.get("date"):
                out[r["date"]] = u
    for name in ("portfolio_signal_stoploss_v1_trades.csv", "portfolio_hypotese1_v1_trades.csv", "portfolio_hoy_risiko_v1_trades.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv", "portfolio_trades.csv"):
        for r in _read(logs / name):
            if r.get("event") == "fill" and (r.get("currency") or "") == "USD":
                u, d = _f(r.get("fx")), r.get("price_date")
                if u and d:
                    out[d] = u
    return out


def fills_to(trades: list[dict], D: str, start: str | None = None) -> list[dict]:
    """Fyllinger med sluttkursdato på eller før D (og ev. fra start). Uten price_date: utelatt (ikke diktet)."""
    out = []
    for r in trades:
        if r.get("event") != "fill":
            continue
        pd_ = r.get("price_date") or ""
        if not pd_ or pd_ > D:
            continue
        if start and pd_ < start:
            continue
        out.append(r)
    return out


def mark_on(s: dict, closes: dict, D: str, usdnok: float | None, fx: dict | None = None,
            fxmap: dict | None = None, strict_fx: bool = False) -> tuple[float | None, list[dict], list[str]]:
    """NAV = kontanter + Σ antall×sluttkurs for D. Mangler kurs for en åpen posisjon: (None, [], manglende).
    Ingen bruk av eldre kurs. strict_fx: USD-posisjoner verdsettes med NOK=X-sluttkursen for D (fxmap[D]); mangler den, står
    posisjonen som manglende («NOK=X») – ingen fill-fx og ingen kjøretidskurs som erstatning. Fills beholder sin fill-fx (kontantene)."""
    missing = []
    pos = []
    nav = s["cash"]
    for t, p in s["open"].items():
        c, kind, ref = resolve_close(closes, t, D)
        if c is None:
            missing.append(t)
            continue
        cur = p.get("currency") or ccy(t)
        if cur == "NOK":
            rate = 1.0
        elif cur == "USD":
            rate = ((fxmap or {}).get(D) if strict_fx else ((fxmap or {}).get(D) or _f(p.get("fx")) or usdnok)) or None
        else:
            rate = _f(p.get("fx")) or _rate(cur, usdnok, fx)
        if not rate:
            missing.append(t if not strict_fx or cur != "USD" else f"{t}(USDNOK)")
            continue
        nok = p["shares"] * c * rate
        nav += nok
        pos.append({"ticker": t, "shares": p["shares"], "close": c, "price_date": D, "fx": rate, "nok": nok,
                    "currency": cur, "close_kind": kind, "close_ref": ref})
    if missing:
        return None, [], missing
    return round(nav, 2), pos, []


def _weights(pos: list[dict], nav: float) -> tuple[float, float]:
    if not nav:
        return 0.0, 0.0
    w_us = sum(p["nok"] for p in pos if p.get("currency") == "USD") / nav
    w_ose = sum(p["nok"] for p in pos if p.get("currency") != "USD") / nav
    return w_ose, w_us


def _next_bench(prev: dict | None, bench: dict, w_ose: float, w_us: float) -> float:
    bi = 100.0
    if prev:
        bi = _f(prev.get("bench_index")) or 100.0
        r = 0.0
        for k, w in (("osebx", w_ose), ("spx", w_us)):
            # bruk vekten på *forrige* komplette rad
            pw = _f(prev.get("w_ose" if k == "osebx" else "w_us"))
            a, b = _f(prev.get(k)), _f(bench.get(k))
            if a and b and pw:
                r += pw * (b / a - 1)
        bi *= 1 + r
    return round(bi, 4)


def run_rows(path: Path) -> list[dict]:
    """NAV-rader som er en faktisk kjøring. Utledede dager (kilde=utledet, dager uten kjøring) er ikke kjøringer: de teller ikke som
    «kjøring», gir ikke univers og skjuler ikke «Ingen kjøring»-hull på testsidene."""
    return [r for r in _read(path) if r.get("kilde") != "utledet"]


def _sync_nav_flag(flags_path: Path, book: str, D: str, *, has_nav: bool, missing: list[str] | None = None,
                   n_open: int | str = "", nav_v0: str = "", kind: str = "missing_close") -> str:
    """Hold portfolio_nav_flags.csv i takt med NAV-raden for (book, D).
    Tom nav på åpen handelsdag -> alltid FLAG i flags_path (umulig å skrive tom nav uten flagg).
    Utfylt nav -> fjern eventuelt FLAG for (book, D)."""
    if not book or not D:
        return "skip"
    from . import handelskalender as HK
    if HK.is_weekend(D) or (HK.closed_reason("OSLO", D) and HK.closed_reason("US", D)):
        return "skip"
    flags = _read(flags_path) if flags_path.exists() else []
    if has_nav:
        keep = [f for f in flags if not (f.get("book") == book and f.get("date") == D)]
        if len(keep) == len(flags):
            return "noop"
        with flags_path.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FLAG_COLS, lineterminator="\n")
            w.writeheader()
            w.writerows([{k: r.get(k, "") for k in FLAG_COLS} for r in keep])
        return "cleared"
    tickers_s = "|".join(dict.fromkeys(str(x) for x in (missing or []) if x))
    n_s = "" if n_open in (None, "") else str(n_open)
    v0_s = "" if D >= NAV_V0_UNTIL else ("" if nav_v0 is None else str(nav_v0))
    updated = False
    found = False
    out = []
    for f in flags:
        if f.get("book") == book and f.get("date") == D:
            found = True
            new_row = {
                "date": D,
                "book": book,
                "kind": f.get("kind") or kind,
                "tickers": tickers_s or f.get("tickers", ""),
                "n_open": n_s if n_s != "" else f.get("n_open", ""),
                "nav_v0": v0_s if v0_s != "" else f.get("nav_v0", ""),
            }
            if new_row != {k: f.get(k, "") for k in FLAG_COLS}:
                updated = True
            out.append(new_row)
        else:
            out.append({k: f.get(k, "") for k in FLAG_COLS})
    if not found:
        out.append({"date": D, "book": book, "kind": kind, "tickers": tickers_s, "n_open": n_s, "nav_v0": v0_s})
        updated = True
    if not updated:
        return "exists"
    flags_path.parent.mkdir(parents=True, exist_ok=True)
    with flags_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FLAG_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    return "flagged"


def _write_nav_row(path: Path, row: dict, *, missing: list[str] | None = None,
                   flags_path: Path | None = None, kind: str = "missing_close") -> str:
    """Legg til rad for ny dato, eller fyll inn en ufullstendig rad (tom nav, eller manglende kurs/bench) på eksisterende dato.
    Rører aldri en komplett rad (og skriver ikke om en ufullstendig rad når den nye raden heller ikke er komplett).
    Strukturell sikring (30.12): en rad med tom nav på åpen handelsdag får alltid FLAG i portfolio_nav_flags.csv ved skriving,
    og når nav fylles inn fjernes flagget automatisk."""
    rows = _read(path)
    by_d = {r["date"]: i for i, r in enumerate(rows)}
    D = row["date"]
    book = str(row.get("rules_version") or "")
    fp = flags_path or (path.parent / NAV_FLAGS.name)
    if D in by_d:
        old = rows[by_d[D]]
        if _f(old.get("nav")) is not None:
            oc, nc = _f(old.get("cash")), _f(row.get("cash"))
            same_cash = oc is not None and nc is not None and abs(oc - nc) < 0.015
            same_n = int(_f(old.get("n_open")) or 0) == int(_f(row.get("n_open")) or 0)
            new_ok = complete_row({k: ("" if row.get(k) is None else row.get(k)) for k in N_COLS})
            if same_cash and same_n and (complete_row(old) or not new_ok):
                _sync_nav_flag(fp, book or str(old.get("rules_version") or ""), D, has_nav=True)
                return "exists"
        # bevar nav_v0, usdnok_v0 og kilde. nav_v0 bare for rader før 07.12 (nye rader skal ha tom nav_v0, AnalBot 07.12 variant A)
        keep_cols = ("usdnok_v0", "kilde") if D >= NAV_V0_UNTIL else ("nav_v0", "usdnok_v0", "kilde")
        keep = {k: old[k] for k in keep_cols if old.get(k) not in (None, "") and not row.get(k)}
        row = {**row, **keep}
        written = {k: ("" if row.get(k) is None else row.get(k)) for k in N_COLS} | {
            k: v for k, v in old.items() if k not in N_COLS
        }
        rows[by_d[D]] = written
        # rewrite file – behold filens linjeskift (nav-loggene er LF; csv-standard CRLF ville endret alle rader som bytes)
        lt = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=N_COLS, lineterminator=lt)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in N_COLS})
        _sync_nav_flag(fp, book or str(old.get("rules_version") or ""), D,
                       has_nav=_f(written.get("nav")) is not None, missing=missing,
                       n_open=written.get("n_open", ""), nav_v0=written.get("nav_v0", ""), kind=kind)
        return "filled"
    _append(path, N_COLS, [row])
    _sync_nav_flag(fp, book, D, has_nav=_f(row.get("nav")) is not None, missing=missing,
                   n_open=row.get("n_open", ""), nav_v0=row.get("nav_v0", ""), kind=kind)
    return "appended"


def _mark(t: str, by: dict, last: dict | None):
    """Kurs for verdsetting: dagens (snapshot/henting) eller siste loggede markedskurs. (kurs, kilde) – (None, '') = ingen kurs."""
    px, pdt = _px(by.get(t))
    if px:
        return px, "dagens"
    if last and t in last:
        return last[t][0], f"siste kjente {last[t][1]}"
    return None, ""


def _value(s: dict, by: dict, usdnok: float, last: dict | None = None, fx: dict | None = None) -> float:
    v = s["cash"]
    for t, p in s["open"].items():
        px, _ = _mark(t, by, last)
        v += p["shares"] * (px or 0.0) * (_rate(p["currency"], usdnok, fx) or 0.0)
    return v


# AnalBot 16.11: fyllinger ført manuelt etter at nattkjøringen feilet (portfolio_books.MANUAL_FILLS). De er ikke en kjøring og
# skal ikke få samme dags kjøring til å hoppe over boka.
MANUAL_FILL_IDS = frozenset({("kontroll_tilfeldig_v1", "2026-11-11-0099")})


def step(snap: dict, usdnok: float | None, bench: dict, trades_path: Path = TRADES, nav_path: Path = NAV,
         rules: dict = RULES, picks: list[dict] | None = None, extra: list[dict] | None = None, why_buy: str = "Kjøp",
         cols: list[str] = T_COLS, annotate=None, px_extra: dict | None = None, logs: Path | None = None,
         fx: dict | None = None, closed: dict | None = None) -> dict:
    """Én kjøring: fyll ventende ordre (sluttkurs dagen etter signalet), legg nye ordre, skriv NAV-rad.
    Standardverdiene = bok 1 (rules_v1, kjøp kun Kjøp). Andre bøker (portfolio_books.py) sender egne regler, ferdig valgte
    kandidater (`picks`, i rekkefølge), `extra` (tema-rader utenfor snapshot, for kurs og røde flagg), egne kolonner (`cols`) og
    `annotate(e)` -> dict med begrunnelse på kjøpsordren (signaldagen). Da logges også referanseindeksens nivå ved inngang (fill)."""
    RULES, RULES_VERSION = rules, rules["version"]   # lokale navn: bok 1 bruker de fryste rules_v1 uendret
    today = str(snap.get("date"))
    trades = _read(trades_path)
    corr = load_corrections(Path(logs or Path(nav_path).parent) / CORR.name)
    # AnalBot 07.12: en NAV-rad uten nav (ventende sluttkurs) er ikke en kjøring. Finnes en slik rad for i dag eller tidligere,
    # går steget videre til NAV-merkingen (5) og fyller den når sluttkurs og Norges Bank-kurs for raddatoen finnes. Ordre og fyllinger (1–3) hoppes over når dagen allerede er kjørt, så ny kjøring samme dag ikke dupliserer. Kursloggen (4) skrives
    # likevel, men bare for nye (ticker, price_date).
    nav_before = _read(nav_path)
    ran_today = any(r["run_date"] == today and (r.get("rules_version"), r.get("order_id")) not in MANUAL_FILL_IDS for r in trades) \
        or any(r["date"] == today for r in nav_before)
    pending = [r["date"] for r in nav_before if r.get("date") and r["date"] <= today and not complete_row(r)]
    # AnalBot 07.12 (variant A): en dag er også ventende når en ufylt ordre har fylldato <= dagen. Da skal step() fylle de
    # ufylte ordrene selv om dagen allerede er kjørt – men uten å legge nye ordre (steg 2–3).
    due = due_unfilled(trades, today)
    if ran_today and not pending and not due:
        return state(trades, corr)                                # allerede kjørt i dag
    fill_only = ran_today and bool(due)
    by = {e["ticker"]: e for e in snap.get("tickers", [])}
    for e in extra or []:
        by.setdefault(e["ticker"], e)
    wait = set()
    if closed is not None:   # AnalBot 11.11: bare lukkede barer (stengetid + 30) til fill, salg og NAV – se closed_view()
        from . import closedbars as CB
        for t, e in list(by.items()):
            st0 = e.get("stats") or {}
            own = (None, None, True)   # utenfor closed_view (f.eks. tema-rader): ingen kurs i dag, venter
            c, d, w = closed.get(t, own)
            by[t] = {**e, "stats": {**((e.get("stats") or {})), "close": c, "last_date": d}}
            if w:
                wait.add(t)
    s = state(trades, corr)
    logs = logs or Path(nav_path).parent
    cpath, mpath = logs / CLOSES.name, logs / MISSING.name
    held = set(s["open"]) | {o["ticker"] for o in s["pending"].values() if o["side"] == "sell"}
    for t, (c, d) in (px_extra or {}).items():   # utenfor lista: hentet sluttkurs (bare for åpne posisjoner / ventende salg)
        if t in held and t not in by and c:
            by[t] = {"ticker": t, "stats": {"close": c, "last_date": d}, "off_list": True}
    last = last_closes(cpath)
    new = []
    runs = sorted({r["date"] for r in _read(nav_path)})
    # Norges Banks kurs per dato (lagret fil + nye datoer fra henting) – også til fyll (AnalBot-FLAG 14.12). Skrives til filen i punkt 5.
    nb_fill = None
    if "hist" in (bench or {}):
        nb_fill = {**{d: v for d, v in ((bench or {}).get("fx_nb") or {}).items() if v}, **fx_rates(logs)}
    # 1) fyll ventende ordre (også når dagen allerede er kjørt, hvis en ufylt ordre har fylldato <= i dag)
    if not ran_today or fill_only:
        for oid, o in list(s["pending"].items()):
            px, pdt = _px(by.get(o["ticker"]))
            cur = ccy(o["ticker"])                                       # valuta etter suffiks (ordreraden kunne før 02.11 si NOK for DKK)
            fxv, fxk = fill_fx_source(cur, pdt, usdnok, fx, nb_fill)
            if px and pdt and pdt > (o["price_date"] or "") and not fxv and cur == "USD" and nb_fill is not None:
                continue                                                  # Norges Banks kurs for price_date er ikke publisert ennå: fyllet venter (ingen kansellering)
            if px and pdt and pdt > (o["price_date"] or "") and fxv:
                illq = o["reason"].endswith("illiquid")
                if o["side"] == "buy":
                    if len(s["open"]) >= RULES["max_positions"] or o["ticker"] in s["open"]:
                        new.append({**o, "event": "cancel", "run_date": today, "reason": "full eller allerede eid"}); continue
                    nok = RULES["position_pct"] * _value(s, by, usdnok or 0, last, fx)
                    nok = min(nok, s["cash"] / (1 + _cost_rate(illq)))
                    if nok <= 0:
                        new.append({**o, "event": "cancel", "run_date": today, "reason": "ingen kontanter"}); continue
                    sh = nok / (px * fxv)
                    r = {**o, "event": "fill", "run_date": today, "price_date": pdt, "price": px, "fx": fxv, "shares": round(sh, 6), "currency": cur,
                         "nok_value": round(nok, 2), "cost_nok": round(nok * _cost_rate(illq), 2)}
                    if annotate:
                        r["bench_entry"] = (bench or {}).get("spx" if is_us(o["ticker"]) else "osebx")
                else:
                    p = s["open"].get(o["ticker"])
                    if not p:
                        new.append({**o, "event": "cancel", "run_date": today, "reason": "ingen posisjon"}); continue
                    nok = p["shares"] * px * fxv
                    cost = nok * _cost_rate(illq)
                    fx_eff = p["shares"] * px * (fxv - p["fx"]) if p["currency"] != "NOK" else 0.0
                    r = {**o, "event": "fill", "run_date": today, "price_date": pdt, "price": px, "fx": fxv, "shares": p["shares"],
                         "nok_value": round(nok, 2), "cost_nok": round(cost, 2), "fx_effect_nok": round(fx_eff, 2),
                         "pnl_nok": round(nok - cost - p["nok_cost"], 2)}
                new.append(r)
                s = state(trades + new, corr)
            elif o["side"] == "buy" and o["ticker"] in wait:
                pass                                                      # AnalBot 11.11: venter på sluttkurs (stengetid + 30) – VENTENDE
            elif o["side"] == "buy":                                      # salg kanselleres aldri (AnalBot 02.11): venter på første kurs
                n_runs = len([d for d in runs if d > o["run_date"]]) + 1
                if n_runs >= RULES["order_expiry_runs"]:
                    new.append({**o, "event": "cancel", "run_date": today, "reason": "ingen kurs"})
                    s = state(trades + new, corr)
        if not ran_today:   # dagen allerede kjørt: bare ufylte ordrer fylles (over), ingen nye ordre
            # 2) salgsordre for åpne posisjoner
            pend_t = {(o["ticker"], o["side"]) for o in s["pending"].values()}
            seq = len(trades) + len(new)
            def order(t, side, why, e):
                nonlocal seq
                seq += 1
                px, pdt = _px(e)
                illq = "illiquid" in ((e or {}).get("cat_flags") or {})
                row = {"rules_version": RULES_VERSION, "event": "order", "order_id": f"{today}-{seq:04d}", "run_date": today, "signal_date": today,
                       "ticker": t, "side": side, "reason": why + (";illiquid" if illq else ""), "price_date": pdt or ("" if why == NO_PRICE else today),
                       "currency": ccy(t)}
                if annotate and side == "buy":
                    row.update(annotate(e))
                    row["bench_signal"] = (bench or {}).get("spx" if is_us(t) else "osebx")
                return row
            closes_stop = close_map(cpath, by) if RULES.get("trailing_stop_loss") is not None else None
            for t, p in s["open"].items():
                if (t, "sell") in pend_t:
                    continue
                e = by.get(t)
                px, pdt = _px(e)
                why = None
                if e is None and not RULES["sell_on_folg_or_lower"]:
                    pdt = today                                               # ute av lista: holdetid telles mot kjøringsdatoen
                if RULES["sell_on_folg_or_lower"] and (e is None or e.get("category") not in ("kjop", "hold")):
                    why = "under Hold"
                elif not px:
                    why = NO_PRICE                                            # ingen kurs i dag: selges første dag det finnes kurs
                elif (e or {}).get("cat_flags"):   # e er None når tickeren har falt ut av lista (bok 2/3); før 02.11 krasjet det her
                    why = "rødt flagg"
                elif RULES.get("stop_loss") is not None and p.get("price") and px <= p["price"] * (1 + RULES["stop_loss"]) + 1e-12:
                    why = "stop loss −10 % fra kjøp"
                if why is None and px and RULES.get("trailing_stop_loss") is not None and p.get("price"):
                    peak = max([p["price"], *[c for d, c in ((closes_stop or {}).get(t) or {}).items()
                                              if c and (not p.get("date") or d >= p["date"]) and (not pdt or d <= pdt)]])
                    if px <= peak * (1 + RULES["trailing_stop_loss"]) + 1e-12:
                        why = "stop loss −12 % fra topp"
                if why is None and pdt and int(np.busday_count(p["date"], pdt)) >= RULES["hold_trading_days"]:
                    why = f"{RULES['hold_trading_days']} handelsdager"
                if why:
                    new.append(order(t, "sell", why, e or {"stats": {}}))
            # 3) kjøpsordre: Kjøp, ikke eid, ikke ventende, plass igjen
            slots = RULES["max_positions"] - len(s["open"]) - len([o for o in s["pending"].values() if o["side"] == "buy"])
            cands = sorted(snap.get("tickers", []), key=lambda x: -(x.get("score") or 0)) if picks is None else picks
            for e in cands:
                if slots <= 0:
                    break
                t = e["ticker"]
                if (picks is not None or e.get("category") == RULES["buy_category"]) and t not in s["open"] and (t, "buy") not in pend_t:
                    new.append(order(t, "buy", why_buy, e)); slots -= 1
        for r in new:   # fx_kilde: bare USD-fyll fra og med 04.12 (AnalBot 14.12)
            if not (r.get("event") == "fill" and r.get("currency") == "USD" and (r.get("price_date") or "") >= FXK_FROM and nb_fill is not None):
                r[FXK_COL] = ""
            else:
                r[FXK_COL] = fill_fx_source("USD", r.get("price_date"), None, None, nb_fill)[1]
        _append(trades_path, trades_cols(trades_path, cols), new)
    s = state(trades + new, corr)
    # 4) kurslogg + price_missing (uendret: siste kjente bare i missing-loggen, ikke i NAV)
    # AnalBot 07.12: nøkkel (ticker, price_date), ikke (kjøringsdato, ticker). Morgenkjøringen kan ha logget gårsdagens sluttkurs
    # under dagens dato; da ble dagens sluttkurs aldri logget ved kveldskjøringen, og den ventende NAV-raden ble stående tom.
    seen = {(r["ticker"], r.get("price_date") or "") for r in _read(cpath)}
    seen |= {(r["ticker"], r.get("price_date") or "") for r in _read(logs / BACKFILL)}
    add_c, add_keys = [], set()
    for t in sorted(s["open"]):
        px, pdt = _px(by.get(t))
        if px and pdt and (t, pdt) not in seen and (t, pdt) not in add_keys:
            add_keys.add((t, pdt))
            add_c.append({"date": today, "ticker": t, "close": px, "price_date": pdt,
                          "source": "yahoo" if (by.get(t) or {}).get("off_list") else "snapshot"})
    _append(cpath, C_COLS, add_c)
    # Referanseindeksene (OSEBX.OL, ^GSPC): lukkede barer fra Yahoo-hentingen, én rad per ny sluttkursdato (datoen på selve baren).
    have_bench = close_map(cpath)
    _append(cpath, C_COLS, [{"date": today, "ticker": sym, "close": v, "price_date": d, "source": "yahoo"}
                            for sym, ser in ((bench or {}).get("hist") or {}).items()
                            for d, v in sorted(ser.items()) if d not in (have_bench.get(sym) or {})])
    miss = []
    for t in sorted(set(s["open"]) | {o["ticker"] for o in s["pending"].values() if o["side"] == "sell"}):
        if not _px(by.get(t))[0]:
            v, src = _mark(t, by, last)
            miss.append({"date": today, "book_id": RULES_VERSION, "ticker": t, "status": "åpen" if t in s["open"] else "ventende salg",
                         "valued_at": v if v else "", "valued_from": src or "ingen kurs: teller 0"})
    _append(mpath, M_COLS, miss)
    # 5) NAV merket med sluttkurs for raddatoen (ikke T−1 / siste kjente). Mangler kurs: ikke skriv/ikke overskriv komplett rad.
    # Fills og _value() over (posisjonsstørrelse) er uendret. Helgedager får ingen NAV-rad. Referanseindeksen leses på samme
    # måte per raddato (sluttkurs for D, eller market_closed); mangler den: tomt felt og tom bench_index.
    from . import handelskalender as HK
    all_trades = trades + new
    closes = close_map(cpath, by)
    for sym, ser in ((bench or {}).get("hist") or {}).items():
        for d, v in ser.items():
            closes.setdefault(sym, {}).setdefault(d, v)
    legacy_bench = bench if (bench and "hist" not in bench) else None   # udatert bench (eldre kall/tester): gjelder bare dagens rad
    # USD/NOK for NAV-radene: Yahoo-sluttkurs NOK=X for raddatoen (closes + hist). Mangler den for en dato: USD-posisjoner uten kurs
    # (tom nav). Ikke kjøretidskursen og ikke fill-fx. Eldre kall uten `hist` (udatert bench, tester) beholder gammel regel.
    legacy_fx = "hist" not in (bench or {})
    if legacy_fx:
        fxmap = {}
        for r in _read(nav_path):
            u = _f(r.get("usdnok"))
            if u and r.get("date"):
                fxmap[r["date"]] = u
        if usdnok:
            fxmap[today] = usdnok
        for r in all_trades:
            if r.get("event") == "fill" and (r.get("currency") or "") == "USD":
                u, d = _f(r.get("fx")), r.get("price_date")
                if u and d:
                    fxmap[d] = u
        fx_kinds = {}
    else:
        # Norges Banks kurs per dato (lagret fil + nye datoer fra henting). Nye datoer legges i filen (aldri endring av gamle).
        nb = fx_rates(logs)
        add = {d: v for d, v in ((bench or {}).get("fx_nb") or {}).items() if d not in nb and v}
        if add:
            from datetime import date as _d
            _append(logs / FX_FILE, FX_COLS, [{"date": d, "usdnok": repr(v), "source": "norges_bank", "series": "EXR/B.USD.NOK.SP",
                                               "fetched": _d.today().isoformat()} for d, v in sorted(add.items())])
            nb.update(add)
        fxmap, fx_kinds = fx_series(nb)
    existing = {r["date"]: r for r in _read(nav_path)}
    # I dag, datoer med fylling (tilbakelegg når kurs finnes), og rader med tom nav. Aldri helg.
    fill_dates = {r.get("price_date") for r in all_trades if r.get("event") == "fill" and r.get("price_date") and r["price_date"] <= today}
    empty_dates = {d for d, r in existing.items() if d <= today and not complete_row(r)}   # tom nav, eller (nytt format) manglende kurs/bench
    candidates = sorted(d for d in (fill_dates | empty_dates | {today}) if not HK.is_weekend(d))

    def _has_bench(r):
        return _f(r.get("nav")) is not None and _f(r.get("bench_index")) is not None and _f(r.get("osebx")) and _f(r.get("spx"))

    def _prev_in_file(D: str):
        """Forrige komplette rad i *filen* (siste rad før D med nav, indeksnivåer og bench_index). 15.12: kjeden går alltid via forrige
        rad i filen, ikke via forrige kandidatdato. Kandidatene er bare fyll-/tomme/dagens datoer; en komplett rad som ikke er kandidat
        (HR 11.12) ble hoppet over, og 14.12 ble regnet fra 10.12 (94,2128) i stedet for 11.12 (94,2071)."""
        prev = None
        for r in _read(nav_path):
            if _has_bench(r) and r["date"] < D:
                prev = r
        return prev

    missing_by_date: dict[str, list[str]] = {}
    for D in candidates:
        old = existing.get(D)
        st = state(fills_to(all_trades, D), corr)
        if old and complete_row(old):
            same_cash = _f(old.get("cash")) is not None and abs((_f(old.get("cash")) or 0) - round(st["cash"], 2)) < 0.015
            same_n = int(_f(old.get("n_open")) or 0) == len(st["open"])
            if same_cash and same_n:
                continue
        nav, pos, missing = mark_on(st, closes, D, (usdnok or fxmap.get(D)) if legacy_fx else None, fx, fxmap, strict_fx=not legacy_fx)
        if missing or nav is None:
            missing_by_date[D] = list(missing or ["nav"])
            if old and _f(old.get("nav")) is None:
                _sync_nav_flag(logs / NAV_FLAGS.name, RULES_VERSION, D, has_nav=False,
                               missing=missing_by_date[D], n_open=old.get("n_open", ""), nav_v0=old.get("nav_v0", ""))
            continue
        w_ose, w_us = _weights(pos, nav)
        bm = bench_on(closes, D)
        if legacy_bench and D == today:
            bm = {"osebx": bm["osebx"] or _f(legacy_bench.get("osebx")), "spx": bm["spx"] or _f(legacy_bench.get("spx"))}
        b_ose, b_spx = bm["osebx"], bm["spx"]
        prev_bench = _prev_in_file(D)
        bi = _next_bench(prev_bench, {"osebx": b_ose, "spx": b_spx}, w_ose, w_us) if (b_ose and b_spx) else None
        if b_ose and b_spx:   # bare logging, ingen endring i regnestykket (AnalBot 15.12: les valgt prev per bok i nightly-loggen)
            print(f"bench_kjede {RULES_VERSION} {D}: prev={(prev_bench or {}).get('date') or '-'} "
                  f"prev_bench_index={(prev_bench or {}).get('bench_index') or '-'} -> bench_index={bi}", flush=True)
        usd = (_f((old or {}).get("usdnok")) or fxmap.get(D) or usdnok) if legacy_fx else fxmap.get(D)
        fxk = "" if legacy_fx else fx_kinds.get(D, "")
        row = {"rules_version": RULES_VERSION, "date": D, "nav": nav, "nav_v0": "" if D >= NAV_V0_UNTIL else (old or {}).get("nav_v0", ""),
               "cash": round(st["cash"], 2), "n_open": len(st["open"]), "usdnok": usd,
               "osebx": b_ose, "spx": b_spx, "w_ose": round(w_ose, 4), "w_us": round(w_us, 4), "bench_index": bi, "fx_kilde": fxk}
        _write_nav_row(nav_path, row, flags_path=logs / NAV_FLAGS.name)
        existing[D] = row
    # I dag (hverdag) uten komplett kurs: rad med tom nav og tom bench (ikke T−1). Markerer at kjøringen er gjort.
    if not HK.is_weekend(today) and _f((existing.get(today) or {}).get("nav")) is None:
        st_t = state(fills_to(all_trades, today), corr)
        old = existing.get(today) or {}
        _write_nav_row(nav_path, {
            "rules_version": RULES_VERSION, "date": today, "nav": "",
            "nav_v0": "" if today >= NAV_V0_UNTIL else old.get("nav_v0", ""), "cash": round(st_t["cash"], 2),
            "n_open": len(st_t["open"]), "usdnok": (_f(old.get("usdnok")) or fxmap.get(today) or usdnok) if legacy_fx else fxmap.get(today),
            "osebx": "", "spx": "", "w_ose": old.get("w_ose", ""), "w_us": old.get("w_us", ""),
            "bench_index": "", "fx_kilde": "" if legacy_fx else fx_kinds.get(today, ""),
        }, missing=missing_by_date.get(today) or ["pending_close"], flags_path=logs / NAV_FLAGS.name)
    return s


def fetch_market() -> tuple[float | None, dict]:
    """USDNOK og referanseindekser. `osebx`/`spx` = siste verdi (som før, brukes til bench_entry/bench_signal). `hist` = lukkede
    daglige barer per indeks {symbol: {dato: sluttkurs}}; NAV-radene bruker bare disse, per raddato (aldri «siste bar»)."""
    import yfinance as yf
    out = {}
    try:
        raw = yf.download(["NOK=X", "OSEBX.OL", "^GSPC"], period="10d", progress=False, auto_adjust=False)["Close"]
        d = raw.ffill()
        last = d.iloc[-1]
        usd = _f(last.get("NOK=X"))
        out = {"osebx": _f(last.get("OSEBX.OL")), "spx": _f(last.get("^GSPC"))}
        from . import closedbars as CB
        hist = {}
        for sym, proxy in (("OSEBX.OL", "OSEBX.OL"), ("^GSPC", "SPY")):
            if sym in raw:
                hist[sym] = {str(i)[:10]: float(v) for i, v in raw[sym].dropna().items() if CB.ok(proxy, str(i)[:10])}
        out["hist"] = hist
        try:   # Norges Banks offisielle USD/NOK (siste 21 dager); mangler: USD-posisjoner uten kurs -> tom nav, ingen gjetning
            from datetime import date as _date, timedelta as _td
            from . import norgesbank
            out["fx_nb"] = norgesbank.fetch((_date.today() - _td(days=21)).isoformat(), _date.today().isoformat())
        except Exception as ex:
            log.warning("norges bank fx: %s", ex)
        return usd, out
    except Exception as ex:
        log.warning("portfolio market data: %s", ex)
        return None, out


def fetch_fx() -> dict:
    """Dagskurs NOK per DKK/SEK/EUR (Yahoo, siste sluttkurs). Mangler = utelatt (ingen fylling i den valutaen den dagen)."""
    out = {}
    try:
        import yfinance as yf
        d = yf.download(sorted(FX_TICKERS.values()), period="10d", progress=False, auto_adjust=False)["Close"].ffill()
        for c, t in FX_TICKERS.items():
            v = _f(d[t].dropna().iloc[-1]) if t in d and len(d[t].dropna()) else None
            if v:
                out[c] = v
    except Exception as ex:
        log.warning("portfolio fx: %s", ex)
    return out


def fx_history(cur: str, day: str) -> tuple[float | None, str | None]:
    """Sluttkurs NOK per `cur` på `day` eller siste handelsdag før (Yahoo). Brukes til korreksjoner bakover."""
    try:
        import datetime as dt
        import yfinance as yf
        d0 = dt.date.fromisoformat(day[:10])
        h = yf.download(FX_TICKERS[cur], start=str(d0 - dt.timedelta(days=10)), end=str(d0 + dt.timedelta(days=1)),
                        progress=False, auto_adjust=False)["Close"]
        h = h.iloc[:, 0] if hasattr(h, "columns") else h
        h = h.dropna()
        return (float(h.iloc[-1]), str(h.index[-1])[:10]) if len(h) else (None, None)
    except Exception as ex:
        log.warning("fx history %s %s: %s", cur, day, ex)
        return None, None


def _hist(tickers: list[str]) -> dict:
    """{ticker: {dato: sluttkurs}} (Yahoo daglig, 1 mnd, auto_adjust=False)."""
    out = {}
    if not tickers:
        return out
    import yfinance as yf
    d = yf.download(sorted(set(tickers)), period="1mo", progress=False, auto_adjust=False)["Close"]
    if not hasattr(d, "columns"):
        d = d.to_frame(sorted(tickers)[0])
    for t in d.columns:
        ser = d[t].dropna()
        out[str(t)] = {str(k)[:10]: float(v) for k, v in ser.items()}
    return out


def fetch_closes(tickers: list[str], now=None, hist=None) -> dict:
    """Siste LUKKEDE sluttkurs (Yahoo, 1 mnd; stengetid + 30 passert, AnalBot 11.11) for tickere utenfor dagens liste:
    {ticker: (close, 'YYYY-MM-DD')}. Mangler = utelatt."""
    from . import closedbars as CB
    out = {}
    if not tickers:
        return out
    try:
        h = (hist or _hist)(tickers)
        for t, ser in h.items():
            c, d = CB.last(ser, t, now)
            if c:
                out[t] = (c, d)
    except Exception as ex:
        log.warning("portfolio closes: %s", ex)
    return out


def closed_view(snap: dict, now=None, hist=None) -> dict:
    """AnalBot 11.11: {ticker: (kurs, dato, venter)} med siste LUKKEDE bar for hver ticker i snapshotet. Er snapshotets bar
    (stats.last_date) ikke lukket (stengetid + 30 min i børsens tidssone), brukes forrige lukkede bar fra Yahoo-historikken og
    venter=True: ventende kjøp kanselleres ikke og fylles aldri til intradagkurs. Ukjent børs: aldri gyldig (None, None, True)."""
    from . import closedbars as CB
    gen = CB.gen_time(snap)   # snapshotets kurs gjelder bare hvis baren var lukket DA den ble hentet
    out, need = {}, []
    for e in snap.get("tickers", []):
        st = e.get("stats") or {}
        c, d = _f(st.get("close")), st.get("last_date")
        if c and gen is not None and CB.ok(e["ticker"], d, min(gen, now) if now else gen):
            out[e["ticker"]] = (c, d, False)
        else:
            need.append(e["ticker"])
    try:
        h = (hist or _hist)(need) if need else {}
    except Exception as ex:
        log.warning("portfolio closed view: %s", ex)
        h = {}
    for t in need:
        c, d = CB.last(h.get(t) or {}, t, now)
        out[t] = (c, d, True)
    return out


def held_off_list(snap: dict, paths: list[Path]) -> list[str]:
    """Åpne posisjoner og ventende salg i alle bøkene som ikke er i dagens liste."""
    on = {e["ticker"] for e in snap.get("tickers", [])}
    out = set()
    for tp in paths:
        s = state(_read(tp))
        out |= set(s["open"]) | {o["ticker"] for o in s["pending"].values() if o["side"] == "sell"}
    return sorted(out - on)


def _continues(new: bytes, old: bytes) -> bool:
    """Origin er en lovlig fortsettelse av lokal fil: tillegg, eller tomme (ventende) NAV-rader fylt inn (logmerge.continues)."""
    from .logmerge import continues
    try:
        return continues(new.decode("utf-8"), old.decode("utf-8"))
    except UnicodeDecodeError:
        return False


def sync_logs_from_origin(logs: Path = LOGS, show=None) -> dict:
    """AnalBot 02.11: rett før papirbøkene kjøres hentes portfolio_*-loggene fra origin på nytt (en annen kjøring kan ha pushet
    samme dato i mellomtiden; 02.11 ble kontroll-boka overskrevet slik). Loggene er bare-tillegg: er lokal fil et prefiks av
    origin-versjonen, tas origin-versjonen; ellers beholdes lokal fil (konflikt logges). Bøker/datoer som da allerede finnes,
    hoppes over av step() («allerede kjørt»). `show(name) -> bytes | None` kan byttes ut i tester; standard er git i CI."""
    import os, subprocess
    if show is None:
        if not os.environ.get("GITHUB_ACTIONS"):
            return {"skipped": "ikke CI"}
        ref = os.environ.get("GITHUB_REF_NAME") or "master"
        subprocess.run(["git", "fetch", "-q", "origin", ref], check=True, timeout=180)
        names = subprocess.run(["git", "ls-tree", "--name-only", f"origin/{ref}", f"{logs.name}/"], capture_output=True, text=True,
                               check=True).stdout.split()

        def show(name):
            r = subprocess.run(["git", "show", f"origin/{ref}:{logs.name}/{name}"], capture_output=True)
            return r.stdout if r.returncode == 0 else None
        files = sorted({Path(n).name for n in names if Path(n).name.startswith("portfolio_")} |
                       {p.name for p in logs.glob("portfolio_*")})
    else:
        files = sorted({p.name for p in logs.glob("portfolio_*")} | set(getattr(show, "names", [])))
    out = {"updated": [], "same": [], "conflict": []}
    for name in files:
        o = show(name)
        if o is None:
            continue
        p = logs / name
        loc = p.read_bytes() if p.exists() else b""
        if o == loc:
            out["same"].append(name)
        elif o.startswith(loc) or _continues(o, loc):
            p.write_bytes(o)
            out["updated"].append(name)
        else:
            out["conflict"].append(name)
            log.warning("portfolio log %s: lokal fil er ikke et prefiks av origin – beholdes lokalt", name)
    return out


def run(snap: dict, status: dict) -> None:
    px_extra, fx = {}, {}
    usd, bench = None, {}
    try:
        sy = sync_logs_from_origin()
        print(f"Papirbøker: logger fra origin {sy}", flush=True)
    except Exception as ex:
        log.warning("portfolio log sync: %s", ex)
    try:
        from . import portfolio_books as PB
        px_extra = fetch_closes(held_off_list(snap, [TRADES] + [PB.paths(b)[0] for b in PB.BOOKS]))
    except Exception as ex:
        log.warning("portfolio off-list closes: %s", ex)
    closed = None
    try:
        closed = closed_view(snap)
    except Exception as ex:
        log.warning("portfolio closed view: %s", ex)
        closed = {}   # aldri intradag: uten oversikt fylles ingenting i dag
    try:
        usd, bench = fetch_market()
        fx = fetch_fx()
        try:
            from . import portfolio_books as PB
            PB.ensure_corrections(fx_hist=fx_history)
        except Exception as ex:
            log.warning("portfolio corrections: %s", ex)
        s = step(snap, usd, bench, px_extra=px_extra, fx=fx, closed=closed)
        status["Signal-boka (papirkonto)"] = f"ok ({len(s['open'])} åpne, {len(s['pending'])} ventende, {len(s['closed'])} lukket)"
    except Exception as ex:
        log.exception("portfolio failed")
        status["Signal-boka (papirkonto)"] = f"FAILED: {ex}"
    try:   # bok 2 (høy risiko, eksperimentell) + bok 3 (tilfeldig kontroll) – egne logger, påvirker aldri bok 1
        from . import portfolio_books
        portfolio_books.run(snap, status, usd, bench, px_extra=px_extra, fx=fx, closed=closed)
    except Exception as ex:
        log.exception("portfolio books failed")
        status["Papirbøker 2/3"] = f"FAILED: {ex}"


def summary(trades_path: Path = TRADES, nav_path: Path = NAV, rules: dict = RULES, name: str = "Signal-boka") -> dict:
    """JSON for siden. Ingen avkastningstall før RULES['min_closed_for_returns'] lukkede handler."""
    RULES, RULES_VERSION = rules, rules["version"]
    trades, navs = _read(trades_path), _read(nav_path)
    s = state(trades)
    n = len(s["closed"])
    show = n >= RULES["min_closed_for_returns"]
    last = last_complete(navs)
    out = {"name": name, "rules_version": RULES_VERSION, "rules": RULES, "start_nok": RULES["start_nok"],
           "closed_trades": n, "open_positions": [{"ticker": p["ticker"], "since": p["date"], "currency": p["currency"]} for p in s["open"].values()],
           "pending_orders": [{"ticker": o["ticker"], "side": o["side"], "signal_date": o["signal_date"], "reason": o["reason"]} for o in s["pending"].values()],
           "as_of": last["date"] if last else (navs[-1]["date"] if navs else None), "returns_visible": show,
           "returns_note": None if show else f"Avkastning vises fra {RULES['min_closed_for_returns']} lukkede handler ({n} så langt)."}
    if show and last:
        nav, bi = _f(last["nav"]), _f(last["bench_index"])
        wins = [c for c in s["closed"] if (c["pnl_nok"] or 0) > 0]
        out["returns"] = {"nav": nav, "total_pct": nav / RULES["start_nok"] - 1, "bench_pct": (bi or 100) / 100 - 1,
                          "fx_effect_nok": sum(c["fx_effect_nok"] or 0 for c in s["closed"]), "hit_rate": len(wins) / n,
                          "nav_series": [[r["date"], _f(r["nav"]), _f(r["bench_index"])] for r in navs if _f(r.get("nav")) is not None]}
    return out


def write_json(path: Path) -> None:
    path.write_text(json.dumps(summary(), ensure_ascii=False, default=str))
