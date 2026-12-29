"""UxBot 06.12 (endelig spesifikasjon): tilbakeknapp, låst header og to-linjers rader på Tickere, to grafer på Trender.

Ingen nye avhengigheter. Grafene er inline SVG i nøytral grå (#8b98a5), uten grønt/rødt, med «per DD.MM» og «kjørt …».
AnalBot 06.12: Regime = OSEBX og S&P 500 mot 10-mnd snitt (sluttkurs ved månedsslutt, samme kilde som regime.apply);
Kandidater = antall og inn/ut per kjøring fra logs/list_members.csv og logs/list_exits.csv. Ingen temagraf/temascore.
"""
from __future__ import annotations

import csv
import html
from collections import Counter, defaultdict
from pathlib import Path

E = lambda x: html.escape("" if x is None else str(x))
ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ROOT / "logs" / "list_members.csv"
EXITS = ROOT / "logs" / "list_exits.csv"
GREY = "#8b98a5"
REGIME_IDX = (("OSEBX.OL", "OSEBX"), ("^GSPC", "S&P 500"))
N_MONTHS = 12


def _dm(d: str) -> str:
    d = str(d or "")
    return f"{d[8:10]}.{d[5:7]}" if len(d) >= 10 else ""


# ---------------------------------------------------------------- 1. Tilbakeknapp
def back_html(pre: str) -> str:
    return (f'<a class="nav-back" href="{pre}index.html" data-home="{pre}index.html" aria-label="Tilbake">'
            '<span aria-hidden="true">‹</span>&nbsp;Tilbake</a>')


# history.back() bare når forrige side er på samme nettsted (samme origin og under sidens rot) og historikken har > 1 steg.
BACK_JS = ("<script>(()=>{document.querySelectorAll('a.nav-back').forEach(a=>a.addEventListener('click',ev=>{try{"
           "const home=new URL(a.getAttribute('data-home')||a.getAttribute('href'),location.href),base=home.pathname.replace(/[^/]*$/,'');"
           "const r=document.referrer?new URL(document.referrer):null;"
           "if(r&&r.origin===location.origin&&r.pathname.startsWith(base)&&history.length>1){ev.preventDefault();history.back()}}catch(_){}}))})()</script>")


def back_target(ref: str | None, origin: str, base: str, hist_len: int) -> str:
    """Python-speil av BACK_JS for tester: 'back' eller 'home'."""
    from urllib.parse import urlparse
    if not ref or hist_len <= 1:
        return "home"
    u = urlparse(ref)
    return "back" if f"{u.scheme}://{u.netloc}" == origin and u.path.startswith(base) else "home"


# ---------------------------------------------------------------- 3. Tickere
def colhead(legend_html: str, risk_tip: str, score_tip: str) -> str:
    """Kolonneheaderen «Aksje · risiko · poeng» (390) / kolonnene (1280). Evidensforklaringen ligger bak ⓘ."""
    tip = (f'<span class="tip n6-tip">{legend_html}<span class="n6-tl">Risiko: {E(risk_tip)}</span>'
           f'<span class="n6-tl">Poeng: {E(score_tip)}</span></span>')
    info = f'<button type="button" class="ri ri-c sc-i n6-i" aria-expanded="false" aria-label="Om kolonnene og evidensmerkene">ⓘ{tip}</button>'
    cols = ('<span class="n6-c n6-c-nm">Navn</span><span class="n6-c n6-c-tk">Ticker</span>'
            '<button type="button" class="n6-c n6-c-rk n6-sort" data-sort="rk-h">Risiko</button><span class="n6-c n6-c-fl">Flagg</span>'
            '<span class="n6-c n6-c-sg">Hovedsignal</span><span class="n6-c n6-c-5">5d</span><span class="n6-c n6-c-20">20d</span>'
            '<button type="button" class="n6-c n6-c-fe n6-sort" data-sort="fe-h">Siden 1. opptak</button>'
            '<span class="n6-c n6-c-pt">Poeng</span><span class="n6-c n6-c-st"><span class="sr">★ Mine</span>☆</span>')
    return (f'<div class="n6-ch" id="n6-ch"><span class="n6-m">Aksje · risiko · poeng</span>{info}'
            f'<span class="n6-cols" aria-hidden="true">{cols}</span></div>')


