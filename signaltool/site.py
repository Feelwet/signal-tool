"""Static website generator (Norwegian UI). Output: site/ (plain HTML/CSS, no JS frameworks) -> hostable on
GitHub Pages / Netlify / Cloudflare Pages for free."""
from __future__ import annotations
import hashlib, html, json, re, shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .config import ROOT, REPORTS
from . import closedbars as _CBARS   # stengetidsregelen for kursgrafen (bare visning)
from . import categories as C
from . import site_extra as X
from . import analyst as AN
from . import theme_maps as TM
from . import mstrip as MS
from . import verden as VN
from . import trender as TR
from . import displayprices as DP   # bare visning på Trender (09.11); aldri i snapshot/score
from . import usability as US
from . import pwa as PWA
from . import ux2 as UX2
from . import ux390 as U390
from . import tema_trend as TT
from . import tabbar as TB
from . import min12 as MIN12
from . import graf0612 as G6
from . import utenfor_topp60 as U60
from .poengformat import fmt_poeng
from .portfolio_pos import PosInvariantError as PP_InvariantError
from . import nyheter_page as NP
from . import sectors as SEC
from . import calendar_view as CV
from . import inflation as INF
from . import site_layout as L
from . import site_quality as Q
from . import evidens as EV
from . import overview as OV
from . import ov_changes as CHG
from . import tickerlist as TL
from . import names as NM
from . import mine as MINE
from . import datacov as DC
from . import since as SN
from . import site_risk as RK
from . import site_congress as CG
from . import site_sources as SS
from . import site_sector as SC
from . import nokkeltall as NK
from . import pricechart as PC
from . import earn_marks as EQ
PC.STALE = _CBARS.refetch   # disk-cache hentet før stengetid hentes på nytt
from . import evidens_status as ES
from . import rowfresh as RF
from . import kjede as KJ
from . import flyt_page as FY
from . import flyt_build as FB
from . import posisjon as POS
from . import nav0612 as NAV6
from . import first_entry as FE
from . import paperbook_history as PBH
from . import ticker_detail as TD
from . import exited_data as EXD
from . import bors as BORS

SITE = ROOT / "site"
CSS_V = ["0"]  # innholds-hash av style.css, settes i build(); ?v= tvinger ny CSS etter hver endring
E = lambda x: html.escape("" if x is None else str(x))

CSS = """
/* Dark theme (default). Contrast vs --card #161b22: ink 14.6:1, mut 7.2:1, acc 8.1:1, up 7.6:1, down 7.1:1, warn 8.9:1 (WCAG AA+).
   UxBot 17.11: --bg #0b0f14 (kort #161b22 skiller seg tydeligere), --line #3a4350. Globalt, alle sider. */
:root{color-scheme:dark;--bg:#0b0f14;--card:#161b22;--card2:#1c2330;--ink:#e6edf3;--mut:#9ea9b5;--acc:#6cb6ff;--acc-bg:rgba(108,182,255,.14);
--up:#4ac26b;--down:#ff8078;--line:#3a4350;--warn:#e3b341;--hdr:#060a10;--pill:#262d38}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
.app{display:flex;min-height:100vh;align-items:stretch}
/* UxBot 21.12: tynn lyseblå scrollstrek til venstre + 212 px gjennomsiktig sidemeny over space-bakgrunnen */
::-webkit-scrollbar{width:0;height:0}
.left-scroll-track{position:fixed;left:4px;top:16px;bottom:16px;width:3px;background:rgba(148,163,184,0.14);border-radius:999px;z-index:60;pointer-events:none}
.left-scroll-thumb{position:relative;top:0;width:100%;height:34%;background:linear-gradient(180deg,#6cb6ff,#93c5fd);border-radius:999px;box-shadow:0 0 8px rgba(108,182,255,0.55)}
.side{position:sticky;top:0;align-self:flex-start;width:212px;flex:0 0 212px;height:100vh;overflow:auto;color:#fff;padding:18px 14px 16px 18px;border-right:1px solid rgba(148,163,184,0.12);display:flex;flex-direction:column;gap:18px}
aside.side#side{background:transparent!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
.side a{color:#fff;text-decoration:none}
.side .brand-wrap{display:flex;flex-direction:column;gap:2px;padding:0 8px}
.side .brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:16px;color:#fff;letter-spacing:-0.01em}
.side .brand-sub{font-size:12px;color:#94a3b8}
.side .nav-group{display:flex;flex-direction:column;gap:3px;margin:0}
.side .nav-label{font-size:12px;font-weight:600;letter-spacing:0.06em;text-transform:uppercase;color:#7c8da6;padding:0 10px 4px}
.side .nav-link{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:34px;padding:6px 10px;border-radius:8px;color:#cbd5e1!important;font-size:14px;font-weight:500;transition:background .12s,color .12s}
.side .nav-link:hover{background:rgba(108,182,255,0.10);color:#fff!important}
.side .nav-link.active,.side .nav-link.on{background:rgba(108,182,255,0.16);color:#fff!important;box-shadow:inset 2px 0 0 var(--acc)}
.side .nav-badge{font-size:12px;font-variant-numeric:tabular-nums;padding:1px 7px;border-radius:999px;background:rgba(148,163,184,0.14);color:#cbd5e1}
.side .nav-link.active .nav-badge,.side .nav-link.on .nav-badge{background:rgba(108,182,255,0.24);color:#e0f2fe}
.side .side-foot{margin-top:auto;padding:10px 10px 0;border-top:1px solid rgba(148,163,184,0.12);font-size:12px;color:#94a3b8;line-height:1.4}
.search-box{display:flex;align-items:center;gap:8px;height:36px;padding:0 12px;width:210px;background:rgba(15,21,36,0.72);border:1px solid rgba(148,163,184,0.16);border-radius:9px;color:#94a3b8;font-size:13px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.search-box input{background:transparent;border:0;outline:0;color:#f1f5f9;font:inherit;width:100%;min-width:0}
.search-box input::placeholder{color:#94a3b8}
.content{flex:1;min-width:0;display:flex;flex-direction:column}
main{max-width:1068px;width:100%;margin:0 auto;padding:10px 24px 28px;flex:1}
@media(min-width:769px){header.top{display:none!important}html:not([data-offline]) html:not([data-offline]) body.pg-oversikt .gen-line,body.pg-oversikt .data-per{display:none!important}}
@media(max-width:768px){.left-scroll-track,.search-box{display:none!important}header.top{height:44px!important;min-height:44px!important;max-height:44px!important;position:sticky;top:0;z-index:40;padding:0 16px!important;justify-content:space-between;background:rgba(8,12,24,0.78)!important;border-bottom:1px solid rgba(148,163,184,0.16)}header.top .brand{font-size:15px!important;flex:0 1 auto!important}header.top .mob-date{font-size:12px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}main{padding:6px 16px 24px}body.pg-oversikt .gen-line,body.pg-oversikt .data-per{display:none!important}}
details.fold{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:0;margin:0 0 14px}
details.fold>summary{list-style:none;cursor:pointer;padding:12px 16px;display:flex;align-items:center;gap:8px;user-select:none}
details.fold>summary::-webkit-details-marker{display:none}
details.fold>summary::before{content:"▸";color:var(--acc);font-size:.85rem;width:1em;flex:0 0 auto;transition:transform .12s}
details.fold[open]>summary::before{transform:rotate(90deg)}
details.fold>summary h2,details.fold>summary h3{margin:0;font-size:1.15rem;flex:1}
details.fold .fold-body{padding:0 16px 14px}
details.fold .fold-body>:first-child{margin-top:0}
/* UxBot 26.10: topplinje én rad, 48 px på mobil og PC; meny 40×40, logo+navn 16 px, «Oppdatert» 12 px #94a3b8 til høyre */
.side-toggle{display:inline-flex;align-items:center;justify-content:center;flex:0 0 40px;width:40px;height:40px;padding:0;background:transparent;border:1px solid var(--line);color:#cfd9e4;border-radius:8px;font-size:18px;line-height:1;cursor:pointer}
header.top{display:flex;flex-wrap:nowrap;height:48px;min-height:48px;max-height:48px;overflow:hidden;background:var(--hdr);color:#fff;padding:0 12px 0 4px;border-bottom:0;box-shadow:inset 0 -1px 0 var(--line);align-items:center;gap:8px}
header.top .brand{font-weight:700;font-size:16px;line-height:20px;color:#fff;text-decoration:none;flex:1 1 auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
header.top .gen{color:#94a3b8;font-size:12px;line-height:16px;white-space:nowrap;flex:0 0 auto}
/* UxBot 28.10: «Oppdatert DD.MM kl. HH:MM» (kjøretidspunkt) 12 px under toppbaren */
.gen-line{margin:6px 0 0;padding:0 16px;color:#94a3b8;font-size:12px;line-height:16px;white-space:nowrap}
/* UxBot 23.11: varsellinje under header.top når snapshotet er mer enn 36 t gammelt (alder regnes i nettleseren) */
.stale-line{display:flex;align-items:center;box-sizing:border-box;height:44px;min-height:44px;max-height:44px;margin:0;padding:0 16px;background:#1f2733;border-left:3px solid var(--warn);color:#e6edf3;font-size:13px;line-height:18px;white-space:nowrap;overflow:hidden}
.stale-line[hidden]{display:none!important}
.data-per{display:flex;align-items:center;box-sizing:border-box;height:44px;min-height:44px;margin:0;padding:0 16px;color:#94a3b8;font-size:13px;line-height:18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* UxBot 09.11: på Oversikt bærer statuslinjen tidspunktet; topplinjens «Oppdatert» skjules (frakoblet-varselet vises fortsatt) */
html:not([data-offline]) p.gen-line[data-ov]{display:none}
.side .gen{display:none!important}
@media (min-width:901px){body.nav-open .side{display:none}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:0 0 14px}
.card.hl{border-left:4px solid var(--acc)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
h1{font-size:1.5rem;margin:.2rem 0 .6rem;color:#f3f6f9}h2{font-size:1.2rem;margin:1.2rem 0 .6rem;color:#f3f6f9}h3{font-size:1.05rem;margin:.2rem 0 .4rem}
a{color:var(--acc)}a:visited{color:#b392f0}a:hover{color:#9dcbff}.mut{color:var(--mut);font-size:.9rem}.up{color:var(--up)}.down{color:var(--down)}
.score{display:inline-block;min-width:3.2em;text-align:center;font-weight:700;border-radius:6px;padding:2px 8px;background:var(--acc-bg);color:var(--acc);border:1px solid rgba(108,182,255,.35)}
.score.hot{background:rgba(255,128,120,.14);color:#ff9a92;border-color:rgba(255,128,120,.45)}.score.warm{background:rgba(227,179,65,.14);color:var(--warn);border-color:rgba(227,179,65,.45)}
.bar{height:8px;background:#262d38;border-radius:4px;overflow:hidden}.bar>i{display:block;height:100%;background:linear-gradient(90deg,#3d8bdb,var(--acc))}
table{border-collapse:collapse;width:100%;font-size:.92rem}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--mut);white-space:nowrap;background:var(--card2)}tr:hover td,tr:focus-within td{background:#1f2733}tr:focus-visible{outline:2px solid var(--acc);outline-offset:-2px}.tw{overflow-x:auto}
.pill{display:inline-block;font-size:.8rem;padding:1px 8px;border-radius:999px;background:var(--pill);color:#d5dde6;border:1px solid #333b47;margin:2px 4px 2px 0;text-decoration:none}
a.pill{color:var(--acc)}
.warnbox{background:#2a2213;border:1px solid #6b5520;color:#f2dfae;border-radius:10px;padding:10px 14px;margin:0 0 14px;font-size:.92rem}
.ok{color:var(--up)}.fail{color:var(--down)}ul.ev{padding-left:18px;margin:.3rem 0}ul.ev li{margin:.2rem 0}
.rel{display:inline-block;font-size:.78rem;padding:1px 8px;border-radius:8px;border:1px solid;white-space:normal}
.rel.hi{color:var(--up);background:rgba(74,194,107,.12);border-color:rgba(74,194,107,.4)}
.rel.mid{color:var(--warn);background:rgba(227,179,65,.12);border-color:rgba(227,179,65,.4)}
.rel.lo{color:var(--down);background:rgba(255,128,120,.12);border-color:rgba(255,128,120,.4)}
.cat{display:inline-block;font-size:.8rem;font-weight:700;padding:1px 9px;border-radius:6px;border:1px solid;white-space:nowrap}
.cat small{font-weight:400;font-size:12px;line-height:17.28px;margin-left:3px;opacity:.9}
/* AnalBot 09.11: Kjøp-merket er nøytralt (samme pille som kandidatene på Oversikt); grønt bare på positive historiske kursendringer */
.cat.kjop{color:var(--ink);background:var(--pill);border-color:var(--line)}
.cat.hold{color:var(--acc);background:var(--acc-bg);border-color:rgba(108,182,255,.5)}
.cat.watch{color:var(--warn);background:rgba(227,179,65,.12);border-color:rgba(227,179,65,.45)}
.why{font-size:.82rem;color:var(--mut);margin-top:3px;min-width:18em;max-width:34em}
.catnote{font-size:.8rem;color:#c9b27a;margin:.4rem 0 0}
td.rule-ok{color:var(--up)}td.rule-no{color:var(--down)}td.rule-na{color:var(--mut)}
pre{background:#0b0f15;border:1px solid var(--line);border-radius:8px;padding:10px;color:#d5dde6}
footer{max-width:1100px;margin:10px auto 30px;padding:0 16px;color:var(--mut);font-size:.85rem}.content footer{width:100%}
svg.spark{vertical-align:middle}svg.spark polyline{stroke:var(--acc)}
@media (max-width:900px){
.app{flex-direction:column}.side{position:fixed;inset:0 auto 0 0;transform:translateX(-105%);transition:transform .18s ease;z-index:40;height:100vh;box-shadow:8px 0 24px rgba(0,0,0,.45)}
body.nav-open .side{transform:none}body.nav-open::after{content:"";position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:30}
}
@media (max-width:600px){body{font-size:15px}main{padding:16px}th,td{padding:5px}}
"""

DISCLAIMER = ("<b>Ikke finansiell rådgivning.</b> Automatisk informasjonsverktøy basert på offentlige data og enkle, "
              "transparente regler. Signaler kan være feil, forsinket eller allerede priset inn. Gjør alltid egne vurderinger.")

COMP_SHORT = {"gdelt_events": "GDELT-hendelser", "gdelt_urls": "Nyhetsvolum (GDELT)", "gdelt_tone": "Negativ tone",
              "news_rss": "RSS-overskrifter", "google_trends": "Google-søk", "sec_8k": "SEC 8-K", "prediction_mkts": "Prediksjonsmarked",
              "price_volume": "Kurs/volum", "ofac": "Sanksjoner (OFAC)", "physical_oil": "Fysisk olje"}
POINT_NO = {"insider_cluster": "Innsidekjøp (USA)", "congress_buys": "Kongresskjøp", "ose_contracts": "Kontrakter (Newsweb)",
            "ose_insider_notices": "Innsidemeldinger (Newsweb)", "federal_award": "Offentlig kontrakt (USA)",
            "unusual_volume": "Uvanlig volum", "price_move": "Uvanlig kursbevegelse", "theme_attention": "Tema-oppmerksomhet",
            "reddit_mentions": "Reddit-omtale", "dod_contract": "DoD-kontrakt", "pead": "Sterk kvartalsrapport"}


