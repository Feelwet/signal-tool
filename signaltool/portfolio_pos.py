"""GSbot 14.12 (UxBot/AnalBot): «Posisjoner og handler» under tabellen på portefolje.html.
Bare eksisterende logger: trades (event=fill), NAV-rader, lukkekurser, Norges Banks USDNOK og logs/portfolio_fill_rettelser.csv.
Mangler noe, står «–». Invarianten Σ(posisjoner) + kontanter = NAV (±1 kr) feiler bygget (ingen deploy) hvis den brytes."""
from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path

from . import portfolio as P
from .graf0612 import LOGS, PF_START, PF_BOOKS, _dm, _f, pct_signed

E = lambda x: html.escape("" if x is None else str(x))
BOOKS = (("hoy_risiko_v1", "Høy risiko"), ("kontroll_tilfeldig_v1", "Kontroll"))
TOL_KR = 1.0
LAST_N = 20
FIELD_NO = {"fx": "fx", "shares": "antall", "nok_value": "beløp", "cost_nok": "kostnad", "pnl_nok": "resultat",
            "fx_effect_nok": "valutaeffekt", "price_date": "kursdato", "price": "kurs"}
RES_HDR = "(kr, inkl. kostnader)"


class PosInvariantError(RuntimeError):
    """Σ(posisjoner) + kontanter ≠ NAV (> 1 kr) – bygget skal feile."""


def nbsp_int(v) -> str:
    return "–" if v is None else f"{v:,.0f}".replace(",", "\u00a0").replace("-", "\u2212")


def num(v, d=2) -> str:
    """Antall/kurs: heltall uten desimaler, ellers d desimaler (nb-format)."""
    if v is None:
        return "–"
    if abs(v - round(v)) < 5e-7:
        return f"{round(v):,}".replace(",", "\u00a0")
    return f"{v:,.{d}f}".replace(",", "\u00a0").replace(".", ",")


def px(v) -> str:
    if v is None:
        return "–"
    return num(v, 4 if abs(v) < 1 else 2)


def _read(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="") as f:
        return list(csv.DictReader(f))


def corrections(logs: Path, key: str) -> dict[str, list[dict]]:
    """order_id -> rettelser (felt, gammel, ny, dato, grunn) for handelsloggen til boka (portfolio_fill_rettelser.csv)."""
    fn = f"portfolio_{key}_trades.csv"
    out: dict[str, list[dict]] = {}
    for r in _read(logs / "portfolio_fill_rettelser.csv"):
        if r.get("file") == fn and r.get("book") == key and r.get("key"):
            out.setdefault(r["key"], []).append({"felt": r.get("field", ""), "old": r.get("old", ""), "new": r.get("new", ""),
                                                 "dato": r.get("date", ""), "grunn": r.get("reason", "")})
    return out


def _chips(r: dict) -> list[tuple]:
    """Bare loggfeltene: kjøp = signal_types + category (egne brikker), salg = reason (utgangsårsak). Ingenting fylles ut i ettertid.
    Kjøp uten signal_types: (None, «type ikke logget») vises som «–»."""
    if r.get("side") == "sell":
        return [(r["reason"], "")] if r.get("reason") else []
    st = [x.strip() for x in re.split(r"[;,|]", r.get("signal_types") or "") if x.strip()]
    ch = [(x, "") for x in st] if st else [(None, "type ikke logget")]
    if r.get("category"):
        ch.append((r["category"], ""))
    return ch