def line2(st: dict, since: dict | None, pct, fe: dict | None = None) -> str:
    """Linje 2 ved 390: 5d og 20d (sluttkurs fra dagshistorikken, samme felt som 5d/20d-kolonnene) og «siden DD.MM»."""
    f = lambda x: pct(x) if x is not None else "–"
    s = (since or {}).get("since")
    sid = f'<span class="n6-si">siden {_dm(s)}</span>' if s and not (since or {}).get("uncertain") else ""
    from . import first_entry as FE
    fe_h = f'<span class="n6-l2-fe">{FE.mobile_inline_html(fe)}</span>' if fe is not None else ""
    return (f'<td class="n6-l2"><span class="n6-l2-a"><span class="n6-r">5d {E(f(st.get("ret_5d")))}</span>'
            f'<span class="n6-r">20d {E(f(st.get("ret_20d")))}</span>{sid}</span>{fe_h}</td>')


STICKY_JS = ("<script>(()=>{const w=document.getElementById('tf-wrap');if(!w)return;"
             "const f=()=>w.classList.toggle('n6-stuck',scrollY>0&&w.getBoundingClientRect().top<=0.5);"
             "addEventListener('scroll',f,{passive:true});addEventListener('resize',f);f();"
             "let feDir=-1;document.querySelectorAll('.n6-sort').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.sort==='fe-h'){feDir=-feDir;b.dataset.dir=feDir>0?'asc':'desc';document.querySelectorAll('#tf-table table.n6t tbody').forEach(tb=>{const rs=[...tb.querySelectorAll('tr.rowlink')];rs.sort((a,b)=>{const av=a.dataset.fe,bv=b.dataset.fe;const an=av!==''&&av!=null?parseFloat(av):null,bn=bv!==''&&bv!=null?parseFloat(bv):null;if(an===null&&bn===null)return 0;if(an===null)return 1;if(bn===null)return -1;return (an-bn)*feDir;});rs.forEach(r=>tb.appendChild(r));});return;}const h=document.querySelector('#tf-table th.'+b.dataset.sort);if(h)h.click()}))})()</script>")


# ---------------------------------------------------------------- 4. Trender-grafer
def kandidat_series(members: Path = MEMBERS, exits: Path = EXITS) -> list[dict]:
    """Per kjøring (dato i list_members.csv): antall, inn (nye mot forrige kjøring) og ut (rader i list_exits.csv)."""
    by = defaultdict(set)
    if Path(members).exists():
        for r in csv.DictReader(open(members, encoding="utf-8")):
            if r.get("date") and r.get("ticker"):
                by[r["date"]].add(r["ticker"])
    ut = Counter()
    if Path(exits).exists():
        for r in csv.DictReader(open(exits, encoding="utf-8")):
            if r.get("date"):
                ut[r["date"]] += 1
    out, prev = [], None
    for d in sorted(by):
        cur = by[d]
        out.append({"date": d, "antall": len(cur), "inn": (len(cur - prev) if prev is not None else None),
                    "ut": ut.get(d, 0) if prev is not None else None,
                    "ut_settdiff": (len(prev - cur) if prev is not None else None)})
        prev = cur
    return out


def regime_series(closes: dict, n_months: int = N_MONTHS) -> dict:
    """Månedsslutt-sluttkurs og 10-mnd snitt (samme regel som regime.assess: inneværende måned bruker siste sluttkurs)."""
    import pandas as pd
    out = {}
    for t, name in REGIME_IDX:
        s = closes.get(t) if closes else None
        if s is None:
            continue
        c = pd.Series(s, dtype=float).dropna()
        if len(c) < 200:
            continue
        m = c.resample("ME").last().dropna()
        sma = m.rolling(10).mean()
        rows = [{"month": str(i.date())[:7], "close": round(float(v), 2), "sma10m": round(float(a), 2),
                 "dist_pct": round((float(v) / float(a) - 1) * 100, 2)} for i, v, a in zip(m.index, m.values, sma.values) if a == a]
        out[t] = {"name": name, "asof": str(c.index[-1].date()), "points": rows[-n_months:]}
    return out