def slug(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", t)


def pct(x, d=1):
    if x is None:
        return "–"
    cls = "up" if x > 0 else "down" if x < 0 else ""
    return f'<span class="{cls}">{x*100:+.{d}f}%</span>'


def num(x, d=2):
    return "–" if x is None else f"{x:.{d}f}"


def num_no(x, d=2):
    """Samme avrunding som num(), norsk format: desimalkomma og ekte minustegn (U+2212). AnalBot 29.10: kun format, ikke verdi."""
    return "–" if x is None else f"{x:.{d}f}".replace(".", ",").replace("-", "\u2212")


def pct_no(x, d=1):
    """Samme avrunding og fortegn som pct(), norsk format «+1,1 %» (hard mellomrom før %)."""
    if x is None:
        return "–"
    cls = "up" if x > 0 else "down" if x < 0 else ""
    return f'<span class="{cls}">{f"{x*100:+.{d}f}".replace(".", ",").replace("-", "\u2212")}\u00a0%</span>'


# Kort-tittel for kurstabellen på tickersiden (UxBot avgjør endelig navn – bytt her). Uten volumdata: KT_TITLE.
KT_TITLE_VOL = "Kursutvikling og volum"
KT_TITLE = "Kursutvikling"


def kt_title(st: dict) -> str:
    return KT_TITLE_VOL if (st or {}).get("vol_ratio_5d") is not None else KT_TITLE


# UxBot 29.10 (bindende), kun tickersidene: kort, hjelpetekst, kildevarsel og kurstabell (nowrap). Emittert inline i ticker_page/tema_ticker_page.
TKP_CSS = ("<style>main{--mut:#cbd5e1}main .card,main details.fold{background:#1c2430;border:1px solid #3b4757;border-top:3px solid #58a6ff}"
           "main .rk-src,main .sec-src,main p.catdisc.rk-status,main .cg-src,main .cg-2,main .src-line,main .since,main .sl-t,main .sl-r,main .pcs,main .nksrc{color:#cbd5e1}"
           "main .src-line.src-bad{color:#fdba74}"
           "table.kt td,table.kt th{white-space:nowrap}table.kt td{font-variant-numeric:tabular-nums}</style>")


# UxBot 29.10 (bindende): kortstilen fra tickersidene på modulene Makro, Sektorer, Oslo og Temaer. Metode får bare kortstilen.
# Ingen tall endres. Nøkkeltallfelt (a.kpi i L.head): #111821, 12 px label i caps, 20 px semibold verdi, ⓘ ved labelen.
MOD_CARD_CSS = ("main .card,main details.fold,main a.scard{background:#1c2430;border:1px solid #3b4757;border-top:3px solid #58a6ff;border-radius:12px}"
                "main .card,main a.scard{padding:16px}@media(max-width:599px){main .card,main a.scard{padding:12px}}"
                "main details.fold>.card,main details.fold .card{border:0;border-top:0;background:transparent}")
MOD_CSS = ("<style>main{--mut:#cbd5e1}" + MOD_CARD_CSS +
           "main .pintro,main p.mut,main .mut,main .src,main .src-line,main .sec-src,main .fold-sum{color:#cbd5e1}"
           "main .src-line.src-bad,main .warnline,main .stale{color:#fdba74}"
           "main .kpis a.kpi,main .kpis.k3 a.kpi{background:#111821;border:0;border-radius:6px;padding:10px 12px}"
           "main .kpis a.kpi .lbl,main .kpis.k3 a.kpi .lbl{font-size:12px;line-height:16px;text-transform:uppercase;letter-spacing:.03em;color:#cbd5e1;overflow-wrap:anywhere}"
           "main .kpis a.kpi .lbl .sc-i{text-transform:none;letter-spacing:0}"
           "main .kpis a.kpi .val,main .kpis.k3 a.kpi .val{font-size:20px;line-height:24px;font-weight:600;margin:4px 0 2px;font-variant-numeric:tabular-nums}"
           "main .kpis a.kpi .sub,main .kpis.k3 a.kpi .sub{font-size:12px;line-height:16px;color:#cbd5e1}"
           "@media(max-width:699px){main .kpis.k3 a.kpi{padding:8px}main .kpis.k3 a.kpi .lbl,main .kpis.k3 a.kpi .val{overflow-wrap:anywhere}}</style>")
MET_CSS = "<style>" + MOD_CARD_CSS + "</style>"


CAT_LABEL = {"kjop": 'Kjøp<small>kandidat</small>', "hold": "Hold", "watch": "Følg"}
CAT_NOTE = ('<p class="catnote">ⓘ Kategoriene Kjøp-kandidat / Hold / Følg er regelbaserte og mekaniske – ikke personlig '
            'finansiell rådgivning, og <b>ikke bevist å slå markedet</b> (ingen kjøpssignal har pålitelig støtte i våre tester; «sterk kvartalsrapport» er eksperimentell med svak evidens – '
            'styrken er de røde flaggene som hjelper deg å unngå svake aksjer). '
            '<a href="{pre}metode.html#kategorier">Reglene</a> · <a href="{pre}tickere.html#treffsikkerhet">Treffsikkerhet</a></p>')
TICKER_HEAD = "<tr><th>Ticker</th><th class=\"sortable rk-h\" title=\"Sorter etter risiko\">Risiko<span class=\"rkp-m\"> · Poeng <button type=\"button\" class=\"ri ri-c sc-i\" aria-expanded=\"false\" aria-label=\"Om poengsummen\">ⓘ<span class=\"tip\">Rangering, ikke testet</span></button></span></th><th class=\"pt-h\">Poeng <button type=\"button\" class=\"ri ri-c sc-i\" aria-expanded=\"false\" aria-label=\"Om poengsummen\">ⓘ<span class=\"tip\">Rangering, ikke testet</span></button></th><th>Signaler</th><th>5d</th><th>20d</th><th class=\"sortable since-h\" title=\"Sorter etter dato\">Dato registrert</th><th class=\"sortable ret-h\" title=\"Sorter etter avkastning\">Avkastning <span class=\"ri\" tabindex=\"0\" aria-expanded=\"false\" aria-label=\"Om avkastning\">ⓘ<span class=\"tip\">" + SN.NOTE + " <a href=\"metode.html#laering\">Slik bruker vi dette tallet ›</a></span></span></th><th><span class=\"sr\">★ Mine</span></th><th class=\"sortable fe-h\">Siden 1. opptak</th></tr>"


def cat_badge(cat):
    return f'<span class="cat {cat}">{CAT_LABEL[cat]}</span>' if cat in CAT_LABEL else '<span class="mut">–</span>'


def tt_row(e) -> str:
    """Egen rad øverst blant testede signaler når topp/topp-PEAD er aktiv."""
    from .config import PEAD_TT_BADGE
    if "pead_tt" not in (e.get("cat_types") or {}):
        return ""
    return (f'<tr class="tt"><td><span class="evb ev-testet">{E(PEAD_TT_BADGE)}</span>'
            f'<div class="mut">{E(e["cat_types"]["pead_tt"])}</div></td><td>{ES.for_key("pead_tt")}</td><td>–</td></tr>')


def cat_cell(e, why=True):
    if not e or not e.get("category"):
        return '<span class="mut">–</span>'
    return cat_badge(e["category"]) + (' <span class="mut">· 1 type: sterk rapport</span>' if e.get("cat_via_tt") else "") + (f'<div class="why clamp">Hvorfor: {E(e.get("cat_reason"))}</div><button type="button" class="mer" onclick="var w=this.previousElementSibling;w.classList.toggle(\'open\');this.textContent=w.classList.contains(\'open\')?\'mindre\':\'mer\'">mer</button>' if why else "")


def theme_cat(catmap, r):
    return '<span class="mut">–</span>' if r.get("role") == "taper" else cat_cell(catmap.get(r["ticker"]))


def cat_summary_html(snap):
    tk = [e for e in snap.get("tickers", []) if e.get("category")]
    if not tk:
        return ""
    cnt = {k: sum(e["category"] == k for e in tk) for k in C.CAT_NO}
    top = [e for e in tk if e["category"] in ("kjop", "hold")]
    items = "".join(f'<li>{cat_badge(e["category"])} <a href="ticker/{slug(e["ticker"])}.html"><b>{E(e["ticker"])}</b></a> '
                    f'<span class="mut">{E(e.get("name") or "")}</span><div class="why">Hvorfor: {E(e["cat_reason"])}</div>'
                    f'<div class="tline">{E(X.P.one_liner(e, {t["key"]: t for t in snap.get("themes", [])}))}</div>{X.plan_html(e, compact=True)}</li>' for e in top)
    none = ('<p>Ingen aksjer oppfyller alle Kjøp-kriteriene i dag. Det er normalt – reglene er bevisst strenge '
            '(minst to uavhengige, pålitelige signaltyper + kursbekreftelse + ingen røde flagg).</p>') if not cnt["kjop"] else ""
    return (f'<div class="card"><h2 style="margin-top:0">Kategorier i dag</h2><p>{cat_badge("kjop")} {cnt["kjop"]} &nbsp; '
            f'{cat_badge("hold")} {cnt["hold"]} &nbsp; {cat_badge("watch")} {cnt["watch"]}</p>{none}'
            + (f'<ul class="ev" style="list-style:none;padding-left:0">{items}</ul>' if items else "")
            + CAT_NOTE.format(pre="") + "</div>")


def cat_rules_html(e):
    if not e.get("category"):
        return ""
    mark = {True: ("rule-ok", "✔ oppfylt"), False: ("rule-no", "✘ ikke oppfylt"), None: ("rule-na", "– ukjent")}
    rows = "".join(f'<tr><td class="rn">{E(r[0])}</td><td class="rs {mark[r[1]][0]}">{mark[r[1]][1]}</td><td class="rd mut">{E(r[2])}</td></tr>' for r in e.get("cat_rules", []))
    meaning = {"kjop": "Alle regler for Kjøp-kandidat er oppfylt i dag. Det betyr «verdt en grundig egen vurdering», ikke en garanti.",
               "hold": "Har du aksjen, støtter signalene den fortsatt – men inngangen er sen/strukket. Ikke jag kursen.",
               "watch": "Noe uvanlig skjer, men bekreftelse mangler. Følg med."}[e["category"]]
    from .config import PEAD_TT_CAVEAT
    via = (' <span style="font-weight:400">· <span class="mut">1 type</span>: sterk rapport</span>' if e.get("cat_via_tt") else "")
    cav = f'<p class="mut" style="margin:0 0 6px">{E(PEAD_TT_CAVEAT)}</p>' if e.get("cat_via_tt") else ""
    return (f'<div class="card"><h2 style="margin-top:0">Kategori: {'<span class="cat kjop">Kjøp</span>' if e.get("cat_via_tt") else cat_badge(e["category"])}{via}</h2>{cav}<p><b>Hvorfor:</b> {E(e.get("cat_reason"))}</p>'
            f'<p class="mut">{meaning}</p><div class="tw"><table class="rtab"><tr><th>Regel (Kjøp-kandidat krever alle)</th><th>Status</th><th>Detalj</th></tr>{rows}</table></div>'
            + CAT_NOTE.format(pre="../") + "</div>")


def _ci(v):
    return "" if not v or v[0] != v[0] else f"{v[0]*100:+.1f} til {v[1]*100:+.1f} %"


def _track_cells(v, min_n, ctrl: dict | None = None):
    """Resultatregler (results.py): under 30 «For få handler (n=X)»; fra 30 snitt mot indeks og kontroll med 95 %-intervall."""
    from . import results as RS
    cells = ""
    for h in C.HORIZONS:
        x = v.get(f"h{h}", {})
        if "mean" in x and RS.enough(x.get("n")):
            ct = RS.control_text(ctrl, h) if ctrl and h == (ctrl.get("h") or 20) else ""
            cells += (f'<td>{pct(x["mean"])} <span class="mut">(95 %: {_ci(x.get("mean_ci")) or "–"})</span><br>'
                      f'<span class="mut">slo indeks {x["hit"]*100:.0f} % (95 %: {x["hit_ci"][0]*100:.0f}–{x["hit_ci"][1]*100:.0f} %), median {pct(x["median"])}, n={x["n"]}'
                      f'<br>{E(ct) if ct else "kontroll: ikke beregnet for denne horisonten"}</span></td>')
        else:
            cells += f'<td class="mut">{RS.few(x.get("n", 0))}</td>'
    return cells


def track_html(snap):
    tr = snap.get("track_record")
    head = ('<div class="card tw" id="treffsikkerhet"><h2 style="margin-top:0">Treffsikkerhet (fremoverlogg)</h2>'
            '<p class="mut">Hver kjøring lagrer dato, ticker, kategori, kurs, <b>signaltyper</b> og <b>flagg</b>. Her måles hvordan <b>uavhengige nye</b> plasseringer '
            'gjorde det 5, 20 og 60 handelsdager senere mot referanseindeks (OSEBX for Oslo Børs, SPY – S&amp;P 500 inkl. utbytte – for USA). '
            'Inngang = første sluttkurs <i>etter</i> kjøringsdatoen. Meravkastning = aksje − indeks, uten kurtasje/spread. '
            'Bare enkeltaksjer på amerikanske børser og Oslo Børs telles (ETF-er og andre børser utelates). '
            '<a href="historikk/kategorier.csv">Last ned loggen (CSV)</a>.</p>')
    if not tr:
        return head + "<p><b>Ikke nok data ennå.</b></p></div>"
    mn = tr.get("min_n")
    nul = tr.get("null") or {}
    rows = "".join(f'<tr><td>{cat_badge(cat)}</td><td>{v["entries"]}</td>{_track_cells(v, mn, {**((nul.get("cats") or {}).get(cat) or {}), "h": nul.get("h")} if nul else None)}</tr>' for cat, v in tr["cats"].items())
    TN = {**C.TYPE_NO}
    trows = "".join(f'<tr><td>{E(TN.get(k, k))}</td><td>{v["entries"]}</td>{_track_cells(v, mn)}</tr>' for k, v in (tr.get("types") or {}).items())
    from .site_extra import _flag_info
    frows = "".join(f'<tr><td>{E(_flag_info(k)[0])}</td><td>{v["entries"]}</td>{_track_cells(v, mn)}</tr>' for k, v in (tr.get("flags") or {}).items())
    enough = any("mean" in v.get(f"h{h}", {}) for v in tr["cats"].values() for h in C.HORIZONS)
    if not enough:
        head += (f'<p><b>Ikke nok data ennå.</b> Tall (snitt, treffrate og 95 %-intervall) vises først når minst {mn} <i>uavhengige</i> nye plasseringer har nådd '
                 f'horisonten. Uavhengig = første dag i en sammenhengende rekke kjøringsdager, og maks én per ticker og kategori per {tr.get("spacing", 60)} handelsdager '
                 '(overlappende 60-dagersvinduer ville blåst opp n). Med få kjøringsdager tar dette flere måneder.</p>')
    miss = ""
    if tr.get("missing") or tr.get("stopped") or tr.get("excluded"):
        miss = ('<p class="mut">' + (f'Uten kursdata (ikke målt): {E(", ".join(tr["missing"]))}. ' if tr.get("missing") else "")
                + (f'Sluttet å handle i vinduet (siste kurs brukt): {E(", ".join(tr["stopped"]))}. ' if tr.get("stopped") else "")
                + (f'Utelatt fra målingen (ETF/annen børs): {E(", ".join(tr["excluded"]))}.' if tr.get("excluded") else "") + '</p>')
    info = (f'<p class="mut">Loggen startet {E(tr.get("first_date"))}; {tr.get("n_days", 0)} kjøringsdager, {tr.get("n_log_rows", 0)} rader.</p>')
    th = '<tr><th>{}</th><th>Uavh. oppføringer</th><th>5 dager</th><th>20 dager</th><th>60 dager</th></tr>'
    return (head + info + f'<h3>Per kategori</h3><table>{th.format("Kategori")}{rows}</table>'
            + (f'<h3>Per signaltype</h3><table>{th.format("Signaltype")}{trows}</table>' if trows else '<p class="mut">Per signaltype: ingen signaltyper logget ennå (kolonnen ble lagt til 2026-09-28).</p>')
            + (f'<h3>Per flagg</h3><table>{th.format("Flagg")}{frows}</table>' if frows else "")
            + miss + '<p class="catnote">Få observasjoner og korte perioder gir mye tilfeldighet – se på intervallene, ikke bare snittet. '
            'Selv gode tall her er ikke bevis for at reglene virker.</p></div>')


def categories_method_html():
    R = C.RULES
    from .oslo_flags import FLAG_INFO
    fl = "".join(f'<li><b>{E(v[0])}</b> ({ {"red": "rødt", "yellow": "gult – halver størrelsen", "note": "tillegg", "info": "info-merke"}[v[1]] }; '
                 f'evidens: {E(v[2])}): {E(v[3])}</li>' for v in FLAG_INFO.values())
    return f"""<div class="card" id="kategorier"><h2 style="margin-top:0">Kategorier: Kjøp-kandidat, Hold, Følg</h2>
<div class="warnbox">{E(C.DISCLAIMER_NO)} Våre historiske tester fant ingen pålitelig fordel for innsidekjøp-klynger, DoD-kontrakter, GDELT-topper,
prediksjonsmarkeder, kursbekreftelsen i seg selv – eller for noe annet kjøpssignal. «Sterk kvartalsrapport» er med som <b>eksperimentell</b> signaltype (svak evidens).
Det som faktisk har holdt i testene, er de <b>røde flaggene for Oslo Børs</b> – de hindrer Kjøp. Reglene er laget for å være strenge og etterprøvbare – ikke for å love avkastning.</div>
<h3>{cat_badge("kjop")} Kjøp-kandidat – krever at ALT dette er oppfylt</h3><ol>
<li><b>Minst {R["min_types"]} uavhengige signaltyper</b> fra kilder med høyere pålitelighet: offentlig kontrakt (DoD-kunngjøring/USAspending, teller som én type),
innsidekjøp-klynge (≥ 2 innsidere kjøper i markedet for ≥ $50k siste 7 dager, inkl. ledelse/styre – ikke bare 10 %-eiere), kontraktsmelding på Oslo Børs (Newsweb),
tema med score ≥ {R["theme_min"]:.1f} der fysisk oljemarked (crack spread, Brent–WTI, futureskurve) bekrefter med z ≥ {R["theme_market_z"]:.1f},
eller <b>sterk kvartalsrapport</b> (kun USA, <b>eksperimentell / svak evidens</b>): EPS-overraskelse ≥ 15 % <i>og</i> kursreaksjon ≥ +4 % mot SPY på reaksjonsdagen, siste 45 dager.
Med punkt-i-tid S&amp;P 500 (inkl. tidligere medlemmer) ga sidens terskler +0,76 pp (t 1,9) før 2016 og +0,36 pp (t 0,7) etter over 60 dager – omtrent null etter
0,75 % kurtasje/valuta (forskningsdefinisjonen: ~+0,6 pp brutto). Variant <b>PEAD-S</b> (1-års daglig volatilitet over median blant S&amp;P 500-aksjene) ≈ +1 pp brutto
(t 1,1–1,3), ≈ +0,25 pp netto – merkes, men er også eksperimentell.
Uvanlig volum, kursbevegelser, Reddit, kongresshandler og innsidemeldinger med ukjent retning teller <i>ikke</i>.</li>
<li>Minst ett av signalene er <b>ferskere enn {R["fresh_days"]} dager</b>.</li>
<li><b>Kursbekreftelse:</b> kurs over 50-dagers glidende snitt <i>og</i> 20-dagers avkastning bedre enn referanseindeksen (OSEBX for .OL, SPY – S&amp;P 500 inkl. utbytte – ellers).</li>
<li><b>Ikke strukket:</b> 5d-avkastning under +{R["stretch_5d"]*100:.0f} %, 20d under +{R["stretch_20d"]*100:.0f} % og under {R["stretch_sma"]*100:.0f} % over 50-dagers snitt.</li>
<li><b>Ingen røde flagg:</b> kraftig økende short (Oslo: +{R["short_7d"]} pp på 7 d eller +{R["short_30d"]} pp på 30 d), kursfall ≥ {abs(R["crash"])*100:.0f} % i løpet av 20 handelsdager,
lav likviditet (median omsetning under ca. ${R["min_adv_usd"]/1e6:.0f}M per dag), pennyaksje (under ca. ${R["min_price_usd"]:.0f}), bare volum-/kurssignal – og for Oslo Børs flaggene under.</li></ol>
<h3>Oslo-flagg (rangert blant likvide Oslo-aksjer ≥ ~2 MNOK/dag, oppdatert daglig)</h3><ul class="ev">{fl}</ul>
<h3>{cat_badge("hold")} Hold</h3><p>Minst én pålitelig signaltype, kursbekreftelse og ingen røde flagg – men inngangen er sen: kursen er strukket,
signalene er eldre enn {R["fresh_days"]} dager, eller aksjen var Kjøp-kandidat de siste {R["hold_memory_days"]} dagene uten ny utløser.
Betydning: <i>har du aksjen, støtter signalene den fortsatt – men ikke jag kursen.</i></p>
<h3>{cat_badge("watch")} Følg</h3><p>Alt annet med oppmerksomhet/avvik: bare én kildetype, bare volum eller tema, fallende kurs, røde flagg eller manglende kursdata.</p>
<p class="mut">Forventning: få eller ingen Kjøp-kandidater de fleste dager. Hver kjøring logges (dato, ticker, kategori, kurs, signaltyper, flagg) slik at treffsikkerheten kan måles
over tid – se <a href="tickere.html#treffsikkerhet">Treffsikkerhet</a>. Terskler: signaltool/categories.py og signaltool/oslo_flags.py.</p></div>"""


def rel_label(txt):
    """Coloured reliability label: høy -> green, middels -> amber, lav -> red."""
    t = str(txt or "").lower()
    lvl = "lo" if "lav" in t else "mid" if ("middels" in t or "foreløp" in t) else "hi" if "høy" in t else "mid"
    return f'<span class="rel {lvl}">{E(txt)}</span>'


SCORE_TIP = "Rangering, ikke testet"   # AnalBot/UxBot 29.10: poengsummen er ikke testet mot avkastning (tiltak 1)
SCORE_CSS = (".score.mu{background:rgba(148,163,184,.08);color:#94a3b8;border-color:rgba(148,163,184,.3)}"
             ".score.mu .sv{font-size:14px;line-height:1}"   # boksen beholder størrelsen (em fra cellen), bare tallet er 14 px
             ".sc-i.ri.ri-c{display:inline-flex;align-items:center;justify-content:center;position:relative;width:14px;height:14px;font-size:14px;line-height:14px;"
             "padding:0;margin:0 0 0 4px;color:#94a3b8;vertical-align:middle}"
             ".sc-i.ri.ri-c::before{content:\"\";position:absolute;left:50%;top:50%;width:32px;height:32px;transform:translate(-50%,-50%)}"   # trykkflate 32×32
             ".sc-i .tip{font-size:12px;line-height:1.35}"
             ".sc-mu{font-size:14px;color:#94a3b8}.ov-bar .sc.sc-mu{font-size:14px;color:#94a3b8}.ov-bar .tr i.mu{background:#475569}\n")


def score_badge(s, hi=2.0, mid=1.0, muted=False):
    """Poengboks. Dempet (grå #94a3b8, tall 14 px) til poengtesten består; tallet og sorteringen er uendret."""
    if muted:
        return f'<span class="score mu" title="{SCORE_TIP}"><span class="sv">{s:.2f}</span><span class="score-note">{SCORE_TIP}</span></span>'
    cls = "hot" if s >= hi else "warm" if s >= mid else ""
    return f'<span class="score {cls}">{s:.2f}</span>'


# ⓘ ved dempet poengsum/evidens (.sc-i) og tabell-ⓘ (.ri.ri-c, f.eks. tickertabellene på Metode, 02.11): delegert klikk på document, så det virker også etter at kort pakkes inn i <details>
# (innerHTML flyttes) og på sider uten felles .ri-håndterer. På tickere.html stopper since.JS klikket før det når hit (ingen dobbel veksling).
SCORE_I_JS = ("<script>(()=>{if(window.__scI)return;window.__scI=1;const d=document,Q='.sc-i,.ri.ri-c',QO='.sc-i[aria-expanded=true],.ri.ri-c[aria-expanded=true]';"
              "const putBack=()=>{d.querySelectorAll('.ms-f>.tip').forEach(t=>{const c=t.parentElement,b=c.querySelector('.ri.ri-c,.sc-i');if(b)b.appendChild(t);t.style.cssText='';c.style.paddingBottom=''})};"
              "const x=k=>{d.querySelectorAll(QO).forEach(b=>b!==k&&b.setAttribute('aria-expanded','false'));if(!k||!k.closest||!k.closest('.ms-f'))putBack()};"
              "d.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest(Q);if(!b){x(null);return}if(e.target.closest('.tip a'))return;e.preventDefault();x(b);"
              "b.setAttribute('aria-expanded',b.getAttribute('aria-expanded')==='true'?'false':'true');if(b.getAttribute('aria-expanded')==='true')P(b);else putBack()});"
              "const P=b=>{const card=b.closest('.ms-f');let t=b.querySelector('.tip')||(card&&card.querySelector(':scope>.tip'));if(!t)return;t.classList.add('pop');"
              "if(card){putBack();if(t.parentElement!==card)card.appendChild(t);"
              "t.style.position='static';t.style.display='block';t.style.left='auto';t.style.top='auto';t.style.right='auto';"
              "t.style.width='100%';t.style.maxWidth='100%';t.style.boxSizing='border-box';t.style.margin='4px 0 0';return}"
              "const W=innerWidth,w=Math.min(280,W-32);t.style.maxWidth=w+'px';t.style.left='16px';t.style.top='0px';"
              "const r=b.getBoundingClientRect(),tw=Math.min(t.offsetWidth||w,w),th=t.offsetHeight;t.style.left=Math.max(16,Math.min(r.left+r.width/2-tw/2,W-tw-16))+'px';"
              "let y=r.bottom+6;if(y+th>innerHeight-8&&r.top-th-6>8)y=r.top-th-6;t.style.top=y+'px'};"
              "addEventListener('scroll',()=>d.querySelectorAll(QO).forEach(P),{passive:true});addEventListener('resize',()=>d.querySelectorAll(QO).forEach(P));"
              "d.addEventListener('keydown',e=>{if(e.key==='Escape')x(null)})})()</script>")



def score_info(label: str = "Om poengsummen", tip: str = SCORE_TIP) -> str:
    """ⓘ (14 px ikon, 32×32 px trykkflate via ::before). Klikk/trykk håndteres av SCORE_I_JS (på alle sider)."""
    return (f'<button type="button" class="ri ri-c sc-i" aria-expanded="false" aria-label="{E(label)}">ⓘ'
            f'<span class="tip">{E(tip)}</span></button>')


# Risiko-kolonnen (PC): evidensmerke «Bestått» + ⓘ (bare for svingninger, ikke avkastning). Skjult under 700 px, mobil uendret.
TICKER_HEAD = TICKER_HEAD.replace('title="Sorter etter risiko">Risiko', 'title="Sorter etter risiko">Risiko<span class="rk-ev">'
                                  + ES.dot("risk")[0].replace('aria-hidden="true"', 'role="img" aria-label="' + E(ES.dot("risk")[1]) + '"', 1)
                                  + score_info("Om risikonivåets evidens", ES.RISK_TIP) + '</span>', 1)


CHIP_MAX = 3   # UxBot 29.10: maks 3 signalbrikker på PC, resten bak «+N»


def chips_html(chips: list) -> str:
    """Første CHIP_MAX brikker i dagens rekkefølge; resten bak en «+N»-brikke med popover (ⓘ-regler: hover/fokus på PC,
    trykk på touch, Esc). Under 700 px er innpakningen display:contents og alle brikker vises som før (mobil uendret)."""
    chips = [c.strip() for c in chips if c and c.strip()]
    if len(chips) <= CHIP_MAX:
        return " ".join(chips)
    vis, rest = chips[:CHIP_MAX], chips[CHIP_MAX:]
    extra = " ".join(c.replace('class="pill"', 'class="pill px"', 1) for c in rest)
    more = (f'<button type="button" class="ri ri-c pill pmore" aria-expanded="false" aria-label="Vis {len(rest)} signal{"er" if len(rest) > 1 else ""} til">'
            f'+{len(rest)}<span class="tip">{" ".join(rest)}</span></button>')
    return (f'<span class="sgw">{" ".join(vis[:-1])} <span class="sgl">{vis[-1]} {extra} {more}</span></span>')


CHIP_CSS = ("#tf-table .pmore{display:none}#tf-table .sgw,#tf-table .sgl{display:contents}#tf-table th.pt-h .sc-i.ri.ri-c{display:flex;margin:2px 0 0 4px;padding:0}.evleg-pc,#tf-table .rk-ev{display:none}@media(min-width:700px){.evleg-pc{display:flex}#tf-table .rk-ev{display:inline-flex;align-items:center;gap:2px;margin-left:4px}}"
            "@media(min-width:700px){#tf-table td.sg-c{width:160px;max-width:160px}#tf-table .pill.px{display:none}"
            "#tf-table td.sg-c .pill{white-space:nowrap;max-width:160px;overflow:hidden;text-overflow:ellipsis;vertical-align:middle;box-sizing:border-box;margin:1px 4px 1px 0;line-height:16px;font-size:12px}"
            "#tf-table .sgw{display:flex;flex-wrap:wrap;align-items:center;max-width:160px}#tf-table .sgl{display:flex;align-items:center;min-width:0;max-width:100%}"
            "#tf-table .sgl>.pill{min-width:0;flex:0 1 auto}#tf-table .sgl>.pmore{flex:none}"
            "#tf-table td.sg-c .pmore.ri.ri-c{display:inline-block;min-width:0;min-height:0;margin:1px 0;font:inherit;font-size:12px;line-height:16px;padding:1px 8px;"
            "border:1px solid #333b47;border-radius:999px;background:var(--pill);color:#d5dde6;cursor:pointer;overflow:visible}"
            "#tf-table td.sg-c .pmore .tip{white-space:normal;width:auto;max-width:260px}#tf-table td.sg-c .pmore .tip .pill{max-width:none;display:inline-block;margin:2px 4px 2px 0}}"
            "@media(min-width:1100px){#tf-table table:not(.ur-tab) tr.rowlink>td:first-child{min-width:160px}}\n")


def spark(vals, w=140, h=32):
    v = [x for x in (vals or []) if x is not None]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    rng = (hi - lo) or 1
    pts = " ".join(f"{i*(w-2)/(len(v)-1)+1:.1f},{h-1-(x-lo)/rng*(h-2):.1f}" for i, x in enumerate(v))
    return f'<svg class="spark" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><polyline fill="none" stroke="#6cb6ff" stroke-width="1.5" points="{pts}"/></svg>'


NAV = [
    ("nyheter.html", "Nyheter"),
    ("index.html", "Oversikt"),
    ("temaer.html", "Temaer"),
    ("tickere.html", "Tickere"),
    ("makro.html", "Makro"),
    ("kalender.html", "Kalender"),
    ("oslo.html", "Oslo Børs"),
    ("sektorer.html", "Sektorer"),
    ("kilder.html", "Kilder og metode"),
]


def fold(title: str, body: str, *, open_: bool = True, hid: str | None = None) -> str:
    """Collapsible section. open_=True keeps it expanded on first load."""
    if not (body or "").strip():
        return ""
    o = " open" if open_ else ""
    i = f' id="{E(hid)}"' if hid else ""
    return (f'<details class="fold"{o}{i}><summary><h2>{title}</h2></summary>'
            f'<div class="fold-body">{body}</div></details>')


def gen_dt(g):
    """snap['generated'] (Oslo-tid, uten sone) som tidssonebevisst tidspunkt, eller None."""
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", str(g or ""))
    if not m:
        return None
    return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)),
                    tzinfo=ZoneInfo("Europe/Oslo"))


