"""«Siden 1. opptak» (AnalBot CLEAR 21.12.2026 + UxBot låst spec):
Ren kursutvikling siden første gang en ticker dukket opp i logs/categories.csv (uavhengig av pauser/runder imellom).

Bindende målekrav fra AnalBot:
1. Første opptak = første dato tickeren dukket opp i logs/categories.csv (ikke kategori 'tema'), med opprinnelig kategori og price_date.
2. Kontekst per ticker = første opptaksdato, innkurs, siste kurs, avkastning i %, antall runder inn/ut + dager på lista, og dagens status (På lista nå / Ute nå).
3. Ærlig merking & datakvalitet:
   - Tydelig merket som ren kursutvikling siden første observasjon (uten kostnader eller stop-loss), ikke porteføljeavkastning.
   - Tickere i config.PRICE_HOLD (f.eks. TECH.OL), manglende fersk kurs (> 10 kalenderdager gammel) eller ubekreftet sluttkurs (close_valid / closedbars) vises som «–».
"""
from __future__ import annotations

import csv
from datetime import date, datetime
from html import escape as E
from pathlib import Path

from . import close_valid as CV
from . import closedbars as CB
from . import ov_changes as CHG
from .config import LOGS, PRICE_HOLD

CAT_NO = {"kjop": "Kjøp", "hold": "Hold", "watch": "Følg"}
FOOTNOTE = "Ren kursutvikling siden første dag på lista (uten kostnader/stop-loss), ikke porteføljeavkastning."
STALE_DAYS = 10


def _dm(d: str | None) -> str:
    s = str(d or "")
    return f"{s[8:10]}.{s[5:7]}" if len(s) >= 10 else "–"


def _dmy(d: str | None) -> str:
    s = str(d or "")
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if len(s) >= 10 else "–"


def _f(v) -> float | None:
    try:
        x = float(v)
        return x if x == x and x > 0 else None
    except (TypeError, ValueError):
        return None


def _px_str(v: float | None, cur: str = "") -> str:
    if v is None:
        return "–"
    dec = 4 if abs(v) < 1 else 2
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    return f"{s} {cur}".strip()


def fmt_pct(ret: float | None) -> tuple[str, str]:
    """Returner (tekst, css_klasse) med ekte minustegn U+2212. Positiv = 'up', negativ = 'down', ellers ''."""
    if ret is None:
        return "–", ""
    r = round(ret * 100.0, 1)
    if r == 0.0:
        return "0,0 %", ""
    if r > 0:
        return f"+{r:.1f} %".replace(".", ","), "up"
    return f"−{abs(r):.1f} %".replace(".", ","), "down"


def _load_cat_rows(path: Path | None = None) -> list[dict]:
    p = Path(path or (LOGS / "categories.csv"))
    if not p.exists():
        return []
    out = []
    with p.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "").strip()
            t = (r.get("ticker") or "").strip()
            cat = (r.get("category") or "").strip()
            if d and t and cat != "tema":
                out.append(r)
    return out


def _load_portfolio_closes(logs: Path | None = None) -> dict[str, tuple[str, float]]:
    """Siste kjente (dato, sluttkurs) per ticker fra logs/portfolio_closes.csv som ekstra fallback for utgåtte tickere."""
    p = Path(logs or LOGS) / "portfolio_closes.csv"
    if not p.exists():
        return {}
    out: dict[str, tuple[str, float]] = {}
    with p.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = (r.get("ticker") or "").strip()
            d = (r.get("date") or "").strip()[:10]
            v = _f(r.get("close"))
            if t and d and v is not None:
                prev = out.get(t)
                if prev is None or d >= prev[0]:
                    out[t] = (d, v)
    return out


def _is_fresh(d: str | None, ref_day: date) -> bool:
    if not d or len(d) < 10:
        return False
    try:
        return (ref_day - date.fromisoformat(d[:10])).days <= STALE_DAYS
    except ValueError:
        return False