def book_data(key: str, logs: Path, start: str, end: str, closes: dict, fxmap: dict, daily_fx: bool) -> dict | None:
    """None når loggen ikke har fyllinger å bygge posisjoner av (stub-logger i tester)."""
    tpath = logs / f"portfolio_{key}_trades.csv"
    trades = _read(tpath)
    if not any(r.get("event") == "fill" and r.get("ticker") and _f(r.get("shares")) for r in trades):
        return None
    corr = P.load_corrections(logs / "portfolio_corrections.csv")
    nav = next((r for r in _read(logs / f"portfolio_{key}_nav.csv") if r.get("date") == end and _f(r.get("nav")) is not None), None)
    if nav is None:
        return None
    nav_kr = _f(nav["nav"])
    fills = P.fills_to(trades, end, start)
    st = P.state(fills, corr)
    _n, mpos, missing = P.mark_on(st, closes, end, _f(nav.get("usdnok")), fxmap=fxmap, strict_fx=daily_fx)
    if missing:
        raise PosInvariantError(f"{key} {end}: kurs/FX mangler for åpne posisjoner {missing} – kan ikke verifisere Σ+kontanter = NAV")
    by = {m["ticker"]: m for m in mpos}
    positions = []
    for t, p in st["open"].items():
        m = by[t]
        base = p["nok_cost"]
        positions.append({"ticker": t, "shares": p["shares"], "buy_date": p["date"], "buy_price": p["price"], "currency": p.get("currency") or "NOK",
                          "close": m["close"], "fx": m["fx"], "value": m["nok"], "nok_cost": base,
                          "pct": (100 * (m["nok"] / base - 1)) if base else None, "andel": 100 * m["nok"] / nav_kr})
    positions.sort(key=lambda x: -x["value"])
    # handelshistorikk: bare event=fill (fylldato = price_date og kurs), sluttkursdato ≤ siste komplette NAV-dato
    rett = corrections(logs, key)
    opn, rows = {}, []
    for i, r in enumerate(fills):
        k = corr.get((r.get("rules_version"), r.get("order_id"), r.get("event"))) if corr else None
        if k:
            r = {**r, **{f: str(v) for f, v in k.items()}}
        v, c = _f(r.get("nok_value")), _f(r.get("cost_nok"))
        row = {"i": i, "date": r["price_date"], "side": r["side"], "ticker": r["ticker"], "shares": _f(r.get("shares")), "price": _f(r.get("price")),
               "currency": r.get("currency") or "NOK", "amount": v, "cost": c, "pnl": None, "pct": None, "chips": _chips(r),
               "order_id": r.get("order_id"), "rett": rett.get(r.get("order_id"), [])}
        if r["side"] == "buy":
            opn[r["ticker"]] = (v or 0) + (c or 0)
        else:
            base = opn.pop(r["ticker"], None)
            row["pnl"] = _f(r.get("pnl_nok"))
            if row["pnl"] is not None and base:
                row["pct"] = 100 * row["pnl"] / base
        rows.append(row)
    rows.sort(key=lambda x: (x["date"], x["order_id"] or "", x["i"]), reverse=True)
    sum_pos = sum(p["value"] for p in positions)
    diff = sum_pos + st["cash"] - nav_kr
    return {"key": key, "end": end, "nav": nav_kr, "cash": st["cash"], "cash_nav_rad": _f(nav.get("cash")), "sum_pos": sum_pos, "diff": diff,
            "positions": positions, "trades": rows, "n_rett": sum(1 for x in rows if x["rett"]),
            "n_fills_etter_end": sum(1 for r in trades if r.get("event") == "fill" and (r.get("price_date") or "") > end)}


def build_data(pd_: dict, logs: Path = LOGS, start: str = PF_START) -> dict:
    """pd_ = graf0612.portfolio_data(). Kaster PosInvariantError ved brudd."""
    from . import graf0612 as G
    end = pd_.get("sluttkurs_per")
    out = {"end": end, "books": {}}
    if not end:
        return out
    closes, fxmap = G._closes_px(logs), G._usdnok_on(logs)
    daily_fx = bool(P.fx_rates(logs))
    for key, _ in BOOKS:
        d = book_data(key, logs, start, end, closes, fxmap, daily_fx)
        if d is not None:
            out["books"][key] = d
    check(out)
    return out


def check(data: dict) -> None:
    bad = [f"{k} {d['end']}: Σ posisjoner {d['sum_pos']:.2f} + kontanter {d['cash']:.2f} − NAV {d['nav']:.2f} = {d['diff']:+.2f} kr"
           for k, d in data["books"].items() if abs(d["diff"]) > TOL_KR]
    if bad:
        raise PosInvariantError("Porteføljeinvariant brutt (> 1 kr): " + "; ".join(bad))