def gen_short(g) -> str:
    """«2026-10-26 21:05» -> «26.10 21:05» (UxBot 26.10: Oppdatert DD.MM HH:MM). Samme kilde som gen_iso."""
    dt = gen_dt(g)
    return f"{dt.strftime('%d.%m %H:%M')}" if dt else str(g or "")


def gen_iso(g) -> str:
    """«2026-10-26 21:05» -> «2026-10-26T21:05:00+01:00» (Europe/Oslo, med sone). Samme kilde som gen_short."""
    dt = gen_dt(g)
    return dt.isoformat() if dt else ""


def ret_all_empty(tickers) -> bool:
    """UxBot 28.11: Avkastning-kolonnen på Tickere skjules når ingen rad har en avkastning (r) å vise."""
    return not any((e.get("_ret") or {}).get("r") is not None and not (e.get("_ret") or {}).get("new") for e in tickers or [])


_RET_TH = re.compile(r'<th class="sortable ret-h".*?</th>', re.S)
_RET_TD = re.compile(r'<td class="ret-c[^"]*"[^>]*>.*?</td>', re.S)


def drop_empty_ret(html_: str, tickers) -> str:
    """Fjerner Avkastning-kolonnen (overskrift, celler og forklaringslinja under tabellen) når alle radene er tomme.
    Ingen erstatningstekst før AnalBot gir den."""
    if not ret_all_empty(tickers):
        return html_
    return _RET_TD.sub("", _RET_TH.sub("", html_)).replace(RET_NOTE, "")


def kurs_per(snap) -> str:
    """AnalBot 28.11 (4c): siste sluttkursdato blant kandidatene, bare lukkede barer (felles lukket serie eller
    stengetid + 30 min passert ved kjøringen). Vanligste dato, likt antall -> nyeste. '' når ukjent (aldri gjettet)."""
    from collections import Counter
    from . import closedbars as CB
    gen = CB.gen_time(snap or {})
    c = Counter()
    for e in (snap or {}).get("tickers") or []:
        st = e.get("stats") or {}
        d = str(st.get("last_date") or "")[:10]
        if len(d) == 10 and (st.get("shared_closed") or (gen is not None and CB.ok(e.get("ticker"), d, gen))):
            c[d] += 1
    return max(c.items(), key=lambda kv: (kv[1], kv[0]))[0] if c else ""


def data_per_line(snap) -> str:
    """AnalBot/UxBot 28.11: «Kurser per DD.MM (sluttkurs) · kjørt DD.MM HH:MM», 44 px under header (Oversikt).
    Begge verdier fra snapshotet; mangler én, vises bare den andre; mangler begge, ingen linje."""
    kd = kurs_per(snap)
    gdt = gen_dt((snap or {}).get("generated"))
    parts = ([f"Kurser per {kd[8:10]}.{kd[5:7]} (sluttkurs)"] if kd else []) + ([f"kjørt {gdt:%d.%m %H:%M}"] if gdt else [])
    return f'<p class="data-per">{E(" · ".join(parts))}</p>' if parts else ""


def page(title: str, body: str, depth=0, snap=None, *, stale_text: str | None = None, stale_ref=None, stale_hours: int = 36) -> str:
    """stale_text/stale_ref (Sektorer 28.11): egen varseltekst, og linja vises allerede i HTML-en (uten JS) når
    tidsstempelet var mer enn 36 timer gammelt ved byggetidspunktet stale_ref. JS-sjekken er uendret."""
    body = L.no_robust(body).replace("(eksperimentell, teller ikke mot Kjøp)", "(eksperimentell)").replace("(eksperimentell – teller ikke mot Kjøp)", "(eksperimentell)")
    pre = "../" * depth
    gdt = gen_dt((snap or {}).get("generated")) if snap else None
    short = gen_short(snap["generated"]) if gdt else ""
    short_kl = short.replace(" ", " kl. ", 1) if short else ""
    gen = f"Oppdatert {E(short_kl)}" if short_kl else ""
    iso = gen_iso(snap["generated"]) if gdt else ""
    # UxBot 23.11: varsellinja vises ikke på Nyheter (10-min oppdatering, status i Kilder-arket).
    old = bool(gdt and stale_ref is not None and (stale_ref - gdt).total_seconds() > stale_hours * 3600)
    stale = "" if title == "Nyheter" else (
        f'<p id="stale-line" class="stale-line"{f" data-h=\"{int(stale_hours)}\"" if stale_hours != 36 else ""}{"" if old else " hidden"}>'
        f'{E(stale_text) if (stale_text and gdt) else (f"Dataene er ikke oppdatert siden {E(short_kl)}." if short_kl else "")}</p>'
    )
    body_g = f' data-generated="{E(iso)}"' if iso else ""
    kd = (kurs_per(snap) if snap else "") or PWA.kurs_date(snap)   # kursdato (fra data) + hentetid (fra build)
    gattr = (f' data-kd="{kd[8:10]}.{kd[5:7]}"' if kd else "") + (f' data-hent="{E(short_kl)}"' if gen else "")
    active = {
        "Trender": "trender.html", "Oversikt": "index.html", "Temaer": "temaer.html", "Tickere": "tickere.html",
        "Makro": "makro.html", "Kalender": "kalender.html", "Oslo Børs": "oslo.html", "Røde flagg Oslo": "tickere.html?filter=flagg", "Sektorer": "sektorer.html",
        "Kilder og metode": "kilder.html", "Metode": "metode.html", "Signal-boka": "portefolje.html", "Papirporteføljer": "portefolje.html", "Kandidater": "tickere.html", "Om siden": "om.html",
        "Nyheter": "nyheter.html", "Flyt": "flyt.html", "Peter Brown": "peter-brown.html",
        "Markedsbredde": "bredde.html",
    }
    cur = active.get(title)
    if cur is None:
        # Theme/ticker detail pages: no top-level match; highlight parent section.
        low = title.lower()
        if low.startswith("portefølje:"):
            cur = "portefolje.html"
        elif low.startswith("sektor"):
            cur = "sektorer.html"
        elif "tema" in low:
            cur = "temaer.html"
        elif any(x in low for x in (".ol", ".us", "ticker")) or re.match(r"^[A-Z0-9.-]{1,12}$", title):
            cur = "tickere.html"
    _cand_n = len(OV.ranked_candidates(snap)) if snap and snap.get("tickers") is not None else None
    nav = L.nav_html(cur, pre, cand_count=_cand_n)
    # UxBot 06.12 (1): sider som ikke er faner i bunnmenyen, og alle undersider (ticker/, tema/), får «‹ Tilbake» og «Mer» aktiv
    _cur_base = TB.TAB_ALIAS.get((cur or "").split("?")[0], (cur or "").split("?")[0])
    _back = depth > 0 or _cur_base not in {h for h, _, _ in TB.TABS}
    _dp_parts = ([f"Kurser {kd[8:10]}.{kd[5:7]}"] if kd else []) + ([short] if short else [])
    _mob_date = " · ".join(_dp_parts)
    script = """<script>
(function(){
  function folds(){return Array.from(document.querySelectorAll('details.fold'));}
  function setAll(open){folds().forEach(function(d){d.open=open;});}
  var openBtn=document.getElementById('folds-open');
  var closeBtn=document.getElementById('folds-close');
  if(openBtn) openBtn.addEventListener('click',function(){setAll(true);});
  if(closeBtn) closeBtn.addEventListener('click',function(){setAll(false);});
  var sl=document.getElementById('stale-line');
  var iso=document.body.getAttribute('data-generated');
  if(sl && iso){
    var ts=Date.parse(iso);
    var dh=+sl.getAttribute('data-h')||0;
    if(!isNaN(ts) && !dh && Date.now()-ts>36*60*60*1000) sl.hidden=false;
    if(!isNaN(ts) && dh && Date.now()-ts>dh*60*60*1000) sl.hidden=false;
  }
  var th=document.getElementById('left-scroll-thumb');
  function syncThumb(){if(!th)return;var h=document.documentElement.scrollHeight-innerHeight;var pct=h>0?scrollY/h:0;var vh=Math.max(12,Math.min(100,innerHeight/Math.max(1,document.documentElement.scrollHeight)*100));th.style.height=vh+'%';th.style.top=(pct*(100-vh))+'%';}
  if(th){syncThumb();addEventListener('scroll',syncThumb,{passive:true});addEventListener('resize',syncThumb);}
  var tog=document.getElementById('nav-toggle');
  if(tog) tog.addEventListener('click',function(){document.body.classList.toggle('nav-open');});
  document.querySelectorAll('.side nav a').forEach(function(a){
    a.addEventListener('click',function(){document.body.classList.remove('nav-open');});
  });
  // Auto-wrap legacy cards that start with h2/h3 into folds (once).
  document.querySelectorAll('main .card').forEach(function(card){
    if(card.closest('details.fold')||card.classList.contains('nofold')) return;
    var h=null;
    for(var i=0;i<card.children.length;i++){
      var c=card.children[i];
      if(c.tagName==='H2'||c.tagName==='H3'){h=c;break;}
      if(c.tagName==='P' && c.classList.contains('mut')) continue;
      break;
    }
    if(!h) return;
    var d=document.createElement('details');
    d.className='fold';
    d.open=true;
    if(card.id){d.id=card.id;card.removeAttribute('id');}
    var sum=document.createElement('summary');
    var hx=document.createElement('h2');
    hx.innerHTML=h.innerHTML;
    sum.appendChild(hx);
    var body=document.createElement('div');
    body.className='fold-body';
    while(card.firstChild){
      var ch=card.firstChild;
      if(ch===h){card.removeChild(ch);continue;}
      body.appendChild(ch);
    }
    d.appendChild(sum);d.appendChild(body);
    card.replaceWith(d);
  });
})();
</script>"""
    return f"""<!doctype html><html lang="no"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{E(title)} – Geo-signal</title><link rel="stylesheet" href="{pre}style.css?v={CSS_V[0]}"><meta name="color-scheme" content="dark">{PWA.head(pre)}<meta name="robots" content="noindex"></head><body class="{UX2.body_class(cur)}"{body_g}>
<div class="left-scroll-track" aria-hidden="true"><div class="left-scroll-thumb" id="left-scroll-thumb"></div></div>
<div class="app">
<aside class="side" id="side" aria-label="Hovedmeny">
<div class="brand-wrap">
<a class="brand" href="{pre}index.html">🛰️ Geo-signal</a>
<span class="brand-sub">Aksjescreening &amp; risiko</span>
</div>
{nav}
<div class="side-foot">Ikke kjøpsråd.{f"<br>Sluttkurs per {kd[8:10]}.{kd[5:7]}." if kd else ""}</div>
</aside>
<div class="content">
<header class="top">{NAV6.back_html(pre) if _back else ""}<a class="brand" href="{pre}index.html">🛰️ Geo-signal</a>{f'<span class="mob-date">{E(_mob_date)}</span>' if _mob_date else ""}</header>{stale}{f'<p class="gen gen-line"{gattr}{" data-ov" if title == "Oversikt" else ""}>{gen}</p>' if gen else ""}
<main>{body}{PWA.install_html() if title == "Oversikt" else ""}</main>
<footer>{DISCLAIMER}<br>Data: GDELT, SEC EDGAR, Polymarket, Oslo Børs Newsweb, Finanstilsynet, SSB, Eurostat, FRED, ONS, SCB, DST, OECD, IMF m.fl. Se «Kilder og metode». · <a href="{pre}metode.html#treffrate">Treffrate</a></footer>
</div></div>
{script}{SEARCH.get("mine", "")}{L.TIP_JS}{SCORE_I_JS}{PWA.js(pre)}{TB.html(cur, pre, more=_back)}{TB.JS}{NAV6.BACK_JS if _back else ""}</body></html>"""


_REG: dict = {}


def _regime_graf(snap: dict | None) -> dict:
    """Regime-grafens data: snap["_regime_closes"] (tester) ellers samme nedlasting som regime.apply. Feiler: tomt (grafen sier «data mangler»)."""
    if snap and snap.get("_regime_closes") is not None:
        return NAV6.regime_series(snap["_regime_closes"])
    if "v" not in _REG:
        try:
            _REG["v"] = NAV6.regime_series(NAV6.fetch_regime_closes())
        except Exception as ex:
            print(f"regime-graf: {ex}")
            _REG["v"] = {}
    return _REG["v"]


_TEMA: dict = {}


def _tema_graf(snap: dict | None) -> list:
    """Temagrafenes data: snap["_tema_closes"] (tester) ellers dagshistorikken (justert sluttkurs). Feiler: tom liste."""
    m = G6.tema_members()
    if snap and snap.get("_tema_closes") is not None:
        return G6.tema_series(snap["_tema_closes"], m)
    if "v" not in _TEMA:
        try:
            _TEMA["v"] = G6.tema_series(G6.fetch_tema_closes(m), m)
        except Exception as ex:
            print(f"tema-graf: {ex}")
            _TEMA["v"] = []
    return _TEMA["v"]


def theme_card(t, pre=""):
    comps = sorted([(k, v) for k, v in t["components"].items() if v["score"] is not None], key=lambda kv: -kv[1]["score"])
    drivers = "".join(f'<span class="pill">{E(COMP_SHORT.get(k, k))} {v["score"]:+.1f}</span>' for k, v in comps[:3])
    w = min(100, t["score"] / 5 * 100)
    pm = t["polymarket"][:1]
    pmh = f'<div class="mut">Marked: <a href="{E(pm[0]["url"])}">{E(pm[0]["question"])}</a> – {num((pm[0]["p_yes"] or 0)*100,0)}%</div>' if pm else ""
    return f"""<div class="card"><h3><a href="{pre}tema/{t['key']}.html">{E(t['name'])}</a></h3>
<div>{score_badge(t['score'])} <span class="mut">{t['headline_count_3d']} overskrifter siste 3 døgn</span></div>
<div class="bar" style="margin:8px 0"><i style="width:{w:.0f}%"></i></div>{drivers}{pmh}
<div class="mut" style="margin-top:6px">Eksponert: {E(', '.join((t['tickers_ose'] + t['tickers_us'])[:6]))}</div></div>"""


RTAB_CSS = ("@media(max-width:599px){table.rtab,table.rtab tbody{display:block;width:100%}table.rtab tr:first-child{display:none}"
            "table.rtab tr{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 8px;padding:8px 0;border-bottom:1px solid var(--line,#ddd)}"
            "table.rtab td{display:block;border:0;padding:0;white-space:normal;word-break:break-word}table.rtab td.rn{flex:1 1 60%;font-weight:600}"
            "table.rtab td.rs{flex:0 0 auto;white-space:nowrap}table.rtab td.rd{flex:1 1 100%;font-size:13px}}\n")
RET_NOTE = f'<p class="mut retnote">Avkastning: {E(SN.NOTE)}</p>'


IKKE_RANGERT_INFO = ("Har en hendelse, men data fra færre enn 4 av 7 kilder, så den får ingen score og ingen plass på lista. "
                     "Det sier ikke at aksjen er dårlig, bare at vi vet for lite. Telles ikke i resultatene.")   # UxBot/AnalBot 25.10, ordrett
UR_I = ('<button type="button" class="rk-i ur-i" aria-expanded="false" aria-controls="ur-tip" aria-label="Om Ikke rangert">ⓘ</button>'
        f'<p id="ur-tip" class="rk-tip ur-tip" hidden>{E(IKKE_RANGERT_INFO)}</p>')
# UxBot 26.10: «Ikke rangert» bruker samme kolonnebredder som den rangerte tabellen
UR_SYNC = ("<script>(function(){function f(){var r=document.querySelector('#tf-table table:not(.ur-tab) tr.rowlink'),u=document.querySelector('#tf-table table.ur-tab tr');"
           "if(!r||!u)return;var c=u.cells[0];c.style.width=c.style.minWidth='';var w=Math.max(110,r.cells[0].getBoundingClientRect().width)+'px';c.style.width=c.style.minWidth=w}"
           "f();addEventListener('resize',f);addEventListener('load',f)})()</script>")
FRZ_CSS = (".ur-head{display:block;width:100%;box-sizing:border-box;padding:12px;white-space:normal;overflow-wrap:anywhere;border-top:1px solid #30363d}"
           ".ur-tip{display:block;width:100%;box-sizing:border-box;margin:8px 0 0;font-weight:400;white-space:normal}.ur-tip[hidden]{display:none}"
           "table.ur-tab .lowchip{white-space:normal;height:auto;min-height:20px;line-height:14px;padding:2px 7px;max-width:100%;overflow:visible;text-overflow:clip}"
           "table.ur-tab .nm,#tf-table table:not(.ur-tab) .nm{word-break:normal;overflow-wrap:normal;hyphens:none;-webkit-hyphens:none}table.ur-tab td:first-child{min-width:110px}"
           "@media(max-width:599px){#tf-table table.ur-tab td{white-space:normal}table.ur-tab td:has(>.lowchip){min-width:140px}}") + "\n" + (".frz-line{margin:8px 0;font-size:12px;color:#92400E}.ur-i{width:44px;height:44px;font-size:16px;margin:-12px 0 -12px -6px;vertical-align:middle}\n")
# UxBot 26.10: stjernen minst 8 px fra kortkanten ved 390 px (sentrert i 44 px-kolonnen, kortet 8 px høyre-padding, ingen
# intern rulling; ⚑-chipen kan brekke så navnekolonnen krymper), scrollWidth = 390
STAR_CSS = ("@media(max-width:699px){#tf-table .card{padding-right:8px}#tf-table .card .tw,#tf-table .card .xscroll{overflow-x:visible}"
            "#tf-table td.mcol{text-align:center}#tf-table td.mcol .mstar{display:block;margin:0 auto}#tf-table .fchip{white-space:normal}"
            "#tf-table table.ur-tab td:has(>.lowchip){min-width:0}}\n")


def frz_text(d: str) -> str:
    """AnalBot 25.10, ordrett."""
    return f"Lista er fryst fra {d[8:10]}.{d[5:7]} fordi Yahoo-data feilet i dag. Tallene oppdateres når kilden svarer igjen."


def row_details(e):
    st = {} if e.get('unranked') else (e.get('stats') or {})
    fmt = lambda x: SN.pct(x) if x is not None else '–'
    since = re.sub(r'^<td[^>]*>', '<div>', SN.cell(e.get('_since'), _cur(e))).replace('</td>', '</div>')
    return ('<details class="ticker-details"><summary>Detaljer</summary>'
            f'<p>5d: {E(fmt(st.get("ret_5d")))}<br>20d: {E(fmt(st.get("ret_20d")))}</p>'
            '<p>Dato registrert og inngangskurs</p>' + since + '</details>')


