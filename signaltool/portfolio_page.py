"""portefolje.html – «Signal-boka» (UxBot-spec). Ingen avkastningstall før 30 lukkede handler; ingen graf ennå."""
from __future__ import annotations

from html import escape as E

import numpy as np

from . import names as NM
from . import portfolio as P
from .portfolio_rules import RULES, RULES_VERSION
from .testbooks_page import result_rules

RULES_LOCKED = "25.10.2026"
# AnalBots tekst, ordrett (25.10.2026)
RULES_TEXT = [
    "Kontoen kjøper bare tickere i kategorien Kjøp, til sluttkurs dagen etter signalet. Hold og Følg blir aldri kjøpt.",
    "Hver posisjon er 5 % av kontoverdien når den kjøpes, og kontoen har maks 20 posisjoner. Det kjøpes ikke mer i en posisjon den allerede har. Kontanter gir 0 % rente.",
    "Den selger etter 60 handelsdager, ved rødt flagg, eller når kategorien faller til Følg eller lavere. Den bruker ikke kursmål eller stopp-loss.",
    "Hver handel koster 0,2 % hver vei, og 0,5 % for lite omsatte aksjer. Amerikanske aksjer regnes om til NOK med dagskurs, og valutaeffekten vises for seg.",
    "Avkastningen sammenlignes med en blanding av OSEBX og S&P 500, vektet slik porteføljen faktisk er fordelt.",
    *result_rules(),   # AnalBot 22.12 (CLEAR): sporing kontra vurdering
    "Handler kan ikke endres i etterkant. Endres reglene, blir det en ny versjon og en ny konto.",
]
RULES_FOOT = "Fiktive penger. Ikke investeringsråd."

CSS = """
.pf-h1{margin:0 0 2px;font-size:22px}.pf-h1 a{color:var(--acc)}.pf-sub{margin:0 0 10px;font-size:13px}
.pf-status{margin:0 0 10px}.pf-bar{height:8px;border-radius:4px;background:#21262d;overflow:hidden;margin-top:8px}.pf-bar i{display:block;height:100%;background:var(--acc)}
.pf-k3{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:0 0 12px}.pf-k3 .card{margin:0;padding:10px}.pf-k3 b{display:block;font-size:20px}.pf-k3 span{font-size:12px;color:var(--mut)}
.pf-cards{display:block}
@media(max-width:599px){.pf-k3 b{font-size:16px}.pf-k3 .card{padding:8px}}
"""


def _nok(x):
    return f"{x:,.0f}".replace(",", " ") + " kr"


def _px(x):
    return "–" if x is None else f"{x:,.2f}".replace(",", " ").replace(".", ",")


def signal_card(t: str, p: dict, e: dict, day: int, fl: str, trades: list, show_ret: bool) -> str:
    """UxBot 01.11: ett kort per signal. Topp: ticker + signaltype + dato. Felt: innpris, siste kurs, avkastning (3 kolonner).
    AnalBot 25.10: avkastning vises først fra 30 lukkede handler – til da «–» med synlig forklaring. «kort periode» under 5 dager."""
    from .ux2 import dm
    buy = [r for r in trades if r.get("event") == "fill" and r.get("side") == "buy" and r.get("ticker") == t]
    typ = (buy[-1].get("reason") or "").split(";")[0] if buy else ""
    st = e.get("stats") or {}
    last = st.get("close")
    nm = NM.name(t, e.get("name")) or ""
    if show_ret and last is not None and p.get("price"):
        v = round((last / p["price"] - 1) * 100, 1)
        cls = "rup" if v > 0 else "rdn" if v < 0 else "r0"
        ret = f'<span class="v rv {cls}">{("+" if v > 0 else "") + f"{v:.1f}".replace(".", ",").replace("-", "\u2212")}\u00a0%</span>'
        ret += '<span class="s">kort periode</span>' if day < 5 else ""
    else:
        ret = f'<span class="v">–</span><span class="s">vises fra {RULES["min_closed_for_returns"]} lukkede handler</span>'
    return (f'<div class="pfs pf-card"><div class="pfs-h"><b><a href="ticker/{E(t.replace(".", "_"))}.html">{E(t)}</a></b>'
            f'<span class="t">{E(typ or nm)}</span><span class="d">{E(dm(p.get("date")))}</span></div>'
            f'<div class="pfs-k"><div><span class="l">Innpris</span><span class="v">{_px(p.get("price"))}</span><span class="s">dag {day} av {RULES["hold_trading_days"]}</span></div>'
            f'<div><span class="l">Siste kurs</span><span class="v">{_px(last)}</span><span class="s">{E(dm(st.get("last_date")))}</span></div>'
            f'<div><span class="l">Avkastning</span>{ret}</div></div>'
            f'<p class="mut" style="margin:6px 0 0;font-size:12px">Flagg: {E(fl)}</p></div>')