# ------------------------------------------------------------------ HTML
def _pct(v) -> str:
    t, c = pct_signed(v)
    return f'<span class="{c}">{t}</span>'


def _link(t: str, pages) -> str | None:
    s = re.sub(r"[^A-Za-z0-9_-]", "_", t)
    return f"ticker/{s}.html" if (pages is None or s in pages) else None


def _rett_chip(rett: list[dict]) -> str:
    if not rett:
        return ""
    d = max(x["dato"] for x in rett)
    tip = "; ".join(f'{FIELD_NO.get(x["felt"], x["felt"])}: {x["old"]} → {x["new"]}' for x in rett)
    why = rett[0]["grunn"]
    return f'<span class="pp-chip pp-rett" title="{E(tip)} · {E(why)}">rettet {_dm(d)}</span>'


def _chip(txt, title="") -> str:
    if txt is None:
        return f'<span class="pf6-z" title="{E(title)}">–</span>'
    return f'<span class="pp-chip">{E(txt)}</span>'


def _chips_html(chips: list) -> str:
    """Egne brikker skilt med « · »: «ose_contract · watch»."""
    if not chips:
        return '<span class="pf6-z" title="grunn ikke logget">–</span>'
    return '<span class="pp-sep"> · </span>'.join(_chip(*c) if isinstance(c, tuple) else _chip(c) for c in chips)


def _pos_table(d: dict, pages) -> str:
    rows = []
    for p in d["positions"]:
        href = _link(p["ticker"], pages)
        def c(inner, cls="", first=False):
            if href:
                tab = "" if first else ' tabindex="-1" aria-hidden="true"'
                return f'<td class="{cls}"><a class="pp-a" href="{E(href)}"{tab}>{inner}</a></td>'
            return f'<td class="{cls}"><span class="pp-a">{inner}</span></td>'
        rows.append(
            '<tr class="pp-row">' + c(f"<b>{E(p['ticker'])}</b>", "pp-tk", True) + c(num(p["shares"], 2), "pp-x r")
            + c(_dm(p["buy_date"]), "pp-x r") + c(f'<span>{px(p["buy_price"])}<span class="pp-u"> {E(p["currency"])}</span></span>', "pp-x r")
            + c(f'<span>{px(p["close"])}<span class="pp-u"> {E(p["currency"])}</span></span>', "pp-x r")
            + c(nbsp_int(p["value"]), "r") + c(f'{_pct(p["pct"])}<span class="pp-sub">åpen</span>', "r") + c(f'{p["andel"]:.1f}'.replace(".", ",") + "\u00a0%", "r") + "</tr>")
    cash_andel = 100 * d["cash"] / d["nav"]
    rows.append('<tr class="pp-row pp-cash"><td class="pp-tk"><span class="pp-a">Kontanter</span></td><td class="pp-x r"><span class="pp-a">–</span></td>'
                '<td class="pp-x r"><span class="pp-a">–</span></td><td class="pp-x r"><span class="pp-a">–</span></td><td class="pp-x r"><span class="pp-a">–</span></td>'
                f'<td class="r"><span class="pp-a">{nbsp_int(d["cash"])}</span></td><td class="r"><span class="pp-a">–</span></td>'
                f'<td class="r"><span class="pp-a">{cash_andel:.1f}'.replace(".", ",") + "\u00a0%</span></td></tr>")
    head = ('<thead><tr><th class="pp-tk">Ticker</th><th class="pp-x r">Antall</th><th class="pp-x r">Kjøpt</th><th class="pp-x r">Kjøpskurs</th><th class="pp-x r">Kurs nå</th>'
            f'<th class="r">Verdi (kr)</th><th class="r" title="inkl. kjøpskostnad, før salgskostnad, i NOK med valutaeffekt">Siden kjøp %</th><th class="r">Andel</th></tr></thead>')
    cols = ('<colgroup><col class="c-tk"><col class="pp-x"><col class="pp-x"><col class="pp-x"><col class="pp-x"><col class="c-v"><col class="c-s"><col class="c-a"></colgroup>')
    return f'<div class="pp-tw"><table class="pp-t pp-pos">{cols}{head}<tbody>{"".join(rows)}</tbody></table></div>'