def _entry_price_for(
    ticker: str,
    first_row: dict,
    series: list[tuple[str, float | None]] | None,
    now: datetime | None,
    times: dict,
    ref_day: date,
) -> tuple[float | None, str | None, str]:
    """Returner (innkurs, price_date, reason_if_missing). Samme prisgrunnlag som kursgraf/since/close_valid."""
    pd_ = (first_row.get("price_date") or "").strip()[:10] or None
    if not pd_:
        return None, None, "mangler innkursdato"
    if now is not None and not CB.ok(ticker, pd_, now):
        return None, pd_, "venter på første sluttkurs"
    # 1) Yahoo dagshistorikk (samme serie som kursgrafen)
    if series:
        for d, v in series:
            if d == pd_ and v is not None and v > 0:
                return float(v), pd_, ""
    # 2) Fallback: logget kurs i categories.csv kun dersom bekreftet sluttkurs (close_valid)
    lp = _f(first_row.get("price"))
    if lp is not None:
        seen = CV.first_seen(times, ticker, pd_, lp) if times else None
        if seen is not None:
            if CV.is_close(ticker, pd_, seen):
                return lp, pd_, ""
            return None, pd_, "ubekreftet sluttkurs ved 1. opptak"
        # Når price_log_times mangler (f.eks. enhetstester), godta bare historiske dager før ref_day
        try:
            if date.fromisoformat(pd_) < ref_day or (now is not None and CB.ok(ticker, pd_, now)):
                return lp, pd_, ""
        except ValueError:
            pass
    return None, pd_, "mangler bekreftet innkurs"


def _last_price_for(
    ticker: str,
    series: list[tuple[str, float | None]] | None,
    snap_entry: dict | None,
    pf_close: tuple[str, float] | None,
    now: datetime | None,
    ref_day: date,
) -> tuple[float | None, str | None, str]:
    """Returner (siste_lukkede_kurs, siste_dato, reason_if_missing). Kun bekreftet og fersk sluttkurs."""
    # 1) Yahoo-serie via closedbars.last (garantert etter stengetid + 30 min)
    if series:
        bar = CB.last(series, ticker, now)
        if bar is not None:
            v, d = (bar[0], bar[1]) if isinstance(bar[1], str) else (bar[1], bar[0])
            v = _f(v)
            if v is not None and v > 0 and _is_fresh(d, ref_day):
                return float(v), d, ""
            return None, d, "mangler fersk sluttkurs"
    # 2) Snapshot stats (for tester / når Yahoo-serie ikke er lastet)
    if snap_entry:
        st = snap_entry.get("stats") or {}
        v = _f(st.get("close"))
        d = str(st.get("last_date") or "")[:10] or None
        if v is not None and d and _is_fresh(d, ref_day):
            if now is None or CB.ok(ticker, d, now):
                return v, d, ""
            return None, d, "ubekreftet sluttkurs"
    # 3) Portfolio closes fallback (for utgåtte tickere med fersk logget sluttkurs)
    if pf_close:
        d, v = pf_close
        if _is_fresh(d, ref_day) and (now is None or CB.ok(ticker, d, now)):
            return v, d, ""
    return None, None, "mangler fersk sluttkurs"