def fetch_regime_closes():
    """Samme nedlasting som regime.apply (categories._download_close, period=2y)."""
    from .categories import _download_close
    return _download_close([t for t, _ in REGIME_IDX], period="2y")


def _pl(vals, x0, x1, y0, y1, lo, hi):
    n = len(vals)
    pts = []
    for i, v in enumerate(vals):
        if v is None:
            continue
        x = x0 + (x1 - x0) * (i / (n - 1) if n > 1 else 0.5)
        y = y1 - (y1 - y0) * ((v - lo) / (hi - lo) if hi > lo else 0.5)
        pts.append(f"{x:.1f},{y:.1f}")
    return " ".join(pts)


def _fig(kind: str, cap: str, svg: str, labels: str) -> str:
    return (f'<figure class="tg tg-{kind}" data-graf="{kind}"><figcaption class="tg-cap">{cap}</figcaption>'
            f'<div class="tg-plot">{svg}{labels}</div></figure>')


def _svg(inner: str) -> str:
    return (f'<svg class="tg-svg" viewBox="0 0 1000 100" preserveAspectRatio="none" role="img" aria-hidden="true" '
            f'fill="none" stroke="{GREY}">{inner}</svg>')


def _pc(v: float) -> str:
    return f"{v:+.0f} %".replace("-", "−")


def regime_svg(reg: dict, kjort: str) -> str:
    pts = {t: reg[t]["points"] for t, _ in REGIME_IDX if t in reg and reg[t]["points"]}
    if not pts:
        return _fig("regime", f"<b>Regime</b> · data mangler · kjørt {E(kjort)}", "", "")
    allv = [p["dist_pct"] for v in pts.values() for p in v] + [0.0]
    lo, hi = min(allv), max(allv)
    pad = max(1.0, (hi - lo) * 0.08)
    lo, hi = lo - pad, hi + pad
    y0 = 100 - (100 * (0 - lo) / (hi - lo))
    inner = f'<line x1="0" x2="1000" y1="{y0:.1f}" y2="{y0:.1f}" stroke-dasharray="2 4" stroke-width="1" vector-effect="non-scaling-stroke" class="tg-zero"/>'
    for t, dash in (("OSEBX.OL", ""), ("^GSPC", ' stroke-dasharray="6 4"')):
        if t in pts:
            inner += (f'<polyline class="tg-l" data-t="{E(t)}" points="{_pl([p["dist_pct"] for p in pts[t]], 4, 996, 4, 96, lo, hi)}" '
                      f'stroke-width="2"{dash} vector-effect="non-scaling-stroke"/>')
    first = next(iter(pts.values()))
    asof = max(reg[t]["asof"] for t in pts)
    m0, m1 = first[0]["month"], first[-1]["month"]
    labels = (f'<span class="tg-y tg-yt">{_pc(hi - pad)}</span><span class="tg-y tg-yb">{_pc(lo + pad)}</span>'
              f'<span class="tg-x tg-xl">{m0[5:7]}.{m0[2:4]}</span><span class="tg-x tg-xr">{m1[5:7]}.{m1[2:4]}</span>')
    cap = (f'<b>Regime</b> · OSEBX (hel linje) og S&amp;P 500 (stiplet) mot 10-mnd snitt (prikket 0-linje), månedsslutt'
           f' · per {_dm(asof)} · kjørt {E(kjort)}')
    return _fig("regime", cap, _svg(inner), labels)


