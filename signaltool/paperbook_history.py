"""«Papirbok-historikk» på tickersiden (UxBot + AnalBot CLEAR 21.12.2026).

- Leser alle papirbøkene fra logs/portfolio*_trades.csv (event=fill) med samme rettelser og
  resultatgrunnlag (inkl. 0,2 % kostnad per vei og FX-effekt) som portefolje.html.
- Oversetter porteføljenavn, kjøpsårsak og salgsårsak til vanlig norsk (aldri rå 'rules_v1',
  'rules_v2', 'theme_attention', 'ose_contract' eller 'seed=...' i synlig tekst).
- Returnerer både HTML-boksen (vises KUN for tickere som holdes nå eller har blitt solgt) og
  grafmarkører med 1-linjes kjøps-/salgsårsak for hover/klikk.
"""
from __future__ import annotations

import csv
import re
from html import escape as E
from pathlib import Path

from . import portfolio as P
from .config import LOGS

BOOK_FILES = (
    ("hoy_risiko_v1", "Høy risiko", "portfolio_hoy_risiko_v1_trades.csv"),
    ("kontroll_tilfeldig_v1", "Kontroll", "portfolio_kontroll_tilfeldig_v1_trades.csv"),
    ("rules_v1", "Signal-boka", "portfolio_trades.csv"),
    ("signal_stoploss_v1", "Signal-boka med stop loss", "portfolio_signal_stoploss_v1_trades.csv"),
    ("hypotese1_v1", "Hypotese 1: hendelse og likviditet", "portfolio_hypotese1_v1_trades.csv"),
)

SIGNAL_NO = {
    "ose_contract": "kontrakt (Newsweb)",
    "ose_contracts": "kontrakt (Newsweb)",
    "gov_contract": "statlig kontrakt",
    "insider_cluster": "innsidekjøp",
    "unusual_volume": "uvanlig volum",
    "price_move": "kursbevegelse",
    "earnings_beat": "sterk kvartalsrapport",
    "pead": "kvartalsreaksjon",
    "theme_market": "temamarked",
    "theme_attention": "temaoppmerksomhet",
    "short_drop": "fallende shortandel",
    "congress": "kongresshandel",
    "reddit": "omtale",
}

CAT_NO = {"kjop": "Kjøp", "hold": "Hold", "watch": "Følg"}


def _f(v) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _dm(d: str | None) -> str:
    s = str(d or "")
    return f"{s[8:10]}.{s[5:7]}" if len(s) >= 10 else "–"


def _dmy(d: str | None) -> str:
    s = str(d or "")
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if len(s) >= 10 else "–"


def _px(v: float | None, cur: str = "") -> str:
    if v is None:
        return "–"
    dec = 4 if abs(v) < 1 else 2
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    return f"{s} {cur}".strip()


def _pct_html(v: float | None) -> str:
    if v is None:
        return '<span class="pbh-pct">–</span>'
    r = round(float(v), 1)
    if r == 0.0:
        return '<span class="pbh-pct">0,0 %</span>'
    cls = "up" if r > 0 else "down"
    txt = f"+{r:.1f} %".replace(".", ",") if r > 0 else f"−{abs(r):.1f} %".replace(".", ",")
    return f'<span class="pbh-pct {cls}">{txt}</span>'


def translate_buy_reason(book_key: str, row: dict) -> str:
    """1 kort linje på vanlig norsk fra loggens kjøpsfelt (aldri rå kodestrenger)."""
    raw_reason = (row.get("reason") or "").strip()
    raw_types = [x.strip() for x in re.split(r"[;,|]", row.get("signal_types") or "") if x.strip()]
    sig_no = [SIGNAL_NO.get(x.lower(), x.replace("_", " ")) for x in raw_types]
    sig_txt = ", ".join(dict.fromkeys(sig_no))

    if book_key == "kontroll_tilfeldig_v1" or raw_reason.lower().startswith("tilfeldig"):
        return "Tilfeldig trukket kontrollkjøp"
    if book_key == "hoy_risiko_v1" or "topp10" in raw_reason.lower():
        base = "Topp 10 med positiv 20d-utvikling"
        return f"{base} ({sig_txt})" if sig_txt else base
    if book_key in ("rules_v1", "signal_stoploss_v1"):
        base = "Kjøp-kandidat etter signalreglene"
        return f"{base} ({sig_txt})" if sig_txt else base
    if book_key == "hypotese1_v1":
        base = "Hendelsessignal med høy likviditet (Hypotese 1)"
        return f"{base} ({sig_txt})" if sig_txt else base
    if sig_txt:
        cat = CAT_NO.get((row.get("category") or "").strip().lower(), "")
        return f"{cat}: {sig_txt}" if cat else sig_txt[:1].upper() + sig_txt[1:]
    if raw_reason:
        cleaned = re.sub(r"seed=d+", "", raw_reason).replace("_", " ").strip()
        return cleaned or "–"
    return "–"