def compute_all(
    *,
    cat_path: Path | None = None,
    pxs: dict | None = None,
    snap: dict | None = None,
    now: datetime | None = None,
    times: dict | None = None,
    logs: Path | None = None,
) -> dict[str, dict]:
    """Beregn «Siden 1. opptak» for alle tickere i logs/categories.csv (uten tema-rader)."""
    rows = _load_cat_rows(cat_path)
    if not rows:
        return {}
    by_ticker: dict[str, list[dict]] = {}
    by_date: dict[str, set[str]] = {}
    for r in rows:
        d, t = r["date"].strip(), r["ticker"].strip()
        by_ticker.setdefault(t, []).append(r)
        by_date.setdefault(d, set()).add(t)

    last_run = max(by_date)
    ref_str = str((snap or {}).get("date") or last_run)[:10]
    try:
        ref_day = date.fromisoformat(ref_str)
    except ValueError:
        ref_day = date.today()

    periods_map = CHG.periods(by_date)
    snap_by_t = {e["ticker"]: e for e in ((snap or {}).get("tickers") or []) if e.get("ticker")}
    pf_closes = _load_portfolio_closes(logs)
    if times is None:
        try:
            times = CV.load()
        except Exception:
            times = {}

    out: dict[str, dict] = {}
    for t, trs in by_ticker.items():
        trs.sort(key=lambda r: r["date"])
        first_row = trs[0]
        last_row = trs[-1]
        first_date = first_row["date"].strip()
        first_cat_raw = (first_row.get("category") or "").strip().lower()
        first_cat = CAT_NO.get(first_cat_raw, first_cat_raw or "–")
        unique_days = sorted({r["date"].strip() for r in trs})
        pers = periods_map.get(t) or []
        rounds = max(1, len(pers))
        on_list = last_run in unique_days or (t in snap_by_t)

        rec: dict = {
            "ticker": t,
            "first_date": first_date,
            "first_category": first_cat,
            "first_price_date": (first_row.get("price_date") or "").strip()[:10] or None,
            "last_list_date": last_row["date"].strip(),
            "rounds": rounds,
            "days_on_list": len(unique_days),
            "on_list": on_list,
            "status": "På lista nå" if on_list else "Ute nå",
            "entry_price": None,
            "last_price": None,
            "last_price_date": None,
            "ret": None,
            "state": "ok",
            "reason": "",
        }

        if t in PRICE_HOLD:
            rec["state"] = "hold"
            rec["reason"] = "kurs under kontroll"
            out[t] = rec
            continue

        ser = (pxs or {}).get(t)
        ep, epd, ereason = _entry_price_for(t, first_row, ser, now, times, ref_day)
        lp, lpd, lreason = _last_price_for(t, ser, snap_by_t.get(t), pf_closes.get(t), now, ref_day)
        rec["entry_price"] = ep
        rec["first_price_date"] = epd
        rec["last_price"] = lp
        rec["last_price_date"] = lpd

        if ep is not None and lp is not None and ep > 0:
            rec["ret"] = (lp / ep) - 1.0
            rec["state"] = "ok"
        else:
            rec["state"] = "missing"
            rec["reason"] = ereason or lreason or "mangler bekreftet sluttkurs"
        out[t] = rec
    return out


def sub_overview(fe: dict | None) -> str:
    """Undertekst på Oversikt (1280 px): '<dd.mm> · <N> r.' eller 'Ny <dd.mm>' ved 1 runde."""
    if not fe:
        return ""
    dm = _dm(fe.get("first_date"))
    r = int(fe.get("rounds") or 1)
    return f"Ny {dm}" if r <= 1 else f"{dm} · {r} r."


def sub_tickere(fe: dict | None) -> str:
    """Sekundærlinje på Kandidater / Gått ut: '<N> runder · <D> d' eller '1. opptak <dd.mm>' ved 1 runde."""
    if not fe:
        return ""
    r = int(fe.get("rounds") or 1)
    d = int(fe.get("days_on_list") or 1)
    if r <= 1:
        return f"1. opptak {_dm(fe.get('first_date'))}"
    return f"{r} runder · {d} d"


DAY1_TXT = "– (opptaksdag)"   # AnalBot + UxBot CLEAR 22.12: 0 handelsdager maalt (inngangsdato == siste kursdato)


def is_day1(entry_px_date, last_px_date) -> bool:
    """True naar inngangens kursdato er samme dag som siste sluttkurs (0 handelsdager maalt)."""
    a, b = str(entry_px_date or "")[:10], str(last_px_date or "")[:10]
    return bool(a) and a == b


def is_day1_entry(fe: dict | None) -> bool:
    """True naar fe har bekreftet kurs, men inntaksdato == siste kursdato (0 handelsdager maalt)."""
    if not fe:
        return False
    if fe.get("entry_price") is None and fe.get("ret") is None:
        return False
    return is_day1(fe.get("first_price_date") or fe.get("first_date"), fe.get("last_price_date"))