def kandidat_svg(ser: list[dict], kjort: str) -> str:
    if not ser:
        return _fig("kandidater", f"<b>Kandidater</b> · data mangler · kjørt {E(kjort)}", "", "")
    n = [r["antall"] for r in ser]
    lo, hi = min(n), max(n)
    if hi == lo:
        lo, hi = lo - 1, hi + 1
    mx = max([r["inn"] or 0 for r in ser] + [r["ut"] or 0 for r in ser] + [1])
    k = len(ser)
    w = 1000 / k
    bars = ""
    for i, r in enumerate(ser):
        x = i * w
        for j, (key, fill) in enumerate((("inn", f' fill="{GREY}" fill-opacity=".55"'), ("ut", ' fill="none"'))):
            v = r.get(key)
            if not v:
                continue
            h = 40 * v / mx
            bars += (f'<rect class="tg-b tg-{key}" x="{x + w * (0.18 + 0.33 * j):.1f}" y="{100 - h:.1f}" width="{w * 0.3:.1f}" height="{h:.1f}"'
                     f'{fill} stroke-width="1" vector-effect="non-scaling-stroke"/>')
    line = (f'<polyline class="tg-l" points="{_pl(n, w / 2, 1000 - w / 2, 4, 52, lo, hi)}" stroke-width="2" '
            f'vector-effect="non-scaling-stroke"/>')
    labels = (f'<span class="tg-y tg-yt">{hi}</span><span class="tg-y tg-ym">{lo}</span>'
              f'<span class="tg-y tg-yr">maks {mx}</span>'
              f'<span class="tg-x tg-xl">{_dm(ser[0]["date"])}</span><span class="tg-x tg-xr">{_dm(ser[-1]["date"])}</span>')
    cap = (f'<b>Kandidater</b> · antall per kjøring (linje), inn (fylt) og ut (omriss) · per {_dm(ser[-1]["date"])}'
           f' · kjørt {E(kjort)}')
    return _fig("kandidater", cap, _svg(bars + line), labels)


def trender_html(reg: dict, ser: list[dict], kjort: str) -> str:
    return f'<section class="tg-wrap" aria-label="Grafer">{regime_svg(reg, kjort)}{kandidat_svg(ser, kjort)}</section>'


def grafdata(reg: dict, ser: list[dict], kjort: str) -> dict:
    return {"kjort": kjort,
            "regime": {"kilde": "categories._download_close(['OSEBX.OL','^GSPC'], period='2y'), samme som regime.apply",
                       "metode": "sluttkurs ved månedsslutt (inneværende måned = siste sluttkurs), 10-mnd glidende snitt; dist_pct = close/sma10m − 1",
                       "serier": reg},
            "kandidater": {"kilde": "logs/list_members.csv (antall, inn = nye mot forrige kjøring), logs/list_exits.csv (ut)",
                           "merknad": "ut_settdiff = tickere i forrige kjøring som mangler nå (kontroll mot list_exits)",
                           "serie": ser}}