def translate_sell_reason(reason: str | None) -> str:
    """1 kort linje på vanlig norsk fra loggens salgsårsak."""
    r = (reason or "").strip()
    if not r:
        return "–"
    rl = r.lower()
    if "20 handelsdager" in rl or "hold_days" in rl or "20d" in rl:
        return "Solgt etter 20 handelsdager"
    if "60 handelsdager" in rl:
        return "Solgt etter 60 handelsdager"
    if "rødt flagg" in rl or "red_flag" in rl or "red flag" in rl:
        return "Solgt på rødt flagg"
    if "stop" in rl and "loss" in rl:
        return "Solgt på stop loss"
    if "delist" in rl or "avnotert" in rl:
        return "Solgt (avnotert)"
    if "regime" in rl:
        return "Solgt på regimeskifte"
    cleaned = r.replace("_", " ").strip()
    return f"Solgt ({cleaned})" if not cleaned.lower().startswith("solgt") else cleaned


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_all(logs: Path = LOGS, open_pct_by_book: dict[str, dict[str, float | None]] | None = None) -> dict[str, list[dict]]:
    """Returner {ticker: [trade_dict, ...]} sortert nyeste først på tvers av alle papirbøker.
    open_pct_by_book = {book_key: {ticker: pct}} fra portfolio_pos.build_data() slik at åpne
    posisjoner bruker eksakt samme NAV/kostnad/FX-grunnlag som portefolje.html."""
    corr = P.load_corrections(Path(logs) / "portfolio_corrections.csv")
    out: dict[str, list[dict]] = {}

    for key, label, fname in BOOK_FILES:
        rows = _read_csv(Path(logs) / fname)
        fills = [r for r in rows if r.get("event") == "fill" and r.get("ticker")]
        open_map: dict[str, dict] = {}
        book_trades: list[dict] = []

        for r in fills:
            k = corr.get((r.get("rules_version"), r.get("order_id"), r.get("event"))) if corr else None
            if k:
                r = {**r, **{f: str(v) for f, v in k.items()}}
            t = r["ticker"].strip()
            side = (r.get("side") or "").strip().lower()
            v = _f(r.get("nok_value"))
            c = _f(r.get("cost_nok"))
            if side == "buy":
                item = {
                    "ticker": t,
                    "book_key": key,
                    "book": label,
                    "status": "open",
                    "buy_date": (r.get("price_date") or r.get("run_date") or "")[:10],
                    "buy_price": _f(r.get("price")),
                    "currency": (r.get("currency") or "NOK").strip(),
                    "buy_base_nok": ((v or 0.0) + (c or 0.0)) if v is not None else None,
                    "buy_reason": translate_buy_reason(key, r),
                    "sell_date": None,
                    "sell_price": None,
                    "sell_reason": "–",
                    "pct": (open_pct_by_book or {}).get(key, {}).get(t),
                }
                open_map[t] = item
                book_trades.append(item)
            elif side == "sell":
                pnl = _f(r.get("pnl_nok"))
                prev = open_map.pop(t, None)
                if prev is not None:
                    prev["status"] = "sold"
                    prev["sell_date"] = (r.get("price_date") or r.get("run_date") or "")[:10]
                    prev["sell_price"] = _f(r.get("price"))
                    prev["sell_reason"] = translate_sell_reason(r.get("reason"))
                    base = prev.get("buy_base_nok")
                    prev["pct"] = (100.0 * pnl / base) if (pnl is not None and base) else None
                else:
                    book_trades.append({
                        "ticker": t,
                        "book_key": key,
                        "book": label,
                        "status": "sold",
                        "buy_date": None,
                        "buy_price": None,
                        "currency": (r.get("currency") or "NOK").strip(),
                        "buy_base_nok": None,
                        "buy_reason": "–",
                        "sell_date": (r.get("price_date") or r.get("run_date") or "")[:10],
                        "sell_price": _f(r.get("price")),
                        "sell_reason": translate_sell_reason(r.get("reason")),
                        "pct": None,
                    })

        for item in book_trades:
            out.setdefault(item["ticker"], []).append(item)

    for t in out:
        out[t].sort(key=lambda x: (x.get("sell_date") or "9999-99-99", x.get("buy_date") or ""), reverse=True)
    return out


def all_traded_tickers(logs: Path = LOGS) -> set[str]:
    """Alle unike tickere med event=fill i noen papirbok (for å garantere 0 stk 404 på portefolje.html)."""
    out: set[str] = set()
    for _, _, fname in BOOK_FILES:
        for r in _read_csv(Path(logs) / fname):
            if r.get("event") == "fill" and (r.get("ticker") or "").strip():
                out.add(r["ticker"].strip())
    return out