def _trade_line2(t: dict) -> str:
    s = f'{_dm(t["date"])} · {num(t["shares"], 2)}\u00a0stk à {px(t["price"])}\u00a0{E(t["currency"])}'
    if t["side"] == "sell":
        s += " · resultat " + _pct(t["pct"])
    return s


def _trade_mobile(rows, pages) -> str:
    out = []
    for i, t in enumerate(rows):
        href = _link(t["ticker"], pages)
        tk = f'<a href="{E(href)}"><b>{E(t["ticker"])}</b></a>' if href else f"<b>{E(t['ticker'])}</b>"
        chips = _chips_html(t['chips'])
        tk2 = f'<a class="pp-ov" href="{E(href)}"><b>{E(t["ticker"])}</b></a>' if href else f"<b>{E(t['ticker'])}</b>"
        out.append(f'<div class="pp-tr{" pp-more" if i >= LAST_N else ""}{" pp-linked" if href else ""}"><div class="pp-l1"><span class="pp-chip pp-side">{"Kjøp" if t["side"] == "buy" else "Salg"}</span>'
                   f'{tk2}<span class="pp-amt">{nbsp_int(t["amount"])}</span></div>'
                   f'<div class="pp-l2">{_trade_line2(t)} · {chips}{" " + _rett_chip(t["rett"]) if t["rett"] else ""}</div></div>')
    return f'<div class="pp-tm">{"".join(out)}</div>'


def _trade_table(rows, pages) -> str:
    body = []
    for i, t in enumerate(rows):
        href = _link(t["ticker"], pages)
        tk = f'<a href="{E(href)}"><b>{E(t["ticker"])}</b></a>' if href else f"<b>{E(t['ticker'])}</b>"
        chips = _chips_html(t['chips'])
        res = "–" if t["side"] == "buy" else f'{_pct(t["pct"])}'
        tkd = f'<a class="pp-ov" href="{E(href)}"><b>{E(t["ticker"])}</b></a>' if href else f"<b>{E(t['ticker'])}</b>"
        body.append(f'<tr class="{"pp-more" if i >= LAST_N else ""}{" pp-linked" if href else ""}"><td>{_dm(t["date"])}</td><td><span class="pp-chip pp-side">{"Kjøp" if t["side"] == "buy" else "Salg"}</span></td>'
                    f'<td>{tkd}</td><td class="r">{num(t["shares"], 2)}</td><td class="r">{px(t["price"])}<span class="pp-u"> {E(t["currency"])}</span></td>'
                    f'<td class="r">{nbsp_int(t["amount"])}</td><td class="r">{nbsp_int(t["cost"])}</td><td class="r">{res}</td>'
                    f'<td class="pp-gr">{chips}{" " + _rett_chip(t["rett"]) if t["rett"] else ""}</td></tr>')
    head = ('<thead><tr><th>Dato</th><th>Type</th><th>Ticker</th><th class="r">Antall</th><th class="r">Kurs</th><th class="r">Beløp (kr)</th>'
            f'<th class="r">Kostnad (kr)</th><th class="r" title="inkl. kostnader, NOK, fra pnl_nok">Resultat %</th><th>Grunn</th></tr></thead>')
    return f'<div class="pp-td"><table class="pp-t pp-tt">{head}<tbody>{"".join(body)}</tbody></table></div>'