def tk_ex(t: str) -> str:
    """Feelwet 22.12: dempet børsmerke for tickere utenfor Oslo Børs (fra bors.bors_of, aldri gjettet)."""
    from signaltool import bors as _BO
    b = _BO.bors_of(t or "")
    if b in ("Oslo", _BO.UKJENT_BORS):
        return ""
    suf = _BO.suffix_of(t)
    tit = f"Børs: {b}" + (f" (suffiks .{suf})" if suf and b != "USA" else (" (amerikansk børs, ingen suffiks)" if b == "USA" and not suf else ""))
    return f'<span class="tk-ex" title="{E(tit)}">{E(b)}</span>'


def tk_ex_list(t: str) -> str:
    """Tickere: landskode på PC, fullt landsnavn i title. Mobil beholder tidligere visning."""
    h = tk_ex(t)
    if not h:
        return h
    from . import bors as _BO
    b = _BO.bors_of(t)
    code = _BO.CODES[b]
    if code == b:
        return h
    suf = _BO.suffix_of(t)
    tit = f"Børs: {b}" + (f" (suffiks .{suf})" if suf else "")
    return (f'<span class="tk-ex ex-mobile" title="{E(tit)}">{E(b)}</span>'
            f'<span class="tk-ex ex-desktop" title="{E(b)}">{E(code)}</span>')


def ticker_row(e, pre=""):
    st = e.get("stats") or {}
    an = AN.tag_html(e.get("_analyst"), st.get("close"))
    unr = bool(e.get("unranked"))
    def _pl(k, v):   # evidenssymbol først i brikken; status, n og dato i aria-label/title (plan 29.10, tiltak 4)
        d, lab = ES.dot(k)
        nm = f'{POINT_NO.get(k, k)}{"" if unr else " " + fmt_poeng(v)}'
        return f'<span class="pill" title="{E(nm + (". " + lab if lab else ""))}" aria-label="{E(nm + (". " + lab if lab else ""))}">{d}{E(nm)}</span>'
    an = an.replace('>DNB</span>', '><i class="evd evd-dnb" aria-hidden="true">◌</i>DNB</span>', 1) if an else an   # DNB forblir ◌
    pts = chips_html([_pl(k, v) for k, v in sorted(e["points"].items(), key=lambda kv: -kv[1]) if v > 0] + ([] if unr else [an]))
    href = f"{pre}ticker/{slug(e['ticker'])}.html"
    _score = e.get("score")
    _no_score = unr or not isinstance(_score, (int, float)) or isinstance(_score, bool) or _score != _score or abs(_score) == float("inf")
    if unr:
        ptc = DC.low_chip(e) + '<span class="pt-none">–</span>'
    elif _no_score:
        ptc = '<span class="pt-none">–</span>'
    else:
        # Én felles avrunding med seksjonen «Fortsatt aktiv …», se signaltool/poengformat.py.
        # data-score-raw beholder råverdien for sortering; eksisterende data-attributter endres ikke.
        ptc = (f'<span class="score mu" title="{SCORE_TIP}" data-score-raw="{E(str(float(_score)))}">'
               f'<span class="sv">{fmt_poeng(_score)}</span><span class="score-note">{SCORE_TIP}</span></span>')   # UxBot 29.10: 390 px viser poeng under risikobrikken (kolonne «Risiko · Poeng»)
    _nm = (NM.name(e["ticker"], e.get("name")) or "").strip()
    if _nm.upper() == e["ticker"].upper():
        _nm = ""
    lab = E(_nm or e["ticker"])
    _ex = tk_ex_list(e["ticker"])
    if not _nm:   # UxBot 30.12 r2: mangler navnet, står tickeren i navnekolonnen og gjentas ikke i ticker-kolonnen (bare børsmerket)
        _tk = _ex
    else:
        _tk = f'{E(e["ticker"])} · {_ex}' if _ex else E(e["ticker"])   # UxBot 29.12: ticker alltid fylt, børsmerke i ticker-kolonnen («MP · USA»)
    _rk = e.get("_risk") if isinstance(e.get("_risk"), dict) else None
    _lv = RK.shown_level(_rk, e["ticker"])
    # UxBot 06.12 (3): hele raden er lenke; ingen Detaljer/Flyt/Data i raden (står på tickersiden). Cellerekkefølgen 0–8 er
    # uendret (sortering bruker indeks), nye celler etter stjernen: ticker, flagg og linje 2 (390).
    # UxBot 22.12: «+n»-kolonnen er fjernet. Linje 1: hovedsignal + dempet «(+N)» (bare N ≥ 1, title = navnene på resten).
    # Linje 2: delpoeng og teststatus for hovedsignalet (aldri rett etter «(+N)»).
    _sigs = [(k, v) for k, v in sorted(e["points"].items(), key=lambda kv: -kv[1]) if v > 0]
    _names = [POINT_NO.get(k, k) for k, _ in _sigs] + ([] if (unr or not (an and an.strip())) else ["Analytikere"])
    _rest = len(_names) - 1
    _more = (f'<span class="sig-more" title="{E(", ".join(_names[1:]))}">(+{_rest})</span>' if _rest >= 1 else "")
    if _sigs:
        _k0, _v0 = _sigs[0]
        _d0, _lab0 = ES.dot(_k0)
        _l2 = " · ".join(x for x in ([] if unr else [fmt_poeng(_v0)]) + ([_lab0] if _lab0 else []) if x)
        _clr = ' data-clear="1"' if (_lab0 and _lab0.replace("Evidens: ", "").startswith("Bestått")) else ""
        _main = (f'<span class="sg-l1"><span class="sg-nm" title="{E(_lab0)}">{_d0}{E(POINT_NO.get(_k0, _k0))}</span>{_more}</span>'
                 + (f'<span class="sg-l2"{_clr}>{E(_l2)}</span>' if _l2 else ""))
    elif not unr and an and an.strip():
        _main = f'<span class="sg-l1"><span class="sg-nm">{an}</span></span>'
    else:
        _main = '<span class="mut">–</span>'
    _rk_td = (f'<td class="rk-c" data-v="{RK.ORDER.get(_lv, "")}">{RK.chip(_rk, small=True, bare=True, ticker=e["ticker"])}</td>' if _lv in RK.ORDER
              else f'<td class="rk-c" data-v="">{RK.dash(e["ticker"])}</td>')
    _fresh = RF.chips(e)
    _frs = "".join(re.findall(r'<span class="frs"[^>]*>.*?</span>', _fresh))
    _fl = TL.chip(e.get("_flag")) + TL.nokurs(e) + _fresh
    _frs_pc = _frs.replace('class="frs"', 'class="frs frs-name"')
    if unr:
        _old_sig = re.sub(r"<[^>]+>", " ", _main)
        _old_sig = " ".join(_old_sig.split())
        _low = DC.low_chip(e)
        if _old_sig and _old_sig != "–":
            # UxBot 29.12 + AnalBot CLEAR: linje 1 hovedsignalet, linje 2 kortform «for lite data»; lang tekst i title.
            _low = ('<span class="lowchip low-short" title="Registrert hendelse · for lite data">for lite data</span>')
            _main = f'<span class="sg-old sg-keep">{_main}</span>' + _low
        else:
            _main = f'<span class="sg-old">{_main}</span>' + _low
    _fe = e.get("_fe")
    _fe_v = f'{_fe["ret"]:.6f}' if (_fe and _fe.get("ret") is not None) else ""
    _fe_r = int((_fe or {}).get("rounds") or 1)
    return (f'<tr class="rowlink" data-href="{E(href)}" data-cat="{E(_lv or "")}" data-t="{E(e["ticker"])}" data-sektor="{E(TL.sektor_slug(e))}" data-bors="{E(TL.bors_slug(e.get("ticker") or ""))}" data-risk="{"1" if _lv else "0"}" data-flag="{"1" if e.get("_flag") else "0"}" data-ny="{"1" if (e.get("_ret") or {}).get("new") else "0"}" data-onlist="1" data-rounds="{_fe_r}" data-fe="{E(_fe_v)}"{' data-unr="1"' if e.get("unranked") else ""}>'
            f'<td class="n6-nm" title="{lab}"><a class="row-a" href="{E(href)}">{lab}</a><span class="tn"><span class="nm" title="{lab}">{lab}</span></span>{_frs_pc}</td>'
            f'{_rk_td}<td class="pt-c">{ptc}</td><td class="sg-c">{_main}</td>'
            f'{"<td class=\"n6-5\">–</td><td class=\"n6-20\">–</td>" if unr else _tint6(st.get("ret_5d"), "n6-5") + _tint6(st.get("ret_20d"), "n6-20")}'
            f'{SN.cell(e.get("_since"), _cur(e))}{"<td class=\"ret-c\">–</td>" if unr else SN.ret_cell(e.get("_ret"), e.get("_since"))}<td class="mcol">{MINE.star(e["ticker"])}</td>'
            f'<td class="n6-tk">{_tk}</td><td class="n6-fl">{_fl}</td>'
            f'{FE.cell_html(_fe, mode="tickere")}'
            f'{NAV6.line2({} if unr else st, None if unr else e.get("_since"), SN.pct, fe=_fe)}</tr>')


SG_NOTE = "Ingen signaler har bestått historisk test ennå — hold over et signal eller åpne Metode for n og dato."


def alt_a(rows_html: str) -> tuple[str, str]:
    """UxBot + AnalBot CLEAR 22.12 (Alternativ A): har 0 hovedsignaler i tabellen bestått test, fjernes linje 2 (sg-l2)
    og én fotnote vises under tabellen. Får ett signal Bestått, vises rad-statusen automatisk igjen."""
    if 'class="sg-l2" data-clear="1"' in rows_html:
        return rows_html, ""
    return re.sub(r'<span class="sg-l2"[^>]*>.*?</span>', "", rows_html), f'<p class="sg-note mut">{E(SG_NOTE)}</p>'


# UxBot 30.12 r2: klebrig kolonnehode (søk + filter + kolonneheader i .tf-wrap) skal slippe når hovedlista slutter, slik at
# seksjonen «Fortsatt aktiv, utenfor topp 60» ikke får hovedlistas kolonnehode over seg. Hovedlistas kort fortsetter rundt
# seksjonen, så en vanlig beholder kan ikke slutte mellom lista og seksjonen uten å dele kortet. Når bunnen av hovedlistas
# tabell når bunnen av det festede hodet, settes hodet til position:relative (blir i flyten, ingen hopp) og følger lista opp
# og ut. Når lista kommer tilbake under hodet, blir det sticky igjen. Uten JS står siden som før.
TF_MAIN_JS = ("<script>(()=>{const w=document.getElementById('tf-wrap');if(!w)return;"
              "const tb=document.querySelector('#tf-table table.n6t:not(.ur-tab)');if(!tb)return;const tw=tb.closest('.tw')||tb;"
              "w.classList.add('tf-main-stick');"
              "const upd=()=>{const h=w.offsetHeight;const lb=tw.getBoundingClientRect().bottom;"
              "const rel=lb<=h+0.5;if(rel!==w.classList.contains('tf-released'))w.classList.toggle('tf-released',rel);};"
              "upd();addEventListener('scroll',upd,{passive:true});addEventListener('resize',upd);addEventListener('load',upd);"
              "if(window.ResizeObserver){try{new ResizeObserver(upd).observe(tw)}catch(e){}}"
              "document.addEventListener('click',()=>setTimeout(upd,0));})()</script>")


def exited_ticker_row(t: str, fe: dict, has_page: bool = False, pre: str = "", risk: dict | None = None) -> str:
    """Rad for utgått ticker fra logs/categories.csv (vises under statusbryter 'Ute nå' / 'Alle')."""
    nm = NM.name(t) or t
    lab = E(nm)
    _ex = tk_ex_list(t)
    if nm.strip().upper() == t.upper():   # UxBot 30.12 r2: mangler navnet, står tickeren i navnekolonnen og gjentas ikke
        tk = _ex
    else:
        tk = f'{E(t)} · {_ex}' if _ex else E(t)   # UxBot 29.12: ticker alltid fylt, børsmerke i ticker-kolonnen («MP · USA»)
    href = f"{pre}ticker/{slug(t)}.html" if has_page else ""
    link_a = f'<a class="row-a" href="{E(href)}">{lab}</a>' if href else ""
    fe_v = f'{fe["ret"]:.6f}' if fe.get("ret") is not None else ""
    rounds = int(fe.get("rounds") or 1)
    _rk = risk if isinstance(risk, dict) else None
    _lv = RK.shown_level(_rk, t)
    _rk_td = (
        f'<td class="rk-c" data-v="{RK.ORDER[_lv]}">{RK.chip(_rk, small=True, bare=True, ticker=t)}</td>'
        if _lv in RK.ORDER
        else '<td class="rk-c" data-v=""><span class="mut">Ute</span></td>'
    )
    return (
        f'<tr class="rowlink fe-exited" data-href="{E(href)}" data-cat="{E(_lv or "")}" data-t="{E(t)}" '
        f'data-sektor="ukjent-sektor" data-bors="{E(TL.bors_slug(t))}" data-risk="{"1" if _lv in RK.ORDER else "0"}" data-flag="0" '
        f'data-ny="0" data-onlist="0" data-rounds="{rounds}" data-fe="{E(fe_v)}" hidden>'
        f'<td class="n6-nm" title="{lab}">{link_a}<span class="tn"><span class="nm" title="{lab}">{lab}</span></span></td>'
        f'{_rk_td}<td class="pt-c"><span class="mut">–</span></td>'
        f'<td class="sg-c"><span class="mut">1. opptak {E(FE._dm(fe.get("first_date")))} ({E(fe.get("first_category") or "–")})</span></td>'
        f'<td class="n6-5">–</td><td class="n6-20">–</td><td class="since-c">–</td><td class="ret-c">–</td>'
        f'<td class="mcol"></td><td class="n6-tk">{tk}</td><td class="n6-fl"></td>'
        f'{FE.cell_html(fe, mode="tickere")}'
        f'{NAV6.line2({}, None, SN.pct, fe=fe)}</tr>'
    )


def _tint6(x, cls: str) -> str:
    """5d/20d-celle: samme avrunding som tint(), norsk format «+9,2 %» (komma og hardt mellomrom) ved 390 og 1280."""
    if x is None:
        return f'<td class="{cls}">–</td>'
    cls2 = "tup" if x > 0 else "tdn" if x < 0 else ""
    return f'<td class="{cls} tint {cls2}">{f"{x*100:+.1f}".replace(".", ",").replace("-", "−")}\u00a0%</td>'


def _dm(pts: str) -> str:
    """UxBot 11.11: «+n» på mobil (én signalbrikke synlig, resten telt). n = alle brikker minus den første."""
    n = pts.count('class="pill"')   # synlige brikker + kopiene av resten i «+N»-popoveren = alle brikker
    return f' data-m="{n - 1}"' if n > 1 else ""


def tint(x):
    """5d/20d cell: faint background tint instead of green/red text."""
    if x is None:
        return "<td>–</td>"
    return f'<td class="tint {"tup" if x > 0 else "tdn" if x < 0 else ""}">{x*100:+.1f}%</td>'


_IDX: dict = {}


def _index_closes() -> dict:
    """Ekte sluttkurser for børsenes hovedindekser (OSEBX.OL, ^IXIC, ^NYA; Yahoo), {ticker: {YYYY-MM-DD: close}}. Feiler nedlastingen: tomt (grå linje utelates)."""
    if "v" in _IDX:
        return _IDX["v"]
    out = {}
    try:
        import yfinance as yf
        idxs = sorted({v[0] for v in SN.BENCH.values()} | {"^GSPC"})
        d = yf.download(idxs, period="1y", auto_adjust=True, progress=False)["Close"]
        for c in idxs:
            if c in d:
                ser = d[c].dropna()
                out[c] = {str(k.date()): float(v) for k, v in ser.items()}
    except Exception:
        out = {}
    _IDX["v"] = out
    return out


def _bench_for(ticker: str, pxs: dict | None, idx_cl: dict | None = None) -> tuple[str, list] | None:
    """(indeksnavn, [(YYYY-MM-DD, close), ...]) for hjemmebørsens hovedindeks; None når børs/data mangler."""
    bm = BORS.benchmark_of(ticker)
    if not bm:
        return None
    sym, name = bm
    ser = (pxs or {}).get(sym)
    if not ser:
        m = (idx_cl or {}).get(sym)
        if isinstance(m, dict) and m:
            ser = sorted((str(d)[:10], float(v)) for d, v in m.items() if v is not None)
    if not ser or sum(1 for _, v in ser if v is not None) < 2:
        return None
    return (name, ser)


def _prep(snap: dict) -> dict:
    """Render-time normalisation (also applied to older snapshots)."""
    from . import calendar_view as _CV
    snap["calendar"] = _CV.upcoming(snap.get("calendar"))   # AnalBot 28.11 (3): bare datoer ≥ i dag, også ved timesbygg fra eldre snapshot
    for t in snap.get("themes", []):
        t["polymarket"] = sorted(t.get("polymarket", []), key=lambda m: (-abs(m.get("chg_1w") or 0), -(m.get("volume_24h") or 0)))
    snap["insider_clusters"] = [r for r in snap.get("insider_clusters", []) if str(r.get("ticker") or "").upper() not in ("", "NONE", "N/A", "NA")]
    from . import regime
    fm = TL.flag_map(snap)
    _rows = SN.load()
    sin = SN.compute(_rows, str(snap.get("date") or "") or None)
    _hist = SN.compute(_rows)          # hele historikken (MAX_MISS uendret): tickere som mangler i dagens kategorier
    _today = str(snap.get("date") or "")
    _seen = SN.seen_dates() if _today else {}
    for e in snap.get("tickers", []):
        if e["ticker"] not in sin and e["ticker"] in _hist:
            # AnalBot 28.10: hull i loggen (> MAX_MISS kjøringer) = innkurs usikker, ingen «siden»/avkastning (før: gammel
            # periode fra _hist, f.eks. EWZ 27.09 −6,8 % selv om ingen logg viste at den sto på lista 28.09–27.10)
            u = SN.uncertain(_rows, e["ticker"], _today, _seen.get(e["ticker"])) if _today else None
            sin[e["ticker"]] = {"uncertain": u} if u else _hist[e["ticker"]]
    # AnalBot 11.11: tickere på lista nå følger listeperiodene (samme som grafen): innkurs ved Inn i gjeldende periode.
    # Bare hull merket «data mangler» holder perioden sammen; ulogget hull før list_members.csv = Ut + Inn.
    _per = CHG.periods(CHG.by_date())
    for e in snap.get("tickers", []):
        inn = SN.current_inn(_per, e["ticker"])
        if inn:
            sin[e["ticker"]] = SN.from_period(_rows, e["ticker"], inn, _today or None)
    # AnalBot 11.11 (bindende): innkurs = Yahoos sluttkurs for price_date (dagshistorikken, samme serie som grafen), bare når
    # stengetid + 30 min har passert i børsens tidssone. Aldri loggede/intradag-verdier.
    _gen = _gen_time(snap)   # innkurs og siste kurs følger snapshotets generated, ikke klokka ved senere bygg
    _ys = [t for t, x in sin.items() if (x or {}).get("src") == "yahoo"]
    _px = {}
    if _ys or snap.get("_frames") or snap.get("shared_closes"):
        if snap.get("_frames") is not None:
            from . import shared_closes as SC
            _px = SC.as_pairs(snap["_frames"])
        elif not snap.get("shared_closes"):
            try:
                _px = PC.download([e["ticker"] for e in snap.get("tickers", [])])
            except Exception as ex:
                print(f"yahoo entry: {ex}"); _px = {}
        for t in _ys:
            SN.yahoo_entry(sin[t], t, _px.get(t), now=_gen)
    for t in list(sin):
        SN.price_hold(sin[t], t)
    snap["_sin"] = sin
    if snap.get("_frames") is not None:
        from . import shared_closes as SC
        from .since import BENCH as _BENCH
        _all = SC.index_closes(snap["_frames"])
        idx = {k: _all[k] for k in {v[0] for v in _BENCH.values()} if k in _all}
        if not idx:
            idx = _index_closes()
    else:
        idx = _index_closes()
    recs = AN.load(universe=[e["ticker"] for e in snap.get("tickers", [])])
    for e in snap.get("tickers", []):
        e["_analyst"] = recs.get(e["ticker"])
        e["_flag"] = fm.get(e["ticker"])
        e["_since"] = sin.get(e["ticker"])
        e["_regime"] = regime.for_ticker(snap, e["ticker"])
        st = e.get("stats") or {}
        _lc, _ld = _last_closed(e, _px or None, _gen)   # AnalBot 11.11/27.11: siste LUKKEDE bar fra snap-stats eller felles serie, ingen egen nedlasting
        e["_ret"] = None if e.get("unranked") else SN.ret(e["_since"], _lc, _ld, idx, e["ticker"], str(snap.get("date") or "") or None)
        if e.get("unranked") and e["_since"] and not e["_since"].get("uncertain"):
            e["_since"] = {"since": e["_since"]["since"]}   # «Ikke rangert»: bare datoen, ingen tall
    try:
        from . import risk
        rk = risk.refresh([e["ticker"] for e in snap.get("tickers", [])])
    except Exception as ex:
        print(f"risk: {ex}"); rk = {}
    _risk_csv = EXD.load_latest_risk()
    for e in snap.get("tickers", []):
        e["_risk"] = rk.get(e["ticker"]) or _risk_csv.get(e["ticker"])
        e["_congress"] = CG.rows_for(snap, e["ticker"])
        e["_srcline"] = SS.line(e, snap.get("status") or {})
    _factor_fix(snap)
    _entry_check(snap)
    for e in snap.get("tickers", []):
        if e.get("_ret"):
            e["_ret"]["note"] = SN.note_for(e.get("_since"))
    return snap


def _gen_time(snap: dict):
    from .closedbars import gen_time
    return gen_time(snap)


