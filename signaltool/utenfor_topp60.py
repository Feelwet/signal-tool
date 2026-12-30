"""Seksjon på Tickere: «Fortsatt aktiv, utenfor topp 60 (n)» (UxBot + AnalBot 30.12).

Viser aksjer tatt ut av topp 60 med code == "out_of_top60" og poengsum >= 1,5 på uttaksdagen,
innenfor siste 20 handelsdager, nyeste uttak først. Aksjer som er tilbake på lista tas ut
slik at ingen aksje vises to steder. Tom seksjon skjules helt.
"""
from __future__ import annotations

import csv
import datetime as dt
import html
from pathlib import Path
from typing import Callable

from . import graf0612 as G6
from . import mine as MINE
from . import names as NM
from .poengformat import fmt_poeng

ROOT = Path(__file__).resolve().parent.parent
EXITS_LOG = ROOT / "logs" / "list_exits.csv"
MIN_SCORE = 1.5
MAX_TRADING_DAYS = 20
SUBTITLE = (
    "Tatt ut fordi lista var full, ikke fordi signalet var borte. "
    "Vises mens vi måler. Ingen påstand om at de gjør det bedre."
)

CSS = (
    ".o60-sec{border-top:1px solid var(--line,#30363d);margin-top:4px;box-sizing:border-box;max-width:100%}"
    ".o60-sum{list-style:none;display:flex;align-items:center;gap:8px;min-height:44px;padding:10px 12px;"
    "cursor:pointer;font-weight:600;font-size:14px;color:var(--fg);box-sizing:border-box;user-select:none}"
    ".o60-sum::-webkit-details-marker{display:none}"
    ".o60-arr{display:inline-block;font-size:12px;color:var(--mut);transition:transform .15s}"
    ".o60-sec[open] .o60-arr{transform:rotate(90deg)}"
    ".o60-sub{margin:0 12px 10px;font-size:12px;color:var(--mut);line-height:1.4}"
    ".o60-head{display:grid;grid-template-columns:minmax(126px,1fr) 96px 96px 120px 44px;align-items:center;"
    "padding:6px 12px;font-size:12px;color:var(--mut);border-top:1px solid var(--line,#30363d);"
    "border-bottom:1px solid var(--line,#30363d);box-sizing:border-box}"
    ".o60-head .o60-h-sc{text-align:right}"
    ".o60-head .o60-h-dt,.o60-head .o60-h-dd{padding-left:12px}.o60-head span{white-space:nowrap}"
    ".o60-row{display:grid;grid-template-columns:minmax(0,1fr) 44px;align-items:center;height:40px;"
    "padding:0 12px;border-bottom:1px solid var(--line,#30363d);box-sizing:border-box}"
    ".o60-row:hover{background:rgba(127,127,127,.06)}"
    ".o60-a{display:grid;grid-template-columns:minmax(126px,1fr) 96px 96px 120px;align-items:center;"
    "height:40px;text-decoration:none;color:inherit;min-width:0;box-sizing:border-box}"
    ".o60-nm{display:flex;align-items:baseline;gap:6px;min-width:0;overflow:hidden;white-space:nowrap;"
    "text-overflow:ellipsis;font-size:14px}"
    ".o60-name{font-weight:600;overflow:hidden;text-overflow:ellipsis}"
    ".o60-tk{font-size:12px;color:var(--mut);flex:none}"
    ".o60-sc{text-align:right;font-variant-numeric:tabular-nums;font-size:13px}"
    ".o60-dt,.o60-dd{padding-left:12px;font-variant-numeric:tabular-nums;font-size:13px;color:var(--mut);white-space:nowrap}"
    ".o60-m2{display:none}"
    ".o60-star{display:flex;align-items:center;justify-content:center;width:44px;height:40px}"
    ".o60-star .mstar{width:44px;height:40px;min-width:44px;min-height:40px;display:flex;align-items:center;justify-content:center}"
    "@media(max-width:699px){"
    ".o60-head{display:none}"
    ".o60-row{height:auto;min-height:52px;padding:8px 8px 8px 12px}"
    ".o60-a{display:block;height:auto}"
    ".o60-nm{white-space:normal;overflow:visible;flex-wrap:wrap;gap:2px 6px}"
    ".o60-sc,.o60-dt,.o60-dd{display:none}"
    ".o60-m2{display:block;font-size:12px;color:var(--mut);margin-top:2px;line-height:1.35}"
    ".o60-star{height:44px}"
    ".o60-star .mstar{width:44px;height:44px;min-width:44px;min-height:44px}"
    "}\n"
)


def _fmt_score(v: float) -> str:
    """Samme visning og avrunding som hovedlistas poengpille (signaltool/poengformat.py)."""
    return fmt_poeng(v)


def _fmt_dm(iso_date: str) -> str:
    if len(iso_date) >= 10:
        return f"{iso_date[8:10]}.{iso_date[5:7]}"
    return iso_date


