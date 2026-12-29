"""Selskapsnavn fra Yahoo Finance (yfinance longName/shortName + fullExchangeName), bufret i signaltool/names.json.
Aldri håndskrevne navn: mangler navnet, vises bare tickeren.  Oppdater: python3 -m signaltool.names TICKER ..."""
from __future__ import annotations

import json, re, sys, time
from html import escape as E
from pathlib import Path

PATH = Path(__file__).with_name("names.json")
_C: dict = {}


def _load() -> dict:
    if not _C:
        try:
            _C.update(json.loads(PATH.read_text()).get("names") or {})
        except Exception:
            pass
    return _C


def name(ticker: str, fallback: str | None = None) -> str | None:
    r = _load().get(ticker) or {}
    return r.get("name") or fallback or None


def has_ticker(text: str | None, ticker: str) -> bool:
    """True iff `ticker` stands as its own token in `text`. A.OL does not match ATEA.OL, SCANA.OL or SNTIA.OL."""
    if not ticker or not text:
        return False
    return re.search(r"(?<![\w.])" + re.escape(ticker) + r"(?![\w.])", text, re.I) is not None


def missing(tickers, fallbacks: dict | None = None) -> list:
    """Tickere uten selskapsnavn i names.json (og uten navn i snapshot). Logges ved bygg; navn diktes aldri opp."""
    fb = fallbacks or {}
    return sorted({t for t in tickers if t and not name(t, fb.get(t))})


def website(ticker: str) -> str | None:
    w = (_load().get(ticker) or {}).get("website") or None
    return w if w and w.startswith(("http://", "https://")) else None


def exchange(ticker: str) -> str | None:
    return (_load().get(ticker) or {}).get("exchange") or None


CSS = """
#tf-table .tn .nm{display:-webkit-box;-webkit-line-clamp:2;line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.tn{display:inline-flex;flex-direction:column;min-width:0;white-space:normal;line-height:1.25}.tn .nm{font-weight:700;overflow-wrap:anywhere}
.tn .tk{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--mut)}.tn .tk a.tv{font-family:inherit}
.thead{margin:0 0 8px}.thead .nm1{font-size:24px;font-weight:700;line-height:1.2;margin:0;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden}
.thead .tk1{font:14px ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--mut);display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.thead .chart{display:inline-flex;color:var(--mut);text-decoration:none;align-items:center;min-height:44px;padding:0 6px;font-family:system-ui,sans-serif}
@media(max-width:599px){.thead .nm1{font-size:20px}}
"""


def cell(ticker: str, href: str | None = None, fallback: str | None = None, extra: str = "") -> str:
    """Navn øverst (fet), ticker under i liten grå tekst med TradingView ↗ rett ved. Uten navn: bare tickeren."""
    from . import sectors as SEC
    n = name(ticker, fallback)
    tk = f'<a href="{E(href)}">{E(ticker)}</a>' if href else E(ticker)
    if not n:
        return f'<span class="tn"><span class="nm">{tk}</span><span class="tk">{SEC.tv_ext(ticker).strip()}{extra}</span></span>'
    nm = f'<a href="{E(href)}">{E(n)}</a>' if href else E(n)
    return f'<span class="tn"><span class="nm" title="{E(n)}">{nm}</span><span class="tk">{E(ticker)}{SEC.tv_ext(ticker)}{extra}</span></span>'


def header(ticker: str, fallback: str | None = None, after: str = "", star: str = "") -> str:
    from . import sectors as SEC
    n = name(ticker, fallback)
    ex = exchange(ticker)
    url = SEC.tv_url(ticker)
    tk = E(ticker) + (f" · {E(ex)}" if ex else "")
    ch = f'<a class="chart" target="_blank" rel="noopener" href="{E(url)}">Chart ↗</a>' if url else ""
    w = website(ticker)
    ch += f'<a class="chart" target="_blank" rel="noopener" href="{E(w)}">Nettside ↗</a>' if w else ""
    from . import bors as _BO
    _country = _BO.bors_of(ticker)
    _land = (f'<span class="tk1-country">{E(_country)}</span>'
             if _country in _BO.CODES and _country != "USA" else "")
    return (f'<div class="thead{" has-star" if star else ""}">{star}<h1 class="nm1" title="{E(n or ticker)}">{E(n or ticker)}</h1>'
            f'<div class="tk1">{"<span>" + tk + _land + "</span>" if n else _land}{ch}{after}</div></div>')


def refresh(tickers) -> list:
    import yfinance as yf
    d = json.loads(PATH.read_text()) if PATH.exists() else {"names": {}}
    miss = []
    for t in tickers:
        try:
            i = yf.Ticker(t).info or {}
        except Exception:
            i = {}
        n = i.get("longName") or i.get("shortName")
        if n:
            d["names"][t] = {"name": n, "exchange": i.get("fullExchangeName") or None, "website": i.get("website") or None}
        else:
            miss.append(t)
        time.sleep(0.3)
    d["source"] = "Yahoo Finance via yfinance (longName, ellers shortName; fullExchangeName; website)"
    d["fetched"] = time.strftime("%Y-%m-%d")
    PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True))
    _C.clear()
    return miss


if __name__ == "__main__":
    print("mangler:", refresh(sys.argv[1:]))