def _last_closed(e: dict, px: dict | None = None, gen=None):
    """(kurs, dato) for siste lukkede bar til Siden-avkastningen: snapshotets bar hvis den er lukket ved `gen`,
    eller hvis den kommer fra den felles lukkede serien (shared_closed). Ellers siste lukkede bar i oppgitt serie
    (`px`, samme tabell som learn_raw). Ingen egen nedlasting. Ingen lukket bar: (None, None)."""
    from . import closedbars as CB
    st = e.get("stats") or {}
    if st.get("close") and st.get("last_date") and gen is not None and (
        CB.ok(e["ticker"], st.get("last_date"), gen) or st.get("shared_closed")
    ):
        return st.get("close"), st.get("last_date")
    return CB.last((px or {}).get(e["ticker"]) or [], e["ticker"], now=gen)


def _cur(e: dict) -> str:
    """Valuta fra kursdataene (Yahoo currency i decision-data, f.eks. NOK, USD, GBp); ukjent = tom."""
    return str((e.get("decision") or {}).get("currency") or "").strip()


def _entry_check(snap):
    """AnalBot 28.10: logget innkurs (s['price'], samme tall som avkastningen) mot Yahoos sluttkurs samme price_date.
    Avvik lagres i s['dev']/s['yclose']; siden viser ⚠ når |avvik| > 0,5 %. Loggen endres ikke."""
    tk = [e for e in snap.get("tickers", []) if (e.get("_since") or {}).get("price") and (e.get("_since") or {}).get("price_date")
          and (e.get("_since") or {}).get("src") != "yahoo"]   # Yahoo-innkurs er selve sluttkursen: ingenting å sammenligne
    if not tk:
        return
    if snap.get("_frames") is not None:
        from . import shared_closes as SC
        pxs = SC.as_pairs(snap["_frames"])
    elif snap.get("shared_closes"):
        return
    else:
        try:
            pxs = PC.download([e["ticker"] for e in snap.get("tickers", [])])
        except Exception as ex:
            print(f"entry check: {ex}"); return
    for e in tk:
        s = e["_since"]
        y = dict((d, v) for d, v in (pxs.get(e["ticker"]) or []) if v is not None).get(s["price_date"])
        if y:
            s["yclose"], s["dev"] = float(y), float(s["price"]) / float(y) - 1


def _factor_fix(snap):
    """Yahoo har justert historikken bakover med konstant faktor (f.eks. TECH.OL): juster innkursen med samme faktor og logg det
    (logs/dq_flags.jsonl). Rålogger endres ikke."""
    from . import learnloop as LL
    tk = [e for e in snap.get("tickers", []) if e.get("_since") and e["_since"].get("price") and e["_since"].get("src") != "yahoo"]
    if not tk:
        return
    if snap.get("_frames") is not None:
        from . import shared_closes as SC
        pxs = SC.as_pairs(snap["_frames"])
    elif snap.get("shared_closes"):
        return
    else:
        pxs = PC.download([e["ticker"] for e in snap.get("tickers", [])])
    rows = SN.load()
    if snap.get("_frames") is not None:
        from . import shared_closes as SC
        from .since import BENCH as _BENCH
        _all = SC.index_closes(snap["_frames"])
        idx = {k: _all[k] for k in {v[0] for v in _BENCH.values()} if k in _all} or _index_closes()
    else:
        idx = _index_closes()
    flags = []
    for e in tk:
        s, t = e["_since"], e["ticker"]
        ser = {d: v for d, v in (pxs.get(t) or []) if v is not None}
        lg = [(r["price_date"], float(r["price"])) for r in rows if r["ticker"] == t and r.get("price") and r.get("price_date") and r["date"] >= s["since"]]
        fc = LL.factor_check(t, lg, ser)
        if not fc or s.get("price_date") not in fc["dates"]:
            continue
        old = s["price"]
        s["price"] = round(old * fc["factor"], 6); s["factor"] = fc["factor"]
        st = e.get("stats") or {}
        e["_ret"] = SN.ret(s, st.get("close"), st.get("last_date"), idx, t, str(snap.get("date") or "") or None)
        flags.append({"date": str(snap.get("date")), "ticker": t, "type": "factor_adjusted_entry", "entry_date": s["price_date"],
                      "logged_price": old, "adjusted_price": s["price"], **fc})
    if flags:
        LL.dq_write(flags)


def overview_html(snap: dict, bad=()) -> str:
    """One overview composition, shared by production and offline layout tests (UxBot 21.12)."""
    kd = (kurs_per(snap) if snap else "") or PWA.kurs_date(snap)
    gdt = gen_dt((snap or {}).get("generated")) if snap else None
    short = gen_short(snap["generated"]) if gdt else ""
    dp_parts = ([f"Kurser {kd[8:10]}.{kd[5:7]}"] if kd else []) + ([short] if short else [])
    date_pill = " · ".join(dp_parts)
    tks = snap.get("tickers") or []
    s_html = SEARCH.get("html", "").replace("{PRE}", "") or L.search_html([e["ticker"] for e in tks], "", slug, {e["ticker"]: NM.name(e["ticker"], e.get("name")) or "" for e in tks})
    return OV.overview_v2_html(snap, bad=bad, search_html=s_html, date_pill=date_pill)


SPACE_BG = (Path(__file__).resolve().parent / "space_bg.css").read_text(encoding="utf-8")


# UxBot 29.12: trykkflater minst 44×44 px på mobil. ⓘ-ikonene beholder størrelsen; ::before utvider trykkflaten sentrert.
TAP44_CSS = (
    "@media(max-width:768px){"
    '.ri.ri-c::before,.sc-i.ri.ri-c::before{content:"";position:absolute;left:50%;top:50%;width:max(100%,44px);height:max(100%,44px);'
    "min-width:44px;min-height:44px;transform:translate(-50%,-50%)}"
    "header.top a.brand{min-height:44px;display:inline-flex;align-items:center;padding-right:12px}"
    "}\n"
)


def full_css() -> str:
    """Hele style.css slik build() skriver den (også brukt av målingstestene)."""
    css = (CSS + RTAB_CSS + NK.CSS + "\n" + PC.CSS + "\n" + MINE.CSS + DC.CSS + SN.CSS + RK.CSS + CG.CSS + SS.CSS + FRZ_CSS + STAR_CSS + U60.CSS + "body.pg-tickere .tf-wrap.tf-released{position:relative!important;top:auto!important}\n" + SCORE_CSS + CHIP_CSS + ES.CSS + RF.CSS + SC.CSS + POS.CSS + X.CSS_EXTRA + L.CSS + EV.CSS + OV.CSS + TL.CSS + NM.CSS + ".card.stale{border-left:4px solid var(--down)}\n"
                                   ".fold-sum{font-weight:400;font-size:.8em;color:var(--mut)}\n"
                                   ".xscroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}.vis-alle{margin:6px 0 10px}.vis-alle summary{cursor:pointer;color:var(--acc);min-height:32px}\n"
                                   "@media(max-width:699px){main,.card{min-width:0;max-width:100%}.card{overflow-wrap:anywhere}pre{white-space:pre-wrap}svg{max-width:100%}}\n")
    css += PWA.CSS + UX2.CSS + TB.CSS + FY.LINK_CSS + TR.CSS + US.CSS + CHG.CSS + U390.CSS + TT.CSS + NP.PAGE_CSS + TL.CSS + MIN12.CSS + NAV6.CSS + G6.CSS   # U390 sist av mobilradene (≤ 599 px); TT etter; Nyheter; Tickere-filter sist så spesifikasjonen vinner over ux2
    css += FE.CSS + PBH.CSS + TD.CSS
    from . import bredde as _BR_CSS
    css += _BR_CSS.W52_CSS
    css += TAP44_CSS   # UxBot 29.12: trykkflater 44 px på mobil
    css += SPACE_BG   # stjernebakgrunn (UxBot SPACE-MOCK) helt sist, etter alle andre regler
    return css


def build(snap: dict) -> Path:
    snap = _prep(snap)
    RF.set_now(snap.get("generated"))
    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "tema").mkdir(parents=True)
    (SITE / "ticker").mkdir()
    _css = full_css()
    CSS_V[0] = hashlib.sha1(_css.encode()).hexdigest()[:10]
    (SITE / "style.css").write_text(_css)
    PWA.write(SITE, hashlib.sha1(f'{snap.get("generated")}|{CSS_V[0]}|{hashlib.sha1(TR.DATA.read_bytes()).hexdigest()}'.encode()).hexdigest()[:12])   # ny build -> ny SW-cache
    Q.FAILED_SECTIONS.clear()
    sec = lambda name, fn, *a: Q.section(name, fn, *a, snap=snap)
    (SITE / ".nojekyll").write_text("")
    themes, tickers = snap["themes"], snap["tickers"]
    from .theme_maps import log_rows as _tema_rows
    _active_set = {e["ticker"] for e in tickers}
    tema = [r for r in _tema_rows(snap) if r["ticker"] not in _active_set]
    _tema_set = {r["ticker"] for r in tema}
    # Del 2: hent papirbok-historikk og alle historisk handlede tickere (0 stk 404 på portefolje.html)
    _open_pct_by_book: dict = {}
    try:
        from . import portfolio_pos as _PP_PRE
        _pfd_pre = G6.portfolio_data()
        _ppd_pre = _PP_PRE.build_data(_pfd_pre)
        for _bk, _bd in (_ppd_pre.get("books") or {}).items():
            _open_pct_by_book[_bk] = {p["ticker"]: p.get("pct") for p in (_bd.get("positions") or [])}
    except Exception:
        pass
    _pb_map = PBH.load_all(open_pct_by_book=_open_pct_by_book)
    _cat_tickers = {r["ticker"] for r in FE._load_cat_rows()}
    hist_tickers = sorted((PBH.all_traded_tickers() | _cat_tickers) - _active_set - _tema_set)
    _all_tks = [e["ticker"] for e in tickers] + [r["ticker"] for r in tema] + hist_tickers
    _bench_syms = sorted({b[0] for t in _all_tks if (b := BORS.benchmark_of(t))})
    # AnalBot 22.12 (bindende): header, grafpille og alle %-tall på samme siste bekreftede sluttkurs. Kuttes ved snapshot-tidspunktet
    # (samme now som «Siden 1. opptak»), så en uferdig dagsbar aldri vises som sluttkurs, heller ikke ved senere site_only-bygg.
    _now_px = datetime.now(ZoneInfo("UTC"))
    _g_px = _gen_time(snap)
    pxs = PC.cut_closed(PC.download(_all_tks + _bench_syms), min(_now_px, _g_px) if _g_px else _now_px,
                        is_closed=_CBARS.chart_ok)
    _idx_cl = _index_closes()
    POS.reset(); POS.register_sources(pxs, _idx_cl)   # Posisjon-kortet bruker seriene som allerede er lastet ned
    _fe_map = FE.compute_all(pxs=pxs, snap=snap, now=_gen_time(snap))
    snap["_fe"] = _fe_map
    snap["_idx_cl"] = _idx_cl
    for e in tickers:
        e["_fe"] = _fe_map.get(e["ticker"])
        e["_pb_trades"] = _pb_map.get(e["ticker"])
        e["_idx_cl"] = _idx_cl
        e["_bench"] = _bench_for(e["ticker"], pxs, _idx_cl)
    _all_page_tickers = _active_set | _tema_set | set(hist_tickers)

    _miss = NM.missing([e["ticker"] for e in tickers], {e["ticker"]: e.get("name") for e in tickers})
    if _miss:   # UxBot/GSbot 29.10: navn mangler i data -> logg (vises bare som ticker), oppdater med python3 -m signaltool.names
        print(f"::warning::selskapsnavn mangler ({len(_miss)}): {', '.join(_miss)} – python3 -m signaltool.names {' '.join(_miss)}")
    SEARCH["mine"] = MINE.script(tickers, slug)
    SEARCH["html"] = L.search_html([e["ticker"] for e in tickers], "{PRE}", slug, {e["ticker"]: NM.name(e["ticker"], e.get("name")) or "" for e in tickers})
    st = snap.get("status") or {}
    rowsL = L.load_log()
    used = [k for k in st if any(x in k for x in ("GDELT 1.0", "Prices (yfinance)", "Kategorier", "News RSS", "Temakart", "Fed FOMC", "ECB meeting", "Norges Bank meeting", "Earnings calendar"))]
    bad = [k for k in used if X.source_state(st[k]) == "fail"]
    today = str(snap.get("date") or date.today())
    nxt = [e for e in snap.get("calendar", []) if str(e.get("date")) >= today][:5]
    b = [overview_html(snap, bad)]
    # flyttet til Metode › Eksperimentelt (ingenting slettet)
    ex = []
    pmm = snap.get("polymarket_movers") or []
    if pmm:
        ex.append(("Prediksjonsmarkeder (1 uke)", f"{len(pmm)} markeder", '<table><tr><th>Spørsmål</th><th>Sannsynlighet</th><th>1 uke</th><th>Volum 24t</th></tr>' +
                   "".join(f'<tr><td><a href="{E(m["url"])}">{E(m["question"])}</a></td><td>{num((m["p_yes"] or 0)*100,0)}%</td><td>{num((m["chg_1w"] or 0)*100,1)} pp</td><td>${m["volume_24h"]:,.0f}</td></tr>' for m in pmm[:8]) + "</table>", "pm", ["Polymarket (Gamma API)"]))
    surprises = [r for r in (snap.get("macro") or {}).get("series", []) if r.get("surprise_z") is not None and abs(r["surprise_z"]) >= 1.5]
    ex.append(("Makro-overraskelser", f"{len(surprises)} med |z| ≥ 1,5", '<ul class="ev">' + "".join(
        f'<li><a href="{E(r["url"])}">{E(r["name"])}</a>: siste {num(r["last"])} ({E(r["last_period"])}), overraskelse z={r["surprise_z"]:+.1f} – {E(r["why"])}</li>' for r in surprises) + "</ul>", "overrask", []))
    oth = [x for x in tickers if not x["themes"]][:8]
    ex.append(("Annen uvanlig aktivitet", f"{len(oth)} tickere", '<p class="mut">Ikke koblet til et geopolitisk tema – uvanlig volum/kurs, innsidehandler eller kontrakter.</p><table>' + TICKER_HEAD + "".join(ticker_row(e) for e in oth) + "</table>" + RET_NOTE + CAT_NOTE.format(pre=""), "annen", []))
    wk = sec("Helgeoppsummering", weekend_html, snap.get("weekend"))
    if wk.strip():
        ex.append(("Helgeoppsummering", "siste helg", wk, "helg", []))
    EXTRA_EXP[:] = ex
    (SITE / "index.html").write_text(page("Oversikt", "".join(b), 0, snap))
    if snap.get("verden"):
        (SITE / "data").mkdir(exist_ok=True)
        (SITE / "data" / "verden_overskrifter.json").write_text(json.dumps(snap["verden"], ensure_ascii=False, indent=1))

    _kj = gen_short(snap.get("generated")) if snap.get("generated") else ""
    _tg = NAV6.trender_html(_regime_graf(snap), NAV6.kandidat_series(), _kj)   # UxBot/AnalBot 06.12: Regime + Kandidater øverst
    _tg += G6.tema_html(_tema_graf(snap))   # AnalBot 06.12 (B): temagrafer under Regime og Kandidater, faste lister
    _trh = TR.html(available_tickers={e["ticker"] for e in tickers}, snap=snap, disp=DP.load())
    _trh = _trh.replace("</h1>", "</h1>" + _tg, 1) if "</h1>" in _trh else _tg + _trh
    (SITE / "trender.html").write_text(page("Trender", _trh, 0, snap))

    # ---------- themes list + pages ----------
    (SITE / "temaer.html").write_text(page("Temaer", MOD_CSS + L.head("Temaer", "Alle geopolitiske temaer rangert etter hvor uvanlig mye oppmerksomhet de får nå mot egen historikk.", [(str(len(themes)), "Temaer", "totalt", "#"), (str(sum(1 for t in themes if (t.get("score") or 0) >= 2)), "Score ≥ 2", "uvanlig høy", "#"), (str(len(TM.MAPS)), "Temakart", "", "#temakart")], meta=UX2.meta("GDELT", snap.get("gdelt_latest"))) + L.EXP() + TT.block(themes, snap, score_badge=score_badge, source_html=UX2.csrc("GDELT", snap.get("gdelt_latest")), score_info_html=score_info("Om temascore")) + sec("Temakart", TM.cards_html), 0, snap))
    have = {e["ticker"] for e in tickers}
    for M in TM.MAPS.values():
        (SITE / "tema" / f"{M['file']}.html").write_text(page(f"Temakart: {M['name']}", sec(f"Temakart: {M['name']}", TM.map_html, M["key"], snap, have), 1, snap))
    for t in themes:
        (SITE / "tema" / f"{t['key']}.html").write_text(page(t["name"], sec(t["name"], theme_page, t, {e["ticker"]: e for e in tickers}, snap), 1, snap))

    # ---------- tickers ----------
    lf = "".join(f'<li>{E(x["date"])} {E(x["form"])}: <a href="{E(x["url"])}">{E(x["company"])}</a></li>' for x in snap.get("late_filings", [])[:20])
    ins = "".join(f'<tr><td>{E(r["ticker"])}</td><td><a href="{E(r["url"])}">{E(r["issuer"])}</a></td><td>{r["n_insiders"]}</td><td>${r["total_value"]:,.0f}</td><td class="mut">{E(r["roles"])}</td></tr>' for r in snap.get("insider_clusters", [])[:20])
    _seen_l: set[str] = set()
    listed = [e for e in TL.listed_tickers(snap) if not (e["ticker"] in _seen_l or _seen_l.add(e["ticker"]))]   # AnalBot 20:53: samme sett som Oversikt (deduplisert på ticker)
    _ex_risk = EXD.load_latest_risk()
    _sgr, _sgn = alt_a("".join(ticker_row(e) for e in listed if not e.get("unranked")))
    _sgu = alt_a("".join(ticker_row(e) for e in listed if e.get("unranked")))[0] if not _sgn and False else ("".join(ticker_row(e) for e in listed if e.get("unranked")) if not _sgn else alt_a("".join(ticker_row(e) for e in listed if e.get("unranked")))[0])   # samme valg også for «Ikke rangert»
    _tk_page = (page("Tickere", fold_tables(f'<h1>Tickere</h1>{TL.tickere_intro(snap)}' + (f'<p class="frz-line">{E(frz_text(snap["frozen_from"]))}</p>' if snap.get("frozen_from") else "")
                                            + TL.filter_row(snap, colhead=NAV6.colhead(ES.legend(dnb=True), ES.RISK_TIP, "Rangering, ikke testet")) + TL.flag_block(snap) + '<div id="tf-table">' + RK.status() + TL.empties() + '<div class="card">' + ES.legend(dnb=True).replace('class="evleg"', 'class="evleg evleg-pc"', 1) + '<div class="tw"><table class="n6t">' + TICKER_HEAD.replace('<tr>', '<tr class="n6-th">', 1) + ''
                                            + _sgr + "</tbody>"
                                            + '<tbody id="tf-exited" hidden>' + "".join(exited_ticker_row(t, fe, has_page=(t in _all_page_tickers), risk=_ex_risk.get(t)) for t, fe in sorted(_fe_map.items()) if not fe.get("on_list") and t not in {e["ticker"] for e in listed}) + "</tbody></table></div>"
                                            + U60.section_html(listed=listed, ref_date=today, page_tickers=_all_page_tickers, slug_fn=slug)
                                            # UxBot 25.10: overskrift + (i)-tekst utenfor scrollboksen, full bredde, bryter linjer
                                            + ('<div class="ur-head"><b>Ikke rangert</b> <span class="mut">· for lite data (under 4/7 grunnfelt)</span>' + UR_I + "</div>"
                                               + '<div class="tw"><table class="ur-tab n6t">' + _sgu + "</table></div>" + UR_SYNC if any(e.get("unranked") for e in listed) else "")
                                            + _sgn + f'<p class="fe-note">{E(FE.FOOTNOTE)}</p>' + RET_NOTE + "</div></div>"
                                            + '<div id="treffsikkerhet"></div>'
                                            + (f'<div class="card tw"><h2 style="margin-top:0">Innsidekjøp i USA (SEC Form 4, 7 dager)</h2><table><tr><th>Ticker</th><th>Selskap</th><th>Innsidere</th><th>Verdi</th><th>Roller</th></tr>{ins}</table></div>' if ins else "")
                                            + (f'<div class="card"><h2 style="margin-top:0">🚩 Forsinkede regnskap (NT 10-K/10-Q, 7 dager)</h2><p class="mut">Klassisk varselsignal (regnskapsproblemer). Ikke automatisk negativt, men verdt å sjekke før kjøp.</p><ul class="ev">{lf}</ul></div>' if lf else ""), 1000, "Vis flere") + TL.JS + SN.JS + RK.JS + NAV6.STICKY_JS + TF_MAIN_JS, 0, snap))
    (SITE / "tickere.html").write_text(drop_empty_ret(_tk_page, tickers))
    tmap = {t["key"]: t for t in themes}
    # pxs, tema, hist_tickers og _fe_map er allerede lastet over
    for e in tickers:
        e["_px"], e["_px_date"] = pxs.get(e["ticker"]), PC._CACHE.get("date")
        if e["_px"]:
            PC.write_json(e["ticker"], e["_px"], SITE / "data" / "kurs" / f"{slug(e['ticker'])}.json", e["_px_date"])
        e["_nk"] = NK.compute(e)
        NK.write_json(e["_nk"], SITE / "data" / "nokkeltall" / f"{slug(e['ticker'])}.json")
        (SITE / "ticker" / f"{slug(e['ticker'])}.html").write_text(page(e["ticker"], sec(e["ticker"], ticker_page, e, tmap), 1, snap))
    # Temakart-tickere (kategori «tema» i fremoverloggen, utenfor kandidatlista) får også en side: alle tickere i dagens logg skal ha side.
    for r in tema:
        t = r["ticker"]
        e = {"ticker": t, "_since": (snap.get("_sin") or {}).get(t), "_px": pxs.get(t), "_px_date": PC._CACHE.get("date"),
             "stats": {"close": r.get("price")}}
        if e["_px"]:
            PC.write_json(t, e["_px"], SITE / "data" / "kurs" / f"{slug(t)}.json", e["_px_date"])
        e["_nk"] = NK.compute(e)
        NK.write_json(e["_nk"], SITE / "data" / "nokkeltall" / f"{slug(t)}.json")
        e["_fe"] = _fe_map.get(t)
        e["_pb_trades"] = _pb_map.get(t)
        e["_idx_cl"] = _idx_cl
        e["_bench"] = _bench_for(t, pxs, _idx_cl)
        (SITE / "ticker" / f"{slug(t)}.html").write_text(page(t, sec(t, tema_ticker_page, e), 1, snap))
    # Utgåtte kandidater og historisk handlede tickere (AnalBot/UxBot 21.12 + Feelwet 22.12)
    _ex_infos = EXD.fetch_info(hist_tickers)
    _ex_an = AN.load(universe=hist_tickers)
    _ex_sig = EXD.load_signal_history()
    for t in hist_tickers:
        _px_t, _vol_t = pxs.get(t), PC.volume(t)
        _st_t = TD.stats_from_px(_px_t, _vol_t)
        _dec_t = dict(_ex_infos.get(t) or {})
        if _st_t.get("close") is not None and _dec_t.get("close") is None:
            _dec_t["close"] = _st_t["close"]
        if _st_t.get("avg_turnover_20d") is not None:
            _dec_t["avg_turnover_20d"] = _st_t["avg_turnover_20d"]
        e = {"ticker": t, "name": NM.name(t), "_since": (snap.get("_sin") or {}).get(t),
             "_px": _px_t, "_vol": _vol_t, "_px_date": PC._CACHE.get("date"), "_fe": _fe_map.get(t),
             "_pb_trades": _pb_map.get(t), "_idx_cl": _idx_cl, "_bench": _bench_for(t, pxs, _idx_cl),
             "stats": _st_t, "decision": _dec_t, "_risk": _ex_risk.get(t), "_analyst": _ex_an.get(t),
             "_sig_hist": _ex_sig.get(t)}
        if e["_px"]:
            PC.write_json(t, e["_px"], SITE / "data" / "kurs" / f"{slug(t)}.json", e["_px_date"])
        e["_nk"] = NK.compute(e)
        NK.write_json(e["_nk"], SITE / "data" / "nokkeltall" / f"{slug(t)}.json")
        (SITE / "ticker" / f"{slug(t)}.html").write_text(page(t, sec(t, historical_ticker_page, e), 1, snap))

    _pages = _all_page_tickers
    try:  # 30.12: feil her gir siden med «–» og stopper ikke resten av bygget (ikke påkrevd i check-site)
        _gu = G6.exits_html(G6.exits_30d(str(snap["date"])), str(snap["date"]), _pages, fe_map=_fe_map)
    except Exception as _ex_gu:
        print(f"gatt-ut.html: {type(_ex_gu).__name__}: {_ex_gu}")
        Q.FAILED_SECTIONS.append("Gått ut siste 30 d")
        _gu = '<h1>Gått ut siste 30 d</h1><p class="mut">–</p>'
    (SITE / "gatt-ut.html").write_text(page("Gått ut siste 30 d", _gu, 0, snap))   # UxBot 06.12 (D) + Del 2 Siden 1. opptak
    (SITE / "makro.html").write_text(page("Makro", MOD_CSS + fold_tables(sec("Makro", makro_page, snap)), 0, snap))
    try:  # UxBot 29.12 Leveranse 1: Markedsbredde Oslo; feil gir side med «–», stopper aldri bygget
        from . import bredde as BR
        _br = BR.page_body()
    except Exception as _ex_br:
        _br = f'<h1>Markedsbredde · Oslo Børs</h1><p class="mut">– ({E(type(_ex_br).__name__)})</p>'
    (SITE / "bredde.html").write_text(page("Markedsbredde", _br, 0, snap))
    (SITE / "kalender.html").write_text(page("Kalender", sec("Kalender", kalender_page, snap), 0, snap))
    FB.maybe_convert()
    from .flyt_schema import FlytError as _FlytError
    try:  # 30.12: feil i Flyt-siden stopper ikke resten av bygget
        FY.write(SITE, snap)
    except _FlytError:
        raise   # datakvalitets-sperre for Flyt: feil høyt, ingen deploy
    except Exception as _ex_fy:
        print(f"flyt.html: {type(_ex_fy).__name__}: {_ex_fy}")
        Q.FAILED_SECTIONS.append("Flyt")
    (SITE / "rode-flagg.html").write_text(L.redirect("tickere.html?filter=flagg", "Røde flagg Oslo"))
    (SITE / "oslo.html").write_text(page("Oslo Børs", MOD_CSS + fold_tables(sec("Oslo Børs", oslo_page, snap), 20, "Vis flere"), 0, snap))
    try:  # 14.12: sektor-ETF-enes sluttkurser (Indeks-blokken på sektorkortene); feil stopper aldri bygget
        from . import sector_index as _SIDX
        _SIDX.refresh()
    except Exception:
        pass
    _f = SEC.load()  # sektorsidene viser når nøkkeltallene faktisk ble hentet, ikke snapshot-tid
    ssnap = {**snap, "generated": _f.get("fetched") or _f.get("asof") or snap.get("generated")}
    # UxBot/GSbot 28.11: varsellinja vises i HTML-en når sektordataene er > 8 dager gamle (runde 3: var 36 t) da siden ble bygd (ikke bare via JS)
    _sdt, _sref = gen_dt(ssnap.get("generated")), datetime.now(ZoneInfo("Europe/Oslo"))   # alder regnes mot byggetidspunktet (timesbygg bruker gammelt snapshot)
    _stxt = f"Sektordataene er ikke oppdatert siden {_sdt:%d.%m}." if _sdt else None
    (SITE / "sektorer.html").write_text(page("Sektorer", MOD_CSS + sec("Sektorer", SEC.index_html), 0, ssnap, stale_text=_stxt, stale_ref=_sref, stale_hours=SEC.FUND_STALE_DAYS * 24))
    for k, S in SEC.SECTORS.items():
        (SITE / "tema" / f"{S['file']}.html").write_text(page(f"Sektor: {S['name']}", sec(f"Sektor: {S['name']}", lambda _k=k: SEC.sector_html(_k, _f, snap=snap, fe_map=_fe_map, ticker_pages=_pages)), 1, ssnap, stale_text=_stxt, stale_ref=_sref, stale_hours=SEC.FUND_STALE_DAYS * 24))
    (SITE / "metode.html").write_text(page("Metode", MET_CSS + fold_tables(sec("Metode", metode_page, snap)), 0, snap))
    (SITE / "kilder.html").write_text(L.redirect("metode.html", "Metode"))
    from . import om_page   # UxBot/AnalBot 02.11: «Om siden» (øverst i Mer-arket)
    (SITE / "om.html").write_text(page("Om siden", sec("Om siden", om_page.html, snap), 0, snap))
    try:  # 30.12: feil i kursfila for Flyt stopper ikke resten av bygget
        FY.write_kurs(SITE / FY.KURS_PATH, snap)   # AnalBot 28.11: data.json (hele snapshotet) publiseres ikke lenger
    except _FlytError:
        raise
    except Exception as _ex_fk:
        print(f"{FY.KURS_PATH}: {type(_ex_fk).__name__}: {_ex_fk}")
        Q.FAILED_SECTIONS.append("Flyt kurs")
    (SITE / "data.json").unlink(missing_ok=True)
    try:
        from . import portfolio
        portfolio.write_json(SITE / "portfolio.json")
        from . import portfolio_page
        from . import portfolio_pos as PP
        _pfd = G6.portfolio_data()
        _pages = {f.stem for f in (SITE / "ticker").glob("*.html")}   # lenk bare til tickersider som finnes i dette bygget
        try:
            from . import portfolio_detail as PFD   # UxBot 22.12: én detaljside per portefølje; feiler den, bygges portefolje.html uten lenker
            snap["_pf_links"] = PFD.write(SITE, page, snap, _pfd, _pages)
        except Exception as ex:
            snap["_pf_links"] = {}
            print(f"porteføljesider: {ex}")
        _pf6 = (G6.portfolio_html(_pfd, gen_short(snap.get("generated")) if snap.get("generated") else "", snap["_pf_links"])      # UxBot/AnalBot 06.12 (C)
                + PP.section(PP.build_data(_pfd), _pages) + G6.PF_JS)   # 14.12: «Posisjoner og handler»; PosInvariantError feiler bygget
        (SITE / "portefolje.html").write_text(page("Signal-boka", _pf6 + sec("Signal-boka", portfolio_page.html, snap), 0, snap))
    except PP_InvariantError:
        raise   # Σ posisjoner + kontanter ≠ NAV (> 1 kr): bygget feiler, ingen deploy
    except Exception as ex:
        print(f"portfolio.json: {ex}")
    if C.LOG_PATH.exists():  # public forward log of every day's categories (also restores CI state if the cache is lost)
        (SITE / "historikk").mkdir(exist_ok=True)
        shutil.copy(C.LOG_PATH, SITE / "historikk" / "kategorier.csv")
    _themes_tab = (L.EXP() + TT.block(themes, snap, score_badge=score_badge, source_html=UX2.csrc("GDELT", snap.get("gdelt_latest")), score_info_html=score_info("Om temascore")) + sec("Temakart", TM.cards_html))
    (SITE / "nyheter.html").write_text(page("Nyheter", MOD_CSS + NP.html(snap, themes_html=_themes_tab, themes_count=len(themes)), 0, snap))
    NP.copy_json(SITE)
    try:
        from . import peter_brown_page as PBP
        _pbm = PBP.refresh_market()
        (SITE / "peter-brown.html").write_text(page("Peter Brown", PBP.html_page(snap, market=_pbm, site_dir=SITE), 0, snap))
    except Exception as ex:
        print(f"peter-brown.html: {ex}")
    from . import nbs_test_page as NTP
    try:  # 30.12: feil i NBS-testrapporten stopper ikke resten av bygget; privat sti i rapporten (/workspace) feiler fortsatt høyt
        NTP.write(SITE, page, snap)
    except ValueError:
        raise
    except Exception as _ex_ntp:
        print(f"tester/nbs_test_2711.html: {type(_ex_ntp).__name__}: {_ex_ntp}")
        Q.FAILED_SECTIONS.append("NBS-test")
    return SITE / "index.html"