def select_rows(
    *,
    active_tickers: set[str],
    ref_date: str,
    exits_path: Path = EXITS_LOG,
    min_score: float = MIN_SCORE,
    max_trading_days: int = MAX_TRADING_DAYS,
) -> list[dict]:
    """Velger kvalifiserte out_of_top60-uttak siste 20 handelsdager, ekskludert aksjer tilbake på topp 60."""
    if not exits_path.exists():
        return []
    ref_d = dt.date.fromisoformat(ref_date[:10])
    latest_by_ticker: dict[str, dict] = {}
    with exits_path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("code") or "").strip() != "out_of_top60":
                continue
            tk = (r.get("ticker") or "").strip()
            if not tk or tk in active_tickers:
                continue
            raw_score = (r.get("new_score") or "").strip()
            if not raw_score:
                continue
            try:
                sc = float(raw_score)
            except ValueError:
                continue
            if sc < min_score:
                continue
            d_str = (r.get("date") or "").strip()[:10]
            try:
                ex_d = dt.date.fromisoformat(d_str)
            except ValueError:
                continue
            if ex_d > ref_d:
                continue
            bdays = G6.bdays_between(ex_d, ref_d)
            if bdays > max_trading_days:
                continue
            prev = latest_by_ticker.get(tk)
            if prev is None or d_str > prev["date"]:
                latest_by_ticker[tk] = {
                    "ticker": tk,
                    "date": d_str,
                    "score": sc,
                    "bdays": bdays,
                }
    items = list(latest_by_ticker.values())
    items.sort(key=lambda x: (x["date"], x["score"], x["ticker"]), reverse=True)
    # Sekundærsortering: ticker stigende ved lik dato og lik score
    items.sort(key=lambda x: (-int(x["date"].replace("-", "")), -x["score"], x["ticker"]))
    return items


def section_html(
    *,
    listed: list[dict],
    ref_date: str,
    page_tickers: set[str],
    slug_fn: Callable[[str], str],
    name_fn: Callable[[str], str | None] = NM.name,
    exits_path: Path = EXITS_LOG,
    pre: str = "",
) -> str:
    """Bygger lukket <details>-seksjon for Tickere. Tom liste -> tom streng (skjules helt)."""
    active = {str(e.get("ticker") or "").strip() for e in listed if e.get("ticker")}
    items = select_rows(active_tickers=active, ref_date=ref_date, exits_path=exits_path)
    if not items:
        return ""
    E = html.escape
    rows_html: list[str] = []
    for it in items:
        tk = it["ticker"]
        nm = (name_fn(tk) or tk).strip()
        _tk_html = "" if nm.upper() == tk.upper() else f'<span class="o60-tk">{E(tk)}</span>'   # UxBot 30.12 r2: mangler navnet -> tickeren bare én gang
        sc_txt = _fmt_score(it["score"])
        dm_txt = _fmt_dm(it["date"])
        d_txt = f"{it['bdays']} d"
        m2_txt = f"Poeng {sc_txt} ved uttak · ut {dm_txt} · {d_txt}"
        nm_html = (
            f'<span class="o60-nm">'
            f'<span class="o60-name">{E(nm)}</span>'
            f"{_tk_html}"
            f"</span>"
            f'<span class="o60-m2">{E(m2_txt)}</span>'
        )
        inner = (
            f"{nm_html}"
            f'<span class="o60-sc">{E(sc_txt)}</span>'
            f'<span class="o60-dt">{E(dm_txt)}</span>'
            f'<span class="o60-dd">{E(d_txt)}</span>'
        )
        if tk in page_tickers:
            href = f"{pre}ticker/{slug_fn(tk)}.html"
            main_el = f'<a class="o60-a" href="{E(href)}">{inner}</a>'
        else:
            main_el = f'<div class="o60-a">{inner}</div>'
        rows_html.append(
            f'<div class="o60-row" data-t="{E(tk)}">'
            f"{main_el}"
            f'<div class="o60-star">{MINE.star(tk)}</div>'
            f"</div>"
        )
    return (
        f'<details class="o60-sec" id="utenfor-topp60">'
        f'<summary class="o60-sum">'
        f'<span class="o60-arr" aria-hidden="true">▸</span>'
        f'<span>Fortsatt aktiv, utenfor topp 60 ({len(items)})</span>'
        f"</summary>"
        f'<p class="o60-sub">{E(SUBTITLE)}</p>'
        f'<div class="o60-head" aria-hidden="true">'
        f"<span>Navn</span>"
        f'<span class="o60-h-sc">Poeng ved uttak</span>'
        f'<span class="o60-h-dt">Uttaksdato</span>'
        f'<span class="o60-h-dd">Handelsdager siden</span>'
        f"<span></span>"
        f"</div>"
        f'<div class="o60-list">{"".join(rows_html)}</div>'
        f"</details>"
    )