def html(snap: dict, trades_path=P.TRADES, nav_path=P.NAV) -> str:
    trades = P._read(trades_path)
    navs = P._read(nav_path)
    s = P.state(trades)
    by = {e["ticker"]: e for e in snap.get("tickers", [])}
    n_closed, need = len(s["closed"]), RULES["min_closed_for_returns"]
    last = P.last_complete(navs)
    nav = P._f(last["nav"]) if last else RULES["start_nok"]
    cash = s["cash"]
    status = ("0 handler: ingen tickere har oppfylt Kjøp-reglene ennå" if not trades
              else (f"For få handler (n={n_closed})" if n_closed < need else f"{n_closed} lukkede handler"))
    w = min(100, n_closed / need * 100)
    from .site_intro import html as intro_html
    _intro_block = intro_html("Signal-boka")
    top = ('<h2 class="pf-h1">Signal-boka · hovedbok</h2>'
           '<p class="pf-sub mut">Fiktive penger · ikke investeringsråd · <a href="#regler">Regler ›</a></p>'
           f'<div class="card pf-status">' + (f'<p class="mut pf-empty" style="margin:0;font-size:12px;line-height:20px;color:#8b949e">For få handler (n=0). Vurdering krever minst 30 lukkede handler.</p>' if not n_closed else '') + (f'<b>{E(status)}</b>' if trades else '') + f'<div class="pf-bar" role="progressbar" aria-valuemin="0" aria-valuemax="{need}" aria-valuenow="{n_closed}"><i style="width:{w:.0f}%"></i></div></div>'
           f'<div class="pf-k3"><div class="card"><span>Kontoverdi</span><b>{_nok(nav)}</b></div>'
           f'<div class="card"><span>Kontanter</span><b>{cash / nav * 100 if nav else 100:.0f} %</b></div>'
           f'<div class="card"><span>Åpne posisjoner</span><b>{len(s["open"])} av {RULES["max_positions"]}</b></div></div>')
    rows, cards = [], []
    for t, p in s["open"].items():
        e = by.get(t) or {}
        pdt = (e.get("stats") or {}).get("last_date")
        day = int(np.busday_count(p["date"], pdt)) if pdt and p["date"] else 0
        fl = "; ".join(str(v) for v in (e.get("cat_flags") or {}).values()) or "–"
        nm = NM.name(t, e.get("name")) or ""
        rows.append(f'<tr><td><a href="ticker/{E(t.replace(".", "_"))}.html">{E(t)}</a></td><td>{E(nm)}</td><td>{E(p["date"])}</td><td>{_px(p["price"])}</td><td>dag {day} av {RULES["hold_trading_days"]}</td><td>{E(fl)}</td></tr>')
        cards.append(signal_card(t, p, e, day, fl, trades, n_closed >= need))
    pos = ('<div class="card"><h2 style="margin-top:0">Åpne posisjoner</h2>' +
           (f'<div class="pf-cards">{"".join(cards)}</div>'
            if rows else '<p class="mut">Ingen åpne posisjoner.</p>') + "</div>")
    fills = [r for r in trades if r["event"] == "fill"]
    lg = "".join(f'<tr><td>{E(r["price_date"])}</td><td>{"Kjøp" if r["side"] == "buy" else "Salg"}</td><td>{E(r["ticker"])}</td><td>{_px(P._f(r["price"]))}</td>'
                 f'<td>{_nok(P._f(r["cost_nok"]) or 0)}</td><td>{E(r["reason"].split(";")[0])}</td></tr>' for r in reversed(fills))
    pend = [r for r in s["pending"].values()]
    pl = "".join(f'<li>{E(r["signal_date"])}: {"kjøp" if r["side"] == "buy" else "salg"} {E(r["ticker"])} ({E(r["reason"].split(";")[0])}) – fylles til neste sluttkurs</li>' for r in pend)
    logh = ('<div class="card"><h2 style="margin-top:0">Handelslogg</h2>' + (f'<ul class="ev">{pl}</ul>' if pl else "") +
            (f'<div class="tw"><table><tr><th>Dato</th><th>Kjøp/salg</th><th>Ticker</th><th>Kurs</th><th>Kostnad</th><th>Regel</th></tr>{lg}</table></div>' if lg
             else '<p class="mut">Ingen gjennomførte handler ennå.</p>') + "</div>")
    from .testbooks_page import NO_PRICE_RULE   # AnalBot 02.11: ordrett, lagt til under de låste punktene (de er uendret)
    rules = (f'<details class="fold" id="regler"><summary><h2>Regler (låst {RULES_LOCKED})</h2></summary><div class="fold-body">{_intro_block}<ol>'
             + "".join(f"<li>{E(x)}</li>" for x in RULES_TEXT + [NO_PRICE_RULE])
             + f'</ol><p class="mut">{E(RULES_FOOT)} Teknisk ID: <code>{RULES_VERSION}</code></p></div></details>')
    from . import gs_index   # egen seksjon øverst; tom streng til >= 60 handelsdager (UxBot/AnalBot 26.10)
    from . import testbooks_page as TB   # bruker 02.11: testporteføljer + GS-indeksen med egne regelbokser (utkast til AnalBots veto)
    return f"<style>{CSS}</style>" + gs_index.section_html() + top + pos + TB.section_html(snap=snap) + logh + rules + TB.rules_html()
