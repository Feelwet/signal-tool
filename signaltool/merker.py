"""Merkelogg (AnalBot 02.12, forhåndsregistrering v1: reports/forhandsregistrering_merker_2026-12-02.md).

Hver natt én rad per ticker i Oslo-universet i logs/merker_logg.csv (bare tillegg). Merkene VISES IKKE på siden og leses ikke
av site-byggingen. Ingen kategoriregel, signaltype eller tall-tekst endres. Terskler (låst i fila, endres ikke her):

  Likviditet (lav)  median(Close × Volume) siste 20 handelsdager (NOK) < 2 000 000        Yahoo dagshistorikk
  Emisjon           Newsweb-tittel «private placement|rettet emisjon» (ikke handels-/innsidemelding), siste 60 handelsdager
  Short             aggregert netto short % (siste registrerte) ≥ 2,0                    Finanstilsynet SSR
  Penny             sluttkurs < 5,00 NOK                                                  Yahoo dagshistorikk

Univers: signaltool/oslo_universe.txt (samme som oslo_flags) uten OSEBX.OL (referanse), uten fond (Yahoo quoteType ETF i
snapshotet), uten site_config/tvangsinnlosning.csv. Kun Oslo; US-tickere får ingen merker. Delistede (verdikjede-rettelse
listed=false) beholdes med delistet=1.

Manglende kilde = TOM verdi (aldri 0): kolonnen og merket som avhenger av den står tom. Bare lukkede bars (børsens stengetid + 30 min,
closedbars.ok). Aldri omskriv eksisterende rader; samme (date, ticker) to ganger gir ingen duplikat (første rad vinner).
"""
from __future__ import annotations

import csv
import io
import logging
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
STALE_DAYS = 7            # siste lukkede bar eldre enn 7 kalenderdager før felles siste handelsdag = foreldet: penny og delistet=0 settes ikke
EMISJON_TDAYS = 60
BENCH = "OSEBX.OL"


def log_path() -> Path:
    return Path(config.LOGS) / "merker_logg.csv"


# ------------------------------------------------------------------------------------------------ univers
def universe(snap: dict | None = None, excluded=None, tickers=None) -> list[str]:
    """Oslo-universet uten referanseindeks, fond (quoteType ETF i snapshotet) og tvangsinnløsning. Sortert, unikt."""
    from .oslo_flags import universe_tickers
    from .overview import is_fund
    if excluded is None:
        from .ikke_rangert import excluded as _ex
        excluded = _ex()
    tick = set(universe_tickers() if tickers is None else tickers)
    funds = {e["ticker"] for e in (snap or {}).get("tickers") or [] if e.get("ticker") and is_fund(e)}
    return sorted(t for t in tick if t != BENCH and t.endswith(".OL") and t not in funds and t not in excluded)


# ------------------------------------------------------------------------------------------------ kurs
def closed_series(df: pd.DataFrame | None, sym: str, now: datetime) -> pd.DataFrame | None:
    """Close/Volume uten bars der børsens stengetid + 30 min ikke er passert (dagens bar før det er intradag)."""
    from . import closedbars
    if df is None or df.empty:
        return None
    df = df.tail(60)
    keep = [closedbars.ok(sym, d, now) for d in df.index]
    out = df.loc[keep, [c for c in ("Close", "Volume") if c in df.columns]].dropna(subset=["Close"])
    return out if len(out) else None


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
    """Median(Close × Volume) over de 20 felles handelsdagene. None når tickeren mangler bar eller volum på én av dem."""
    if df is None or len(cal) < ADV_DAYS or "Volume" not in df.columns:
        return None
    w = df.reindex(cal)
    t = (w["Close"] * w["Volume"])
    if t.isna().any():
        return None
    return float(t.median())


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
               tickers: list[str] | None = None, delisted: set | None = None) -> tuple[list[dict], dict]:
    """Rader for alle tickere i universet (en per ticker) + dekning/manglende-tall per kilde."""
    from .categories import _d
    now = now or datetime.now(timezone.utc)
    day = _d(snap.get("date")) or date.today()
    tick = universe(snap) if tickers is None else tickers
    if delisted is None:
        try:
            from .ov_changes import _delisted
            delisted = _delisted(day.isoformat())
        except Exception as ex:   # noqa: BLE001
            log.warning("merker: delisted-kilde feilet: %s", ex)
            delisted = set()
    ser = {t: s for t in tick if (s := closed_series((prices or {}).get(t), t, now)) is not None}
    cal = common_calendar(ser)
    emis, emis_status = emisjon_events(nw, day)
    shorts, unresolved, sinfo = short_lookup(sh, nw)
    rows = []
    for t in tick:
        s = ser.get(t)
        close = None if s is None else float(s["Close"].iloc[-1])
        pdate = "" if s is None else s.index[-1].date().isoformat()
        adv = adv20(s, cal)
        r = dict.fromkeys(COLUMNS, "")
        r.update(date=day.isoformat(), ticker=t, price_date=pdate, close=_fmt(close), adv20_nok=_fmt(adv, 2))
        if adv is not None:
            r["likv"] = int(adv < ADV_MAX)
        if emis is not None:
            r["emisjon"] = int(t in emis)
        if shorts is not None:
            if t in shorts:
                r["short_pct"] = _fmt(shorts[t], 2)
                r["short"] = int(shorts[t] >= SHORT_MIN)
            elif not unresolved:      # ingen registrert posisjon ≥ 0,5 % og ingen uløst utsteder over 2,0 %: under grensen
                r["short"] = 0
        fresh = close is not None and bool(cal) and s.index[-1] >= cal[-1] - pd.Timedelta(days=STALE_DAYS)
        if fresh:
            r["penny"] = int(close < PENNY_MAX)
        if t in delisted:
            r["delistet"] = 1
        elif fresh:
            r["delistet"] = 0
        rows.append(r)
    miss = lambda k: sum(1 for r in rows if r[k] == "")
    info = {"date": day.isoformat(), "n": len(rows), "kalender": [str(d.date()) for d in cal[:1] + cal[-1:]],
            "likv_1": sum(1 for r in rows if r["likv"] == 1), "emisjon_1": sum(1 for r in rows if r["emisjon"] == 1),
            "short_1": sum(1 for r in rows if r["short"] == 1), "penny_1": sum(1 for r in rows if r["penny"] == 1),
            "delistet_1": sum(1 for r in rows if r["delistet"] == 1),
            "mangler_kurs": miss("close"), "mangler_penny": miss("penny"), "mangler_adv20": miss("adv20_nok"), "mangler_emisjon": miss("emisjon"),
            "mangler_short": miss("short"), "emisjon_status": emis_status, "short_info": sinfo, "short_register": shorts is not None}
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
