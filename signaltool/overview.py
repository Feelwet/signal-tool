"""Oversikt (index.html): statusstripe, temascore, kandidater + røde flagg, endringer og varsler, kalender.
Kun ekte data fra snapshot/logger; mangler tallet, vises ingenting (aldri oppdiktede verdier)."""
from __future__ import annotations

import csv
import re
from datetime import date, timedelta
from html import escape as E
from pathlib import Path

from . import evidens as EV
from . import site_layout as L
from . import names as NM
from . import briefing as BR
from . import ux2 as UX2
from . import ov_changes as CHG
from . import first_entry as FE

THEME_LOG = Path(__file__).resolve().parent.parent / "logs" / "theme_score.csv"
CATS = (("kjop", "Kjøp", "#56d364"), ("hold", "Hold", "#6cb6ff"), ("watch", "Følg", "#e3b341"))
MARKET_HREF = "metode.html#regime"   # Markedsregime-kortet (OSEBX/S&P mot 10-mnd snitt) – det flisa viser; HASH_JS åpner folden
MIN_N = 30  # under dette: «For få handler (n=X)» (results.py)

CSS = """
.ov-strip{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:8px 0 14px}
.ov-tile{display:block;background:var(--card,#161b22);border:1px solid #30363d;border-radius:10px;padding:10px 12px;color:inherit;text-decoration:none;min-width:0}
.ov-tile .lbl{font-size:.8em;color:var(--mut)}.ov-tile{position:relative}.ov-tile .stretch{float:right;font-size:1em;text-decoration:none;color:var(--acc,#6cb6ff)}.ov-tile .stretch::after{content:"";position:absolute;inset:0}.ov-tile .sub a.in{position:relative;z-index:1;color:inherit;text-decoration:none;display:inline-block;padding:4px 0}.ov-tile.tap:hover{border-color:var(--acc,#6cb6ff)}.ov-tile .lbl a{color:var(--mut);text-decoration:none}.ov-tile .lbl a:hover{color:var(--acc)}.ov-tile .big{font-size:1.5em;font-weight:700;line-height:1.25;margin:2px 0}
.ov-tile .sub{font-size:.85em;color:var(--mut)}.ov-tile .sub2{font-size:.78em;color:var(--mut);margin-top:3px}
.ov-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 3px 0 6px;vertical-align:middle}.ov-dot.up{background:var(--mut)}.ov-dot.dn{background:#f85149}
.ov-stack{display:flex;height:12px;border-radius:6px;overflow:hidden;background:#262d38;margin:6px 0 4px}.ov-stack i{display:block;height:100%}
.ov-th{margin:0 0 8px}.ov-th h2{margin:0 0 6px}.ov-bar{display:grid;grid-template-columns:minmax(0,15em) 1fr 3.2em 4em;gap:8px;align-items:center;padding:3px 0;color:inherit;text-decoration:none}
.ov-bar .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ov-bar .tr{background:#262d38;height:10px;border-radius:5px;overflow:hidden}.ov-bar .tr i{display:block;height:100%;background:var(--acc,#6cb6ff)}
.ov-bar .sc{text-align:right;font-variant-numeric:tabular-nums}.ov-bar .wk{font-size:.85em;text-align:right}.ov-bar .wk{color:#94a3b8}
.ov-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:0 0 14px}.ov-2 .card{margin:0}.ov-2 h2{margin:0 0 6px;font-size:1.05em}
.ov-list{list-style:none;margin:0;padding:0}.ov-list li{display:flex;justify-content:space-between;gap:8px;padding:3px 0;border-bottom:1px solid #21262d;min-width:0}
.ov-list li>span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ov-low h2{font-size:1.05em;margin:0 0 6px}
.ov-th,.ov-2 .card,.ov-low{padding:10px 14px}.ov-th h2,.ov-2 h2,.ov-low h2{font-size:1.05em;margin:0 0 4px}.ov-bar{padding:0;line-height:1.28}
.ov-list li{padding:1px 0;align-items:center}.ov-list .tn{line-height:1.12}.ov-list .tn .tk{font-size:12px}.ov-2 .card>p{margin:4px 0 0!important}.ov-list li>span:last-child{white-space:nowrap;flex:none}.ov-th .vis-alle{margin:0}.ov-foot{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline;margin-top:4px}.ov-foot details[open]{flex-basis:100%}.ov-strip{margin:2px 0 8px}.ov-2>*,.ov-strip>*,.ov-th{min-width:0}.ov-tile{padding:8px 12px}.ov-tile .big{font-size:1.3em;margin:0}.ov-2{margin:0 0 10px}
@media(max-width:599px){.ov-bar{grid-template-columns:1fr auto auto;row-gap:2px;padding:3px 0}.ov-bar .nm{grid-column:1/-1;white-space:normal}}
@media(min-width:600px) and (max-width:699px){.ov-bar{grid-template-columns:minmax(0,1fr) 30% 2.6em 3.4em}}
@media(max-width:699px){.ov-strip{grid-template-columns:1fr 1fr}.ov-2{grid-template-columns:1fr}}
.ov-low2{display:grid;grid-template-columns:1fr 1fr;gap:12px}.ov-low2>*{margin:0;min-width:0}@media(max-width:699px){.ov-low2{grid-template-columns:1fr}}

.ov-page{font-size:16px;line-height:24px}.ov-page>header,.ov-page>section,.ov-page>.ov-low2{margin:0 0 32px}
.ov-page h2{margin:0 0 16px}.ov-market{display:grid;gap:16px}.ov-market h2{margin:0}.ov-page .ov-market .ov-strip{margin:0;gap:16px}.ov-strip-three{grid-template-columns:repeat(3,minmax(0,1fr))}
.ov-page .ov-candidates{padding:20px;margin:0 0 16px}.ov-page .ov-candidates>h2{margin:0 0 16px}.ov-page .ov-list li{padding:8px 0;gap:16px;align-items:flex-start}.ov-page .ov-list li>span:first-child{overflow:visible;text-overflow:clip;white-space:normal}.ov-page .ov-list .nm{white-space:normal;overflow:visible;text-overflow:clip}.ov-page .ov-list a{min-height:44px;display:inline-flex;align-items:center;white-space:normal}.ov-page .ov-list .tn{line-height:24px}
.ov-entries{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.ov-entries>a{display:flex;flex-direction:column;justify-content:center;min-height:44px;padding:12px 0;border-top:1px solid var(--line);text-decoration:none;color:inherit}.ov-entries span{color:#cbd5e1;font-size:14px;line-height:22px}.ov-page .ov-low2{gap:16px}.ov-page .ov-low2>.ov-low{padding:0}.ov-page .ov-about{display:inline-flex;align-items:center;min-height:44px}.ov-page .ov-tile .lbl>a{display:inline-flex;align-items:center;min-height:44px}body.pg-index .ov-page .ov-tile .sub a.in{display:inline-flex;align-items:center;min-height:44px;padding:0 6px}.ov-page .sc-i{min-width:44px;min-height:44px}.ov-page .ov-low2 a{display:inline-flex;align-items:center;min-height:44px}
@media(max-width:699px){.ov-page>header,.ov-page>section,.ov-page>.ov-low2{margin-bottom:24px}.ov-market .ov-strip{grid-template-columns:minmax(0,1fr)}.ov-entries{grid-template-columns:minmax(0,1fr)}.ov-page .ov-candidates{padding:16px}}
"""


