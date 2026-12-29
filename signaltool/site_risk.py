"""Risikochip (UxBot-spec, AnalBots tekster ordrett). Ingen ikon, pil eller tall i chipen."""
from __future__ import annotations
from html import escape as E

from .bors import RANKED, bors_of

INFO = ("Risikonivået er regnet ut fra hvor mye aksjen har svingt de siste 60 dagene, det største fallet de siste 12 månedene og hvor mye "
        "aksjen omsettes. Det er relativt til andre aksjer på samme børs: Høy i USA er omtrent som Middels i Oslo. I historiske tester "
        "svingte Høy klart mer enn Lav de neste 60 dagene, men nivåene overlapper. Risikonivået sier ingenting om avkastning og er ikke et kjøpsråd.")
STATUS = "Risikonivå er testet på historiske data. Kategoriene er ikke bekreftet."
ORDER = {"Lav": 1, "Middels": 2, "Høy": 3}
KEY = {"Lav": "lav", "Middels": "middels", "Høy": "hoy"}


def _dm(d: str | None) -> str:
    return f"{d[8:10]}.{d[5:7]}" if d else "–"


NA_LABEL = "ikke vurdert"   # UxBot/AnalBot 14.12, grå uten farge


def shown_level(r: dict | None, ticker: str | None = None) -> str | None:
    """Nivå som vises på siden. Oslo/USA med Lav/Middels/Høy, også når aksjen er rangert mot universet utenfra (in_universe=0).

    AnalBot CLEAR 29.12: aksjer utenfor rangeringsuniverset viser nivået sitt, med «rangert mot …» i tooltip.
    Når ticker er None (enhetstester av chip/cell), brukes bare level-feltet.
    """
    if ticker is not None and bors_of(ticker) not in RANKED:
        return None
    if not r:
        return None
    lv = r.get("level")
    return lv if lv in ORDER else None


RANK_TIP = {"USA": "rangert mot S&P 500", "Oslo": "rangert mot Oslo-universet"}
WHY_SHORT = "under 252 kursdager"
WHY_NOTRADE = "ingen handel siste 5 dager"
WHY_DD = "for kort kurshistorikk (maks fall krever ca. 2 år)"   # AnalBot CLEAR 29.12 (a): dd=NaN i risk._metrics
_PX: dict | None = None


def rank_tip(r: dict | None, ticker: str | None) -> str:
    """«rangert mot S&P 500» / «rangert mot Oslo-universet» bare når nivået vises for en aksje utenfor universet."""
    if ticker is None or shown_level(r, ticker) is None:
        return ""
    try:
        outside = int((r or {}).get("in_universe") or 0) != 1
    except (TypeError, ValueError):
        outside = True
    return RANK_TIP.get(bors_of(ticker), "") if outside else ""


def _prices() -> dict:
    """Daglige sluttkurser fra kursgraf-cachen (data/cache/pricechart_5y.json.gz). Tom dict hvis den mangler."""
    global _PX
    if _PX is None:
        try:
            from . import pricechart as PC
            _PX = (PC._load_disk_cache(PC.DISK_CACHE) or {}).get("px") or {}
        except Exception:
            _PX = {}
    return _PX


def missing_reason(ticker: str | None, px: dict | None = None) -> str:
    """Grunn til manglende nivå, bare når kursdata viser det:
    «under 252 kursdager», «ingen handel siste 5 dager», eller «for kort kurshistorikk (maks fall krever ca. 2 år)».
    Ukjent grunn gir tom streng (aldri gjettet).
    «under 252 kursdager» er risk.compute_market sin egen sjekk (hist >= 252) og beholdes for serier under 252 dager.
    Største fall (dd) i risk._metrics er en dobbel rullering over 252 dager (min_periods=240), så dd blir først et tall
    etter minst ca. 480 handelsdager. Er dd NaN på siste rad og ingen av de to første grunnene gjelder, brukes WHY_DD."""
    if not ticker or bors_of(ticker) not in RANKED:
        return ""
    src = _prices() if px is None else px
    ser = src.get(ticker)
    if not ser:
        return ""
    closes = [x for x in ser if isinstance(x, (list, tuple)) and len(x) >= 2]
    n = sum(1 for x in closes if x[1] is not None)
    if n < 252:
        return WHY_SHORT
    if closes and all(x[1] is None for x in closes[-5:]):
        return WHY_NOTRADE
    if _dd_is_nan(closes):
        return WHY_DD
    return ""