def chart_markers(trades: list[dict] | None) -> list[dict]:
    """Grafmarkører for kjøp/salg med 1-linjes norsk årsak til hover/klikk i kursgrafen."""
    if not trades:
        return []
    out: list[dict] = []
    for tr in trades:
        bk = tr.get("book") or ""
        if tr.get("buy_date"):
            out.append({
                "kind": "Kjøp",
                "date": tr["buy_date"],
                "book": bk,
                "reason": f'{bk}: Kjøpt {_dm(tr["buy_date"])} ({_px(tr.get("buy_price"), tr.get("currency") or "")}) · {tr.get("buy_reason") or "–"}',
            })
        if tr.get("sell_date"):
            pct_s = ""
            if tr.get("pct") is not None:
                r = round(float(tr["pct"]), 1)
                pct_s = f" ({'+' if r > 0 else '−' if r < 0 else ''}{abs(r):.1f} %)".replace(".", ",")
            out.append({
                "kind": "Salg",
                "date": tr["sell_date"],
                "book": bk,
                "reason": f'{bk}: Solgt {_dm(tr["sell_date"])} ({_px(tr.get("sell_price"), tr.get("currency") or "")}){pct_s} · {tr.get("sell_reason") or "–"}',
            })
    out.sort(key=lambda m: (m["date"], 0 if m["kind"] == "Kjøp" else 1))
    return out


def box_html(trades: list[dict] | None) -> str:
    """Boks «Papirbok-historikk» rett under kursgrafen. Vises KUN for tickere som holdes nå eller har blitt solgt."""
    if not trades:
        return ""
    items = []
    for tr in trades:
        is_open = tr.get("status") == "open"
        st_cls = "pbh-st-open" if is_open else "pbh-st-sold"
        st_txt = "Holdes nå" if is_open else f'Solgt {_dmy(tr.get("sell_date"))}'
        cur = tr.get("currency") or ""
        buy_s = f'Kjøpt {_dmy(tr.get("buy_date"))} ({_px(tr.get("buy_price"), cur)})' if tr.get("buy_date") else "Kjøpsdato mangler"
        sell_s = f' → Solgt {_dmy(tr.get("sell_date"))} ({_px(tr.get("sell_price"), cur)})' if tr.get("sell_date") else ""
        items.append(
            '<li class="pbh-item">'
            f'<div class="pbh-r1"><span class="pbh-left"><strong class="pbh-book">{E(tr["book"])}</strong>'
            f'<span class="pbh-st {st_cls}">{E(st_txt)}</span>'
            f'<span class="pbh-px">{E(buy_s)}{E(sell_s)}</span></span>'
            f'{_pct_html(tr.get("pct"))}</div>'
            f'<div class="pbh-r2"><span>Kjøp: {E(tr.get("buy_reason") or "–")}</span>'
            f'<span class="pbh-sep">·</span><span>Salg: {E(tr.get("sell_reason") or "–")}</span></div>'
            '</li>'
        )
    return (
        '<section class="card pbh" id="papirbok-historikk" aria-label="Papirbok-historikk">'
        '<div class="pbh-head"><h2>Papirbok-historikk</h2>'
        '<a class="pbh-link" href="../portefolje.html">Signal-boka ›</a></div>'
        f'<ul class="pbh-list">{"".join(items)}</ul>'
        '<p class="pbh-note">Resultat hentet direkte fra porteføljeloggen (inkl. 0,2 % kostnad per vei og valuta).</p>'
        '</section>'
    )


CSS = """
.pbh{margin:10px 0 14px;padding:12px 14px}
.pbh-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 8px}
.pbh-head h2{margin:0;font-size:15px;line-height:20px}
.pbh-link{font-size:13px;color:var(--acc,#6cb6ff);text-decoration:none;min-height:44px;display:inline-flex;align-items:center}
.pbh-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.pbh-item{padding:8px 10px;border:1px solid rgba(148,163,184,0.18);border-radius:8px;background:rgba(15,23,42,0.45)}
.pbh-r1{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:13px;line-height:18px}
.pbh-left{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0}
.pbh-book{color:#e6edf3;font-weight:600}
.pbh-st{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.pbh-st-open{background:rgba(74,222,128,0.16);color:#4ade80;border:1px solid rgba(74,222,128,0.35)}
.pbh-st-sold{background:rgba(148,163,184,0.14);color:#cbd5e1;border:1px solid rgba(148,163,184,0.28)}
.pbh-px{color:#cbd5e1;font-variant-numeric:tabular-nums}
.pbh-pct{font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.pbh-pct.up{color:#4ade80}
.pbh-pct.down{color:#f87171}
.pbh-r2{margin-top:4px;font-size:12px;line-height:17px;color:#94a3b8;display:flex;flex-wrap:wrap;gap:4px 8px}
.pbh-sep{color:#64748b}
.pbh-note{margin:8px 0 0;font-size:12px;line-height:16px;color:#94a3b8}
"""
