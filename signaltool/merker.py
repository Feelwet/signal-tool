"""Merkelogg (AnalBot 02.12, forhåndsregistrering v1: reports/forhandsregistrering_merker_2026-12-02.md).

Hver natt én rad per ticker i Oslo-universet i logs/merker_logg.csv (bare tillegg). Merkene VISES IKKE på siden og leses ikke
av site-byggingen. Ingen kategoriregel, signaltype eller tall-tekst endres. Terskler (låst i fila, endres ikke her):

  Likviditet (lav)  median(Close × Volume) siste 20 handelsdager (NOK) < 2 000 000        Yahoo dagshistorikk
  Emisjon           Newsweb-tittel «private placement|rettet emisjon» (ikke handels-/innsidemelding), siste 60 handelsdager
  Short             aggregert netto short % (siste registrerte) ≥ 2,0                    Finanstilsynet SSR
  Penny             sluttkurs < 5,00 NOK                                                  Yahoo dagshistorikk

Univers: signaltool/oslo_universe.txt (samme som oslo_flags) uten OSEBX.OL (referanse), uten fond (Yahoo quoteType ETF/ETN/MUTUALFUND
for *alle* tickere i lista, cachet i data/cache/quote_type_ol.json; snapshot brukes bare som én kilde), uten
site_config/tvangsinnlosning.csv. Ukjent quoteType diktes ikke opp og beholdes i universet. Kun Oslo; US-tickere får ingen merker.
Delistede beholdes med delistet=1: verdikjede-rettelse listed=false, eller bekreftet strøket i site_config/strykning.csv
(Newsweb-melding + siste handelsdag; CADLR.OL står i fila uten delistet=1 til vedtak 10.12). Yahoo-barer etter siste_handelsdag
brukes ikke. Når delistet=1 eller close er tom, står likv, emisjon, short og penny tomme (raden telles verken som merket eller umerket).

Manglende kilde = TOM verdi (aldri 0): kolonnen og merket som avhenger av den står tom. Bare lukkede bars (børsens stengetid + 30 min,
closedbars.ok). Siste lukkede bar mer enn 5 handelsdager eldre enn forventet Oslo-sesjon (freshness.expected_session): close,
adv20_nok, likv og penny står tomme (samme når bar mangler). I adv20 telles en dag i den felles 20-dagerskalenderen der tickeren
mangler bar (typisk Yahoo volum 0 og tom Close, fjernet av closed_series.dropna) som omsetning 0 — forutsatt at tickeren har en
lukket bar innenfor 5 handelsdager (bar_usable) og ikke er strøket (delistet) eller suspendert. Det finnes ingen egen
suspendert-kilde i repoet (ingen liste, ingen felt); suspendert dekkes i praksis av stale-regelen (CADLR.OL, siste bar 5.11, forblir
tom). Aldri omskriv eksisterende rader; samme (date, ticker) to ganger gir ingen duplikat (første rad vinner).
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import config

log = logging.getLogger(__name__)

COLUMNS = ["date", "ticker", "price_date", "close", "adv20_nok", "likv", "emisjon", "short_pct", "short", "penny", "delistet"]
ADV_MAX = 2_000_000.0     # likv = 1 når median omsetning < 2 000 000 NOK (strengt under)
SHORT_MIN = 2.0           # short = 1 når aggregert netto short ≥ 2,0 % (like over eller lik)
PENNY_MAX = 5.0           # penny = 1 når sluttkurs < 5,00 NOK (strengt under)
ADV_DAYS = 20
STALE_TDAYS = 5           # close/adv20/likv/penny tomme når siste lukkede bar er > 5 handelsdager eldre enn forventet Oslo-sesjon
EMISJON_TDAYS = 60
BENCH = "OSEBX.OL"
FUND_TYPES = frozenset({"ETF", "ETN", "MUTUALFUND"})
QUOTE_CACHE = "quote_type_ol.json"


def log_path() -> Path:
    """Standard: <LOGS>/merker_logg.csv. MERKER_LOGG overstyrer stien (brukes av tester for å isolere loggen)."""
    env = os.environ.get("MERKER_LOGG")
    return Path(env) if env else Path(config.LOGS) / "merker_logg.csv"


# ------------------------------------------------------------------------------------------------ univers / quoteType
def quote_cache_path() -> Path:
    return Path(config.CACHE) / QUOTE_CACHE


def _norm_qt(v) -> str | None:
    s = str(v or "").strip().upper()
    return s or None


def _types_from_snap(snap: dict | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for e in (snap or {}).get("tickers") or []:
        t, q = e.get("ticker"), _norm_qt((e.get("decision") or {}).get("quoteType"))
        if t and q:
            out[t] = q
    return out


def _load_quote_cache(path: Path | None = None) -> dict[str, str | None]:
    import json
    p = Path(path or quote_cache_path())
    if not p.exists():
        return {}
    try:
        j = json.loads(p.read_text())
        raw = j.get("types", j) if isinstance(j, dict) else {}
        return {str(k): _norm_qt(v) for k, v in raw.items()}
    except Exception as ex:  # noqa: BLE001
        log.warning("quoteType-cache uleselig: %s", ex)
        return {}


def _save_quote_cache(types: dict, path: Path | None = None) -> None:
    import json
    p = Path(path or quote_cache_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "types": {k: types[k] for k in sorted(types)}}, ensure_ascii=False, indent=1))


def _fetch_quote_types(tickers: list[str]) -> dict[str, str | None]:
    """Yahoo v7/finance/quote (feltet quoteType) i bunter, via yfinance-sesjonen (crumb/cookie, samme som pipelinen).
    Mangler/feil = ikke med (ukjent, diktes ikke opp)."""
    import yfinance as yf
    out: dict[str, str | None] = {}
    data = yf.Ticker(tickers[0] if tickers else "OSEBX.OL")._data
    url = "https://query1.finance.yahoo.com/v7/finance/quote?"
    for i in range(0, len(tickers), 40):
        batch = tickers[i:i + 40]
        try:
            j = data.get_raw_json(url, params={"symbols": ",".join(batch), "fields": "symbol,quoteType", "formatted": "false"})
        except Exception as ex:  # noqa: BLE001
            log.warning("quoteType-henting feilet for %s…: %s", batch[0], ex)
            continue
        for q in ((j or {}).get("quoteResponse") or {}).get("result") or []:
            sym = q.get("symbol")
            if sym:
                out[str(sym)] = _norm_qt(q.get("quoteType"))
    return out


def quote_types(tickers: list[str] | None = None, snap: dict | None = None, fetch: bool = True,
                cache: Path | None = None, types: dict | None = None) -> tuple[dict[str, str | None], dict]:
    """Yahoo quoteType for alle gitte tickere. Rekkefølge: eksplisitt types, deretter cache, deretter snapshot, deretter henting.
    Ukjent = None (diktes ikke opp som EQUITY). info: funds, unknown, other, fetched."""
    from .oslo_flags import universe_tickers
    tick = list(dict.fromkeys(tickers if tickers is not None else universe_tickers()))
    out: dict[str, str | None] = {t: None for t in tick}
    if cache is not False:
        out.update({k: v for k, v in _load_quote_cache(None if cache is None else cache).items() if k in out or not tick})
        if not tick:
            out = _load_quote_cache(None if cache is None else cache)
    for k, v in _types_from_snap(snap).items():
        if k in out:
            out[k] = v
    if types is not None:
        out.update({k: _norm_qt(v) for k, v in types.items() if k in out or not tick})
    missing = [t for t in tick if t not in out or out[t] is None]
    fetched = 0
    if fetch and missing:
        got = _fetch_quote_types(missing)
        fetched = len(got)
        out.update(got)
        if cache is not False:
            saved = _load_quote_cache(None if cache is None else cache)
            saved.update({t: out[t] for t in tick if out.get(t) is not None})
            _save_quote_cache(saved, None if cache is None else cache)
    funds = sorted(t for t in tick if out.get(t) in FUND_TYPES)
    other = {t: out[t] for t in tick if out.get(t) and out[t] not in FUND_TYPES and out[t] != "EQUITY"}
    unknown = sorted(t for t in tick if not out.get(t))
    info = {"n": len(tick), "funds": funds, "fund_types": {t: out[t] for t in funds},
            "mutualfund": [t for t in funds if out.get(t) == "MUTUALFUND"],
            "other": other, "unknown": unknown, "fetched": fetched}
    return out, info


def universe(snap: dict | None = None, excluded=None, tickers=None, types: dict | None = None,
             fetch: bool = True) -> list[str]:
    """Oslo-universet uten referanseindeks, fond (Yahoo quoteType ETF/ETN/MUTUALFUND for hele lista) og tvangsinnløsning."""
    from .oslo_flags import universe_tickers
    if excluded is None:
        from .ikke_rangert import excluded as _ex
        excluded = _ex()
    tick = set(universe_tickers() if tickers is None else tickers)
    qt, _ = quote_types(sorted(tick), snap=snap, fetch=fetch, types=types)
    funds = {t for t, q in qt.items() if q in FUND_TYPES}
    return sorted(t for t in tick if t != BENCH and t.endswith(".OL") and t not in funds and t not in excluded)


# ------------------------------------------------------------------------------------------------ kurs
def closed_series(df: pd.DataFrame | None, sym: str, now: datetime, last: date | None = None) -> pd.DataFrame | None:
    """Close/Volume uten bars der børsens stengetid + 30 min ikke er passert, og uten bars etter siste_handelsdag
    (site_config/strykning.csv) når den er kjent."""
    from . import closedbars
    if df is None or df.empty:
        return None
    if last is None:
        from .strykning import last_trading_day
        last = last_trading_day(sym)
    df = df.tail(90) if last is not None else df.tail(60)
    keep = []
    for d in df.index:
        dd = d.date() if hasattr(d, "date") else date.fromisoformat(str(d)[:10])
        if last is not None and dd > last:
            keep.append(False)
            continue
        keep.append(closedbars.ok(sym, d, now))
    out = df.loc[keep, [c for c in ("Close", "Volume") if c in df.columns]].dropna(subset=["Close"])
    return out if len(out) else None


def bar_usable(pdate, now: datetime) -> bool:
    """True når siste lukkede bar er høyst 5 handelsdager eldre enn forventet Oslo-sesjon. Ingen bar / ukjent sesjon = False."""
    from .freshness import expected_session, tdays_old
    exp = expected_session("OSEBX.OL", now)
    n = tdays_old(pdate, exp)
    return n is not None and n <= STALE_TDAYS


def common_calendar(series: dict[str, pd.DataFrame]) -> list:
    """De siste 20 handelsdagene felles for universet: datoer der minst halvparten av tickerne har en lukket bar."""
    if not series:
        return []
    cnt: dict = {}
    for df in series.values():
        for d in df.index[-60:]:
            cnt[d] = cnt.get(d, 0) + 1
    need = len(series) / 2
    days = sorted(d for d, n in cnt.items() if n >= need)
    return days[-ADV_DAYS:]


def adv20(df: pd.DataFrame | None, cal: list) -> float | None:
    """Median(Close × Volume) over de 20 felles handelsdagene.

    En dag i kalenderen der tickeren mangler bar (ingen rad, eller tom Close etter
    closed_series.dropna — typisk Yahoo volum 0 og tom Close) telles som omsetning 0.
    Kalleren setter adv til None når siste bar ikke er bar_usable eller tickeren er
    strøket: >5 handelsdager = tom, delistet = tom. Suspendert dekkes i praksis av
    stale-regelen; det finnes ingen egen suspendert-kilde. Manglende Volume på en
    eksisterende bar (Close til stede) gir fortsatt None.
    """
    if df is None or len(cal) < ADV_DAYS or "Volume" not in df.columns:
        return None
    w = df.reindex(cal)
    present = w["Close"].notna()
    if present.any() and w.loc[present, "Volume"].isna().any():
        return None
    turn = (w["Close"] * w["Volume"]).where(present, 0.0)
    return float(turn.median())


# ------------------------------------------------------------------------------------------------ Emisjon (Newsweb)
def emisjon_events(nw: pd.DataFrame | None, today: date) -> tuple[set | None, str]:
    """({tickere med første rettet-emisjon-melding siste 60 handelsdager}, status). None når Newsweb mangler eller ikke dekker
    60 handelsdager bakover (da er emisjon ukjent, ikke 0). Samme regel som oslo_flags.newsweb_events (research H29)."""
    from .oslo_flags import newsweb_events
    if nw is None or len(nw) == 0:
        return None, "mangler"
    first = pd.to_datetime(nw["published"], utc=True).dt.tz_convert("Europe/Oslo").min().date()
    if first > today - timedelta(days=int(EMISJON_TDAYS * 7 / 5)):
        return None, f"dekker ikke 60 handelsdager (eldste melding {first})"
    return {t for t, ev in newsweb_events(nw, today).items() if ev.get("placement")}, "ok"


# ------------------------------------------------------------------------------------------------ Short (Finanstilsynet)
_EXTRA = re.compile(r"\b(p f|corp|corporation|a s|n v|nv|bermuda|plc|company)\b")


def _norm2(name: str) -> str:
    """Strengere navnenormalisering enn collectors.shorts._norm (umlaut, p/f, corp., A/S ...). Bare eksakt likhet."""
    from .collectors.shorts import _norm
    n = (name or "").lower().replace("ö", "o").replace("ø", "o").replace("ä", "a").replace("å", "a").replace("æ", "ae")
    n = _norm(n)
    n = _EXTRA.sub(" ", n)
    return re.sub(r"\s+", " ", n).strip()


def short_lookup(sh: pd.DataFrame | None, nw: pd.DataFrame | None) -> tuple[dict | None, bool, dict]:
    """(ticker -> short_pct siste registrerte, uløste_over_grensen, info). None når registeret mangler.
    Registeret lister bare utstedere med posisjoner ≥ 0,5 %: en ticker uten rad har ingen rapportert posisjon.
    uløste_over_grensen = en utsteder med siste short ≥ 2,0 % som ikke lar seg koble til en ticker (da kan ikke fravær
    i registeret tolkes som «under 2,0 %» for noen ticker)."""
    if sh is None or len(sh) == 0 or "short_pct" not in sh.columns:
        return None, True, {"issuers": 0, "mapped": 0, "unmapped": 0, "unresolved_ge2": 0}
    sh = sh.copy()
    if "ticker" not in sh.columns:
        sh["ticker"] = None
    # 2. pass: utstedere uten ticker fra pipeline-koblingen, eksakt likhet på strengere normalisert navn mot Newsweb-utstedere
    if nw is not None and len(nw) and {"issuer", "issuer_name"} <= set(nw.columns):
        lut = {}
        for iss, nm in nw.drop_duplicates("issuer")[["issuer", "issuer_name"]].itertuples(index=False):
            lut.setdefault(_norm2(str(nm)), set()).add(str(iss))
        for i, r in sh[sh["ticker"].isna()].iterrows():
            c = lut.get(_norm2(str(r["issuer"])), set())
            if len(c) == 1:
                sh.at[i, "ticker"] = f"{next(iter(c))}.OL"
    mapped = sh[sh["ticker"].notna()]
    un = sh[sh["ticker"].isna()]
    out: dict = {}
    for r in mapped.itertuples():
        if r.ticker in out and out[r.ticker][1] >= str(r.last_change):   # to utstedere på samme ticker: nyeste registrering
            continue
        out[r.ticker] = (float(r.short_pct), str(r.last_change))
    unres = int((un["short_pct"].astype(float) >= SHORT_MIN).sum())
    return {t: v[0] for t, v in out.items()}, bool(unres), {"issuers": len(sh), "mapped": len(mapped), "unmapped": len(un), "unresolved_ge2": unres}


# ------------------------------------------------------------------------------------------------ rader
def _fmt(x, nd: int | None = None) -> str:
    if x is None or (isinstance(x, float) and x != x):
        return ""
    return f"{x:.{nd}f}" if nd is not None else repr(round(float(x), 4))   # Yahoo-float32-støy (411.7999878) avrundes til 4 desimaler


def build_rows(snap: dict, prices: dict, nw: pd.DataFrame | None, sh: pd.DataFrame | None, now: datetime | None = None,
               tickers: list[str] | None = None, delisted: set | None = None, types: dict | None = None,
               fetch: bool = True) -> tuple[list[dict], dict]:
    """Rader for alle tickere i universet (en per ticker) + dekning/manglende-tall per kilde."""
    from .categories import _d
    now = now or datetime.now(timezone.utc)
    day = _d(snap.get("date")) or date.today()
    tick = universe(snap, tickers=tickers, types=types, fetch=fetch)
    if delisted is None:
        delisted = set()
        try:
            from .ov_changes import _delisted
            delisted |= set(_delisted(day.isoformat()))
        except Exception as ex:   # noqa: BLE001
            log.warning("merker: verdikjede-delistet feilet: %s", ex)
        try:
            from .strykning import delisted_set
            delisted |= set(delisted_set())
        except Exception as ex:   # noqa: BLE001
            log.warning("merker: strykning.csv feilet: %s", ex)
    ser = {t: s for t in tick if (s := closed_series((prices or {}).get(t), t, now)) is not None}
    cal = common_calendar(ser)
    emis, emis_status = emisjon_events(nw, day)
    shorts, unresolved, sinfo = short_lookup(sh, nw)
    rows = []
    for t in tick:
        s = ser.get(t)
        close = None if s is None else float(s["Close"].iloc[-1])
        pdate = "" if s is None else s.index[-1].date().isoformat()
        usable = close is not None and bar_usable(pdate, now)
        is_del = t in delisted
        adv = adv20(s, cal) if usable else None
        r = dict.fromkeys(COLUMNS, "")
        r.update(date=day.isoformat(), ticker=t, price_date=pdate)
        if usable:
            r["close"] = _fmt(close)
            r["adv20_nok"] = _fmt(adv, 2)
        # Når delistet=1 eller close er tom: de fire merkene står tomme (verken merket eller umerket).
        if usable and not is_del:
            if adv is not None:
                r["likv"] = int(adv < ADV_MAX)
            r["penny"] = int(close < PENNY_MAX)
            if emis is not None:
                r["emisjon"] = int(t in emis)
            if shorts is not None:
                if t in shorts:
                    r["short_pct"] = _fmt(shorts[t], 2)
                    r["short"] = int(shorts[t] >= SHORT_MIN)
                elif not unresolved:      # ingen registrert posisjon ≥ 0,5 % og ingen uløst utsteder over 2,0 %: under grensen
                    r["short"] = 0
        if is_del:
            r["delistet"] = 1
        elif usable:
            r["delistet"] = 0
        rows.append(r)
    miss = lambda k: sum(1 for r in rows if r[k] == "")
    info = {"date": day.isoformat(), "n": len(rows), "kalender": [str(d.date()) for d in cal[:1] + cal[-1:]],
            "likv_1": sum(1 for r in rows if r["likv"] == 1), "emisjon_1": sum(1 for r in rows if r["emisjon"] == 1),
            "short_1": sum(1 for r in rows if r["short"] == 1), "penny_1": sum(1 for r in rows if r["penny"] == 1),
            "delistet_1": sum(1 for r in rows if r["delistet"] == 1),
            "mangler_kurs": miss("close"), "mangler_penny": miss("penny"), "mangler_adv20": miss("adv20_nok"), "mangler_emisjon": miss("emisjon"),
            "mangler_short": miss("short"), "emisjon_status": emis_status, "short_info": sinfo, "short_register": shorts is not None}
    qt, qinfo = quote_types(tick, snap=snap, fetch=False, types=types)
    info["quote_types"] = qinfo
    return rows, info


def append_rows(rows: list[dict], path: Path | None = None) -> int:
    """Legger bare til rader hvis (date, ticker) ikke finnes. Eksisterende bytes røres aldri. Returnerer antall nye rader."""
    p = Path(path or log_path())
    have: set = set()
    needs_nl = False
    if p.exists() and p.stat().st_size:
        raw = p.read_bytes()
        needs_nl = not raw.endswith(b"\n")
        rd = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
        if rd[0] != COLUMNS:
            raise ValueError(f"{p.name}: kolonnene er {rd[0]}, forventet {COLUMNS}; rører ikke fila")
        have = {(r[0], r[1]) for r in rd[1:] if len(r) >= 2}
    new = [r for r in rows if (r["date"], r["ticker"]) not in have and not have.add((r["date"], r["ticker"]))]
    if not new and p.exists() and p.stat().st_size:
        return 0
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    if not p.exists() or not p.stat().st_size:
        w.writerow(COLUMNS)
    for r in new:
        w.writerow([r[c] for c in COLUMNS])
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("ab") as f:
        f.write((b"\n" if needs_nl else b"") + buf.getvalue().encode("utf-8"))
    return len(new)


def log_run(snap: dict, nw: pd.DataFrame | None = None, sh: pd.DataFrame | None = None, now: datetime | None = None,
            path: Path | None = None, prices: dict | None = None) -> dict:
    """Pipeline-inngang: bygger dagens rader fra det pipelinen allerede har hentet og legger dem til i loggen."""
    from .categories import _d
    if prices is None:
        from .oslo_flags import universe_prices
        prices = universe_prices(fetch=True, today=_d(snap.get("date")) or date.today())   # samme nøkkel som oslo_flags.apply: ingen ny henting
    rows, info = build_rows(snap, prices, nw, sh, now=now)
    info["nye_rader"] = append_rows(rows, path)
    return info


def run_summary(info: dict) -> str:
    return (f"merkelogg {info['date']}: {info['n']} tickere, {info['nye_rader']} nye rader; mangler kurs {info['mangler_kurs']}, penny {info['mangler_penny']}, "
            f"adv20 {info['mangler_adv20']}, emisjon {info['mangler_emisjon']}, short {info['mangler_short']}")