def weekend_html(wk):
    if not wk:
        return ""
    cnt = ", ".join(f"{E(k)}: {v}" for k, v in list(wk["theme_headline_counts"].items())[:6])
    hs = "".join(f"<li><b>{E(k)}</b>: " + " · ".join(f'<a href="{E(h["link"])}">{E(h["title"])}</a>' for h in v[:2]) + "</li>" for k, v in wk["top_headlines"].items())
    pm = "".join(f'<li><a href="{E(m["url"])}">{E(m["question"])}</a> – {num((m["p_yes"] or 0)*100,0)}% ({num((m["chg_1d"] or 0)*100,1)} pp siste døgn)</li>' for m in wk["polymarket_1d_movers"][:5])
    return (f'<div class="card hl"><h2 style="margin-top:0">🗓️ Helgeoppsummering</h2><p class="mut">Siden fredag {E(wk["since"])} (norsk tid). Futures åpner {E(wk["futures_reopen"])}.</p>'
            f'<p>Overskrifter per tema: {cnt or "ingen"}</p><ul class="ev">{hs}</ul>' + (f'<h3>Prediksjonsmarkeder – største døgnbevegelser</h3><ul class="ev">{pm}</ul>' if pm else "") + "</div>")


def theme_page(t, catmap=None, snap=None):
    catmap = catmap or {}
    scen = X.scenario_html(t, snap or {})
    comp_rows = "".join(f'<tr><td>{E(v["label"])}</td><td>{num(v["score"])}</td><td>{v["weight"]}</td><td class="mut">{E(v["detail"])}</td></tr>' for v in t["components"].values())
    ser = t.get("gdelt_series") or {}
    trend = f'<p class="mut">GDELT-andel siste {len(ser.get("share", []))} dager: {spark(ser.get("share"), 300, 50)} &nbsp; nyhets-URL-andel: {spark(ser.get("url"), 300, 50)}</p>' if ser else ""
    tick = "".join(f'<tr><td><a href="../ticker/{slug(r["ticker"])}.html">{E(r["ticker"])}</a>{SEC.tv_ext(r["ticker"])}</td><td>{theme_cat(catmap, r)}</td><td>{E(r["role"])}</td><td>{pct(r["ret_1d"])}</td><td>{pct(r["ret_5d"])}</td><td>{pct(r["ret_20d"])}</td><td>{num(r["ret5_z"],1)}</td><td>{num(r["vol5_z"],1)}</td></tr>' for r in t["tickers"])
    pm = "".join(f'<tr><td><a href="{E(m["url"])}">{E(m["question"])}</a></td><td>{num((m["p_yes"] or 0)*100,0)}%</td><td>{num((m["chg_1d"] or 0)*100,1)} pp</td><td>{num((m["chg_1w"] or 0)*100,1)} pp</td><td>${m["volume_24h"]:,.0f}</td></tr>' for m in t["polymarket"])
    heads = "".join(f'<li><a href="{E(h["link"])}">{E(h["title"])}</a> <span class="mut">– {E(h["source"])}, {E(str(h.get("published") or "")[:16].replace("T", " "))} UTC</span></li>' for h in t["headlines"])
    red = "".join(f'<li><a href="{E(r["link"])}">{E(r["title"])}</a> <span class="mut">r/{E(r["sub"])}</span></li>' for r in t["reddit"])
    ek = "".join(f'<li><a href="{E(x["url"])}">{E(x["company"])}</a> <span class="mut">{E(x["date"])}</span></li>' for x in t["eightk_examples"])
    return f"""<h1>{E(t['name'])} {score_badge(t['score'], muted=True)}{score_info("Om temascore")}</h1>
{TT.SCORE_MEANS_HTML}
{TT.theme_chart(t, snap or {})}
<div class="card"><h2 style="margin-top:0">Geopolitisk scenario</h2><p>{E(t['reasoning'])}</p>
<p><b>⚠️ Hva kan gå galt:</b> {E(t['risks'])}</p>
<p><b>Sektorer:</b> {E(', '.join(t['sectors']))}<br><b>Vinnere ved eskalering (eksempler):</b> USA: {E(', '.join(t['tickers_us']))}; Oslo: {E(', '.join(t['tickers_ose']) or '–')}{('; andre: ' + E(', '.join(t['tickers_other']))) if t['tickers_other'] else ''}<br>
<b>Tapere:</b> {E(', '.join(t['losers']) or '–')} &nbsp; <b>Råvarer/FX:</b> {E(', '.join(t['commodities']) or '–')}</p></div>
{scen}
{TM.related_html(t['key'])}
<div class="card tw"><h2 style="margin-top:0">Hvorfor scoren er {t['score']:.2f}</h2>{trend}<table><tr><th>Komponent</th><th>Score (z)</th><th>Vekt</th><th>Detalj</th></tr>{comp_rows}</table></div>
{'<div class="card tw"><h2 style="margin-top:0">Prediksjonsmarkeder (Polymarket)</h2><p class="mut">Pris = markedets sannsynlighet for «Ja».</p><table><tr><th>Spørsmål</th><th>Sanns.</th><th>1d</th><th>1u</th><th>Volum 24t</th></tr>' + pm + '</table></div>' if pm else ''}
<div class="card tw"><h2 style="margin-top:0">Berørte aksjer og råvarer</h2><table><tr><th>Ticker</th><th>Kategori</th><th>Rolle</th><th>1d</th><th>5d</th><th>20d</th><th>5d-z</th><th>Volum-z</th></tr>{tick}</table>{CAT_NOTE.format(pre="../")}</div>
<div class="card"><h2 style="margin-top:0">Siste nyheter</h2><ul class="ev">{heads or '<li class="mut">Ingen treff siste 3 døgn.</li>'}</ul>
{('<h3>Reddit</h3><ul class="ev">' + red + '</ul>') if red else ''}{('<h3>Siste 8-K som nevner temaet</h3><ul class="ev">' + ek + '</ul>') if ek else ''}</div>"""


def _fe_for_entry(e: dict) -> dict | None:
    if "_fe" in e:
        return e.get("_fe")
    try:
        return FE.compute_all(pxs={e["ticker"]: e.get("_px")} if e.get("_px") else None).get(e["ticker"])
    except Exception:
        return None


def _pb_for_entry(e: dict) -> list[dict]:
    if "_pb_trades" in e:
        return e.get("_pb_trades") or []
    try:
        return PBH.load_all().get(e["ticker"]) or []
    except Exception:
        return []


def _w52_html(px) -> str:
    """UxBot/AnalBot 29.12 Leveranse 3: 52-ukersposisjon under nøkkeltallstripa. Feil gir «–»."""
    try:
        from . import bredde as BR
        return BR.pos_52w_html(px)
    except Exception:
        return '<div class="w52"><span class="w52-l">52-ukersposisjon</span><span class="w52-t">–</span></div>'


def tema_ticker_page(e):
    """Side for temakart-ticker (fremoverlogg-kategori «tema»): ikke kandidat, ingen Kjøp/Hold/Følg-vurdering."""
    s = e.get("_since")
    line = '<p class="since mut"><span class="cat">Tema</span></p>'
    _per = CHG.ticker_periods(e["ticker"])
    _fe = _fe_for_entry(e)
    _pb = _pb_for_entry(e)
    _cur_s = _cur(e)
    _top = (
        f'{TKP_CSS}{NM.header(e["ticker"], None, star=MINE.star(e["ticker"]))}'
        f'{FY.jump(e["ticker"], pre="../")}'
        f'{KJ.jump_html(e["ticker"])}'
        f'{line}'
        f'{TD.above_fold_strip(e, _cur_s, e.get("_idx_cl"))}'
        f'{_w52_html(e.get("_px"))}'
    )
    _chdr = TD.chart_header_html(e["ticker"], _fe, e.get("_px"), _per, _cur_s, s, None)
    _note = f'<p class="fe-note">{E(FE.FOOTNOTE)}</p>'
    _chart = (PC.html(e["ticker"], e.get("_px"), SN.dot_date(s), e.get("_px_date"), _per,
                      first_entry_date=(_fe or {}).get("first_price_date") or (_fe or {}).get("first_date"),
                      paper_markers=PBH.chart_markers(_pb), header_html=_chdr, note_html=_note, q_events=EQ.load(e["ticker"]), bench=e.get("_bench"), currency=_cur_s or next((tr.get("currency") for tr in (_pb or []) if tr.get("currency")), ""))
              or TD.missing_chart_html(_chdr, _note))
    ov_tab = (
        f'{_chart}'
        f'{PBH.box_html(_pb)}'
        f'{POS.next_row_html(e["ticker"], e.get("_px"), _per, _cur_s)}'
        f'{KJ.section_html(e["ticker"])}'
        '<div class="card"><p class="mut" style="margin:0">Med i et temakart, ikke på kandidatlista. Ingen kategori (Kjøp/Hold/Følg) i dag. Se <a href="../temaer.html">temaene</a>.</p></div>'
    )
    nk_tab = NK.html(e["_nk"]) if e.get("_nk") else '<div class="card"><p class="mut" style="margin:0">Ingen nøkkeltall tilgjengelig.</p></div>'
    ml_tab = '<div class="card"><p class="mut" style="margin:0">Ingen selskapsmeldinger logget for denne temakart-tickeren.</p></div>'
    return f'{_top}{TD.tabs_wrap(ov_tab, nk_tab, ml_tab, n_meld=0)}'