def _dd_is_nan(closes: list) -> bool:
    """True når største fall (dd), regnet nøyaktig som risk._metrics, er NaN på siste rad. False hvis det ikke kan regnes."""
    try:
        import pandas as pd
        from . import risk
        idx = pd.to_datetime([x[0] for x in closes])
        s = pd.Series([float(x[1]) if x[1] is not None else float("nan") for x in closes], index=idx).sort_index()
        C = s.to_frame("t")
        V = pd.DataFrame(1.0, index=C.index, columns=["t"])
        dd = risk._metrics(C, V)[1]["t"]
        return bool(pd.isna(dd.iloc[-1]))
    except Exception:
        return False


def dash(ticker: str | None, px: dict | None = None) -> str:
    """Grå «–» (ikke pille) for manglende risikonivå, med grunn i tooltip når den er kjent."""
    why = missing_reason(ticker, px)
    a = f' title="{E(why)}" aria-label="{E("– " + why)}"' if why else ""
    return f'<span class="rk-dash"{a}>–</span>'


def level_counts(rows: list) -> dict:
    """AnalBot 28.11 (4a): telling per vist nivå med samme regel som merket i tabellen (shown_level med ticker).
    {"Lav": n, "Middels": n, "Høy": n, NA_LABEL: n}; summen er alltid len(rows)."""
    out = {k: 0 for k in ORDER} | {NA_LABEL: 0}
    for e in rows:
        lv = shown_level(e.get("_risk") if isinstance(e.get("_risk"), dict) else None, e.get("ticker"))
        out[lv if lv in ORDER else NA_LABEL] += 1
    return out


def chip(r: dict | None, small: bool = False, bare: bool = False, ticker: str | None = None) -> str:
    """bare=True: kun nivået (tabellceller under kolonneoverskriften «Risiko»)."""
    lv = shown_level(r, ticker)
    pre = "" if bare else "Risiko: "
    if lv not in ORDER:
        return f'<span class="rk rk-na{" rk-s" if small else ""}">{pre}{NA_LABEL}</span>'
    tip = rank_tip(r, ticker)
    chip_html = f'<span class="rk rk-{KEY[lv]}{" rk-s" if small else ""}">{pre}{lv}</span>'
    return f'<span class="rk-w" title="{E(tip)}">{chip_html}</span>' if tip else chip_html


def date_after(r: dict | None, ticker: str | None = None) -> str:
    """UxBot 14.12: risk_date i grå 12 px rett etter brikken, «· uke 11.12». Bare ved vist nivå (ellers ingen dato, som src())."""
    if shown_level(r, ticker) is None or not (r or {}).get("date"):
        return ""
    return f'<span class="rk-d" title="Risikonivå beregnet for uken med fredag {_dm(r["date"])}">· uke {_dm(r["date"])}</span>'


def info_btn() -> str:
    return ('<button type="button" class="rk-i" aria-expanded="false" aria-controls="rk-tip" aria-label="Om risikonivå">ⓘ</button>')


def tip() -> str:
    return f'<p id="rk-tip" class="rk-tip" hidden>{E(INFO)}</p>'


def src(r: dict | None, ticker: str | None = None) -> str:
    """Beregningsdato ved vist nivå. Ingen dato når shown_level er None (AnalBot 20:06).
    ticker=None bare i enhetstester, samme unntak som shown_level."""
    if shown_level(r, ticker) is None:
        return ""
    return f'<p class="rk-src">Beregnet fra kursdata · {_dm((r or {}).get("date"))}</p>'


def status() -> str:
    """AnalBot 01.11: kort synlig linje ved risikofeltet; resten av STATUS-teksten i ⓘ."""
    from .ux2 import RISK_LINE, i
    return f'<p class="catdisc rk-status">{E(RISK_LINE)}{i(STATUS, "Om risikonivået")}</p>'


NA_TIP = "ikke vurdert"