# ---------------------------------------------------------------- CSS (lastes sist i style.css)
_R = "#tf-table#tf-table table.n6t.n6t tr.rowlink.rowlink"   # dobbel id/klasse: vinner over eldre mobilregler (ux390/ux2/usability)
CSS = f"""
/* UxBot 06.12 (1): tilbakeknapp i topplinja */
header.top .nav-back{{display:inline-flex;align-items:center;min-width:44px;min-height:44px;box-sizing:border-box;padding:0 10px 0 0;margin:0 6px 0 0;color:#e6edf3;text-decoration:none;font-size:15px;line-height:20px;white-space:nowrap}}
header.top .nav-back span{{font-size:22px;line-height:20px}}
header.top .nav-back:focus-visible{{outline:2px solid #60a5fa;outline-offset:2px}}
/* UxBot 06.12 (3): søk, filter og kolonneheader låst */
body.pg-tickere .tf-wrap{{position:sticky!important;top:0!important;z-index:30!important;background:#111821!important;margin:0!important;padding:0!important;box-sizing:border-box;box-shadow:none}}
#tf-chips[hidden]{{display:none!important}}
body.pg-tickere #tf-count{{margin:4px 0 0!important}}body.pg-tickere #tf-table>.rk-status{{margin:4px 0 2px!important}}
body.pg-tickere .tf-wrap.n6-stuck{{box-shadow:0 1px 0 #3b4757}}
body.pg-tickere .tf-wrap .tf-top{{margin:0!important;padding:0!important}}
.n6-ch{{display:flex;align-items:center;gap:4px;box-sizing:border-box;height:44px;padding:0 0 0 12px;font-size:12px;line-height:16px;color:#94a3b8;border-top:1px solid #3b4757;background:#111821}}
.n6-ch .n6-m{{font-weight:600;white-space:nowrap}}
.n6-ch .n6-i{{width:44px;height:44px;min-width:44px;padding:0;font-size:16px;background:none;border:0;color:#94a3b8;position:relative}}
.n6-ch .n6-tip .evs{{display:inline-block;margin:0 8px 4px 0}}.n6-ch .n6-tl{{display:block;margin-top:4px}}
.n6-ch .n6-cols{{display:none}}
#tf-table .card>.evleg-pc{{display:none!important}}
#tf-table table.n6t tr.n6-th{{display:none!important}}
#tf-table table.n6t{{display:block;width:100%;border-collapse:separate}}
#tf-table table.n6t tbody{{display:block}}
{_R}{{position:relative!important;display:grid!important;align-items:center;box-sizing:border-box;border-bottom:1px solid #263241;overflow:hidden}}
{_R}[hidden]{{display:none!important}}
{_R}>td{{display:block!important;border:0!important;padding:0!important;margin:0!important;min-width:0!important;width:auto!important;max-width:none!important;height:auto!important;background:none!important;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:12px;line-height:16px;position:static}}
{_R}>td.n6-nm{{grid-area:nm!important}}{_R}>td.n6-tk{{grid-area:tk!important;color:#94a3b8}}{_R}>td.rk-c{{grid-area:rk!important;overflow:visible}}
{_R} .tk-ex{{flex:none;display:inline-block;margin-left:0;padding:0 4px;border:1px solid #334155;border-radius:4px;font-size:12px;line-height:14px;color:#94a3b8;white-space:nowrap}}
{_R}>td.n6-fl{{grid-area:fl!important}}{_R}>td.pt-c{{grid-area:pt!important;text-align:right}}{_R}>td.mcol{{grid-area:st!important;position:relative;z-index:2;overflow:visible}}
{_R}>td.sg-c{{grid-area:sg!important}}{_R}>td.n6-5{{grid-area:r5!important}}{_R}>td.n6-20{{grid-area:r20!important}}{_R}>td.n6-fe{{grid-area:fe!important;text-align:right;overflow:visible}}{_R}>td.n6-l2{{grid-area:l2!important;color:#94a3b8}}
{_R}>td.since-c,{_R}>td.ret-c{{display:none!important}}
{_R} a.row-a{{position:absolute!important;top:0!important;left:0!important;bottom:0!important;right:44px!important;z-index:1!important;overflow:hidden;color:transparent!important;font-size:0!important;line-height:0!important;text-decoration:none;display:block!important}}
{_R}:has(a.row-a:focus-visible){{outline:2px solid #60a5fa;outline-offset:-2px}}
{_R} .nm{{font-size:15px!important;line-height:20px!important;font-weight:600;color:#e6edf3;display:inline!important;white-space:nowrap!important}}
{_R} .tn{{display:inline!important}}
{_R} .score-note{{display:none!important}}{_R} .score{{font-size:13px!important;line-height:16px!important}}
{_R} .rk{{height:20px!important;padding:0 6px!important;font-size:12px!important}}
{_R} .fchip,{_R} .nokurs,{_R} .frs,{_R} .ntr{{font-size:12px!important;line-height:16px!important;white-space:nowrap!important;padding:1px 5px!important;display:inline-block!important;margin:0 0 0 4px!important}}
{_R} .mstar{{width:44px!important;height:44px!important;min-width:44px!important;margin:0!important;display:block!important}}
{_R} .n6-r,{_R} .n6-si{{margin-right:6px}}
{_R}>td.n6-l2,{_R}>td.n6-5,{_R}>td.n6-20{{font-variant-numeric:tabular-nums}}
@media(max-width:768px){{
 body.pg-tickere .tf-wrap .tf-top{{height:44px;overflow:hidden}}
 {_R}{{grid-template-columns:minmax(0,1fr) auto auto auto 44px!important;grid-template-rows:20px 20px auto!important;grid-template-areas:"nm tk rk fl st" "sg sg sg pt st" "l2 l2 l2 l2 st"!important;column-gap:4px!important;row-gap:2px!important;padding:6px 0 6px 10px!important;min-height:0!important;height:auto!important;max-height:112px}}
 {_R}>td.n6-5,{_R}>td.n6-20,{_R}>td.n6-fe{{display:none!important}}
 {_R}>td.sg-c{{display:block!important;white-space:nowrap!important;overflow:visible!important}}{_R}>td.sg-c .sg-l2{{display:none!important}}{_R}>td.sg-c .sg-l1{{font-size:12px;line-height:20px}}
 {_R}>td.n6-tk{{font-size:12px!important}}
 {_R}>td:not(.mcol):not(.n6-l2){{height:20px!important;line-height:20px!important;align-self:center}}
 {_R}>td.n6-l2{{height:auto!important;line-height:18px!important;white-space:normal!important;overflow:visible!important}}
 {_R} .n6-l2-a{{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
 {_R} .n6-l2-fe{{display:block;margin-top:2px}}
}}
@media(max-width:768px){{{_R} .ex-desktop,.thead .tk1-country,{_R} .frs-name,{_R} .pt-none,{_R}>td.sg-c>.lowchip{{display:none!important}}}}
@media(max-width:768px){{{_R}>td.sg-c .sg-old{{display:contents}}}}
@media(max-width:768px){{{_R}>td.sg-c>.lowchip.low-short{{display:none!important}}}}
/* UxBot 29.12: Tickere mobil – rader med pillen «for lite data»: hovedsignalet på linje 1 i full bredde (én linje, ellipsis), kortformen på linje 2 i vanlig flyt. PC uendret. */
@media(max-width:768px){{
 body.pg-tickere .lowchip{{font-size:12px!important}}
 {_R}:has(>td.sg-c>.lowchip.low-short){{grid-template-rows:20px auto auto!important;max-height:none!important}}
 {_R}:has(>td.sg-c>.lowchip.low-short)>td.sg-c{{grid-column:1/5!important;grid-row:2!important;height:auto!important;align-self:stretch!important;min-width:0!important;overflow:hidden!important;white-space:normal!important}}
 {_R}:has(>td.sg-c>.lowchip.low-short)>td.pt-c{{display:none!important}}
 {_R}>td.sg-c .sg-old.sg-keep{{display:block!important;min-width:0;overflow:hidden}}
 {_R}>td.sg-c .sg-keep .sg-l1{{display:block!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important;max-width:100%}}
 {_R}>td.sg-c>.lowchip.low-short{{display:inline-block!important;position:static!important;width:auto;max-width:none;height:auto!important;max-height:none;margin:2px 0 0;padding:0 6px!important;border:1px solid #30363d;border-radius:10px;background:#21262d;color:#cbd5e1;white-space:nowrap!important;overflow:visible!important;text-overflow:clip!important;font-size:12px!important;line-height:16px!important}}
}}
@media(min-width:769px){{
 body.pg-tickere .tf-wrap .tf-top{{height:34px;min-height:0!important;align-items:center;overflow:visible}}
 body.pg-tickere .tf-wrap .tf-top :is(input,button){{height:30px!important;min-height:30px!important;box-sizing:border-box}}
 body.pg-tickere #tf-table>.rk-status .sc-i.ri.ri-c::before,body.pg-tickere #tf-table>p.catdisc.rk-status .sc-i.ri.ri-c::before{{width:32px;height:32px;min-width:32px;min-height:32px}}
 .n6-ch{{height:22px;padding:0;gap:0;overflow:visible}}
 .n6-ch .n6-m{{display:none}}
 .n6-ch .n6-i{{width:24px;min-width:24px;height:24px;min-height:24px;font-size:13px;box-sizing:border-box}}
 .n6-ch .n6-i::before{{width:24px!important;height:24px!important;min-width:24px!important;min-height:24px!important}}
 .n6-ch .n6-cols{{display:grid;flex:1 1 auto;min-width:0;align-items:center}}
 .n6-ch .n6-c{{font-size:12px;line-height:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:none;border:0;padding:0;color:#94a3b8;text-align:left;font-weight:600}}
 .n6-ch .n6-sort{{cursor:pointer;text-decoration:underline dotted;display:inline-flex;align-items:center;min-height:24px;min-width:24px;padding:4px 0;margin:-4px 0;box-sizing:border-box}}
 .n6-ch .n6-c-5,.n6-ch .n6-c-20,.n6-ch .n6-c-fe,.n6-ch .n6-c-pt{{text-align:right;justify-content:flex-end}}
 .n6-ch .n6-cols,{_R}{{grid-template-columns:minmax(150px,1fr) 84px 72px 64px 150px 60px 64px 108px 48px 44px!important;column-gap:10px!important}}
 .n6-ch{{position:relative}}.n6-ch .n6-cols{{padding:0 0 0 12px;margin:0 17px}}   /* 17 px = kortets kant + padding, så kolonnene står over cellene */
 .n6-ch .n6-i{{position:absolute!important;left:66px;top:-1px;margin:0!important}}
 {_R}{{grid-template-rows:minmax(47px,auto)!important;grid-template-areas:"nm tk rk fl sg r5 r20 fe pt st"!important;height:auto!important;min-height:48px!important;max-height:64px!important;padding:0 0 0 12px!important;row-gap:0!important;align-items:center}}
 {_R}>td.n6-l2{{display:none!important}}
 {_R}>td.sg-c{{min-width:0!important;overflow:hidden!important;white-space:normal!important}}{_R}>td.n6-fl{{overflow:visible!important}}
 {_R}>td.n6-5,{_R}>td.n6-20{{text-align:right;font-size:13px;white-space:nowrap!important;overflow:visible!important}}
 {_R}>td.n6-nm{{min-width:0!important;overflow:hidden!important;white-space:nowrap!important;text-overflow:ellipsis!important}}
 {_R}>td.sg-c .sg-l1{{display:-webkit-box!important;-webkit-box-orient:vertical;-webkit-line-clamp:2;white-space:normal!important;overflow:hidden!important;max-height:36px}}
 {_R}>td.n6-fl .fchip{{margin-left:0!important;padding-left:3px!important;padding-right:3px!important}}
 body.pg-tickere .lowchip{{font-size:12px!important}}
 {_R}>td.n6-tk{{white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
 {_R}>td.n6-tk .ex-mobile{{display:none!important}}
 {_R}>td.n6-tk .ex-desktop{{display:inline-block!important}}
 {_R}>td.n6-fl .frs{{display:none!important}}
 {_R}>td.n6-nm:has(>.frs-name) .tn{{display:block!important;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}}
 {_R}>td.n6-nm .frs.frs-name{{display:block!important;position:static!important;inset:auto!important;float:none!important;transform:none!important;margin:0!important;padding:0!important;border:0!important;border-radius:0!important;background:none!important;box-shadow:none!important;color:#f59e0b!important;font-size:12px!important;line-height:16px!important;white-space:nowrap!important;overflow:hidden;text-overflow:ellipsis}}
 {_R}>td.pt-c>.lowchip{{display:none!important}}
 {_R}>td.pt-c .pt-none{{display:block!important;text-align:right!important;color:#94a3b8!important;font-size:13px;line-height:16px}}
 {_R}>td.sg-c .sg-old{{display:none!important}}
 {_R}>td.sg-c .sg-old.sg-keep{{display:block!important;min-width:0;overflow:hidden}}
 {_R}>td.sg-c .sg-keep .sg-l1{{display:block!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important;max-height:18px;-webkit-line-clamp:unset}}
 {_R}>td.sg-c .sg-keep .sg-l2{{display:none!important}}
 {_R}>td.sg-c>.lowchip{{display:-webkit-box!important;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;box-sizing:border-box;width:fit-content;max-width:100%;height:auto!important;min-height:0;max-height:40px;margin:0;padding:2px 5px!important;border:1px solid #30363d;border-radius:10px;background:#21262d;color:#cbd5e1;font-size:12px!important;line-height:16px!important;white-space:normal!important;overflow:hidden!important;text-overflow:ellipsis}}
 {_R}>td.sg-c>.lowchip.low-short{{display:inline-block!important;width:auto;max-width:none;height:auto!important;max-height:none;margin-top:2px;padding:0 6px!important;white-space:nowrap!important;overflow:visible!important;text-overflow:clip!important;-webkit-line-clamp:unset;line-clamp:unset;font-size:12px!important;line-height:16px!important}}
 {_R}>td.n6-fl{{overflow:hidden!important;text-overflow:ellipsis}}
 {_R}>td.n6-fl .fchip{{max-width:100%;box-sizing:border-box;white-space:normal!important;overflow-wrap:normal}}
 .thead .tk1-country{{display:inline!important}}
 .thead .tk1>span>.tk1-country::before{{content:" · "}}
 {_R} .pill{{font-size:12px!important;max-width:100%!important;overflow:hidden!important;text-overflow:clip!important;white-space:normal!important;display:-webkit-box!important;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-height:20px!important;max-height:40px!important;height:auto!important;box-sizing:border-box;hyphens:none;-webkit-hyphens:none}}
}}
.fchip .fchip-n{{display:none}}
{_R}>td.sg-c .sg-l1{{display:block;white-space:nowrap;font-size:13px;line-height:18px;color:#e6edf3}}
{_R}>td.sg-c .sg-l2{{display:block;font-size:12px;line-height:16px;color:var(--muted,#94a3b8);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
{_R}>td.sg-c .sig-more{{white-space:nowrap;margin-left:4px;font-size:12px;font-weight:500;color:var(--muted,#94a3b8)}}
@media(max-width:768px){{
 .n6-ch .n6-i,.n6-ch button.n6-i{{width:44px!important;min-width:44px!important;height:44px!important;min-height:44px!important}}
 .n6-ch .n6-i::before,.n6-ch button.n6-i::before{{width:44px!important;height:44px!important;min-width:44px!important;min-height:44px!important}}
 .fchip .fchip-full{{display:none!important}}.fchip .fchip-n{{display:inline!important}}
 body.pg-tickere #tf-table>.rk-status,body.pg-tickere #tf-table>p.catdisc.rk-status{{overflow:visible}}
 body.pg-tickere #tf-table>.rk-status .sc-i.ri.ri-c,body.pg-tickere #tf-table>p.catdisc.rk-status .sc-i.ri.ri-c{{z-index:2}}
 body.pg-tickere #tf-table>.rk-status .sc-i.ri.ri-c::before,body.pg-tickere #tf-table>p.catdisc.rk-status .sc-i.ri.ri-c::before{{width:44px;height:44px;min-width:44px;min-height:44px}}
}}
/* UxBot 06.12/07.12 (3): plottet og SVG er 120 px (390) / 200 px (1280); figuren er høyere pga. bildetekst */
.tg-wrap{{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin:12px 0 16px}}
.tg{{margin:0;height:auto;box-sizing:border-box;display:flex;flex-direction:column;border:1px solid #3b4757;border-radius:8px;padding:6px 8px;background:#111821}}
.tg-cap{{font-size:12px;line-height:16px;color:{GREY};flex:0 0 auto}}.tg-cap b{{color:#cbd5e1}}
.tg-plot{{position:relative;flex:0 0 120px;height:120px;min-height:120px;margin:4px 28px 14px 28px}}
.tg-svg{{position:absolute;inset:0;width:100%;height:100%;overflow:visible}}
.tg-y,.tg-x{{position:absolute;font-size:12px;line-height:12px;color:{GREY};white-space:nowrap}}
.tg-yt{{top:0;left:-28px}}.tg-yb,.tg-ym{{bottom:0;left:-28px}}.tg-ym{{bottom:auto;top:calc(52% - 6px)}}.tg-yr{{top:60%;right:-28px}}
.tg-xl{{bottom:-14px;left:0}}.tg-xr{{bottom:-14px;right:0}}
@media(min-width:769px){{.tg-plot{{flex-basis:200px;height:200px;min-height:200px}}.tg-wrap{{grid-template-columns:1fr 1fr}}}}
"""