def historical_ticker_page(e):
    """Side for utgått kandidat eller historisk handlet ticker (AnalBot krav #2: tydelig Ute nå / historisk merking, ingen falsk i-dag-status)."""
    t = e["ticker"]
    _per = CHG.ticker_periods(t)
    _fe = _fe_for_entry(e)
    _pb = _pb_for_entry(e)
    _cur_s = _cur(e) or next((tr.get("currency") for tr in (_pb or []) if tr.get("currency")), "") or ("NOK" if t.endswith(".OL") else "")
    _last_exit = next((p.get("ut") for p in reversed(_per) if p.get("ut")), None)
    _rk = e.get("_risk") if isinstance(e.get("_risk"), dict) else None
    evs_risk = (f'<span class="evs-unit">{ES.for_key("risk", short=True)}</span>'
                if RK.shown_level(_rk, t) is not None else "")
    _rk_line = (
        SN.line_rk(None, SC.chip(e) + RK.chip(_rk, ticker=t) + RK.date_after(_rk, t) + RK.info_btn() + evs_risk, None)
        .replace('class="since mut rk-line"', 'class="since mut rk-line has-sec"', 1)
        + RK.tip()
    )
    _chdr = TD.chart_header_html(t, _fe, e.get("_px"), _per, _cur_s, e.get("_since"), None)
    _note = f'<p class="fe-note">{E(FE.FOOTNOTE)}</p>'
    _chart = (PC.html(t, e.get("_px"), None, e.get("_px_date"), _per,
                      first_entry_date=(_fe or {}).get("first_price_date") or (_fe or {}).get("first_date"),
                      paper_markers=PBH.chart_markers(_pb), header_html=_chdr, note_html=_note, q_events=EQ.load(t), bench=e.get("_bench"), currency=_cur_s)
              or TD.missing_chart_html(_chdr, _note))
    ov_tab = (
        f'{_chart}'
        f'{PBH.box_html(_pb)}'
        f'{POS.next_row_html(t, e.get("_px"), _per, _cur_s)}'
        f'<div class="src-grey">{RK.src(_rk, ticker=t)}{SC.SRC}{RK.status()}</div>'
        f'{KJ.section_html(t)}'
    )
    st = dict(TD.stats_from_px(e.get("_px"), e.get("_vol")))
    st.update({k: v for k, v in (e.get("stats") or {}).items() if v is not None})
    kd = lambda k: NK.info_i(NK.KT_DEFS[k], (e.get("_nk") or {}).get("date") or st.get("last_date"))
    kt_card = (
        f'<div class="card"><h2 class="kt-h" style="margin-top:0">{E(kt_title(st))}</h2>'
        f'<table class="kt"><tr><th>Kurs</th><th>1d{kd("ret")}</th><th>5d{kd("ret")}</th><th>20d{kd("ret")}</th><th>5d-z{kd("z")}</th><th>Volum 5d vs normalt{kd("vol")}</th><th>Sist handlet</th></tr>'
        f'<tr><td data-k="close" data-d="2">{num_no(st.get("close"))}</td><td data-k="ret_1d" data-d="1" data-p="1">{pct_no(st.get("ret_1d"))}</td><td data-k="ret_5d" data-d="1" data-p="1">{pct_no(st.get("ret_5d"))}</td><td data-k="ret_20d" data-d="1" data-p="1">{pct_no(st.get("ret_20d"))}</td><td data-k="ret5_z" data-d="1">{num_no(st.get("ret5_z"),1)}</td><td data-k="vol_ratio_5d" data-d="1">{num_no(st.get("vol_ratio_5d"),1)}{"x" if st.get("vol_ratio_5d") is not None else ""}</td><td>{E(st.get("last_date") or "–")}</td></tr></table>'
        f'<p class="mut"><a href="https://finance.yahoo.com/quote/{E(t)}">Yahoo Finance</a></p></div>'
    )
    nk_base = (NK.html(e["_nk"]) if e.get("_nk") else "") or '<div class="card"><p class="mut" style="margin:0">Nøkkeltall mangler for denne tickeren.</p></div>'
    nk_tab = f'{nk_base}{AN.line_html(e.get("_analyst"), st.get("close"))}{kt_card}'
    _sig_hist = e.get("_sig_hist") or []
    if _pb:
        ml_msg = 'Ingen aktive meldinger i dagens kjøring (historisk handel). Se <a href="../portefolje.html">Signal-boka</a> for full handelslogg.'
    else:
        ml_msg = 'Ingen aktive meldinger i dagens kjøring — aksjen er ute av kandidatlista nå.'
    ml_tab = f'<div class="card"><p class="mut" style="margin:0">{ml_msg}</p></div>{EXD.signal_history_html(_sig_hist)}{TM.ticker_html(e)}'
    return (
        f'{TKP_CSS}{NM.header(t, e.get("name"), star=MINE.star(t))}'
        f'{KJ.jump_html(t)}'
        f'{TD.historical_banner_html(t, has_pb=bool(_pb), last_exit=_last_exit)}'
        f'{_rk_line}'
        f'{TD.above_fold_strip(e, _cur_s, e.get("_idx_cl"))}'
        f'{_w52_html(e.get("_px"))}'
        f'{TD.tabs_wrap(ov_tab, nk_tab, ml_tab, n_meld=len(_sig_hist))}{RK.JS}'
    )


def ticker_page(e, tmap):
    st = e.get("stats") or {}
    kd = lambda k: NK.info_i(NK.KT_DEFS[k], (e.get("_nk") or {}).get("date") or st.get("last_date"))
    pts = "".join(f'<tr><td>{E(POINT_NO.get(k, k))}</td><td>{ES.for_key(k) or "<span class=mut>–</span>"}</td><td>{v:.2f}</td></tr>' for k, v in sorted(e["points"].items(), key=lambda kv: -kv[1]))
    ev = "".join(f'<li>{("<a href=" + chr(34) + E(x["url"]) + chr(34) + ">" + E(x["text"]) + "</a>") if x.get("url") else E(x["text"])}</li>' for x in e["evidence"])
    flags = "".join(f'<li>⚠️ {E(f)}</li>' for f in e.get("flags", []))
    th = "".join(f'<a class="pill" href="../tema/{k}.html">{E(tmap[k]["name"])}</a>' for k in e["themes"] if k in tmap)
    # AnalBot 02.12 10:16: evs-pillen og evidens-ⓘ bare når shown_level vises.
    _rk = e.get("_risk") if isinstance(e.get("_risk"), dict) else None
    evs_risk = (f'<span class="evs-unit">{ES.for_key("risk", short=True)}</span>'
                if RK.shown_level(_rk, e["ticker"]) is not None else "")
    _per = CHG.ticker_periods(e["ticker"])
    _fe = _fe_for_entry(e)
    _pb = _pb_for_entry(e)
    _cur_s = _cur(e)
    _top = (
        f'{TKP_CSS}{NM.header(e["ticker"], e.get("name"), star=MINE.star(e["ticker"]), after=DC.low_chip(e) if e.get("unranked") else score_badge(e["score"], 4, 2, muted=True) + score_info())}'
        f'{FY.jump(e["ticker"], pre="../")}'
        f'<p class="n6-tkdata">{DC.chip(e)}</p>'
        f'{KJ.jump_html(e["ticker"])}'
        f'{SN.line_rk(None, SC.chip(e) + RK.chip(e.get("_risk"), ticker=e["ticker"]) + RK.date_after(e.get("_risk"), e["ticker"]) + RK.info_btn() + evs_risk, None).replace("class=\"since mut rk-line\"", "class=\"since mut rk-line has-sec\"", 1)}{RK.tip()}{SS.fb_line(e)}{RF.line(e)}'
        f'{TD.above_fold_strip(e, _cur_s, e.get("_idx_cl"))}'
        f'{_w52_html(e.get("_px"))}'
    )
    _chdr = TD.chart_header_html(e["ticker"], _fe, e.get("_px"), _per, _cur_s, e.get("_since"), e.get("_ret"))
    _note = f'<p class="fe-note">{E(FE.FOOTNOTE)}</p>'
    _chart = (PC.html(e["ticker"], e.get("_px"), SN.dot_date(e.get("_since"), e.get("_ret")), e.get("_px_date"), _per,
                      first_entry_date=(_fe or {}).get("first_price_date") or (_fe or {}).get("first_date"),
                      paper_markers=PBH.chart_markers(_pb), header_html=_chdr, note_html=_note, q_events=EQ.load(e["ticker"]), bench=e.get("_bench"), currency=_cur_s or next((tr.get("currency") for tr in (_pb or []) if tr.get("currency")), ""))
              or TD.missing_chart_html(_chdr, _note))
    _n_meld = len(e.get("evidence") or []) + len(e.get("flags") or [])

    ov_tab = (
        f'{_chart}'
        f'{PBH.box_html(_pb)}'
        f'{POS.next_row_html(e["ticker"], e.get("_px"), _per, _cur_s)}'
        f'{X.pead_exp_html(e)}'
        f'<div class="src-grey">{RK.src(e.get("_risk"), ticker=e["ticker"])}{SC.SRC}{e.get("_srcline") or ""}{RK.status()}</div>'
        f'{KJ.section_html(e["ticker"])}'
        f'{X.thesis_html(e, tmap)}'
        f'<div class="card"><h2 style="margin-top:0">Signaler og bevis</h2>{ES.legend()}<table><tr><th>Signal</th><th>Evidens</th><th>Poeng</th></tr>{tt_row(e)}{pts}</table></div>'
        f'<div class="card"><h3>Hvorfor dette kan bety noe</h3><p>{E(e["why"])}</p><h3>Hva kan gå galt</h3><p>{E(e["risks"])}</p></div>'
    )
    nk_tab = (
        f'{NK.html(e["_nk"])}'
        f'{AN.line_html(e.get("_analyst"), st.get("close"))}'
        f'<div class="card"><h2 class="kt-h" style="margin-top:0">{E(kt_title(st))}</h2><p>{th}</p><table class="kt"><tr><th>Kurs</th><th>1d{kd("ret")}</th><th>5d{kd("ret")}</th><th>20d{kd("ret")}</th><th>5d-z{kd("z")}</th><th>Volum 5d vs normalt{kd("vol")}</th><th>Sist handlet</th></tr>'
        f'<tr><td data-k="close" data-d="2">{num_no(st.get("close"))}</td><td data-k="ret_1d" data-d="1" data-p="1">{pct_no(st.get("ret_1d"))}</td><td data-k="ret_5d" data-d="1" data-p="1">{pct_no(st.get("ret_5d"))}</td><td data-k="ret_20d" data-d="1" data-p="1">{pct_no(st.get("ret_20d"))}</td><td data-k="ret5_z" data-d="1">{num_no(st.get("ret5_z"),1)}</td><td data-k="vol_ratio_5d" data-d="1">{num_no(st.get("vol_ratio_5d"),1)}{"x" if st.get("vol_ratio_5d") is not None else ""}</td><td>{E(st.get("last_date"))}</td></tr></table>'
        f'<p class="mut"><a href="https://finance.yahoo.com/quote/{E(e["ticker"])}">Yahoo Finance</a></p></div>'
        f'{DC.card(e)}'
    )
    ml_tab = (
        f'{X.flags_html(e)}'
        f'<div class="card"><h2 style="margin-top:0">Meldinger og kilder</h2><ul class="ev">{ev}{flags}</ul>{CG.html(e.get("_congress") or [])}</div>'
        f'{TM.ticker_html(e)}'
        f'{X.base_rate_html(e)}'
    )
    return f'{_top}{TD.tabs_wrap(ov_tab, nk_tab, ml_tab, n_meld=_n_meld)}{RK.JS}'


def fold_tables(h: str, keep: int = 12, label: str = "Vis alle") -> str:
    """Pakker hver tabell i en horisontal scroll-container; tabeller med > keep rader viser de første keep og resten i <details> «Vis alle»."""
    def one(m):
        t = m.group(0)
        rows = re.findall(r"<tr\b[^>]*>.*?</tr>", t, re.S)
        if len(rows) > keep + 1:
            head, body = rows[0], rows[1:]
            open_tag = re.match(r"<table[^>]*>", t).group(0)
            first = open_tag + head + "".join(body[:keep]) + "</table>"
            rest = open_tag + head + "".join(body[keep:]) + "</table>"
            return (f'<div class="xscroll">{first}</div><details class="vis-alle"><summary>{label} ({len(body)} rader)</summary>'
                    f'<div class="xscroll">{rest}</div></details>')
        return f'<div class="xscroll">{t}</div>'
    return re.sub(r"<table[^>]*>.*?</table>", one, h, flags=re.S)


def _makro_meta(infl: dict) -> str:
    """Metalinje Makro: kildene i inflasjonsgrafen + siste måned som faktisk finnes i dataene (MM.ÅÅÅÅ). Ingen data -> bare kildene."""
    ms = [str(v[-1][0])[:7] for v in ((infl or {}).get("series") or {}).values() if v]
    src = "Eurostat, SSB, ONS, FRED, OECD"
    last = max(ms) if ms else ""
    return f'<p class="pmeta">{E(src)}{" t.o.m. " + E(last[5:7] + "." + last[:4]) if len(last) == 7 else ""}</p>'


def makro_page(snap):
    mac = snap.get("macro") or {}
    rows = ""
    for r in mac.get("series", []):
        ch = "–" if r["change"] is None else (f"{r['change']:+.2f}%" if r["change_type"] == "%" else f"{r['change']:+.2f}")
        z = r.get("surprise_z")
        zc = "down" if z is not None and abs(z) >= 2 else ""
        rows += (f'<tr><td><a href="{E(r["url"])}">{E(r["name"])}</a><br><span class="mut">{E(r["why"])}</span></td><td>{E(r["source"])}<br><span class="mut">{E(r["country"])}</span></td>'
                 f'<td>{E(r["last_period"])}</td><td>{num(r["last"])} {E(r["unit"])}</td><td>{ch}</td><td class="{zc}">{num(z,1)}</td><td>{spark(r.get("spark"))}</td><td>{rel_label(r["reliability"])}</td></tr>')
    imf = mac.get("imf_weo_gdp") or {}
    imf_rows = "".join(f'<tr><td>{E(c)}</td>' + "".join(f'<td>{num(v,1)}</td>' for v in vals.values()) + "</tr>" for c, vals in imf.items())
    imf_head = "".join(f"<th>{E(y)}</th>" for y in (next(iter(imf.values())).keys() if imf else []))
    eu = "".join(f'<li><a href="{E(x["link"])}">{E(x["title"])}</a> <span class="mut">{E(x["published"])}</span></li>' for x in mac.get("eurostat_updates", []))
    fx = snap.get("nok_fx") or {}
    fxh = "".join(f'<p>{E(k)}: siste {num(v[-1],4)} {spark(v, 220, 36)}</p>' for k, v in fx.items() if k != "dates" and v)
    press = "".join(f'<li><a href="{E(p["link"])}">{E(p["title"])}</a> <span class="mut">{E(p.get("published"))}</span></li>' for p in snap.get("norgesbank_press", []))
    oil = snap.get("oil") or {}
    oilh = "".join(f'<tr><td>{E(v["label"])}</td><td>{num(v["last"])}</td><td>{num(v.get("z"),1)}</td><td>{spark(v.get("spark"))}{(" " + E(", ".join(f"{c}: {p}" for c, p in v["contracts"].items()))) if v.get("contracts") else ""}</td></tr>' for v in oil.values())
    dodh = "".join(f'<tr><td>{E(r["day"])}</td><td>{E(r["company"])}</td><td>${r["amount"]/1e6:,.1f}M</td><td>{E(r.get("ticker") or "")}</td><td><a href="{E(r["url"])}">kunngjøring</a></td></tr>' for r in snap.get("dod_awards", [])[:20])
    def strip_h2(h):
        return re.sub(r'<h2 style="margin-top:0">.*?</h2>', "", h, count=1, flags=re.S)
    from datetime import date
    MD = "Mangler data"
    nf = lambda v, d=1: "–" if v is None else f"{v:.{d}f}".replace(".", ",")
    pf = lambda v, d=1: "–" if v is None else (f"{v*100:+.{d}f} %").replace(".", ",").replace("-", "−")
    # --- sammendrag i titlene (bare fra eksisterende data) ---
    al = snap.get("policy_alerts") or []
    if al:
        ld = max(a.get("date") or "" for a in al)
        dm = f"{ld[8:10]}.{ld[5:7]}" if len(ld) >= 10 else ld
        s_pol = f"{len(al)} varsler · siste varsel {'publiseres ' if ld[:10] > date.today().isoformat() else ''}{dm}"
    else:
        s_pol = MD
    nor = imf.get("NOR") or {}
    yr = str(date.today().year)
    s_imf = (f"Norge {yr}: {nf(nor.get(yr))} % · hentet {str(snap.get('generated', ''))[:10]}") if nor.get(yr) is not None else MD
    cp = [v.get("alle") or {} for v in (snap.get("chokepoints") or {}).values()]
    cp = [a for a in cp if a.get("last7") is not None]
    if cp:
        tot = sum(a["last7"] for a in cp)
        base = sum(a["last7"] / (1 + a["vs90"]) for a in cp if a.get("vs90") not in (None, -1))
        s_cp = f"{nf(tot, 0)} skip/dag i {len(cp)} sund · {pf(tot / base - 1, 0) if base else MD} mot 90-dagers normal"
    else:
        s_cp = MD
    tw = snap.get("taiwan_revenue") or {}
    tb = (tw.get("latest") or {}).get("basket")
    s_tw = f"{tw.get('month')}: {pf(tb)} å/å (AI/halvleder-kurv)" if tb is not None and tw.get("month") else MD
    ws = (snap.get("oil_nowcast") or {}).get("WCESTUS1") or {}
    s_oil = (f"råoljelagre {nf(ws.get('last'))} mill. fat, {pf(ws.get('dev_pct'))} mot 5-årssnitt (uke t.o.m. {ws.get('date')})"
             if ws.get("dev_pct") is not None else MD)
    T = lambda name, summ: f'{name} <span class="fold-sum">– {E(summ)}</span>'
    oil_body = strip_h2(X.oil_nowcast_html(snap))
    if oilh:
        oil_body += (f'<h3>Fysisk oljemarked (futures via Yahoo)</h3><table><tr><th>Mål</th><th>Siste</th><th>z (1 år)</th><th>Trend / kontrakter</th></tr>{oilh}</table>'
                     '<p class="mut">Pålitelighet: markedsdata – høy, men uoffisiell tilgang (yfinance).</p>')
    stat = ('<p class="mut">«Overraskelse (z)» = hvor uvanlig siste endring er sammenlignet med de 24 foregående endringene (z-score (median/MAD)). Ikke det samme som avvik fra analytikerforventning (konsensus er ikke fritt tilgjengelig).</p>'
            f'<table><tr><th>Serie</th><th>Kilde</th><th>Periode</th><th>Siste</th><th>Endring</th><th>Overr. (z)</th><th>Trend</th><th>Pålitelighet</th></tr>{rows}</table>')
    nser = len(mac.get("series", []))
    imf_body = ('<table><tr><th>Land</th>' + imf_head + '</tr>' + imf_rows + '</table><p class="mut">Pålitelighet: offisiell prognose – anslag, ikke fasit.</p>') if imf else ""
    dod_body = (f'<table><tr><th>Dag</th><th>Selskap</th><th>Beløp</th><th>Ticker</th><th>Kilde</th></tr>{dodh}</table><p class="mut">Pålitelighet: offisiell kunngjøring – høy. Ticker-kobling er automatisk (navnematch) og kan bomme.</p>') if dodh else ""
    nd = len(snap.get("dod_awards", []))
    rowsL = L.load_log()
    MK = lambda srcs: L.stale_mark(rowsL, srcs)
    futures = (f'<table><tr><th>Mål</th><th>Siste</th><th>z (1 år)</th><th>Trend / kontrakter</th></tr>{oilh}</table>'
               '<p class="mut">Pålitelighet: markedsdata – høy, men uoffisiell tilgang (yfinance).</p>') if oilh else ""
    MOVED.clear()
    MOVED["exp"] = [
        ("⚖️ Politikkvarsler", s_pol, strip_h2(X.policy_html(snap)), "politikk", ["Politikkvarsler (Federal Register / EU)"]),
        ("IMF WEO – BNP-vekst", s_imf, imf_body, "imf", ["Makro: IMF WEO (DataMapper)"]),
        ("Offisiell statistikk", f"{nser} serier" if nser else MD, stat, "stat", ["Makro: SSB", "Makro: Eurostat"]),
        ("Amerikanske forsvarskontrakter (DoD)", f"{nd} kunngjøringer" if nd else MD, dod_body, "dod", ["US DoD daily contracts (war.gov)"]),
    ]
    MOVED["tested"] = [
        ("🚢 Sundpassasjer", s_cp, strip_h2(X.chokepoints_html(snap)), "sund", ("mot tankrederier/Brent: ingen signifikante funn (alle p>0,1; 21–31 hendelser, 16 tester)", "https://github.com/Feelwet/signal-tool/blob/master/reports/natt/chokepoint.md")),
        ("🔌 Forsyningskjede-radar (Taiwan)", s_tw, strip_h2(X.taiwan_html(snap)), "taiwan", ("mot SMH/TSM/EWT: ingen pålitelig sammenheng (|t|≤1,1 fra 2020, n≈79)", "https://github.com/Feelwet/signal-tool/blob/master/reports/natt/taiwan.md")),
        ("🛢️ Oljelagre mot sesongnormal", s_oil, strip_h2(X.oil_nowcast_html(snap)), "olje", ("mot WTI/XLE: fortegnet skifter mellom periodene (t 3,1 før 2015, −1,5 fra 2015, n=608)", "https://github.com/Feelwet/signal-tool/blob/master/reports/natt/oil_stocks.md")),
    ]
    infl = mac.get("inflation") or {}
    nb = (infl.get("rates") or {}).get("NO") or {}
    nb_rate = "–" if nb.get("rate") is None else f'{nb["rate"]:.2f} %'.replace(".", ",")
    nb_sub = f'Styringsrente · {E(nb.get("date") or "")}'.strip(" ·")
    no_card = (infl.get("cards") or {}).get("NO") or []
    no_last = no_card[-1] if isinstance(no_card, list) and no_card else None
    no_val = no_last[1] if isinstance(no_last, (list, tuple)) and len(no_last) >= 2 else (no_card.get("value") if isinstance(no_card, dict) else None)
    no_per = no_last[0] if isinstance(no_last, (list, tuple)) and len(no_last) >= 2 else (no_card.get("period") if isinstance(no_card, dict) else None)
    no_inf = "–" if no_val is None else f'{float(no_val):.1f} %'.replace(".", ",")
    no_inf_sub = f'SSB KPI · {no_per or "–"}'
    eur_s = fx.get("EURNOK") or []
    usd_s = fx.get("USDNOK") or []
    fx_val = f'{float(eur_s[-1]):.3f}'.replace(".", ",") if eur_s else "–"
    fx_sub = f'EURNOK · USDNOK {f"{float(usd_s[-1]):.3f}".replace(".", ",") if usd_s else "–"}'
    cal = snap.get("calendar") or []
    td = str(snap.get("date") or date.today())
    fut_cal = [e for e in cal if str(e.get("date") or "") >= td]
    cb_cal = [e for e in fut_cal if "sentral" in str(e.get("kind", "")).lower() or any(k in str(e.get("source", "")) for k in ("FOMC", "ECB", "Norges Bank", "Fed"))]
    next_cb = cb_cal[0] if cb_cal else None
    cb_val = f'{next_cb["date"][8:10]}.{next_cb["date"][5:7]} · {str(next_cb.get("source") or "Sentralbank")[:14]}' if next_cb and len(str(next_cb.get("date") or "")) >= 10 else "–"
    cb_sub = str(next_cb.get("title") or "Ingen planlagt neste 45 d")[:48] if next_cb else "Ingen planlagt neste 45 d"
    cal_rows = "".join(f'<tr><td>{E(e["date"])}</td><td>{E(e.get("time") or "")}</td><td>{E(e.get("kind",""))}</td><td>{E(e["source"])}</td><td>{E(e["title"])}</td></tr>' for e in cal)
    cal_body = (L.stale_mark(rowsL, ["Fed FOMC calendar", "ECB meeting calendar", "Norges Bank meeting calendar", "Earnings calendar (yfinance)"])
                + '<p class="mut">Tider i norsk tid der kilden oppgir tid. «(estimert)» = beregnet fra fast publiseringsrytme, ikke offisiell kalender. Sentralbankmøter vises 45 dager frem, øvrige 14–21 dager.</p>'
                + CV.calendar_html(cal, f'<div class="card tw"><table><tr><th>Dato</th><th>Tid</th><th>Type</th><th>Kilde</th><th>Hendelse</th></tr>{cal_rows}</table></div>'))
    mk_css = """<style>
.mk-top{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 12px}
.mk-top h1{margin:0;font-size:24px;line-height:1.2}
.mk-tag{color:var(--mut);font-size:13px;margin:4px 0 0}
.mk-tabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px;border-bottom:1px solid var(--line);padding-bottom:10px}
.mk-tab{min-height:38px;padding:6px 14px;border-radius:999px;border:1px solid var(--line);background:rgba(15,21,36,.72);color:var(--ink);font:inherit;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.mk-tab.active{background:rgba(108,182,255,.16);border-color:var(--acc);color:var(--acc);font-weight:600}
.mk-tcnt{font-size:12px;padding:0 6px;border-radius:999px;background:rgba(148,163,184,.16);color:var(--ink)}
.mk-panel{display:none}.mk-panel.active{display:block}
.mk-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0 0 14px}
.mk-kpi{background:rgba(15,21,36,.72);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:3px;min-width:0}
.mk-kpi-l{font-size:12px;color:var(--mut)}.mk-kpi-v{font-size:19px;font-weight:700;line-height:1.25;font-variant-numeric:tabular-nums}.mk-kpi-s{font-size:12px;color:var(--mut);line-height:1.35}
#inflasjon .chip button{font-size:12px!important}
@media(max-width:768px){.mk-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.mk-tab,#inflasjon .chip button{min-height:44px!important;min-width:44px!important}}
</style>"""
    mk_js = """<script>(()=>{
function setMk(k){
  document.querySelectorAll('.mk-tab').forEach(b=>{const on=b.getAttribute('data-mktab')===k;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on));});
  document.querySelectorAll('.mk-panel').forEach(p=>p.classList.toggle('active',p.id==='mk-panel-'+k));
}
document.querySelectorAll('.mk-tab').forEach(b=>b.addEventListener('click',()=>setMk(b.getAttribute('data-mktab'))));
if(location.hash==='#kalender') setMk('kalender');
window.addEventListener('hashchange',()=>{if(location.hash==='#kalender') setMk('kalender'); else if(location.hash==='#makro') setMk('makro');});
})()</script>"""
    return (mk_css
            + '<div class="mk-top"><div><h1>Makro &amp; kalender</h1>'
            + '<p class="mk-tag">Inflasjon, styringsrenter og kommende makrodatoer · kildenes tall, ingen egne prognoser</p></div>'
            + _makro_meta(infl) + '</div>'
            + '<div class="mk-tabs" role="tablist" aria-label="Makro og kalender">'
            + '<button type="button" class="mk-tab active" role="tab" aria-selected="true" data-mktab="makro">Makro</button>'
            + f'<button type="button" class="mk-tab" role="tab" aria-selected="false" data-mktab="kalender">Kalender <span class="mk-tcnt">{len(fut_cal)}</span></button>'
            + '</div>'
            + '<div class="mk-panel active" id="mk-panel-makro">'
            + '<section class="mk-kpis" aria-label="Nøkkeltall makro">'
            + f'<div class="mk-kpi"><span class="mk-kpi-l">Norges Bank</span><span class="mk-kpi-v">{E(nb_rate)}</span><span class="mk-kpi-s">{nb_sub}</span></div>'
            + f'<div class="mk-kpi"><span class="mk-kpi-l">Norge inflasjon</span><span class="mk-kpi-v">{E(no_inf)}</span><span class="mk-kpi-s">{E(no_inf_sub)}</span></div>'
            + f'<div class="mk-kpi"><span class="mk-kpi-l">Valuta (Norges Bank)</span><span class="mk-kpi-v">{E(fx_val)}</span><span class="mk-kpi-s">{E(fx_sub)}</span></div>'
            + f'<div class="mk-kpi"><span class="mk-kpi-l">Neste sentralbank</span><span class="mk-kpi-v">{E(cb_val)}</span><span class="mk-kpi-s">{E(cb_sub)}</span></div>'
            + '</section>'
            + MK(["Inflasjon HICP (Eurostat)", "Inflasjon Norge KPI (SSB)", "Inflasjon UK (ONS D7G7)", "Inflasjon USA KPI-U (FRED CPIAUCSL)", "Inflasjon Sverige KPIF (SCB)"])
            + f'<div id="inflasjon">{INF.html_block(mac.get("inflation"), snap.get("calendar"))}</div>'
            + f'<div class="card"><h2 style="margin-top:0">Norges Bank{MK(["Norges Bank"])}</h2>{fxh}<ul class="ev">{press}</ul></div>'
            + fold(T("Fysisk oljemarked (futures)", f"{len(oil)} mål") + MK(["Oil spreads & curves (yfinance futures)"]), futures, open_=False, hid="futures")
            + (fold(T("Nylig oppdatert hos Eurostat", f"{len(mac.get('eurostat_updates', []))} oppdateringer"), f'<ul class="ev">{eu}</ul>', open_=False, hid="eurostat") if eu else "")
            + '<p class="mut">Flyttet til <a href="metode.html#eksperimentelt">Metode</a>: politikkvarsler, IMF, offisiell statistikk, DoD-kontrakter (eksperimentelt) og sundpassasjer, Taiwan-radar, oljelagre (testet, ingen effekt).</p>'
            + '</div>'
            + f'<div class="mk-panel" id="mk-panel-kalender">{cal_body}</div>'
            + mk_js)