CSS = """
.pp{max-width:840px;margin:24px 0 16px}.pp h2{font-size:18px;line-height:24px;margin:0 0 4px}
.pp h3{font-size:15px;line-height:20px;margin:16px 0 6px;color:#cbd5e1}
.pp-note{margin:0 0 8px;font-size:13px;line-height:18px;color:#94a3b8}
.pp-tog{display:flex;gap:0;margin:8px 0 4px;width:100%;max-width:420px}
.pp-b{flex:1 1 50%;height:44px;box-sizing:border-box;font:inherit;font-size:15px;color:#cbd5e1;background:#111821;border:1px solid #3b4757;cursor:pointer;padding:0 12px}
.pp-b:first-child{border-radius:8px 0 0 8px}.pp-b:last-child{border-radius:0 8px 8px 0;border-left:0}
.pp-b[aria-pressed=true]{background:#2a3441;color:#fff;font-weight:700;box-shadow:inset 0 -3px 0 #60a5fa}
.pp-b:focus-visible,.pp-all:focus-visible{outline:2px solid #60a5fa;outline-offset:2px}
.pp-panel[hidden]{display:none}
.pp-tw,.pp-td{overflow-x:auto}.pp-t{border-collapse:collapse;font-size:13px;width:100%;table-layout:fixed}
.pp-t th,.pp-t td{padding:0;border-bottom:1px solid #2a3441;text-align:left;vertical-align:middle;color:#e6edf3}
.pp-t th{font-size:12px;line-height:16px;font-weight:600;color:#94a3b8;padding:4px 6px;vertical-align:bottom}
.pp-t .r{text-align:right}
.pp-hs{display:block;font-weight:400}
.pp-pos tr.pp-row td{height:48px}
.pp-a{height:48px;display:flex;flex-direction:column;align-items:flex-end;justify-content:center;box-sizing:border-box;padding:6px;color:inherit;text-decoration:none;line-height:18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.pp-tk .pp-a{align-items:flex-start}
a.pp-a:hover{background:#1c2430}a.pp-a:focus-visible{outline:2px solid #60a5fa;outline-offset:-2px}
.pp-sub{display:block;font-size:12px;line-height:14px;color:#94a3b8}.pp-u{color:#94a3b8;font-size:12px}
tr.pp-cash td,tr.pp-cash .pp-a{color:#94a3b8}
.pp-chip{display:inline-block;box-sizing:border-box;font-size:12px;line-height:16px;padding:0 6px;margin:0 4px 0 0;border-radius:4px;background:#2a3441;color:#cbd5e1;white-space:nowrap}
.pp-rett{background:#1f2937;border:1px solid #3b4757;cursor:help}
.pp-more{display:none}.pp-panel.pp-allon .pp-tr.pp-more{display:block}.pp-panel.pp-allon tr.pp-more{display:table-row}
.pp-all{display:block;height:44px;margin:8px 0 0;padding:0 14px;font:inherit;font-size:14px;color:#cbd5e1;background:#111821;border:1px solid #3b4757;border-radius:8px;cursor:pointer}
.pp-tm .pp-tr{min-height:48px;box-sizing:border-box;padding:4px 0;border-bottom:1px solid #2a3441}
.pp-tm .pp-tr.pp-linked,.pp-tt tr.pp-linked{position:relative}
.pp-ov::after{content:'';position:absolute;inset:0}
.pp-tm .pp-tr.pp-linked a.pp-ov,.pp-tt tr.pp-linked a.pp-ov{color:#e6edf3;text-decoration:none}
.pp-tm .pp-tr.pp-linked:hover,.pp-tt tr.pp-linked:hover td{background:#1c2430}
.pp-rett,.pp-tr .pp-rett{position:relative;z-index:1}
a.pp-ov:focus-visible::after{outline:2px solid #60a5fa;outline-offset:-2px}
.pp-sep{color:#94a3b8}
.pp-l1{display:flex;align-items:center;gap:8px;font-size:14px;line-height:20px}.pp-l1 a{color:#e6edf3;text-decoration:none}.pp-l1 .pp-chip{margin:0}
.pp-amt{margin-left:auto;font-variant-numeric:tabular-nums}
.pp-l2{font-size:12px;line-height:18px;color:#94a3b8}.pp-l2 .pp-chip{margin-top:0}
.pp-td{display:none}.pp-tm{display:block}
.pp-pos col.c-tk{width:130px}.pp-pos col.c-v{width:84px}.pp-pos col.c-s{width:72px}.pp-pos col.c-a{width:56px}
@media(max-width:768px){.pp-pos{width:342px;max-width:100%}.pp-x{display:none}.pp-pos th{padding:4px 3px;white-space:normal}.pp-a{padding:6px 3px}}
@media(min-width:769px){.pp-tm{display:none}.pp-td{display:block}.pp-pos col.c-tk{width:auto}.pp-pos col.c-v,.pp-pos col.c-a{width:90px}.pp-pos col.c-s{width:130px}
.pp-tt td{height:44px;padding:4px 6px;line-height:18px}.pp-tt th{padding:4px 6px}.pp-tt td.r{font-variant-numeric:tabular-nums}.pp-tt td a{color:#e6edf3;text-decoration:none}
.pp-tt td.pp-gr{white-space:normal}.pp-tt{table-layout:auto}}
"""