def cell(r: dict | None, score_html: str = "", ticker: str | None = None) -> str:
    """Risikocelle. score_html: poengboksen dupliseres under brikken, vises bare på 390 px (kolonne «Risiko · Poeng», UxBot 29.10)."""
    sc = f'<span class="rkp-s">{score_html}</span>' if score_html else ""
    lv = shown_level(r, ticker)
    if lv not in ORDER:
        return (f'<td class="rk-c" data-v=""><span class="ri ri-c" tabindex="0" aria-expanded="false" aria-label="{NA_TIP}">'
                f'<span class="rk rk-na rk-s" title="{NA_TIP}">{NA_LABEL}</span>ⓘ<span class="tip">{NA_TIP}</span></span>{sc}</td>')
    return f'<td class="rk-c" data-v="{ORDER.get(lv, "")}">{chip(r, small=True, bare=True, ticker=ticker)}{sc}</td>'


EMPTY_BOOK = "Ingen avsluttede handler ennå. Resultater vises etter 30."

CSS = """
.rk{display:inline-flex;align-items:center;box-sizing:border-box;height:28px;padding:0 10px;border-radius:6px;font-size:13px;font-weight:700;line-height:1;white-space:nowrap;color:var(--ink,#e6edf3);vertical-align:middle}
/* UxBot 14.12 (erstatter 17.11): Lav grønn, Middels oransje, Høy rød på tekst og ramme; ordet står alltid i brikken. Ikke vurdert: grå uten farge. */
.rk-lav,.rk-middels,.rk-hoy,.rk-na{background:transparent;color:var(--ink,#e6edf3);border:1px solid #6b7787}
.rk-lav{color:#4ade80;border-color:#4ade80}.rk-middels{color:#fbbf24;border-color:#fbbf24}.rk-hoy{color:#f87171;border-color:#f87171}.rk-na{color:#94a3b8;border-color:#6b7787}
.rk-dash{color:#94a3b8;font-size:13px;font-weight:400}
.rk-d{flex:none;margin-left:6px;font-size:12px;line-height:16px;font-weight:400;color:#94a3b8;white-space:nowrap}
.rk.rk-s{height:20px;padding:0 7px;font-size:12px;line-height:16px;border-radius:5px}
p.since.rk-line{display:flex;align-items:center;gap:0;overflow:visible;white-space:nowrap;margin:0 0 8px;min-height:28px}
p.since.rk-line .sl-t{overflow:hidden;text-overflow:ellipsis;min-width:0}
.rk-i{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;margin:-8px 0 -8px -6px;padding:0;border:0;background:none;color:var(--mut);font:inherit;font-size:16px;cursor:pointer}
.rt-i{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;margin:-8px -10px -8px -10px;padding:0;border:0;background:none;color:var(--mut);font:inherit;font-size:14px;cursor:pointer}.sl-r{flex:none;white-space:nowrap}.rt-i[aria-expanded=true],.rk-i[aria-expanded=true]{color:var(--fg,#e6edf3)}
.rk-tip{margin:0 0 6px;padding:8px 10px;font-size:13px;line-height:1.4;border:1px solid #30363d;border-radius:6px;background:#161b22}
.rk-src{margin:-6px 0 0;font-size:12px;line-height:16px;color:#8b949e}
p.catdisc.rk-status{margin:2px 0 4px;font-size:12px;line-height:1.3;color:#8b949e;white-space:nowrap}
@media(max-width:599px){p.since.rk-line{margin:-8px 0 8px}}
td.rk-c{white-space:nowrap}
td.rk-c,th.rk-h{width:1%;min-width:64px;box-sizing:border-box}
.rkp-m,.rkp-s{display:none}
@media(max-width:599px){#tf-table th.pt-h,#tf-table td.pt-c{display:none}#tf-table .rkp-m{display:inline}#tf-table th.rk-h,#tf-table td.rk-c{width:68px;min-width:68px;max-width:68px;padding-left:2px;padding-right:2px;text-align:center}#tf-table th.rk-h{white-space:normal;line-height:1.2}#tf-table td.rk-c{white-space:normal;vertical-align:top}#tf-table td.rk-c .rk-na{white-space:normal;height:auto;padding:2px 4px;line-height:1.2}#tf-table td.rk-c .rkp-s{display:block;margin-top:4px}}
"""