MOVED: dict = {}
EXTRA_EXP: list = []
SEARCH: dict = {}

def kalender_page(snap):
    rows = "".join(f'<tr><td>{E(e["date"])}</td><td>{E(e.get("time") or "")}</td><td>{E(e.get("kind",""))}</td><td>{E(e["source"])}</td><td>{E(e["title"])}</td></tr>' for e in snap.get("calendar", []))
    cal = snap.get("calendar", [])
    td = str(snap.get("date") or date.today())
    fut = [e for e in cal if str(e.get("date")) >= td]
    return L.stale_mark(L.load_log(), ["Fed FOMC calendar", "ECB meeting calendar", "Norges Bank meeting calendar", "Earnings calendar (yfinance)"]) + L.head("Kalender", "Kommende sentralbankmøter, resultater og makrotall i én månedsvisning.",
                  [(str(len(fut)), "Kommende", "hendelser", "#"), (str(sum(1 for e in fut if "sentral" in str(e.get("kind","")).lower() or "FOMC" in str(e.get("source","")) or "ECB" in str(e.get("source","")) or "Norges Bank" in str(e.get("source","")))), "Sentralbank", "kommende", "#"), ((fut[0]["date"] if fut else "–"), "Neste", "dato", "#")]) + f"""<p class="mut">Tider i norsk tid der kilden oppgir tid. «(estimert)» = beregnet fra fast publiseringsrytme, ikke offisiell kalender. Sentralbankmøter vises 45 dager frem, øvrige 14–21 dager.</p>
""" + CV.calendar_html(snap.get("calendar", []), f'<div class="card tw"><table><tr><th>Dato</th><th>Tid</th><th>Type</th><th>Kilde</th><th>Hendelse</th></tr>{rows}</table></div>')


def oslo_page(snap):
    con = "".join(f'<tr><td class="nw">{E(r["published"][:10])}</td><td><b>{E(r["issuer"])}</b></td><td><a href="{E(r["url"])}">{E(r["title"])}</a></td></tr>' for r in snap.get("newsweb_contracts", [])[:40])
    ins = "".join(f'<tr><td class="nw">{E(r["published"][:10])}</td><td><b>{E(r["issuer"])}</b></td><td><a href="{E(r["url"])}">{E(r["title"])}</a></td></tr>' for r in snap.get("newsweb_insider", [])[:40])
    sh = "".join(f'<tr><td>{E(r["issuer"])}</td><td>{E(r["ticker"] or "")}</td><td>{r["short_pct"]:.2f}%</td><td>{r["chg_7d"]:+.2f}</td><td>{r["chg_30d"]:+.2f}</td><td class="mut">{E(r["top_holders"])}</td></tr>' for r in snap.get("shorts", []))
    nc, ni, ns = len(snap.get("newsweb_contracts", [])), len(snap.get("newsweb_insider", [])), len(snap.get("short_positions", []) or [])
    rowsL = L.load_log()
    ins_x = X.oslo_insider_html(snap)
    mx = re.match(r'\s*<div class="card tw" id="innside"><h2 style="margin-top:0">(.*?)</h2>(.*)</div>\s*$', ins_x or "", re.S)
    nx = max(0, (ins_x or "").count("<tr") - 1)
    T = lambda name, summ: f'{name} <span class="fold-sum">– {E(summ)}</span>'
    raw = lambda t, n, extra="": T(t, f"{n} rader") + " " + L.RAW() + extra
    _ld = lambda rs: max((str(r.get("published") or "")[:10] for r in rs), default="") or None
    lc, li = _ld(snap.get("newsweb_contracts", [])), _ld(snap.get("newsweb_insider", []))
    raw = lambda t, n, extra="", src="": T(t, f"{n} rader") + " " + L.RAW() + extra + src
    return (L.head("Oslo", "Rådata fra Oslo Børs: kontraktsmeldinger, innsidehandel og short – ikke filtrert eller testet som signal.",
                  [(str(nc), "Kontraktsmeldinger", "14 dager", "#kontrakter"), (str(ni), "Innsidemeldinger", "14 dager", "#innside-meld"), ("Rådata", "Status", "ikke signal", "#")],
                  meta=UX2.meta("Oslo Børs Newsweb, Finanstilsynet", max([x for x in (lc, li) if x], default=None)),
                  visible="Ikke filtrert eller testet som signal.")
            + Q.source_note(snap, "Oslo Børs Newsweb", "Finanstilsynet short register")
            + fold(raw("Kontrakts- og ordremeldinger (Newsweb, 14 dager)", min(nc, 40), L.stale_mark(rowsL, ["Oslo Børs Newsweb"]), UX2.csrc("Newsweb", lc) if lc else ""), f'<table><tr><th>Dato</th><th>Selskap</th><th>Melding</th></tr>{con}</table>', open_=False, hid="kontrakter")
            + (fold(raw(mx.group(1), nx), mx.group(2), open_=False, hid="innside") if mx else ins_x)
            + fold(raw("Meldepliktige handler – primærinnsidere (14 dager)", min(ni, 40), "", UX2.csrc("Newsweb", li) if li else ""), f'<p class="mut">Tittelen sier ikke alltid om det er kjøp eller salg – åpne meldingen.</p><table><tr><th>Dato</th><th>Selskap</th><th>Melding</th></tr>{ins}</table>', open_=False, hid="innside-meld")
            + fold(raw("Shortposisjoner (Finanstilsynet) – største endringer", len(snap.get("shorts", [])), L.stale_mark(rowsL, ["Finanstilsynet short register"])), f'<p class="mut">Netto shortposisjoner ≥ 0,5 % offentliggjøres. Økende short = noen profesjonelle vedder på fall.</p><table><tr><th>Selskap</th><th>Ticker</th><th>Short</th><th>Endr. 7d (pp)</th><th>Endr. 30d</th><th>Største aktører</th></tr>{sh}</table>', open_=False, hid="short"))


LEARN = ("Hvordan vi lærer: Hver kveld logger vi hvordan aksjene på lista går mot indeksen på samme børs, regnet fra dagen de kom inn. "
         "Vi ser aldri på én aksje alene. Vi samler resultatene per regel og signaltype, og vi konkluderer først når en gruppe har minst 30 "
         "avsluttede perioder på 60 handelsdager. En regel endres bare når en forhåndsregistrert test består. Foreløpig har vi for lite data "
         "til å si noe om hvor godt signalene treffer.")


def _learn_html():
    from .learnloop import completed_periods
    try:
        x, y = completed_periods()
    except Exception:
        return ""
    return (f'<div class="card" id="laering"><h2 style="margin-top:0">Slik lærer vi av resultatene</h2><p style="font-size:14px">{E(LEARN)}</p>'
            f'<p class="mut" style="font-size:12px;margin:0">Avsluttede 60-dagersperioder: {x} totalt. Største gruppe: {y} av 30 som trengs for å konkludere.</p></div>')


def metode_page(snap):
    st = snap.get("status") or {}
    rowsL = L.load_log()
    stt = {k: X.source_state(v) for k, v in st.items()}
    ok = sum(1 for v in stt.values() if v == "ok"); n = sum(1 for v in stt.values() if v != "skip")
    fails = [k for k, v in stt.items() if v == "fail"]
    part = [k for k, v in st.items() if stt[k] == "ok" and isinstance(v, str) and ("->" in v or "fallback" in v.lower() or "delvis" in v.lower())]
    T = lambda name, summ: f'{name} <span class="fold-sum">– {E(summ)}</span>'
    li = lambda ks: "".join(f'<li><b>{E(k)}</b>: <span class="mut">{E(str(st[k])[:160])}</span></li>' for k in ks)
    src = (f'<p>Kilder OK {ok}/{n} i siste kjøring. «Delvis OK» telles som OK.</p>'
           + (f'<h3>Feilet</h3><ul class="ev">{li(fails)}</ul>' if fails else "")
           + (f'<h3>Delvis OK (reservekilde brukt)</h3><ul class="ev">{li(part)}</ul>' if part else "")
           + '<p class="mut">Regel: 3 netter på rad med feil gir «⏱ Utdatert» på seksjonen; 14 dager uten ferske data flytter den til Eksperimentelt (logs/source_status.jsonl).</p>')
    tested = MOVED.get("tested", [])
    tested_h = "".join(f'<details class="vis-alle"><summary><b>{E(nm)}</b> – {E(res[0])} · <a href="{E(res[1])}">rapport</a> <span class="mut">(siste: {E(sm)})</span></summary>{body or "<p class=mut>Mangler data</p>"}</details>' for nm, sm, body, _, res in tested)
    exp = list(EXTRA_EXP) + list(MOVED.get("exp", []))
    exp_h = "".join(fold(T(nm, sm) + L.stale_mark(rowsL, srcs), body or '<p class="mut">Mangler data</p>', open_=False, hid=hid) for nm, sm, body, hid, srcs in exp)
    kb = kilder_page(snap)
    m = re.search(r'<div class="card tw"><h2 style="margin-top:0">Kildestatus ved siste kjøring</h2>.*?</div>', kb, re.S)
    if m:  # én plass for kildetabellen: under Kildestatus
        kb = kb.replace(m.group(0), ""); src += m.group(0)
    hon = X.honesty_html(extra=Q.section("Datakvalitet", Q.dq_line, snap, snap=snap))
    return (L.head("Metode", "Hvordan signalene lages, hva som er testet, kildestatus og hva som fortsatt er eksperimentelt.",
                   [(f"{ok}/{n}", "Kilder OK", "siste kjøring", "#kilder"), (str(len(tested)), "Testet, ingen effekt", "fjernet fra Makro", "#testet"), (str(len(exp)), "Eksperimentelt", "ikke testet", "#eksperimentelt")])
            + _learn_html()
            + fold(T("Evidens per signaltype", "status, n og dato fra AnalBots oversikt"), ES.table_html(), open_=False, hid="evidens")
            + fold(T("Ærlig status", "hva verktøyet kan og ikke kan"), hon, open_=False, hid="status")
            + fold(T("Porteføljeregler og markedsregime", "regler for posisjoner"), X.portfolio_rules_html() + Q.section("Markedsregime", X.regime_html, snap, snap=snap), open_=False, hid="regler")
            + fold(T("Treffrate", "fremoverlogg, Følg og Kjøp"), L.watch_text(snap.get("track_record")), open_=False, hid="treffrate")
            + fold(T("Kildestatus", f"Kilder OK {ok}/{n} · {len(fails)} feilet · {len(part)} delvis"), src, open_=False, hid="kilder")
            + fold(T("Rapporter, backtester og kildeliste", "metode, overtilpasning, basisrater, rapporter"), kb, open_=False, hid="rapporter")
            + fold(T("Testet, ingen effekt", ", ".join(t[0].split(" ", 1)[-1] for t in tested) or "–"), tested_h, open_=False, hid="testet")
            + '<h2 id="eksperimentelt">Eksperimentelt ' + L.xbadge("Eksperimentelt · ikke testet") + '</h2>'
            + '<p class="mut">Temascore logges hver natt i logs/theme_score.csv. Primærmål: snitt sluttkurs for temaets kandidat-tickere (mean_close_candidates); enkeltticker (info_ticker) er kun informasjon. Treffrate måles ved n ≥ 100.</p>' + exp_h)


def kilder_page(snap):
    st = "".join(f'<tr><td>{E(k)}</td><td class="{"ok" if str(v).startswith("ok") else "fail" if "FAIL" in str(v) else "mut"}">{E(v)}</td></tr>' for k, v in snap["status"].items())
    bt = REPORTS / "backtest.md"
    bt_html = ""
    if bt.exists():
        txt = bt.read_text()
        bt_html = '<div class="card"><h2 style="margin-top:0">Historisk validering (backtest)</h2><pre style="white-space:pre-wrap;font-size:.85rem">' + E(txt) + "</pre></div>"
    cb = REPORTS / "backtest_categories.md"
    if cb.exists():
        bt_html += '<div class="card"><h2 style="margin-top:0">Historisk sjekk av Kjøp-reglene</h2><pre style="white-space:pre-wrap;font-size:.85rem">' + E(cb.read_text()) + "</pre></div>"
    bn = REPORTS / "backtest_natt.md"
    if bn.exists():
        bt_html = ('<div class="card" id="natt"><h2 style="margin-top:0">Nattens tester (2026-09-28): hva leder faktisk kursene?</h2>'
                   '<pre style="white-space:pre-wrap;font-size:.8rem">' + E(bn.read_text()) + "</pre></div>") + bt_html
    return f"""<h1>Kilder og metode</h1><div class="warnbox">{DISCLAIMER}</div>
{X.honesty_html()}
{Q.section("Datakvalitet", Q.dq_html, snap, snap=snap)}
{Q.section("Kontroll mot overtilpasning", Q.kontroll_html, snap, snap=snap)}
{categories_method_html()}
{X.dropped_html()}
<div class="card"><h2 style="margin-top:0">Slik fungerer det</h2><ol>
<li><b>Innsamling</b> fra gratis, offentlige kilder (ingen betalte tjenester, ingen API-nøkler).</li>
<li><b>Temakart:</b> 10 geopolitiske temaer koblet til sektorer, råvarer og eksempel-tickere (USA og Oslo Børs), med skriftlig begrunnelse.</li>
<li><b>Avviksdeteksjon:</b> for hvert tema og hver ticker sammenlignes siste periode med egen historikk (z-score (median/MAD) = (siste − median) / (1,4826 × MAD)).</li>
<li><b>Temascore 0–5</b> = vektet snitt av positive, avkortede komponentscorer: GDELT-hendelser, nyhetsvolum, tone, RSS, Google-søk, SEC 8-K, prediksjonsmarkeder, kurs/volum, OFAC.</li>
<li><b>Ticker-poeng</b> = sum av enkle, dokumenterte poeng (innsidekjøp-klynger, kongresskjøp, kontraktsmeldinger, uvanlig volum/kurs, tema-oppmerksomhet).</li>
<li><b>Beslutningsgrunnlag per ticker</b> (Yahoo via yfinance): hva som allerede er priset inn (avkastning mot indeks og sektor-ETF, avstand til 52-ukers topp),
verdsettelse (P/E, EV/EBITDA, P/B, utbytte, analytikersnitt der det er gratis), risiko (volatilitet, største fall, beta, ATR, likviditet, short, neste rapport)
og ugyldiggjøringsnivå (50-dagers snitt og 2×ATR under kurs).</li>
<li><b>Scenarioer per tema</b> (bull/base/bear) med levende nøkkelindikatorer: kurs, sundpassasjer (IMF PortWatch), oljelagre mot 5-årssnitt (EIA),
Taiwans månedsomsetning (MOPS), politikkdokumenter (Federal Register/EU) og prediksjonsmarked.</li>
<li><b>Testbar tese</b> per ticker (hvorfor den kan stige, hva som bekrefter og hva som avkrefter – med konkrete nivåer), <b>historisk treffrate</b>
for hvert signal fra våre egne tester, og en <b>eksempelplan</b> for Kjøp/Hold: inngangssone, stopp (strengeste av 50-dagers snitt og 2×ATR),
første mål (2:1) og størrelse ved 1 % risiko per handel (maks 5 %, halvert ved høy volatilitet, lav likviditet eller svakt markedsregime). Eksempelberegning – ikke råd.</li>
<li><b>Markedsregime</b>: S&amp;P 500 og OSEBX mot 10-måneders snitt og 1-måneds volatilitet – brukes bare til å halvere nye posisjoner, ikke som salgssignal.</li>
<li><b>«Hva bør jeg se på i dag?»</b> og <b>«Nytt siden i går»</b>: automatisk prioritering og sammenligning med forrige lagrede kjøring; 🔔 = varsel.</li></ol>
<h3>Viktige forbehold</h3><ul>
<li>Ingen språkmodell – nøkkelord kan gi feiltreff (f.eks. «strait» eller «war» i andre sammenhenger).</li>
<li>Oppmerksomhet er ikke det samme som avkastning; mye kan allerede være priset inn.</li>
<li>RSS- og Reddit-baseline bygges opp over tid; de første dagene er disse komponentene svake.</li>
<li>Innsidedata (Form 4) kommer inntil 2 virkedager etter handel; kongresshandler inntil 45 dager.</li>
<li>Pålitelighet: offisiell statistikk (høy, men revideres) &gt; markedsdata (høy) &gt; nyheter (middels) &gt; sosiale medier (lav).</li></ul></div>
{bt_html}
<div class="card tw"><h2 style="margin-top:0">Kildestatus ved siste kjøring</h2><table><tr><th>Kilde</th><th>Status</th></tr>{st}</table>
<p class="mut">Full dokumentasjon av kildene: research/sources.md i prosjektet.</p></div>"""