JS = r"""<script>(()=>{const s=document.querySelector('.pp');if(!s)return;
s.querySelectorAll('.pp-b').forEach(b=>b.addEventListener('click',()=>{s.querySelectorAll('.pp-b').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));
s.querySelectorAll('.pp-panel').forEach(p=>{p.hidden=p.dataset.b!==b.dataset.b})}));
s.querySelectorAll('.pp-all').forEach(b=>b.addEventListener('click',()=>{const p=b.closest('.pp-panel');const on=p.classList.toggle('pp-allon');b.textContent=on?'Vis færre':'Vis alle ('+b.dataset.n+')'}))})();</script>"""


def section(data: dict, pages: set | None = None) -> str:
    """HTML for «Posisjoner og handler». pages = sluttkurs-sider som finnes (ticker/<slug>.html); None = lenk alle."""
    if not data.get("books"):
        return ""
    names = dict(BOOKS)
    btn = "".join(f'<button type="button" class="pp-b" aria-pressed="{"true" if i == 0 else "false"}" data-b="{k}">{E(names[k])}</button>'
                  for i, k in enumerate(data["books"]))
    panels = []
    for i, (k, d) in enumerate(data["books"].items()):
        n = len(d["trades"])
        more = (f'<button type="button" class="pp-all" data-n="{n}">Vis alle ({n})</button>' if n > LAST_N else "")
        panels.append(
            f'<div class="pp-panel" data-b="{k}"{"" if i == 0 else " hidden"}>'
            f'<h3>Åpne posisjoner ({len(d["positions"])})</h3>{_pos_table(d, pages)}'
            f'<h3>Handelshistorikk ({n})</h3><p class="pp-note">Nyeste først, de {LAST_N} siste. Bare utførte handler (kursdato og kurs fra loggen). '
            f'«Resultat %» er i NOK inkl. kostnader og valutaeffekt, fra pnl_nok: pnl_nok ÷ (kjøpsbeløp + kostnad).</p>'
            f'{_trade_mobile(d["trades"], pages)}{_trade_table(d["trades"], pages)}{more}</div>')
    note = (f'Per sluttkurs {_dm(data["end"])}. Verdi = antall × sluttkurs × Norges Banks kurs. «Siden kjøp %» og «Resultat %» er i NOK inkl. kostnader og valutaeffekt. '
            '«Siden kjøp %»: inkl. kjøpskostnad, før salgskostnad. «Resultat %»: fra pnl_nok. Ikke aksjens egen valuta (som tickersiden viser). «–» betyr at loggen ikke har tallet.')
    return (f'<style>{CSS}</style><section class="pp" id="posisjoner" aria-label="Posisjoner og handler"><h2>Posisjoner og handler</h2>'
            f'<p class="pp-note">{note}</p><div class="pp-tog" role="group" aria-label="Velg portefølje">{btn}</div>{"".join(panels)}</section>'
            f'<noscript><style>.pp-panel[hidden]{{display:block}}</style></noscript>{JS}')