def fmt_fe(fe: dict | None) -> tuple[str, str]:
    """Visningstekst og css-klasse for 'Siden 1. opptak'. Opptaksdag gir alltid '– (opptaksdag)', aldri 0,0 %."""
    if not fe:
        return "–", ""
    if is_day1_entry(fe):
        return DAY1_TXT, ""
    return fmt_pct(fe.get("ret"))


def cell_html(fe: dict | None, *, mode: str = "tickere") -> str:
    """Rendrer <td class="n6-fe ..."> eller kompakt innhold for 'Siden 1. opptak'."""
    if not fe:
        return '<td class="num n6-fe" data-fe=""><span class="fe-val">–</span></td>'
    day1 = is_day1_entry(fe)
    txt, cls = fmt_fe(fe)
    sub = sub_overview(fe) if mode == "overview" else sub_tickere(fe)
    val_attr = "" if day1 else (f'{fe["ret"]:.6f}' if fe.get("ret") is not None else "")
    tip = fe.get("reason") or f'1. opptak {_dmy(fe.get("first_date"))} ({fe.get("first_category")}) · {fe.get("rounds")} runder · {fe.get("days_on_list")} d'
    sub_h = f'<span class="fe-sub">{E(sub)}</span>' if sub else ""
    return (
        f'<td class="num n6-fe" data-fe="{E(val_attr)}" title="{E(tip)}">'
        f'<span class="fe-val {cls}">{E(txt)}</span>{sub_h}</td>'
    )


def mobile_inline_html(fe: dict | None) -> str:
    """Mobil-rad for aksjekort: 'Siden 1. opptak +14,2 % · 3 runder · 18 d'."""
    if not fe:
        return '<span class="fe-mob">Siden 1. opptak <strong class="fe-val">–</strong></span>'
    txt, cls = fmt_fe(fe)
    sub = sub_tickere(fe)
    sub_part = f" · {E(sub)}" if sub else ""
    return f'<span class="fe-mob">Siden 1. opptak <strong class="fe-val {cls}">{E(txt)}</strong>{sub_part}</span>'


def since_item_html(label: str, val: str, cls: str, parts: list[str]) -> str:
    """Ett felt i den smale stripa: «Siden 1. opptak +14,2 % · Inn 02.11.2026 (Følg) · 10,00 → 11,42 NOK · 1 runde» (UxBot 22.12)."""
    return (f'<div class="td-si"><span class="td-si-l">{E(label)}</span><strong class="td-si-v{" " + cls if cls else ""}">{E(val)}</strong>'
            f'<span class="td-si-d">{" · ".join(f"<span>{E(p)}</span>" for p in parts if p)}</span></div>')


def px_arrow(a: float | None, b: float | None, cur: str = "") -> str:
    return f"{_px_str(a)} → {_px_str(b, cur)}"


def kpi_tile_html(fe: dict | None, cur: str = "") -> str:
    """«Siden 1. opptak» i stripa over grafen på tickersiden."""
    if not fe:
        return since_item_html("Siden 1. opptak", "–", "", ["Ikke logget i kandidatlista"])
    txt, cls = fmt_pct(fe.get("ret"))
    ep, lp = fe.get("entry_price"), fe.get("last_price")
    if ep is not None and is_day1(fe.get("first_price_date"), fe.get("last_price_date")):
        txt, cls = DAY1_TXT, ""
    r = int(fe.get("rounds") or 1)
    return since_item_html("Siden 1. opptak", txt, cls, [
        f'Inn {_dmy(fe.get("first_date"))} ({fe.get("first_category") or "–"})',
        px_arrow(ep, lp, cur) if ep is not None and lp is not None else (fe.get("reason") or "kurs mangler"),
        "1 runde" if r == 1 else f"{r} runder"])


CSS = """
.fe-val{font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.fe-val.up{color:#4ade80}
.fe-val.down{color:#f87171}
.fe-sub{display:block;font-size:12px;line-height:15px;color:#94a3b8;font-weight:400;white-space:nowrap}
.fe-note{margin:8px 0 0;font-size:12px;line-height:17px;color:#94a3b8}
.fe-mob{display:inline-flex;align-items:center;gap:4px;font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap;font-variant-numeric:tabular-nums}
.fe-mob strong{font-weight:600}
"""