def _slug(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", t)


def _nb(x: float, d: int = 2) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def kjop_hit_line(tr: dict | None) -> str:
    """Kjøp-treffrate fra fremoverloggen, med faktisk n. FLAG når n er for lav eller KI ikke skiller fra 50 %."""
    from . import results as RS
    h = (((tr or {}).get("cats") or {}).get("kjop") or {}).get("h5") or {}
    n = int(h.get("n") or 0)
    if not RS.enough(n) or h.get("hit") is None:
        return f'Kjøp-treffrate: {RS.few(n)}'
    ci = h.get("hit_ci") or [None, None]
    ok = ci[0] is not None and ci[0] > 0.5
    ct = RS.control_text((((tr or {}).get("null") or {}).get("cats") or {}).get("kjop"))
    return (f'Kjøp-treffrate 5 d: slo indeks {_nb(h["hit"] * 100, 0)} % (95 %: {_nb(ci[0] * 100, 0)}–{_nb(ci[1] * 100, 0)} %), n={n}'
            + ("" if ok else ", ikke skilt fra tilfeldig") + (f"; {ct}" if ct else "; kontroll: ikke beregnet"))


def week_change(path: Path = THEME_LOG, today: str | None = None) -> dict:
    """Endring i temascore mot loggført verdi 5–9 dager tidligere (nærmest 7). Tom dict hvis loggen mangler slik historikk."""
    try:
        rows = list(csv.DictReader(path.open()))
    except Exception:
        return {}
    by = {}
    for r in rows:
        try:
            by.setdefault(r["date"], {})[r["theme"]] = float(r["score"])
        except (KeyError, ValueError, TypeError):
            continue
    if not by:
        return {}
    t = date.fromisoformat(today or max(by))
    cands = [d for d in by if 5 <= (t - date.fromisoformat(d)).days <= 9]
    if not cands or str(t) not in by:
        return {}
    ref = min(cands, key=lambda d: abs((t - date.fromisoformat(d)).days - 7))
    return {k: (v - by[ref][k], ref) for k, v in by[str(t)].items() if k in by[ref]}


def strip_html(snap: dict, include_calendar: bool = True) -> str:
    reg = snap.get("regime") or {}
    risk = any(v.get("risk_off") for v in reg.values())
    dots = "".join(f'<span class="ov-dot {"dn" if v.get("below") else "up"}"></span>{E(n)}'
                   for k, n in (("OSEBX.OL", "OSEBX"), ("^GSPC", "S&P")) if (v := reg.get(k)))
    t1 = (f'<div class="ov-tile"><div class="lbl"><a href="{MARKET_HREF}">Marked →</a></div><div class="big">{"Halver nye" if risk else "Normalt"}</div>'
          f'<div class="sub">{dots or "regime ukjent"} <span class="mut">mot 10-mnd snitt</span></div></div>') if reg else \
         '<div class="ov-tile"><div class="lbl">Marked</div><div class="big">–</div><div class="sub">ikke beregnet</div></div>'
    tk = ranked_candidates(snap)   # UxBot 09.11: populasjonen er kandidatene (samme utvalg som tabellen)
    from . import site_risk as RK
    RC = (("Lav", "lav"), ("Middels", "middels"), ("Høy", "hoy"))
    cnt = RK.level_counts(tk)   # AnalBot 28.11 (4a): samme funksjon som tabellens risikomerke (shown_level)
    k0 = cnt[RK.NA_LABEL]
    # Tre like, nøytrale segmenter med antall. Ingen aktivt trinn: dataene har ikke ett samlet risikonivå (UxBot 09.11);
    # trinnet utledes aldri fra største gruppe.
    t2 = (f'<div class="ov-tile tap"><div class="lbl">Kandidater etter risiko<a class="stretch" href="tickere.html">Vis alle →</a></div>'
          f'<div class="ov-steps" role="group" aria-label="Lav {cnt["Lav"]}, Middels {cnt["Middels"]}, Høy {cnt["Høy"]}">'
          + "".join(f'<a class="in" href="tickere.html?filter={f}">{k} <b>{cnt[k]}</b></a>' for k, f in RC) + '</div>'
          + (f'<div class="sub2 ov-r0">{k0} uten risikonivå</div>' if k0 else "")   # egen grå linje, ikke et fjerde segment
          + f'<div class="sub2 rkl">{E(UX2.RISK_LINE)}{UX2.i(RK.STATUS, "Om risikonivået")}</div>'   # AnalBot 01.11
          '</div>')
    rows, c = EV.red_rows(snap), EV.coverage(snap)
    m = sum(1 for r in rows if EV.ntest(r) >= 2)
    t3 = (f'<div class="ov-tile tap"><div class="lbl">Røde flagg Oslo<a class="stretch" href="tickere.html?filter=flagg">Vis alle →</a></div><div class="big">{m}</div>'
          f'<div class="sub">av {len(rows)} Oslo-aksjer med 2+ flagg</div><div class="sub2">data per {E(c["asof"] or "–")}</div></div>') if c["n"] else \
         '<div class="ov-tile"><div class="lbl"><a href="tickere.html?filter=flagg">Røde flagg Oslo →</a></div><div class="big">–</div><div class="sub">ikke beregnet</div></div>'
    nx = upcoming(snap, 1)
    if nx:
        e = nx[0]
        d = date.fromisoformat(str(e["date"])[:10])
        dd = (d - date.fromisoformat(str(snap.get("date"))[:10])).days
        when = "I dag" if dd == 0 else "I morgen" if dd == 1 else f"Om {dd} d"
        t4 = (f'<div class="ov-tile"><div class="lbl"><a href="kalender.html">Neste hendelse →</a></div><div class="big">{when}</div>'
              f'<div class="sub">{E(e["title"])}</div></div>')
    else:
        t4 = '<div class="ov-tile"><div class="lbl"><a href="kalender.html">Neste hendelse →</a></div><div class="big">–</div><div class="sub">ingen i kalenderen</div></div>'
    return f'<section class="ov-strip{" ov-strip-three" if not include_calendar else ""}" aria-label="Status">{t1}{t2}{t3}{t4 if include_calendar else ""}</section>'


def upcoming(snap: dict, n: int) -> list:
    today = str(snap.get("date") or date.today())
    return sorted([e for e in snap.get("calendar") or [] if str(e.get("date")) >= today], key=lambda e: (str(e["date"]), e.get("time") or ""))[:n]


def _bar(t, mx, wk) -> str:
    s = float(t.get("score") or 0)
    w = min(100, max(2, s / mx * 100))
    ch = wk.get(t["key"])
    # AnalBot 01.11: temascoreendring grå, uten piler og farge (rangering, ikke testet)
    wkh = (f'<span class="wk">{"+" if ch[0] > 0 else "−" if ch[0] < 0 else "±"}{_nb(abs(ch[0]), 1)}</span>'
           if ch else '<span class="wk"></span>')
    return (f'<a class="ov-bar" href="tema/{E(t["key"])}.html"><span class="nm">{E(t["name"])}</span>'
            f'<span class="tr"><i class="mu" style="width:{w:.0f}%"></i></span><span class="sc sc-mu">{_nb(s)}</span>{wkh}</a>')   # dempet (plan 29.10)


def themes_html(snap: dict, wk: dict | None = None, stale: str = "") -> str:
    th = sorted(snap.get("themes") or [], key=lambda x: -(x.get("score") or 0))
    if not th:
        return ""
    wk = week_change(today=str(snap.get("date"))) if wk is None else wk
    mx = max(float(t.get("score") or 0) for t in th) or 1
    note = (f'<span class="mut" style="font-size:.85em">Endring mot {E(next(iter(wk.values()))[1])}. Rangering, ikke testet.</span>' if wk
            else '<span class="mut" style="font-size:.85em">Ukeendring vises når loggen har en uke historikk. Rangering, ikke testet.</span>')
    rest = th[6:]
    more = (f'<details class="vis-alle"><summary>Alle temaer ({len(th)})</summary>{"".join(_bar(t, mx, wk) for t in rest)}'
            f'<p class="mut" style="margin:6px 0 0"><a href="temaer.html">Temaer og temakart →</a></p></details>') if rest else ""
    from .site import score_info   # én ⓘ i overskriften, ikke på hver stolpe (plan 29.10)
    return (f'<section class="card ov-th" id="temascore"><h2>Temascore {score_info("Om temascore")} {stale}{UX2.csrc("GDELT", snap.get("gdelt_latest")) if snap.get("gdelt_latest") else ""}</h2>'
            f'{"".join(_bar(t, mx, wk) for t in th[:6])}<div class="ov-foot">{more}{note}</div></section>')


def candidates_html(snap: dict) -> str:
    tk = sorted([e for e in snap.get("tickers") or [] if e.get("score") is not None], key=lambda e: -e["score"])[:5]
    from . import site_risk as RK
    li = "".join(f'<li><span>{NM.cell(e["ticker"], "ticker/" + _slug(e["ticker"]) + ".html", e.get("name"))} '
                 f'{RK.chip(e.get("_risk"), small=True, ticker=e["ticker"])}</span><span class="sc-mu" title="Rangering, ikke testet">{_nb(e["score"], 1)} p<span class="score-note">Rangering, ikke testet</span></span></li>' for e in tk)
    from .site import score_info
    left = (f'<div class="card"><h2>Kandidater {score_info()}</h2><ul class="ov-list">{li or "<li class=mut>Ingen.</li>"}</ul>'
            f'<p style="margin:6px 0 0"><a class="ov-all" href="tickere.html">Alle tickere →</a></p></div>')
    return left


def two_col_html(snap: dict) -> str:
    left = candidates_html(snap)
    rows, c = EV.red_rows(snap), EV.coverage(snap)
    rl = "".join(f'<li><span>{NM.cell(r["ticker"])}</span>'
                 f'<span class="mut">{E(EV.nlabel(r))}</span></li>' for r in rows[:5])
    right = (f'<div class="card"><h2>Røde flagg Oslo</h2><ul class="ov-list">{rl or "<li class=mut>Ingen.</li>"}</ul>'
             f'<p style="margin:6px 0 0"><a href="tickere.html?filter=flagg">Se alle ({len(rows)}) →</a> <span class="mut">data per {E(c["asof"] or "–")}</span></p></div>') if c["n"] else \
            '<div class="card"><h2>Røde flagg Oslo</h2><p class="mut">Ikke beregnet i denne kjøringen.</p></div>'
    return f'<section class="ov-2">{left}{right}</section>'


NOTICE = "HAS, CLF: Kjøp trukket tilbake. Regelen på siden var ikke den som ble testet. Ny test før den slås på igjen."
NOTICE_UNTIL = "2026-11-01"


def changes_alerts_html(snap: dict, link=lambda x: x) -> str:
    b = snap.get("briefing") or {}
    items, seen = [], set()
    if False and str(snap.get("date") or "") <= NOTICE_UNTIL:   # Kjøp vises ikke lenger (risikorunden)   # fast melding i 7 dager (t.o.m. 01.11.2026)
        items.append(f'<li>ⓘ {E(NOTICE)}</li>')
    for a in b.get("alerts") or []:
        k = a["title"].split(":")[0].strip().lower()
        if k not in seen:
            seen.add(k)
            items.append(f'<li>{"🔔" if a.get("level") == "alert" else "ⓘ"} <a href="{E(link(a.get("link", "")))}">{E(BR.fix_days_text(a["title"]))}</a></li>')
    for x in ((b.get("changes") or {}).get("items") or []):
        if x.get("kind") in ("ny", "opp", "ned", "tema"):   # kategoriendringer vises ikke (risikorunden); temascore ut av «Endringer» (AnalBot 01.11); logges fortsatt
            continue
        items.append(f'<li>{"🔔 " if x.get("level") == "alert" else ""}{change_text(x["text"])}</li>')
    if not items:
        return ""
    pd = (b.get("changes") or {}).get("prev_date")
    return (f'<div class="card ov-low" id="endringer"><h2>Endringer og varsler{f" <span class=mut style=font-weight:400>siden {E(pd)}</span>" if pd else ""}</h2>'
            f'<ul class="ev" style="margin:0">{"".join(items[:5])}</ul></div>')


_ARROW = re.compile(r"^(.*?):?\s*score\s+(-?\d+(?:[.,]\d+)?)\s*→\s*(-?\d+(?:[.,]\d+)?)\s*$")


def change_text(t: str) -> str:
    """«Tema «X»: score 1.48 → 2.48» → «Tema «X» ▲1,00 (nå 2,48)». Bare tall fra teksten; ellers uendret."""
    m = _ARROW.match(t or "")
    if not m:
        return E(t)
    a, b = (float(x.replace(",", ".")) for x in m.group(2, 3))
    d = b - a
    ar, cl = ("▲", "up") if d > 0 else ("▼", "down") if d < 0 else ("=", "mut")
    return f'{E(m.group(1).rstrip(": "))} <span class="{cl}">{ar}{_nb(abs(d))}</span> <span class="mut">(nå {_nb(b)})</span>'


def calendar_html(snap: dict) -> str:
    nx = upcoming(snap, 3)
    if not nx:
        return ""
    return ('<div class="card ov-low"><h2>Kalender</h2><ul class="ev" style="margin:0">'
            + "".join(f'<li>{E(e["date"])} {E(e.get("time") or "")} – {E(e["title"])} <span class="mut">({E(e["source"])})</span></li>' for e in nx)
            + '</ul><a href="kalender.html">Hele kalenderen →</a></div>')


def entries_html() -> str:
    return ('<nav class="ov-entries" aria-label="Undersøk videre">'
            '<a href="temaer.html"><b>Temaer</b><span>Nyhetsoppmerksomhet og temakart</span></a>'
            '<a href="trender.html"><b>Trender</b><span>Dokumentert bruk og selskapskoblinger</span></a></nav>')


# ---------------------------------------------------------------------------------------------------------------------------
# UxBot 09.11 (låst, med AnalBots krav): statuslinje, tre innganger, kompakt kandidattabell og risikotrinn.
# Bare oppsett: tall, signaltekster, merker, sortering og kategoriregler er uendret og leses fra snapshotet (aldri oppdiktet).
SCORE_HEAD = "Score (rangering, ikke testet)"   # AnalBot 09.11: én gang i kolonneoverskriften på PC
TOP_N = 6
NO_FLAG_NOTE = "Bare Oslo-aksjer er sjekket for røde flagg."   # ordrett fra Tickere › Røde flagg

CSS += """
.ov-status{margin:0 0 8px;font-size:14px;line-height:20px;color:#94a3b8}.ov-status .ov-when{white-space:nowrap}
.ov-hmeta{display:flex;flex-wrap:wrap;align-items:center;column-gap:16px}.ov-page .ov-hmeta .pmeta{margin:0}
.ov-page>header .page-intro{margin:0 0 4px}
.ov-go{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.ov-go>a,.ov-go>button{box-sizing:border-box;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;height:56px;min-height:44px;margin:0;padding:6px 12px;background:#111821;border:1px solid #3b4757;border-radius:6px;color:inherit;font:inherit;font-size:16px;line-height:22px;font-weight:600;text-align:left;text-decoration:none;cursor:pointer}
.ov-go>a:hover,.ov-go>button:hover{border-color:var(--acc,#6cb6ff)}.ov-go>button[aria-pressed=true]{border-color:var(--acc,#6cb6ff)}
.ov-go .gsub{display:block;font-size:13px;line-height:18px;font-weight:400;color:#94a3b8}
.ov-fbar{display:flex;flex-wrap:wrap;align-items:center;column-gap:8px;margin:0 0 8px;font-size:14px;line-height:20px}.ov-fbar[hidden]{display:none}
.ov-fbar button{min-height:44px;padding:0 4px;background:none;border:0;color:var(--acc,#6cb6ff);font:inherit;cursor:pointer}.ov-fbar .mut{flex-basis:100%;font-size:13px;line-height:18px}
.ov-page .ov-cand{padding:12px 16px;margin:0 0 16px}.ov-page .ov-cand>h2{margin:0 0 8px}
.ov-page table.ov-ct{display:table;overflow:visible;width:100%;border-collapse:collapse;margin:0}
.ov-ct thead th{position:sticky;top:0;z-index:2;background:var(--bg,#0d1117);font-size:12px;line-height:16px;font-weight:600;color:#94a3b8;text-align:left;padding:8px;white-space:nowrap}
.ov-ct td{padding:8px;vertical-align:middle;border-top:1px solid #21262d}
.ov-ct tr[hidden]{display:none}
.ov-ct .tn{display:block;line-height:20px}.ov-ct .tn .nm{display:block;font-size:15px;line-height:20px;font-weight:600;white-space:normal;overflow:visible;text-overflow:clip}.ov-ct .tn .tk{display:block;font-size:12px;line-height:16px;color:#94a3b8}
.ov-ct .fl{white-space:nowrap;font-size:13px;line-height:18px}.ov-ct .fl.n0{color:#94a3b8}
.ov-ct .sgc{display:inline-flex;align-items:center;gap:4px;max-width:100%;padding:1px 8px;border-radius:999px;border:1px solid #333b47;background:var(--pill,#1c2430);font-size:12px;line-height:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ov-ct .sc{white-space:nowrap;font-variant-numeric:tabular-nums;color:#94a3b8}.ov-ct .sc .sl,.ov-ct .sc .snt{display:none}
.ov-ct .rt{white-space:nowrap;font-variant-numeric:tabular-nums;font-size:13px;line-height:18px}.ov-ct .rt .rtl{display:none}.ov-ct .ov-ret{display:inline-block;padding:0 4px;border-radius:4px}.ov-ct .ov-ret.tup{background:rgba(63,185,80,.12)}.ov-ct .ov-ret.tdn{background:rgba(248,81,73,.12)}
/* bruker 09.11: 5d/20d grønn ved positiv, rød ved negativ (historisk kursendring); 0/mangler grå. Grønn aldri på status/score/kandidat */
/* UxBot 09.11: ↗ går til TradingView (annen URL enn navnet) -> 44x44 trykkflate, negativ marg holder raden lav */
.ov-page a.tv,.ov-ct a.tv{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px;margin:-14px -12px -14px -10px;box-sizing:border-box}
.ov-fl .ov-ret,.ov-ct .ov-ret{color:var(--mut)}.ov-fl .ov-ret.tup,.ov-ct .ov-ret.tup{color:var(--up)}.ov-fl .ov-ret.tdn,.ov-ct .ov-ret.tdn{color:var(--down)}
.sr-fl{display:inline-block;white-space:nowrap;font-size:13px;line-height:18px;padding:1px 8px;border-radius:999px}.fl-red{color:var(--down);border:1px solid var(--down);font-weight:700}
.ov-ct .sgn{display:block;font-size:15px;line-height:20px;white-space:normal}
.ov-ct .sgs{display:flex;align-items:center;gap:4px;font-size:13px;line-height:18px;color:#cbd5e1;white-space:nowrap}.ov-ct .sgs.sgs-fail{color:var(--mut,#94a3b8)}.ov-ct .sgs .evd{flex:none}
.ov-scoreline{margin:8px 0 0;font-size:13px;line-height:18px;color:var(--mut,#94a3b8)}
.ov-funds{margin:8px 0 0;border-top:1px solid #21262d}.ov-funds>summary{display:flex;align-items:center;min-height:44px;cursor:pointer;font-size:15px;line-height:20px;font-weight:600}
.ov-fl{list-style:none;margin:0;padding:0}.ov-fl li{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:4px 16px;min-height:44px;border-top:1px solid #21262d}.ov-fl .rt{white-space:nowrap;font-variant-numeric:tabular-nums;font-size:13px;line-height:18px}
.ov-more{min-height:44px;margin:4px 0 0;padding:0;background:none;border:0;color:var(--acc,#6cb6ff);font:inherit;cursor:pointer}.ov-more[hidden]{display:none}
.ov-ct a.ov-ak{display:flex;flex-direction:column;justify-content:center;box-sizing:border-box;min-height:44px;color:inherit;text-decoration:none}
.ov-ct a.ov-ak .nm{color:var(--acc,#6cb6ff);text-decoration:underline}
.ov-ct a.ov-kj{display:inline-flex;align-items:center;box-sizing:border-box;min-height:44px;padding:0 2px;font-size:13px;line-height:18px;color:var(--acc,#6cb6ff);text-decoration:none;white-space:nowrap}
.ov-all{display:inline-flex;align-items:center;box-sizing:border-box;min-height:44px}

.ov-steps{display:flex;gap:2px;margin:4px 0}.ov-steps a{flex:1 1 0;display:flex;align-items:center;justify-content:center;gap:4px;min-height:44px;border-radius:4px;background:#1c2430;color:#cbd5e1;font-size:12px;line-height:16px;text-decoration:none}
.ov-steps a{position:relative;z-index:1}body.pg-index .ov-tile .sub2.ov-r0,.ov-tile .sub2.ov-r0{display:block;margin:2px 0 0;font-size:13px;line-height:18px;color:#94a3b8}.ov-steps a b{font-weight:600}
@media(max-width:699px){
.ov-go{grid-template-columns:minmax(0,1fr)}
.ov-page>header,.ov-page>section.ov-entry{margin-bottom:16px}.ov-page .ov-cand{padding:12px}
.ov-page table.ov-ct,.ov-ct tbody{display:block;width:100%}.ov-ct thead{display:none}
/* UxBot 19:44: rad 1 navn+ticker (bredde = indre − 52) og ↗ 44×44 øverst til høyre; dato egen rad;
   score egen linje, kurs+piller under; tom datocelle skjules. Kolonnegap 8 px (↗-kolonne 44 + gap 8 = 52).
   UxBot 20:49: Risiko-raden bare pille + «ikke sjekket»/flagg (minst 8 px mellom). Hovedsignal egen rad
   under, hele kortets bredde, 13/18; tittel uten ellipse, maks 2 linjer; status på samme rad ved minst
   8 px luft, ellers på linja under. */
.ov-ct tr{display:grid;grid-template-columns:auto auto minmax(0,1fr) 44px;grid-template-areas:"nm nm nm tv" "rk fl . ." "sg sg sg sg" "sc sc sc sc" "rt rt rt rt";gap:4px 8px;align-items:center;padding:8px 0;border-top:1px solid #21262d}
.ov-ct tr[hidden]{display:none}
.ov-ct td{display:block;padding:0;border:0;min-width:0}
.ov-ct td.nmc{display:contents}.ov-ct td.rkc{grid-area:rk}.ov-ct td.fl{grid-area:fl}.ov-ct td.sgt{grid-area:sg}.ov-ct td.sc{grid-area:sc}.ov-ct td.rt{grid-area:rt;justify-self:start}
.ov-ct a.ov-ak{grid-area:nm;min-width:0;max-width:100%;flex-direction:row;justify-content:flex-start;align-items:center}
.ov-ct a.tv{grid-area:tv;justify-self:end;align-self:start;margin:0;width:44px;height:44px;min-width:44px;min-height:44px}
.ov-ct tr:has(td.dg .dgl){grid-template-areas:"nm nm nm tv" "dg dg dg dg" "rk fl . ." "sg sg sg sg" "sc sc sc sc" "rt rt rt rt"}
.ov-ct tr.kj{grid-template-areas:"nm nm nm tv" "kj kj kj kj" "rk fl . ." "sg sg sg sg" "sc sc sc sc" "rt rt rt rt"}
.ov-ct tr.kj:has(td.dg .dgl){grid-template-areas:"nm nm nm tv" "dg dg dg dg" "kj kj kj kj" "rk fl . ." "sg sg sg sg" "sc sc sc sc" "rt rt rt rt"}
.ov-ct a.ov-kj{grid-area:kj;justify-self:start;margin-top:-4px}
.ov-ct td.dg:not(:has(.dgl)){display:none}
.ov-ct .tn{display:flex;flex-direction:row;align-items:baseline;gap:6px;min-width:0;max-width:100%}
.ov-ct .tn .nm{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden;min-width:0;flex:1 1 auto;font-size:15px;line-height:20px}.ov-ct .tn .tk{display:block;flex:none;margin-left:0}
.ov-ct td.sgt{display:block;width:100%;max-width:100%;font-size:13px;line-height:18px}.ov-ct .sgn{display:inline;font-size:13px;line-height:18px;white-space:normal;overflow:visible;text-overflow:clip}.ov-ct .sgs{display:inline-flex;vertical-align:baseline;margin-left:8px}
.ov-ct .sc{font-size:13px;line-height:18px}.ov-ct .sc .sl,.ov-ct .sc .snt{display:inline}
.ov-ct .rt .rtl{display:inline;font-size:13px;line-height:18px;color:#94a3b8}
}
"""


def _flag_state(snap: dict) -> tuple[set, dict]:
    """(sjekkede Oslo-tickere, {ticker: flaggrad}) fra samme snapshot som kandidattabellen."""
    return {r.get("ticker") for r in snap.get("oslo_universe_flags") or []}, {r["ticker"]: r for r in EV.red_rows(snap)}


def candidates(snap: dict) -> list:
    """Alle tickere med score, høyest først (inkl. ETF-er). list_members skrives fra ranked_candidates()."""
    return sorted([e for e in snap.get("tickers") or [] if e.get("score") is not None], key=lambda e: -e["score"])


def is_fund(e: dict) -> bool:
    """AnalBot 28.11: fond/indeks bare når Yahoo sier quoteType = ETF (ingen håndskrevet liste)."""
    return str((e.get("decision") or {}).get("quoteType") or "").strip().upper() == "ETF"


def ranked_candidates(snap: dict, excluded=None) -> list:
    """Kandidattabellens rader (AnalBot 28.11): aksjer med score, høyest først. ETF-er (quoteType) står i «Fond og indekser»,
    selskaper med kunngjort tvangsinnløsning (site_config/tvangsinnlosning.csv) rangeres ikke. Score og rekkefølge uendret."""
    if excluded is None:
        from .ikke_rangert import excluded as _ex
        excluded = _ex()
    return [e for e in candidates(snap) if not is_fund(e) and e["ticker"] not in excluded]


def funds(snap: dict) -> list:
    return [e for e in candidates(snap) if is_fund(e)]


def status_line_html(snap: dict) -> str:
    """«{n} kandidater · {m} kandidat(er) med 2+ flagg · Oppdatert {dato kl}» – n, m og tidspunkt fra samme snapshot som tabellen (AnalBot 09.11)."""
    tk = ranked_candidates(snap)
    _, fm = _flag_state(snap)
    m = sum(1 for e in tk if e["ticker"] in fm and EV.ntest(fm[e["ticker"]]) >= 2)
    parts = [E(f"{len(tk)} kandidat{'' if len(tk) == 1 else 'er'}"), E(f"{m} kandidat{'' if m == 1 else 'er'} med 2+ flagg")]
    from .site import gen_short
    if snap.get("generated"):   # snap["generated"] er lokal Oslo-tid; tidspunkt + sone brytes aldri (UxBot 09.11)
        parts.append(f'<span class="ov-when">Oppdatert {E(gen_short(snap["generated"]).replace(" ", " kl. ", 1))} Oslo-tid</span>')
    return f'<p class="ov-status">{" · ".join(parts)}</p>'


def go_html(snap: dict | None = None) -> str:
    """Tre like innganger (UxBot 09.11). «Kandidater uten røde flagg» er bare et filter – samme utseende, ingen farge eller ikon.
    Hver inngang har undertekst på alle bredder, som «Høyest temascore» (UxBot-funn 09.11, 390 px)."""
    rf = ''
    if snap is not None:
        rows, c = EV.red_rows(snap), EV.coverage(snap)
        if c["n"]:
            m = sum(1 for r in rows if EV.ntest(r) >= 2)
            rf = f'<span class="gsub">{m} av {len(rows)} Oslo-aksjer med 2+ flagg</span>'
    return ('<nav class="ov-go" aria-label="Snarveier">'
            '<button type="button" class="go-nf" aria-pressed="false" aria-controls="kandidater">Kandidater uten røde flagg'
            f'<span class="gsub">{E(GO_NF_SUB)}</span></button>'
            f'<a href="temaer.html">Høyest temascore<span class="gsub">{E(THEME_SUB)}</span></a>'
            f'<a href="tickere.html?filter=flagg">Røde flagg Oslo{rf}</a></nav>')


GO_NF_SUB = "Filter: 0 røde flagg (bare Oslo) · Vis alle"


RET_HEAD = "Kurs 5d / 20d"   # UxBot 27.11: bare etikett, samme tall
SCORE_TIP_TEXT = "Rangering, ikke testet"
THEME_SUB = "Temaets score · " + SCORE_TIP_TEXT   # UxBot 09.11: temaets score, ikke kandidatens; AnalBots ordlyd intakt


def _ret(label: str, x) -> str:
    if x is None:
        return f'<span class="ov-ret">{label} –</span>'
    v = round(x * 100, 1)   # farge etter vist verdi: «+0.0%» er grå, ikke grønn
    if v == 0:
        return f'<span class="ov-ret">{label} 0.0%</span>'
    return f'<span class="ov-ret {"tup" if v > 0 else "tdn"}">{label} {v:+.1f}%</span>'   # samme format og farger som 5d/20d i Tickere


def _main_signal(e: dict) -> str:
    from .site import POINT_NO
    from . import evidens_status as ES
    pts = [(k, v) for k, v in (e.get("points") or {}).items() if v and v > 0]
    if e.get("unranked") or not pts:
        return '<span class="mut">–</span>'
    k = max(pts, key=lambda kv: kv[1])[0]
    d, lab = ES.dot(k)
    nm = POINT_NO.get(k, k)
    return f'<span class="sgc" title="{E(nm + (". " + lab if lab else ""))}">{d}{E(nm)}</span>'


def _main_signal_cell(e: dict) -> str:
    """UxBot 28.11: signalnavn 15/20, evidensstatus som tekst 13/18 under («ikke bestått» --muted, «ikke testet» som før).
    Bare Oversikt; Trender bruker fortsatt _main_signal."""
    from .site import POINT_NO
    from . import evidens_status as ES
    pts = [(k, v) for k, v in (e.get("points") or {}).items() if v and v > 0]
    if e.get("unranked") or not pts:
        return '<span class="mut">–</span>'
    k = max(pts, key=lambda kv: kv[1])[0]
    nm = POINT_NO.get(k, k)
    r = ES.by_name(ES.KEY_ROW.get(k, ""))
    st = ""
    if r:
        kl = ES.klass(r["status"])
        st = (f'<span class="sgs sgs-{ES.CLS[kl]}" title="{E(ES.text(r))}"><i class="evd evd-{ES.CLS[kl]}" aria-hidden="true"></i>'
              f'{E(kl[:1].lower() + kl[1:])}</span>')
    return f'<span class="sgn" title="{E(nm)}">{E(nm)}</span>{st}'


def _flag_cell(t: str, checked: set, fm: dict) -> tuple[str, bool]:
    """Bruker/UxBot/AnalBot 09.11: rødt merke «⚑ 2» ved flagg; sjekket uten flagg grå «✔ 0 flagg»; ikke-Oslo grå «ikke sjekket» (aldri ✔)."""
    if t in fm:
        r = fm[t]
        n, eb = EV.ntest(r), "neg_ebit" in r.get("flags", {})
        txt = (f"⚑ {n}" + (" + EBIT" if eb else "")) if n else "⚑ bare EBIT"
        return f'<td class="fl"><span class="sr-fl fl-red">{E(txt)}</span></td>', False
    if t in checked:
        return '<td class="fl n0">✔ 0</td>', True
    return '<td class="fl n0">ikke sjekket</td>', False



def _aksje_cell(e: dict) -> str:
    """Hele Aksje-cellen er én lenke (min-height 44). TradingView-↗ og ev. kjedelenke er egne 44 px-flater (annen URL)."""
    from . import sectors as SEC
    from . import verdikjeder as VK
    t = e["ticker"]
    href = "ticker/" + _slug(t) + ".html"
    n = NM.name(t, e.get("name"))
    if n:
        inner = f'<span class="tn"><span class="nm" title="{E(n)}">{E(n)}</span><span class="tk">{E(t)}</span></span>'
    else:
        inner = f'<span class="tn"><span class="nm">{E(t)}</span></span>'
    return f'<a class="ov-ak" href="{href}">{inner}</a>{SEC.tv_ext(t)}{VK.overview_link(t)}'


def candidates_table_html(snap: dict) -> str:
    from . import site_risk as RK
    from . import verdikjeder as VK
    tk = ranked_candidates(snap)
    checked, fm = _flag_state(snap)
    dmap, since = CHG.days_ctx()   # UxBot 27.11: overskrift «På lista siden», celle «DD.MM»
    rows = []
    for i, e in enumerate(tk):
        t = e["ticker"]
        fl, nf = _flag_cell(t, checked, fm)
        st = e.get("stats") or {}
        rt = "–" if e.get("unranked") else _ret("5d", st.get("ret_5d")) + " " + _ret("20d", st.get("ret_20d"))
        cls = " ".join(c for c, on in (("more", i >= TOP_N), ("kj", bool(VK.overview_link(t)))) if on)
        rows.append(f'<tr data-nf="{1 if nf else 0}"{f" class=\"{cls}\"" if cls else ""}{" hidden" if i >= TOP_N else ""}>'
                    f'<td class="nmc">{_aksje_cell(e)}</td>'
                    f'<td class="rkc">{RK.chip(e.get("_risk"), small=True, ticker=e["ticker"])}</td>{fl}<td class="sgt">{_main_signal_cell(e)}</td>'
                    f'<td class="sc"><span class="sl">Score </span><span class="sv">{_nb(e["score"], 1)}</span><span class="snt"> · ikke testet</span></td>'
                    f'<td class="rt"><span class="rtl">{E(RET_HEAD)} </span>{rt}</td>{CHG.days_cell(t, dmap, since)}</tr>')
    more = (f'<button type="button" class="ov-more" aria-expanded="false">Vis alle ({len(tk)})</button>' if len(tk) > TOP_N else "")
    head = (f'<thead><tr><th scope="col">Aksje</th><th scope="col">Risiko</th><th scope="col">Røde flagg</th><th scope="col">Hovedsignal</th>'
            f'<th scope="col">{E(SCORE_HEAD)}</th><th scope="col">{E(RET_HEAD)}</th><th scope="col" class="dg-h">{E(CHG.DAYS_HEAD)}</th></tr></thead>')
    fbar = (f'<p class="ov-fbar" hidden>Filter: 0 røde flagg · <button type="button" class="ov-clear">Vis alle</button>'
            f'<span class="mut">{E(NO_FLAG_NOTE)}</span></p>')
    empty = '<p class="ov-none mut" hidden>Ingen kandidater uten røde flagg nå.</p>'
    body = (f'<table class="ov-ct">{head}<tbody>{"".join(rows)}</tbody></table>' if rows else '<p class="mut">Ingen.</p>')
    score_line = f'<p class="ov-scoreline">{E(SCORE_LINE)}</p>' if rows else ""
    return (f'<div class="card ov-candidates ov-cand" id="kandidater"><h2>Kandidater</h2>{fbar}{empty}{body}{more}{score_line}'
            f'{funds_html(snap)}<p style="margin:6px 0 0"><a class="ov-all" href="tickere.html">Alle tickere →</a></p></div>{CAND_JS}')


SCORE_LINE = "Score = sum av signalpoeng. Rangeringen er ikke testet mot avkastning."   # AnalBot 28.11 (1b), ordrett


def funds_html(snap: dict) -> str:
    """UxBot 28.11: lukket seksjon «Fond og indekser (n)», 44 px, ikke rangert med aksjene (ingen score). Tom: ingenting."""
    fs = funds(snap)
    if not fs:
        return ""
    li = "".join(f'<li>{NM.cell(e["ticker"], "ticker/" + _slug(e["ticker"]) + ".html", e.get("name"))}'
                 f'<span class="rt">{_ret("5d", (e.get("stats") or {}).get("ret_5d"))} {_ret("20d", (e.get("stats") or {}).get("ret_20d"))}</span></li>'
                 for e in fs)
    return (f'<details class="ov-funds"><summary>Fond og indekser ({len(fs)})</summary>'
            f'<ul class="ov-fl">{li}</ul></details>')


CAND_JS = """<script>(()=>{const c=document.getElementById('kandidater');if(!c)return;const R=[...c.querySelectorAll('.ov-ct tbody tr')],
M=c.querySelector('.ov-more'),F=c.querySelector('.ov-fbar'),N=c.querySelector('.ov-none'),G=document.querySelector('.ov-go .go-nf');let all=false,nf=false;
function draw(){let n=0;R.forEach((r,i)=>{const on=nf?r.dataset.nf==='1':(all||i<""" + str(TOP_N) + """);r.hidden=!on;if(on)n++});
if(F)F.hidden=!nf;if(N)N.hidden=!(nf&&n===0);if(M){M.hidden=nf;M.setAttribute('aria-expanded',all?'true':'false');M.textContent=all?'Vis færre':'Vis alle ('+R.length+')'}
if(G)G.setAttribute('aria-pressed',nf?'true':'false')}
if(M)M.addEventListener('click',()=>{all=!all;draw()});
const clr=c.querySelector('.ov-clear');if(clr)clr.addEventListener('click',()=>{nf=false;draw()});
if(G)G.addEventListener('click',()=>{nf=!nf;draw();if(nf)c.scrollIntoView({block:'start'})});draw()})()</script>"""


# ---------------------------------------------------------------------------------------------------------- UxBot 21.12 (ny forside)
OVERVIEW_V2_CSS = """
.ov2{display:flex;flex-direction:column;gap:8px}
.ov2 .topbar{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:36px}
.ov2 .title-col{display:flex;flex-direction:column;gap:2px;min-width:0}
.ov2 .title-row{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.ov2 h1{margin:0;font-size:22px;line-height:26px;font-weight:700;letter-spacing:-0.02em;color:#fff}
.ov2 .tagline{font-size:13px;line-height:18px;color:#94a3b8}
.ov2 .tagline a{color:var(--acc,#6cb6ff);text-decoration:none;margin-left:6px}
.ov2 .top-actions{display:flex;align-items:center;gap:10px;flex:0 0 auto}
.ov2 .date-pill{display:inline-flex;align-items:center;height:36px;padding:0 12px;border-radius:9px;background:rgba(15,21,36,0.72);border:1px solid rgba(148,163,184,0.16);font-size:12px;color:#cbd5e1;font-variant-numeric:tabular-nums;white-space:nowrap}
.ov2 .kpi-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.ov2 .kpi{background:rgba(15,21,36,0.72);border:1px solid rgba(148,163,184,0.16);border-radius:12px;padding:7px 12px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);display:flex;flex-direction:column;gap:2px;min-width:0;box-shadow:0 6px 20px rgba(0,0,0,0.28)}
.ov2 .kpi-top{display:flex;align-items:center;justify-content:space-between;gap:6px}
.ov2 .kpi-label{font-size:12px;font-weight:600;color:#94a3b8;letter-spacing:0.01em}
.ov2 .kpi-link{font-size:12px;color:var(--acc,#6cb6ff);text-decoration:none;white-space:nowrap}
.ov2 .kpi-val{font-size:19px;line-height:23px;font-weight:700;letter-spacing:-0.02em;font-variant-numeric:tabular-nums;color:#fff;display:flex;align-items:baseline;gap:6px;flex-wrap:wrap}
.ov2 .kpi-val-risk{font-size:14px;line-height:23px;gap:6px;flex-wrap:nowrap}
.ov2 .kpi-sub{font-size:12px;line-height:15px;color:#cbd5e1;font-variant-numeric:tabular-nums}
.ov2 .kpi-bar{display:flex;height:5px;border-radius:999px;overflow:hidden;gap:2px;margin-top:2px}
.ov2 .kpi-bar .b-lo{background:#4ade80}
.ov2 .kpi-bar .b-mid{background:#fbbf24}
.ov2 .kpi-bar .b-hi{background:#f87171}
.ov2 .pulse{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:5px 12px;border-radius:10px;background:rgba(12,18,32,0.68);border:1px solid rgba(148,163,184,0.16);font-size:12px;line-height:17px;font-variant-numeric:tabular-nums}
.ov2 .pulse-items{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.ov2 .pulse-item{display:inline-flex;align-items:center;gap:5px;color:#cbd5e1;white-space:nowrap}
.ov2 .pulse-item strong{color:#fff;font-weight:600}
.ov2 .pulse-regime{display:inline-flex;align-items:center;gap:6px;padding:2px 9px;border-radius:999px;background:rgba(251,191,36,0.12);color:#fbbf24;font-weight:600;font-size:12px;white-space:nowrap}
.ov2 .pulse-regime-ok{background:rgba(148,163,184,0.14);color:#cbd5e1}
.ov2 .panel{background:rgba(18,25,42,0.84);border:1px solid rgba(148,163,184,0.16);border-radius:14px;backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);box-shadow:0 10px 28px rgba(0,0,0,0.36);overflow:hidden}
.ov2 .panel-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:6px 12px;border-bottom:1px solid rgba(148,163,184,0.16)}
.ov2 .panel-title-wrap{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.ov2 .panel-head h2{margin:0;font-size:15px;line-height:20px;font-weight:700;color:#fff}
.ov2 .pills{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.ov2 .pill{display:inline-flex;align-items:center;min-height:28px;padding:0 10px;border-radius:999px;border:1px solid rgba(148,163,184,0.16);background:rgba(255,255,255,0.03);color:#cbd5e1;font-size:12px;font-weight:500;text-decoration:none;white-space:nowrap;cursor:pointer;font-family:inherit}
.ov2 .pill.on{background:rgba(108,182,255,0.14);border-color:rgba(108,182,255,0.45);color:#fff;font-weight:600}
.ov2 .all-link{font-size:13px;font-weight:600;color:var(--acc,#6cb6ff);text-decoration:none;white-space:nowrap}
.ov2 table.cand{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;margin:0;display:table}
.ov2 table.cand th{padding:6px 12px;font-size:12px;font-weight:600;color:#94a3b8;text-align:left;border-bottom:1px solid rgba(148,163,184,0.16);background:rgba(10,15,28,0.45);white-space:nowrap}
.ov2 table.cand th.num,.ov2 table.cand td.num{text-align:right;white-space:nowrap}
.ov2 table.cand td{padding:9px 12px;border-bottom:1px solid rgba(148,163,184,0.10);vertical-align:middle;font-size:13px;line-height:18px}
.ov2 table.cand tbody tr:last-child td{border-bottom:0}
.ov2 table.cand tbody tr:hover td{background:rgba(30,41,66,0.78)}
.ov2 table.cand tr[hidden]{display:none}
.ov2 .stock-cell{display:flex;flex-direction:column;gap:1px}
.ov2 .stock-name{font-weight:600;color:#fff;text-decoration:none}
.ov2 .stock-name:hover{color:var(--acc,#6cb6ff)}
.ov2 .stock-sub{font-size:12px;color:#94a3b8;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.ov2 .tk-ex{display:inline-block;padding:0 4px;border:1px solid #334155;border-radius:4px;font-size:12px;line-height:14px;color:#94a3b8;white-space:nowrap}
.ov2 .new-tag{display:inline-flex;align-items:center;padding:0 6px;border-radius:4px;background:rgba(148,163,184,0.16);color:#cbd5e1;font-size:12px;line-height:17px}
.ov2 .risk{display:inline-flex;align-items:center;justify-content:center;padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600;border:1px solid;white-space:nowrap}
.ov2 .risk.hi{color:#f87171;background:rgba(248,113,113,0.12);border-color:rgba(248,113,113,0.35)}
.ov2 .risk.mid{color:#fbbf24;background:rgba(251,191,36,0.12);border-color:rgba(251,191,36,0.35)}
.ov2 .risk.lo{color:#4ade80;background:rgba(74,222,128,0.12);border-color:rgba(74,222,128,0.35)}
.ov2 .risk.na{color:#94a3b8;background:rgba(148,163,184,0.08);border-color:rgba(148,163,184,0.22)}
.ov2 .rk-dash{color:#94a3b8;font-size:13px;font-weight:400}
.ov2 .flag-chip{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:6px;font-size:12px;color:#f87171;background:rgba(248,113,113,0.12);border:1px solid rgba(248,113,113,0.32);white-space:nowrap}
.ov2 .flag-mut{font-size:12px;color:#94a3b8;white-space:nowrap}
.ov2 .sig-main{color:#f1f5f9;font-size:13px}
.ov2 .sig-ev{font-size:12px;color:#94a3b8}
.ov2 .up{color:#4ade80;font-weight:600}
.ov2 .down{color:#f87171;font-weight:600}
.ov2 .flat{color:#94a3b8;font-weight:500}
.ov2 .score-box{display:inline-flex;align-items:center;justify-content:center;min-width:44px;padding:2px 8px;border-radius:6px;font-weight:700;font-size:13px;background:rgba(148,163,184,0.12);color:#e2e8f0;border:1px solid rgba(148,163,184,0.22)}
.ov2 .panel-foot{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:9px 14px;border-top:1px solid rgba(148,163,184,0.16);font-size:12px;color:#94a3b8;background:rgba(10,15,28,0.35)}
.ov2 .ov2-empty{padding:14px;margin:0;font-size:13px;color:#94a3b8}
.ov2 .below-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.ov2 .mini-card{background:rgba(15,21,36,0.72);border:1px solid rgba(148,163,184,0.16);border-radius:12px;padding:12px 14px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.ov2 .mini-card h3{margin:0 0 8px;font-size:14px;font-weight:700;color:#fff;display:flex;justify-content:space-between;align-items:center;gap:8px}
.ov2 .mini-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px;font-size:13px;color:#cbd5e1}
.ov2 .mini-list li{display:flex;justify-content:space-between;gap:8px;padding-bottom:6px;border-bottom:1px solid rgba(148,163,184,0.10)}
.ov2 .mini-list li:last-child{padding-bottom:0;border-bottom:0}
.ov2 .mini-list a{color:var(--acc,#6cb6ff);text-decoration:none}
.ov2 .mob-list{display:none}
@media(max-width:768px){
  .ov2{gap:6px}
  .ov2 .topbar{min-height:auto}
  .ov2 h1{font-size:18px;line-height:20px}
  .ov2 .tagline{font-size:12px;line-height:15px}
  .ov2 .top-actions,.ov2 .table-wrap,.ov2 .all-link{display:none}
  .ov2 .kpi-grid{display:flex;overflow-x:auto;gap:8px;padding-bottom:2px;scroll-snap-type:x mandatory;-webkit-overflow-scrolling:touch}
  .ov2 .kpi{flex:0 0 auto;min-width:168px;padding:6px 10px;gap:1px;scroll-snap-align:start}
  .ov2 .kpi-sub{font-size:12px;line-height:14px;white-space:nowrap}
  .ov2 .kpi-val{font-size:17px;line-height:21px}
  .ov2 .kpi-val-risk{font-size:14px;line-height:20px;gap:6px}
  .ov2 .kpi-sub{font-size:12px;line-height:15px}
  .ov2 .kpi-link,.ov2 .tagline a{display:inline-flex;align-items:center;min-height:44px;padding:0 4px;margin:-12px -4px}
  .ov2 .tagline a{margin:-12px 0}
  .ov2 .pulse{flex-wrap:wrap;overflow-x:visible;padding:6px 10px;gap:6px 10px}
  .ov2 .pulse-items{flex-wrap:wrap;gap:6px 12px}
  .ov2 .pulse-regime{white-space:normal;max-width:100%}
  .ov2 .panel-head{padding:6px 10px 4px;gap:4px}
  .ov2 .panel-title-wrap{width:100%;gap:6px}
  .ov2 .panel-head h2{font-size:15px}
  .ov2 .pills{flex-wrap:nowrap;overflow-x:auto;width:100%;gap:6px;-webkit-overflow-scrolling:touch}
  .ov2 .pill{min-height:44px;padding:0 12px;font-size:13px;flex:0 0 auto}
  .ov2 .mob-list{display:flex;flex-direction:column}
  .ov2 .mob-row{display:flex;flex-direction:column;gap:5px;padding:11px 12px;border-bottom:1px solid rgba(148,163,184,0.12);text-decoration:none;color:inherit;min-height:68px}
  .ov2 .mob-row[hidden]{display:none}
  .ov2 .mob-row:last-child{border-bottom:0}
  .ov2 .mob-r1{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
  .ov2 .mob-r1 .stock-name{font-size:14px}
  .ov2 .mob-r1 .mob-pct{display:flex;align-items:center;gap:8px;font-size:13px;font-variant-numeric:tabular-nums;white-space:nowrap}
  .ov2 .mob-r2{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:12px;color:#94a3b8}
  .ov2 .mob-r2-left{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.ov2 .mob-r3{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:#94a3b8}
  .ov2 .below-grid{grid-template-columns:1fr}
}
"""


def _pct_v2(x) -> tuple[str, str]:
    if x is None:
        return "–", "flat"
    v = round(float(x) * 100, 1)
    if v == 0:
        return "0,0 %", "flat"
    txt = (f"+{v:.1f}" if v > 0 else f"−{abs(v):.1f}").replace(".", ",") + " %"
    return txt, ("up" if v > 0 else "down")


def _mstrip_pair(snap: dict, sym: str, dec: int) -> tuple[str, str, str]:
    """Returnerer (pris_tekst, pct_1d_tekst, pct_cls) fra snap['mstrip'], eller ('–', '', 'flat')."""
    from . import mstrip as MS
    ser = ((snap.get("mstrip") or {}).get(sym) or {})
    ds, cs = ser.get("dates") or [], ser.get("close") or []
    pairs = [(date.fromisoformat(str(d)[:10]), float(c)) for d, c in zip(ds, cs) if c is not None and c == c and float(c) > 0]
    if not pairs:
        return "–", "", "flat"
    d, last = pairs[-1]
    px_txt = MS._num(last, dec)
    btc = sym == "BTC-USD"
    if len(pairs) >= 2 and not (not btc and MS.roll_day(pairs[-2][0], d)):
        ptxt, pcls = _pct_v2(last / pairs[-2][1] - 1)
        return px_txt, ptxt, pcls
    return px_txt, "", "flat"


def _kpi_paperbook_html() -> str:
    """AnalBot 21.12 bindende krav #1 + UxBot låst ordlyd:
    Tittel 'Høy risiko · papirbok', undertekst med '{d} d · under måling', og respekterer 30-lukkede-låsen."""
    from . import graf0612 as G6
    from . import testbooks_page as TB
    from .config import LOGS
    from .portfolio_rules import RULES
    min_closed = RULES["min_closed_for_returns"]
    try:
        bd = TB.book_data("hoy_risiko_v1", LOGS)
        pd_ = G6.portfolio_data(LOGS)
    except Exception:
        bd, pd_ = {"closed": 0}, {}
    n_closed = int(bd.get("closed") or 0)
    nd = pd_.get("handelsdager")
    days_txt = f"{nd} d · under måling" if nd is not None else "under måling"
    if n_closed < min_closed:
        val = f'{n_closed} av {min_closed} lukkede'
        sub = days_txt
    else:
        bks = pd_.get("bøker") or {}
        hr_ser = [p for p in (bks.get("hoy_risiko_v1") or {}).get("serie", []) if p.get("nav_kr") is not None]
        kt_ser = [p for p in (bks.get("kontroll_tilfeldig_v1") or {}).get("serie", []) if p.get("nav_kr") is not None]
        if hr_ser:
            hp = G6.pct_of_kr(hr_ser[-1]["nav_kr"])
            htxt, hcls = _pct_v2(hp / 100.0 if hp is not None else None)
            val = f'<span class="{hcls}">{htxt}</span>'
        else:
            val = "–"
        if kt_ser:
            kp = G6.pct_of_kr(kt_ser[-1]["nav_kr"])
            ktxt, _ = _pct_v2(kp / 100.0 if kp is not None else None)
            sub = f"Kontroll {ktxt} · {days_txt}"
        else:
            sub = days_txt
    return (
        '<div class="kpi">'
        '<div class="kpi-top"><span class="kpi-label">Høy risiko · papirbok</span><a class="kpi-link" href="portefolje.html">Åpne ›</a></div>'
        f'<div class="kpi-val">{val}</div>'
        f'<div class="kpi-sub">{E(sub)}</div>'
        '</div>'
    )


def _bredde_card() -> str:
    try:
        from . import bredde as BR
        return BR.index_card_html()
    except Exception:
        return '<a class="pulse-bredde" href="bredde.html"><span>Bredde Oslo · <strong>–</strong></span></a>'


def _pulse_html(snap: dict) -> str:
    """1-linjes markedspuls (34 px). AnalBot 21.12 bindende krav #2 + UxBot låst ordlyd:
    'Papirbok-regime: halv størrelse' (aldri handlingspåbudet 'Halver nye')."""
    b_px, b_pct, b_cls = _mstrip_pair(snap, "BZ=F", 2)
    btc_px, btc_pct, btc_cls = _mstrip_pair(snap, "BTC-USD", 0)
    infl = (snap.get("macro") or {}).get("inflation") or {}
    nb_rate = ((infl.get("rates") or {}).get("NO") or {}).get("rate")
    nb_txt = "–" if nb_rate is None else f"{float(nb_rate):.2f} %".replace(".", ",")
    fx_vals = [v for v in ((snap.get("nok_fx") or {}).get("USDNOK") or []) if v is not None]
    fx_txt = "–" if not fx_vals else f"{float(fx_vals[-1]):.2f}".replace(".", ",")
    items = [
        f'<span class="pulse-item">Brent <strong>{E(b_px)}</strong>' + (f' <span class="{b_cls}">{b_pct}</span>' if b_pct else "") + "</span>",
        f'<span class="pulse-item">Bitcoin <strong>{E(btc_px)}</strong>' + (f' <span class="{btc_cls}">{btc_pct}</span>' if btc_pct else "") + "</span>",
        f'<span class="pulse-item">Norges Bank <strong>{E(nb_txt)}</strong></span>',
        f'<span class="pulse-item">USD/NOK <strong>{E(fx_txt)}</strong></span>',
    ]
    reg = snap.get("regime") or {}
    badge = ""
    if reg:
        risk_off = any(v.get("risk_off") for v in reg.values())
        if risk_off:
            badge = '<span class="pulse-regime">Papirbok-regime: halv størrelse</span>'
        else:
            badge = '<span class="pulse-regime pulse-regime-ok">Papirbok-regime: normal størrelse</span>'
    # UxBot 29.12: lite kort «Bredde Oslo» ved siden av Brent/Bitcoin (på mobil etter de andre feltene, så raden ikke blir høyere)
    return f'<div class="pulse" aria-label="Markedspuls"><div class="pulse-items">{"".join(items)}</div>{_bredde_card()}{badge}</div>'


def _main_signal_parts(e: dict) -> tuple[str, str]:
    from .site import POINT_NO
    from . import evidens_status as ES
    pts = [(k, v) for k, v in (e.get("points") or {}).items() if v and v > 0]
    if e.get("unranked") or not pts:
        return "–", ""
    k = max(pts, key=lambda kv: kv[1])[0]
    nm = POINT_NO.get(k, k)
    r = ES.by_name(ES.KEY_ROW.get(k, ""))
    ev = ""
    if r:
        kl = ES.klass(r["status"])
        ev = kl[:1].lower() + kl[1:]
    return nm, ev


def _risk_pill(e: dict) -> tuple[str, str]:
    from . import site_risk as RK
    lv = RK.shown_level(e.get("_risk"), ticker=e.get("ticker"))
    tip = RK.rank_tip(e.get("_risk"), e.get("ticker"))
    ta = f' title="{E(tip)}"' if tip else ""
    if lv == "Høy":
        return f'<span class="risk hi"{ta}>Høy</span>', "hi"
    if lv == "Middels":
        return f'<span class="risk mid"{ta}>Middels</span>', "mid"
    if lv == "Lav":
        return f'<span class="risk lo"{ta}>Lav</span>', "lo"
    return RK.dash(e.get("ticker")), "na"


def _flag_pill(t: str, checked: set, fm: dict) -> tuple[str, bool]:
    if t in fm:
        r = fm[t]
        n, eb = EV.ntest(r), "neg_ebit" in r.get("flags", {})
        txt = (f"⚑ {n}" + (" + EBIT" if eb else "")) if n else "⚑ bare EBIT"
        return f'<span class="flag-chip">{E(txt)}</span>', False
    if t in checked:
        return '<span class="flag-mut">✔ 0 flagg</span>', True
    return '<span class="flag-mut">ikke sjekket</span>', False


def overview_v2_html(snap: dict, bad=(), search_html: str = "", date_pill: str = "") -> str:
    """UxBot 21.12 godkjent forside + AnalBots to bindende tekstkrav + KPI-2 bonus."""
    from . import site_risk as RK
    tk = ranked_candidates(snap)
    n_all = len(tk)
    checked, fm = _flag_state(snap)
    diff = CHG.diff(CHG.by_date())
    new_set = set(diff["inn"]) if diff else set()
    prev_dm = CHG._dm(diff["prev"]) if diff else ""
    last_dm = CHG._dm(diff["last"]) if diff else (f"{str(snap.get('date') or '')[8:10]}.{str(snap.get('date') or '')[5:7]}" if snap.get("date") else "")
    n_new = sum(1 for e in tk if e["ticker"] in new_set)

    # KPI 1: Kandidater i dag
    kpi1_sub = f'{len(diff["inn"])} inn · {len(diff["ut"])} ut siden {prev_dm}' if diff else "–"
    kpi1 = (
        '<div class="kpi">'
        '<div class="kpi-top"><span class="kpi-label">Kandidater i dag</span><a class="kpi-link" href="gatt-ut.html">Inn/ut ›</a></div>'
        f'<div class="kpi-val">{n_all}</div>'
        f'<div class="kpi-sub">{E(kpi1_sub)}</div>'
        '</div>'
    )

    # KPI 2: Risikofordeling (+ AnalBot bonus: '· {N} uten' dynamisk når n_uten > 0)
    cnt = RK.level_counts(tk)
    n_lo, n_mid, n_hi, n_uten = cnt["Lav"], cnt["Middels"], cnt["Høy"], cnt[RK.NA_LABEL]
    n_rated = n_lo + n_mid + n_hi
    kpi2_sub = f'<div class="kpi-sub">{n_rated} vurdert · {n_uten} uten</div>' if n_uten > 0 else ""
    kpi2 = (
        '<div class="kpi">'
        '<div class="kpi-top"><span class="kpi-label">Risikofordeling</span><a class="kpi-link" href="tickere.html">Filter ›</a></div>'
        f'<div class="kpi-val kpi-val-risk"><span class="up">{n_lo} Lav</span><span style="color:#fbbf24">{n_mid} Mid</span><span class="down">{n_hi} Høy</span></div>'
        f'<div class="kpi-bar" aria-hidden="true"><span class="b-lo" style="flex:{n_lo}"></span><span class="b-mid" style="flex:{n_mid}"></span><span class="b-hi" style="flex:{n_hi}"></span></div>'
        f'{kpi2_sub}</div>'
    )

    # KPI 3: Røde flagg (Oslo)
    n_checked = len(checked)
    n_flagged = sum(1 for t in checked if t in fm)
    n_2plus = sum(1 for e in tk if e["ticker"] in fm and EV.ntest(fm[e["ticker"]]) >= 2)
    kpi3_val = f'{n_flagged} <span style="font-size:14px;color:#94a3b8;font-weight:500">av {n_checked}</span>' if n_checked else "–"
    kpi3_sub = (f'{n_2plus} kandidat{"er" if n_2plus != 1 else ""} med 2+ flagg') if n_checked else "ikke beregnet"
    kpi3 = (
        '<div class="kpi">'
        '<div class="kpi-top"><span class="kpi-label">Røde flagg (Oslo)</span><a class="kpi-link" href="tickere.html?filter=flagg">Vis ›</a></div>'
        f'<div class="kpi-val">{kpi3_val}</div>'
        f'<div class="kpi-sub">{E(kpi3_sub)}</div>'
        '</div>'
    )

    # KPI 4: Høy risiko · papirbok
    kpi4 = _kpi_paperbook_html()

    # Topbar
    pill_html = f'<div class="date-pill">{E(date_pill)}</div>' if date_pill else ""
    topbar = (
        '<div class="topbar">'
        '<div class="title-col"><div class="title-row"><h1>Oversikt</h1>'
        '<span class="tagline">Daglig aksjescreening og risikosjekk · ikke kjøpsråd <a href="metode.html">Metode ›</a></span>'
        '</div></div>'
        f'<div class="top-actions">{search_html}{pill_html}</div>'
        '</div>'
    )

    # Toppkandidater table + mobile rows (UxBot låst spec 21.12: bytt ut 20d med Siden 1. opptak)
    fe_map = snap.get("_fe") if isinstance(snap.get("_fe"), dict) else FE.compute_all(snap=snap)
    trows, mrows = [], []
    for i, e in enumerate(tk):
        t = e["ticker"]
        href = f'ticker/{_slug(t)}.html'
        nm = NM.name(t, e.get("name")) or t
        if nm.strip().upper() == t.upper():
            nm = t
        is_new = t in new_set
        mkt = "oslo" if t.endswith(".OL") else "usa"
        fl_html, is_nf = _flag_pill(t, checked, fm)
        rk_html, _ = _risk_pill(e)
        sig_main, sig_ev = _main_signal_parts(e)
        st = e.get("stats") or {}
        p5, c5 = _pct_v2(st.get("ret_5d"))
        fe = fe_map.get(t)
        fe_td = FE.cell_html(fe, mode="overview")
        fe_txt, fe_cls = FE.fmt_fe(fe)
        fe_sub = FE.sub_overview(fe)
        from .site import tk_ex
        ex_h = tk_ex(t)
        tk_disp = f'{E(t)} · {ex_h}' if ex_h else E(t)
        sc_txt = "–" if e.get("score") is None else _nb(e["score"], 2)
        new_tag = f' <span class="new-tag">Ny {E(last_dm)}</span>' if is_new and last_dm else ""
        hid = " hidden" if i >= TOP_N else ""
        attrs = f'data-nf="{1 if is_nf else 0}" data-new="{1 if is_new else 0}" data-mkt="{mkt}" data-top="{1 if i < TOP_N else 0}"{hid}'
        trows.append(
            f'<tr {attrs}>'
            f'<td><div class="stock-cell"><a class="stock-name" href="{href}" title="{E(nm)}">{E(nm)}</a>'
            f'<span class="stock-sub">{tk_disp}{new_tag}</span></div></td>'
            f'<td>{rk_html}</td>'
            f'<td>{fl_html}</td>'
            f'<td><div class="sig-main">{E(sig_main)}</div>' + (f'<div class="sig-ev">{E(sig_ev)}</div>' if sig_ev else "") + '</td>'
            f'<td class="num {c5}">{p5}</td>'
            f'{fe_td}'
            f'<td class="num"><span class="score-box">{E(sc_txt)}</span></td>'
            '</tr>'
        )
        mrows.append(
            f'<a class="mob-row" href="{href}" {attrs}>'
            f'<div class="mob-r1"><span class="stock-name" title="{E(nm)}">{E(nm)}</span>'
            f'<span class="mob-pct"><span class="{c5}">5d {p5}</span><span class="score-box">{E(sc_txt)}</span></span></div>'
            f'<div class="mob-r2"><span class="mob-r2-left"><span>{tk_disp}</span>{rk_html}{fl_html}</span>'
            f'<span>{E(sig_main)}</span></div>'
            f'<div class="mob-r3"><span class="fe-mob">Siden 1. opptak <strong class="fe-val {fe_cls}">{E(fe_txt)}</strong>' + (f' · {E(fe_sub)}' if fe_sub else '') + '</span></div>'
            '</a>'
        )

    panel = (
        '<section class="panel" id="ov2-panel" aria-label="Toppkandidater">'
        '<div class="panel-head"><div class="panel-title-wrap"><h2>Toppkandidater i dag</h2>'
        '<div class="pills" role="tablist">'
        f'<button type="button" class="pill on" data-f="all" role="tab" aria-selected="true">Alle ({n_all})</button>'
        '<button type="button" class="pill" data-f="nf" role="tab" aria-selected="false">Uten røde flagg</button>'
        f'<button type="button" class="pill" data-f="new" role="tab" aria-selected="false">Nye ({n_new})</button>'
        '<button type="button" class="pill" data-f="oslo" role="tab" aria-selected="false">Oslo</button>'
        '<button type="button" class="pill" data-f="usa" role="tab" aria-selected="false">USA</button>'
        '</div></div>'
        f'<a class="all-link" href="tickere.html">Alle {n_all} kandidater →</a></div>'
        '<div class="table-wrap"><table class="cand"><thead><tr>'
        '<th>Aksje</th><th>Risiko</th><th>Røde flagg</th><th>Hovedsignal</th>'
        '<th class="num">5d</th><th class="num">Siden 1. opptak</th><th class="num">Poeng</th>'
        f'</tr></thead><tbody>{"".join(trows)}</tbody></table></div>'
        f'<div class="mob-list">{"".join(mrows)}</div>'
        '<p class="ov2-empty" id="ov2-empty" hidden>Ingen kandidater treffer dette filteret.</p>'
        '<div class="panel-foot">'
        '<span>Poeng = sum av signalpoeng (rangering, ikke testet mot avkastning). Risiko testet for kurssvingninger.</span>'
        f'<span class="fe-note-inline">{E(FE.FOOTNOTE)}</span>'
        + (f'<span>{n_uten} kandidater uten risikonivå</span>' if n_uten > 0 else "")
        + '</div></section>'
    )

    # Below-the-fold 2-col mini-cards
    chg_items = []
    if diff:
        for t in diff["ut"][:3]:
            chg_items.append(f'<li><span>{E(t)} falt ut av listen</span><span style="color:#94a3b8">Ut</span></li>')
        chg_items.append(
            f'<li><span>{len(diff["inn"])} nye aksjer inn · {len(diff["stay"])} står fortsatt</span>'
            '<a href="tickere.html">Vis alle ›</a></li>'
        )
    else:
        chg_items.append('<li><span>Ingen tidligere kjøring å sammenligne med ennå.</span><span>–</span></li>')
    mc1 = (
        f'<div class="mini-card"><h3><span>Siste endringer{f" siden {E(prev_dm)}" if prev_dm else ""}</span>'
        '<a class="kpi-link" href="gatt-ut.html">Gått ut (30 d) ›</a></h3>'
        f'<ul class="mini-list">{"".join(chg_items)}</ul></div>'
    )

    cal_items = []
    for ev in upcoming(snap, 2):
        dt = str(ev.get("date") or "")[:10]
        dm_s = f"{dt[8:10]}.{dt[5:7]}" if len(dt) >= 10 else dt
        tm = str(ev.get("time") or "")
        when = f"{dm_s} {tm}".strip()
        cal_items.append(f'<li><span>{E(ev.get("title") or "")}</span><span style="color:#94a3b8;white-space:nowrap">{E(when)}</span></li>')
    gd = str(snap.get("gdelt_latest") or "")[:10]
    if gd:
        gd_dm = f"{gd[8:10]}.{gd[5:7]}" if len(gd) >= 10 else gd
        cal_items.append(f'<li><span>GDELT nyhetsstrøm oppdatert t.o.m. {E(gd_dm)}</span><a href="nyheter.html">Nyheter ›</a></li>')
    if not cal_items:
        cal_items.append('<li><span>Ingen kommende hendelser registrert.</span><span>–</span></li>')
    mc2 = (
        '<div class="mini-card"><h3><span>Neste på kalenderen</span>'
        '<a class="kpi-link" href="makro.html">Makro &amp; kalender ›</a></h3>'
        f'<ul class="mini-list">{"".join(cal_items)}</ul></div>'
    )

    warn = (f'<p class="warnline">⚠ Kilde feilet i siste kjøring: {E(", ".join(bad))}. <a href="metode.html#kilder">Kildestatus</a></p>' if bad else "")

    return (
        f'<style>{OVERVIEW_V2_CSS}</style>'
        f'<div class="ov2">{topbar}'
        f'<section class="kpi-grid" aria-label="Nøkkeltall">{kpi1}{kpi2}{kpi3}{kpi4}</section>'
        f'{_pulse_html(snap)}'
        f'{warn}{panel}'
        f'<section class="below-grid" aria-label="Siste hendelser">{mc1}{mc2}</section>'
        f'{funds_html(snap)}</div>{OVERVIEW_V2_JS}'
    )


OVERVIEW_V2_JS = """<script>(()=>{const p=document.getElementById('ov2-panel');if(!p)return;
const pills=[...p.querySelectorAll('.pill[data-f]')],trs=[...p.querySelectorAll('table.cand tbody tr')],mobs=[...p.querySelectorAll('.mob-list .mob-row')],emp=document.getElementById('ov2-empty');
function apply(f){
  let shown=0;
  const match=el=>{
    if(f==='all')return el.dataset.top==='1';
    if(f==='nf')return el.dataset.nf==='1';
    if(f==='new')return el.dataset.new==='1';
    if(f==='oslo')return el.dataset.mkt==='oslo';
    if(f==='usa')return el.dataset.mkt==='usa';
    return true;
  };
  trs.forEach(r=>{const ok=match(r);r.hidden=!ok;if(ok)shown++});
  mobs.forEach(r=>{r.hidden=!match(r)});
  if(emp)emp.hidden=shown>0;
  pills.forEach(b=>{const on=b.dataset.f===f;b.classList.toggle('on',on);b.setAttribute('aria-selected',on?'true':'false')});
}
pills.forEach(b=>b.addEventListener('click',()=>apply(b.dataset.f)));
})();</script>"""
