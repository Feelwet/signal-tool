"""«Data X/7»: hvilke av sju grunnfelt som faktisk finnes i snapshotet for en ticker.

Bare det som allerede er hentet telles; ingenting hentes fra reservekilder. ETF-er måles av 2 (kurs, 50-dagers snitt):
sektor, markedsverdi, P/E, neste rapport og analytikere gjelder ikke for fond."""
from __future__ import annotations

from html import escape as E

FIELDS = (("close", "Kurs"), ("sma50", "50-dagers snitt"), ("sector", "Sektor"), ("marketCap", "Markedsverdi"),
          ("trailingPE", "P/E"), ("next_earnings", "Neste rapport"), ("numberOfAnalystOpinions", "Analytikere"))
ETF_ONLY = ("close", "sma50")
NA = "Ikke tilgjengelig ennå"
NOT_REL = "Ikke relevant"


def is_etf(e: dict) -> bool:
    from .categories import ETFS
    return e.get("ticker") in ETFS or str((e.get("decision") or {}).get("quoteType") or "").upper() == "ETF"


def _val(e: dict, k: str):
    st, dec = e.get("stats") or {}, e.get("decision") or {}
    v = st.get(k) if k in ("close", "sma50") else dec.get(k)
    if v is None and k in ("close", "sma50"):
        v = dec.get(k)
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, float) and v != v:   # NaN
        return None
    return v


def coverage(e: dict) -> dict:
    etf = is_etf(e)
    keys = [k for k, _ in FIELDS if not etf or k in ETF_ONLY]
    have = [k for k in keys if _val(e, k) is not None]
    return {"etf": etf, "have": len(have), "of": len(keys), "missing": [lab for k, lab in FIELDS if k in keys and k not in have]}


def chip(e: dict) -> str:
    c = coverage(e)
    if c["have"] >= c["of"]:
        return ""
    # UxBot/AnalBot 28.10: trykk-popover (samme ⓘ-mønster som avkastningscellen), tekst fra `missing`
    tip = f'{c["have"]} av {c["of"]} grunnfelt finnes. Mangler: {", ".join(c["missing"])}.'
    return (f'<span class="ri ri-c dci" tabindex="0" aria-expanded="false" aria-label="{E(tip)}">'
            f'<span class="dchip">Data {c["have"]}/{c["of"]}</span><span class="tip">{E(tip)}</span></span>')


def _fmt(k: str, v) -> str:
    if k == "marketCap":
        v = float(v)
        return f"{v/1e12:.2f}".replace(".", ",") + " bill." if v >= 1e12 else f"{v/1e9:.1f}".replace(".", ",") + " mrd." if v >= 1e9 else f"{v/1e6:.0f} mill."
    if k in ("close", "sma50", "trailingPE"):
        return f"{float(v):.2f}".replace(".", ",")
    if k == "numberOfAnalystOpinions":
        return f"{int(v)}"
    return E(str(v)[:10] if k == "next_earnings" else str(v))


NK_KEYS = {"marketCap": "mcap", "trailingPE": "pe"}   # AnalBot 28.11 (3a): Nøkkeltall er eneste kilde for disse på tickersiden


def nk_value(e: dict, k: str):
    """Visningsverdien fra Nøkkeltall (nokkeltall.compute) for markedsverdi/P/E; None når Nøkkeltall viser «mangler»."""
    nk = e.get("_nk")
    if nk is None:
        from . import nokkeltall as NK
        nk = NK.compute(e)
    return next((f.get("value") for f in nk.get("fields") or [] if f.get("key") == NK_KEYS[k]), None)


def card(e: dict) -> str:
    etf = is_etf(e)
    rows, have, of = [], 0, 0
    for k, lab in FIELDS:
        if etf and k not in ETF_ONLY:
            cell = f'<span class="mut">{NOT_REL}</span>'
        else:
            of += 1
            if k in NK_KEYS:
                v = nk_value(e, k)
                cell = f'<span class="mut">{NA}</span>' if v is None else E(str(v))
            else:
                v = _val(e, k)
                cell = f'<span class="mut">{NA}</span>' if v is None else _fmt(k, v)
            have += v is not None
        rows.append(f"<tr><td>{lab}</td><td>{cell}</td></tr>")
    return (f'<div class="card dcov"><h2 style="margin-top:0">Grunndata <span class="mut" style="font-weight:400;font-size:.7em">{have} av {of}'
            f'{" (ETF)" if etf else ""}</span></h2><table>{"".join(rows)}</table></div>')


CSS = ".ri.ri-c.dci{font-size:inherit;padding:0}.ri.ri-c.dci .tip{font-weight:400}.dchip{display:inline-block;margin-left:6px;padding:0 6px;border-radius:9px;background:#21262d;color:var(--mut);border:1px solid #30363d;font-size:.8em;white-space:nowrap;cursor:help}\n"


MIN_HAVE = 4   # AnalBot/rom 25.10: score vises og rangeres bare med minst 4/7 grunnfelt (ETF: 2/2 teller som fullt)


def rankable(e: dict) -> bool:
    c = coverage(e)
    return c["have"] >= c["of"] if c["etf"] else c["have"] >= MIN_HAVE


def low_chip(e: dict) -> str:
    c = coverage(e)
    return f'<span class="lowchip">Registrert hendelse · for lite data ({c["have"]}/{c["of"]})</span>'


CSS += ".lowchip{display:inline-flex;align-items:center;box-sizing:border-box;height:20px;padding:0 7px;border-radius:5px;background:#21262d;color:#8b949e;border:1px solid #30363d;font-size:11px;white-space:nowrap}\n"