JS = """<script>(()=>{const B=[...document.querySelectorAll('.rk-i,.rt-i')];const close=x=>B.forEach(b=>{if(b!==x){b.setAttribute('aria-expanded','false');const t=document.getElementById(b.getAttribute('aria-controls'));if(t)t.hidden=true}});
B.forEach(b=>b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();const t=document.getElementById(b.getAttribute('aria-controls'));const o=b.getAttribute('aria-expanded')!=='true';close(b);b.setAttribute('aria-expanded',o?'true':'false');if(t)t.hidden=!o}));
document.addEventListener('click',e=>{if(!e.target.closest('.rk-tip'))close(null)});document.addEventListener('keydown',e=>{if(e.key==='Escape')close(null)})})()</script>"""

# Brukeren 29.10: ⓘ (.ri, .rk-i, .rt-i) åpnes ved mus-hover og lukkes når musa går ut – bare (hover:hover) and (pointer:fine).
# Klikk mens hover-åpen fester popoveren (lukkes med klikk utenfor / Esc). Touch: uendret (bare trykk).
HOVER_JS = r"""<script>(()=>{if(window.__stHov)return;window.__stHov=1;const mq=matchMedia('(hover:hover) and (pointer:fine)'),d=document,Q='.ri,.rk-i,.rt-i';
const tgt=b=>b.classList.contains('ri')?null:d.getElementById(b.getAttribute('aria-controls'));
const pos=b=>{const t=b.querySelector('.tip');if(!t||!b.classList.contains('ri-c'))return;t.classList.add('pop');const r=b.getBoundingClientRect(),w=Math.min(260,innerWidth-16);t.style.maxWidth=w+'px';const tw=Math.min(t.offsetWidth||w,w);t.style.left=Math.max(8,Math.min(r.left+r.width/2-tw/2,innerWidth-tw-8))+'px';const th=t.offsetHeight;let y=r.bottom+6;if(y+th>innerHeight-8&&r.top-th-6>8)y=r.top-th-6;t.style.top=y+'px'};
const set=(b,o)=>{b.setAttribute('aria-expanded',o?'true':'false');const t=tgt(b);if(t)t.hidden=!o;if(o)pos(b)};
const fine=e=>mq.matches&&e.pointerType==='mouse';
d.querySelectorAll(Q).forEach(b=>{
b.addEventListener('pointerenter',e=>{if(!fine(e))return;d.querySelectorAll(Q).forEach(x=>{if(x!==b&&x.getAttribute('aria-expanded')==='true'&&!x.dataset.pin)set(x,false)});if(b.getAttribute('aria-expanded')!=='true'){b.dataset.hov='1';b.dataset.pin='';set(b,true)}});
b.addEventListener('pointerleave',e=>{if(!fine(e))return;if(b.dataset.hov&&!b.dataset.pin)set(b,false);b.dataset.hov=''})});
d.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest(Q);if(!b||!b.dataset.hov||b.dataset.pin||!mq.matches)return;if(e.target.closest('.tip a'))return;e.preventDefault();e.stopPropagation();b.dataset.pin='1'},true);
const shut=()=>d.querySelectorAll(Q).forEach(x=>{x.dataset.pin='';x.dataset.hov='';if(x.getAttribute('aria-expanded')==='true')set(x,false)});
d.addEventListener('focusin',e=>{const b=e.target.closest&&e.target.closest(Q);if(b&&mq.matches&&b.matches(':focus-visible')&&b.getAttribute('aria-expanded')!=='true'){b.dataset.hov='1';b.dataset.pin='';set(b,true)}});
d.addEventListener('focusout',e=>{const b=e.target.closest&&e.target.closest(Q);if(b&&mq.matches&&b.dataset.hov&&!b.dataset.pin&&!b.contains(e.relatedTarget)){b.dataset.hov='';set(b,false)}});
d.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('.ri.ri-c');if(b)setTimeout(()=>{if(b.getAttribute('aria-expanded')==='true')pos(b)},0)},true);
addEventListener('scroll',()=>d.querySelectorAll('.ri.ri-c[aria-expanded=true]').forEach(pos),{passive:true});
d.addEventListener('click',e=>{if(e.target.closest&&e.target.closest(Q))return;shut()});d.addEventListener('keydown',e=>{if(e.key==='Escape')shut()})})()</script>"""
JS += HOVER_JS
