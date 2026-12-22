"""«Posisjon»-kort på tickersiden (UxBot 14.12, tallregler fra AnalBot 14.12) + skjult komponent «Neste rapport».

Bare felt som allerede finnes i loggene/kursdataene siden bygger fra; manglende verdi = «–» med title som forklarer hvorfor.
  Linje 1  Kurs nå      = siste LUKKEDE sluttkurs i Yahoo-serien (closedbars.last: børsens stengetid + 30 min), med dato. Aldri intradag.
  Linje 2  Inn / Ut     = periodene fra ov_changes.ticker_periods (logs/categories.csv + list_members.csv). Inn-kurs = Yahoo-sluttkurs for
                          price_date på Inn-raden i categories.csv (Yahoo vinner ved avvik; loggkurs bare når Yahoo mangler datoen).
                          Ut-kurs = Yahoo-sluttkurs for price_date som kjøringen på Ut-datoen brukte (modus av price_date i categories.csv for
                          samme børsgruppe den dagen); mangler den: «–».
  Linje 3  Avkastning   = sluttkurs ut (eller siste lukkede sluttkurs) / sluttkurs inn − 1, tickerens egen valuta. ≥ 40 % hopp uten
                          bekreftelse fra annen kilde (loggkurs innenfor 0,5 % av Yahoo i begge ender) = «–». «mot indeks» bare når
                          indeksen i radens benchmark-felt (categories.csv) har sluttkurser for samme to datoer.
  Linje 4/5 Hvorfor     = bare loggfeltene: category + types (categories.csv, Inn-raden) og list_exits.csv (code, old_score, new_score).
                          Aldri etterfylt: perioder fra før feltene ble logget får «–» med «grunn ikke logget før dd.mm».
"""
from __future__ import annotations

import csv
from collections import Counter
from datetime import date
from html import escape as E

from . import closedbars as CB
from . import ov_changes as CHG
from . import since as SN
from .config import LOGS, ROOT

JUMP = 0.40            # AnalBot 14.12: hopp >= 40 % uten annen kilde -> «–»
CONFIRM_DEV = 0.005    # loggkurs innenfor 0,5 % av Yahoo = bekreftelse fra annen kilde (samme grense som since.DEV_MAX)
REGISTRY: dict = {}    # ticker -> {linje: ok|"–"} for dekningstelling (fylles ved bygg)
_CTX: dict = {}


def _dm(d) -> str:
    d = str(d or "")
    return f"{d[8:10]}.{d[5:7]}" if len(d) >= 10 else "–"


def _dmy(d) -> str:
    d = str(d or "")
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}" if len(d) >= 10 else "–"


def _px(v: float, cur: str = "") -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + (f" {cur}" if cur else "")


CUR_BY_SUFFIX = {".OL": "NOK", ".CO": "DKK", ".DE": "EUR", ".PA": "EUR", ".AS": "EUR", ".MI": "EUR", ".HE": "EUR",
                 ".BR": "EUR", ".LS": "EUR", ".ST": "SEK", ".L": "GBp", ".TO": "CAD", ".AX": "AUD"}


def currency_for(ticker: str, cur: str = "") -> str:
    """Valuta fra kursdataene; mangler den (f.eks. temakart-tickere uten decision), utledes den fra børsgruppen (suffiks). Uten suffiks = USA (USD)."""
    cur = (cur or "").strip()
    if cur:
        return cur
    if "." not in ticker:
        return "USD"
    return CUR_BY_SUFFIX.get("." + ticker.rsplit(".", 1)[1], "")


def _pct(x: float) -> tuple[str, str]:
    """(tekst, klasse). 0,0 % (avrundet) er grått uten fortegn; ellers alltid +/−."""
    r = round(x * 100, 1)
    if r == 0:
        return "0,0 %", "pos-0"
    return (f"{r:+.1f} %".replace(".", ",").replace("-", "−"), "pos-up" if r > 0 else "pos-dn")


def _pp(x: float) -> str:
    r = round(x * 100, 1)
    return (f"{r:+.1f} pp".replace(".", ",").replace("-", "−")) if r else "0,0 pp"


def _mkt(t: str) -> str:
    return "." + t.rsplit(".", 1)[1] if "." in t else ""


# ------------------------------------------------------------------------------------------------ kontekst fra loggene
def _read(path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("date") and r.get("ticker")]


def load_ctx(cat_path=None, exits_path=None, entry_path=None) -> dict:
    """Leser loggene én gang. cat_path/exits_path/entry_path kan overstyres i tester."""
    cat = _read(cat_path or SN.LOG)
    side = _read(entry_path if entry_path is not None else SN.ENTRY_LOG)
    ex = _read(exits_path or CHG.EXITS)
    have = {(r["date"], r["ticker"]) for r in cat}
    rows: dict = {}
    for r in cat:
        rows.setdefault(r["ticker"], {})[r["date"]] = dict(r, _src="categories")
    for r in side:   # ETF-er o.l.: bare innkurs/kategori i sideloggen, ingen signaltyper
        if (r["date"], r["ticker"]) not in have and r["date"] >= SN.SIDE_START:
            rows.setdefault(r["ticker"], {})[r["date"]] = dict(r, _src="entry")
    pd_by: dict = {}
    for r in cat:
        if r.get("price_date"):
            pd_by.setdefault((r["date"], _mkt(r["ticker"])), Counter())[r["price_date"][:10]] += 1
    types_dates = [r["date"] for r in cat if (r.get("types") or "").strip()]
    return {"rows": rows, "pd_by": pd_by, "exits": {(r["date"], r["ticker"]): r for r in ex},
            "types_start": min(types_dates) if types_dates else None,
            "exits_start": min((r["date"] for r in ex), default=None)}


def ctx() -> dict:
    if "c" not in _CTX:
        _CTX["c"] = load_ctx()
    return _CTX["c"]


def load_next_cached() -> dict:
    if "next" not in _CTX:
        _CTX["next"] = load_next()
    return _CTX["next"]


def reset() -> None:
    _CTX.clear()
    REGISTRY.clear()


def register_sources(pxs: dict | None, idx: dict | None) -> None:
    """Kalles fra site.build: Yahoo-seriene som allerede er lastet ned (ingen ny nedlasting)."""
    _CTX["pxs"], _CTX["idx"] = pxs or {}, idx or {}


def _bench_series(sym: str) -> dict:
    idx = _CTX.get("idx") or {}
    if idx.get(sym):
        return idx[sym]
    s = (_CTX.get("pxs") or {}).get(sym)
    return {d: v for d, v in s if v is not None} if s else {}


# ------------------------------------------------------------------------------------------------ hvorfor
def type_label(t: str) -> tuple[str, str]:
    """(kort chip-tekst, full tekst til title) fra categories.TYPE_NO; ukjent type vises som loggverdien."""
    from .categories import TYPE_NO
    full = TYPE_NO.get(t)
    return ((full.split(" (")[0] if full else t), full or t)


def cat_label(c: str) -> str:
    from .categories import CAT_NO
    return CAT_NO.get(c, "Tema" if c == "tema" else c)


def why_in(ticker: str, inn: str, c: dict) -> dict:
    """{chips: [(tekst, title)], none: title|None}. Bare category + types fra Inn-raden; aldri etterfylt."""
    r = (c["rows"].get(ticker) or {}).get(inn)
    ts = c.get("types_start")
    if not r:
        return {"chips": [], "none": f"ingen loggrad for {_dm(inn)}"}
    if r["_src"] == "categories" and ts and inn < ts:
        return {"chips": [], "none": f"grunn ikke logget før {_dm(ts)}"}
    chips = []
    if r.get("category"):
        chips.append((cat_label(r["category"]), "Kategori på Inn-dagen (logs/categories.csv)"))
    if r["_src"] == "categories":
        ty = [t for t in (r.get("types") or "").split("|") if t]
        chips += [type_label(t) for t in ty]
        if not ty and chips:
            chips.append(("ingen signaltype", "n_types = 0 på Inn-dagen"))
    return {"chips": chips, "none": None if chips else "ingen kategori i loggen"}


def why_out(ticker: str, ut: str, c: dict) -> dict:
    es = c.get("exits_start")
    row = c["exits"].get((ut, ticker))
    if row:
        t = CHG.reason_text(row)
        if t:
            return {"chips": [(t, "Utgangsårsak (logs/list_exits.csv)")], "none": None}
        return {"chips": [], "none": f"utgangskode mangler i loggen for {_dm(ut)}"}
    if es and ut < es:
        return {"chips": [], "none": f"grunn ikke logget før {_dm(es)}"}
    return {"chips": [], "none": f"ingen utgangsrad i loggen for {_dm(ut)}"}


# ------------------------------------------------------------------------------------------------ ≥40 % på én dag
MOVE_FILE = ROOT / "site_config" / "kursbevegelse_kilder.csv"   # valgfri offentlig kilde per ticker/dato: ticker,date,url
MOVE_TEXT = "≥40 % på én dag, ikke kryssjekket"


def load_move_sources(path=None) -> dict:
    p = path or MOVE_FILE
    if not p.exists():
        return {}
    with p.open(newline="") as f:
        return {(r["ticker"], r["date"][:10]): r["url"] for r in csv.DictReader(f)
                if r.get("ticker") and r.get("date") and str(r.get("url") or "").startswith("https://")}


def one_day_move(ticker: str, series, last_px, last_d, path=None) -> dict | None:
    """Generisk regel: siste lukkede sluttkurs mot forrige sluttkurs i Yahoo-serien. |endring| >= 40 % -> merke. Ellers None."""
    if last_px is None or not last_d:
        return None
    closes = [(d, v) for d, v in sorted(series or [], key=lambda x: x[0]) if v is not None and v == v and d <= last_d]
    if len(closes) < 2 or closes[-1][0] != last_d:
        return None
    prev_d, prev = closes[-2]
    if not prev:
        return None
    chg = last_px / prev - 1
    if abs(chg) < JUMP - 1e-9:
        return None
    return {"chg": chg, "prev_date": prev_d, "date": last_d, "url": load_move_sources(path).get((ticker, last_d))}


# ------------------------------------------------------------------------------------------------ priser og avkastning
def _close(ser: dict, d: str | None):
    v = ser.get(d) if d else None
    return float(v) if v not in (None, 0) and v == v else None


def out_price_date(ticker: str, ut: str, c: dict) -> str | None:
    """price_date kjøringen på Ut-dagen brukte for børsgruppen. Mer enn én ulik price_date i gruppen den dagen: None (velger ikke, viser «–»)."""
    cnt = c["pd_by"].get((ut, _mkt(ticker)))
    return next(iter(cnt)) if cnt and len(cnt) == 1 else None


def out_ambiguous(ticker: str, ut: str, c: dict) -> bool:
    return len(c["pd_by"].get((ut, _mkt(ticker))) or ()) > 1


def compute(ticker: str, series, periods: list[dict], cur: str = "", c: dict | None = None, now=None) -> dict:
    """Alt kortet viser, som verdier. series = [(dato, sluttkurs|None)] fra Yahoo. periods = ov_changes.ticker_periods."""
    c = c or ctx()
    ser = {d: v for d, v in (series or []) if v is not None}
    last_px, last_d = CB.last(series or [], ticker, now)
    cur = currency_for(ticker, cur)
    out = {"ticker": ticker, "cur": cur, "now": (last_px, last_d) if last_px is not None else None}
    out["move"] = one_day_move(ticker, series, last_px, last_d) if last_px is not None else None
    p = periods[-1] if periods else None
    out["period"] = p
    if not p:
        return out
    inn, ut = p["inn"], p["ut"]
    row = (c["rows"].get(ticker) or {}).get(inn) or {}
    pd_in = (row.get("price_date") or "")[:10] or None
    y_in = _close(ser, pd_in)
    log_in = None
    try:
        log_in = float(row.get("price")) if row.get("price") not in (None, "") else None
    except ValueError:
        pass
    src_in = "yahoo" if y_in else ("logg" if log_in else None)
    out["inn"] = {"date": inn, "px_date": pd_in, "price": y_in or log_in, "src": src_in, "first": p.get("first")}
    # slutt: Ut-kurs eller siste lukkede sluttkurs
    if ut:
        pd_out = out_price_date(ticker, ut, c)
        y_out = _close(ser, pd_out)
        out["ut"] = {"date": ut, "px_date": pd_out, "price": y_out, "src": "yahoo" if y_out else None, "ambig": out_ambiguous(ticker, ut, c)}
        end_px, end_d, end_log = y_out, pd_out, None   # ingen loggkurs finnes for Ut-dagen -> ingen bekreftelse
    else:
        out["ut"] = None
        end_px, end_d = last_px, last_d
        lr = (c["rows"].get(ticker) or {})
        lastrow = lr.get(max(lr)) if lr else None
        end_log = None
        if lastrow and (lastrow.get("price_date") or "")[:10] == end_d and lastrow.get("price"):
            try:
                end_log = float(lastrow["price"])
            except ValueError:
                pass
    ret = {"value": None, "why": None, "open": ut is None}
    if out["inn"]["price"] is None:
        ret["why"] = "innkurs mangler (ingen sluttkurs for innkursdatoen i Yahoo eller loggen)"
    elif end_px is None:
        ret["why"] = (("flere ulike kursdatoer i børsgruppen på Ut-dagen: utkurs ikke valgt" if out["ut"].get("ambig") else "sluttkurs ut mangler")
                      if ut else "ingen lukket sluttkurs ennå")
    elif pd_in and end_d and pd_in >= end_d and not ut:
        ret["why"] = "venter på første sluttkurs etter inn"
    else:
        r = end_px / out["inn"]["price"] - 1
        conf_in = y_in is not None and log_in is not None and abs(log_in / y_in - 1) <= CONFIRM_DEV
        conf_end = end_log is not None and abs(end_log / end_px - 1) <= CONFIRM_DEV
        if abs(r) >= JUMP and not (conf_in and conf_end):
            ret["why"] = f"hopp på {abs(r) * 100:.0f} % uten bekreftelse fra annen kilde (loggkurs)"
        else:
            ret["value"] = r
    out["end"] = {"price": end_px, "date": end_d}
    out["ret"] = ret
    # mot indeks: radens benchmark-felt, samme to datoer og samme kurser som aksjen
    out["bench"] = None
    bsym = (row.get("benchmark") or "").strip()
    if bsym and ret["value"] is not None and pd_in and end_d:
        bs = _bench_series(bsym)
        if bs.get(pd_in) and bs.get(end_d):
            out["bench"] = {"sym": bsym, "ex": ret["value"] - (bs[end_d] / bs[pd_in] - 1)}
    out["why_in"] = why_in(ticker, inn, c)
    out["why_out"] = why_out(ticker, ut, c) if ut else None
    return out


# ------------------------------------------------------------------------------------------------ html
def _chips(w: dict) -> str:
    if w["none"]:
        return f'<span class="pos-chip pos-none" title="{E(w["none"])}">–</span>'
    return "".join(f'<span class="pos-chip" title="{E(t)}">{E(x)}</span>' for x, t in w["chips"])


def card_html(d: dict) -> str:
    cur, p = d.get("cur") or "", d.get("period")
    now = d.get("now")
    mvhtml = ""
    if now:
        l1 = (f'<span class="pos-px">{E(_px(now[0], cur))}</span> <span class="pos-d">sluttkurs {E(_dm(now[1]))}</span>')
        mv = d.get("move")
        mvhtml = ""
        if mv:
            tip = f"Siste sluttkurs endret seg {mv['chg'] * 100:+.0f} % fra forrige sluttkurs ({_dm(mv['prev_date'])}). Ikke kryssjekket mot annen kilde."
            if mv.get("url"):
                mvhtml = (f'<p class="pos-mv" title="{E(tip)}">{MOVE_TEXT} · <a href="{E(mv["url"])}" rel="noopener">kilde ↗</a></p>')
            else:
                mvhtml = f'<p class="pos-mv" title="{E(tip)}">{MOVE_TEXT}</p>'
    else:
        l1 = '<span class="pos-px pos-na" title="ingen lukket sluttkurs i Yahoo-serien">–</span>'
    rows = [f'<p class="pos-1">{l1}<span class="pos-h">Posisjon</span></p>'] + ([mvhtml] if mvhtml else [])
    if not p:
        rows.append('<p class="pos-2"><span class="pos-na" title="tickeren har aldri stått på kandidatlista i loggen">–</span> '
                    '<span class="pos-d">ikke på kandidatlista</span></p>')
        return _wrap(rows)
    inn, ut, end = d["inn"], d["ut"], d["end"]
    lead = "På lista fra før" if inn.get("first") else "Inn"
    t_first = ' title="Loggstart: tickeren kan ha stått på lista før"' if inn.get("first") else ""

    def part(label, x):
        if x["price"] is None:
            why = "flere ulike kursdatoer i børsgruppen på Ut-dagen: utkurs ikke valgt" if x.get("ambig") else "sluttkurs mangler i Yahoo og loggen"
            return f'{label} {E(_dm(x["date"]))} <span class="pos-na" title="{why}">til –</span>'
        tt = ' title="kurs fra logg: Yahoo mangler datoen"' if x.get("src") == "logg" else ""
        return (f'{label} {E(_dm(x["date"]))} til <b{tt}>{E(_px(x["price"], cur))}</b> '
                f'<span class="pos-d">({E("sluttkurs " + _dm(x["px_date"]) if x["px_date"] else "dato mangler")})</span>')
    s2 = f'<span class="pos-in"{t_first}>{part(lead, inn).rstrip()}</span>'
    if ut:
        s2 += f'<span class="pos-out">{part("Ut", ut)}</span>'
    else:
        s2 += '<span class="pos-out">på lista nå</span>'
    rows.append(f'<p class="pos-2">{s2}</p>')
    r = d["ret"]
    label = ("Avkastning inn–ut" if ut else ("siden loggstart" if inn.get("first") else "siden inn"))
    if r["value"] is None:
        s3 = f'{label} <span class="pos-na" title="{E(r["why"] or "")}">–</span>'
    else:
        txt, cls = _pct(r["value"])
        s3 = f'{label} <span class="pos-r {cls}">{E(txt)}</span>'
    if not ut:
        s3 += ' <span class="pos-d">· åpen, ikke endelig</span>'
    if d.get("bench"):
        b = d["bench"]
        s3 += f'<span class="pos-d pos-bench">mot indeks ({E(b["sym"])}) {E(_pp(b["ex"]))}</span>'
    rows.append(f'<p class="pos-3">{s3}</p>')
    rows.append(f'<p class="pos-w"><span class="pos-l">Hvorfor inn:</span> {_chips(d["why_in"])}</p>')
    if ut:
        rows.append(f'<p class="pos-w"><span class="pos-l">Hvorfor ut:</span> {_chips(d["why_out"])}</p>')
    return _wrap(rows)


def _wrap(rows: list[str]) -> str:
    return f'<section class="card pos" id="posisjon" aria-label="Posisjon">{"".join(rows)}</section>'


NEXT_FILE = ROOT / "site_config" / "neste_rapport_oslo.csv"   # statisk, bare offentlige felt (Newsweb-finanskalender); ingen henting i nattkjøringen


def load_next(path=None, today: str | None = None) -> dict:
    """{ticker: {date, type, url, published}} fra den statiske filen. Datoer før i dag droppes (da vises «–»)."""
    p = path or NEXT_FILE
    if not p.exists():
        return {}
    today = today or date.today().isoformat()
    out = {}
    with p.open(newline="") as f:
        for r in csv.DictReader(f):
            if r.get("ticker") and (r.get("report_date") or "") >= today:
                out[r["ticker"]] = {"date": r["report_date"], "type": r.get("report_type") or "rapport",
                                    "url": r.get("url") or "", "published": r.get("published") or ""}
    return out


def next_report_html(ticker: str, data: dict | None = None) -> str:
    """«Neste rapport» (64 px). AnalBot 14.12: CLEAR bare for Oslo (.OL); USA skjult (ingenting rendres). Ingen EPS/estimater.
    Linje 1 16 px fet «Planlagt <type> dd.mm»; linje 2 grå 12 px «fra finanskalender publisert dd.mm.åååå ↗» (lenke til Newsweb-meldingen, 44 px ved 390).
    Ingen dato: «–»."""
    if not ticker.endswith(".OL"):
        return ""
    if not data or not data.get("date"):
        return ('<section class="card pos-next" aria-label="Neste rapport"><p class="pn-1"><span class="pos-na" '
                'title="ingen fremtidig rapportdato i siste finanskalender">–</span></p></section>')
    l1 = f'<p class="pn-1">Planlagt {E(data.get("type") or "rapport")} {E(_dm(data["date"]))}</p>'
    txt = "fra finanskalender" + (f' publisert {E(_dmy(data["published"]))}' if data.get("published") else "")
    url = str(data.get("url") or "")
    l2 = (f'<a class="pn-2" href="{E(url)}" rel="noopener">{txt} ↗</a>' if url.startswith("https://newsweb.oslobors.no/")
          else f'<p class="pn-2">{txt}</p>')
    return f'<section class="card pos-next" aria-label="Neste rapport">{l1}{l2}</section>'


def row_html(ticker: str, series, periods: list[dict], cur: str = "") -> str:
    """Posisjon-raden: kortet til venstre (2/3 ved 1280), høyre tredjedel reservert for «Neste rapport» (skjult)."""
    d = compute(ticker, series, periods, cur)
    REGISTRY[ticker] = {"l1": d["now"] is not None, "period": bool(d.get("period")),
                        **({"l2_inn": d["inn"]["price"] is not None, "l2_ut": (None if not d["ut"] else d["ut"]["price"] is not None),
                            "l3": d["ret"]["value"] is not None, "l3_why": d["ret"]["why"], "open": d["ut"] is None,
                            "l4": not d["why_in"]["none"], "l4_why": d["why_in"]["none"],
                            "l5": None if not d["ut"] else (not d["why_out"]["none"]), "l5_why": (d["why_out"] or {}).get("none"),
                            "bench": bool(d["bench"]), "ret": d["ret"]["value"]} if d.get("period") else {})}
    return f'<div class="pos-row">{card_html(d)}{next_report_html(ticker, load_next_cached().get(ticker))}</div>'


def next_row_html(ticker: str, series, periods: list[dict], cur: str = "") -> str:
    """UxBot 22.12: «Posisjon»-kortet er fjernet fra tickersiden (kurs/status/Hvorfor inn står i grafheaderen).
    REGISTRY fylles fortsatt (samme tallregler); bare «Neste rapport» rendres her."""
    row_html(ticker, series, periods, cur)
    nr = next_report_html(ticker, load_next_cached().get(ticker))
    return f'<div class="pos-row pos-row-nr">{nr}</div>' if nr else ""


CSS = """
.pos-row.pos-row-nr{grid-template-columns:minmax(0,1fr)}.pos-row.pos-row-nr>.pos-next{grid-column:1}
.pos-row{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin:0 0 12px}
@media(min-width:900px){.pos-row{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}.pos-row>.pos{grid-column:1}.pos-row>.pos-next{grid-column:2}}
main .card.pos{margin:0;padding:10px 12px;color:#e6edf3}
.pos p{margin:0}.pos-1{display:flex;align-items:baseline;gap:8px;font-size:20px;line-height:26px;font-weight:700}
.pos-px{font-variant-numeric:tabular-nums}.pos-h{margin-left:auto;font-size:12px;line-height:16px;font-weight:400;color:#94a3b8;text-transform:uppercase;letter-spacing:.04em}
.pos-d{font-size:13px;line-height:18px;font-weight:400;color:#94a3b8}.pos-2 .pos-d{font-size:12px}
.pos-2{font-size:14px;line-height:20px;margin-top:2px}.pos-2 b{font-weight:600;font-variant-numeric:tabular-nums}.pos-in,.pos-out{display:block}
.pos-3{font-size:16px;line-height:22px;margin-top:4px}.pos-3 .pos-d{font-size:13px}
main .pos-r{font-weight:700;font-variant-numeric:tabular-nums}
main .pos-up,main .rv.rup,main .rn.rup,main .rup{color:#4ade80}main .pos-dn,main .rv.rdn,main .rn.rdn,main .rdn{color:#f87171}main .pos-0,main .rv.r0,main .rn.r0,main .r0,main .pos-na{color:#94a3b8}
.pos-w{display:flex;flex-wrap:wrap;align-items:center;gap:4px 6px;margin-top:6px;font-size:12px;line-height:16px;color:#94a3b8;max-height:52px;overflow:hidden}
.pos-l{color:#94a3b8;margin-right:2px}
main .ov-fl .ov-ret.tup,main .ov-ct .ov-ret.tup,main table.kt .up,main .mine-tile .up{color:#4ade80}main .ov-fl .ov-ret.tdn,main .ov-ct .ov-ret.tdn,main table.kt .down,main .mine-tile .dn{color:#f87171}
main .src-grey{margin:6px 0 12px;font-size:12px;line-height:16px;color:#94a3b8}main .src-grey p{display:inline;margin:0;font-size:12px;line-height:16px;color:#94a3b8}
main .src-grey p.src-line.src-bad{color:#fdba74}main .src-grey p::after{content:" · "}main .src-grey p:last-child::after{content:""}main .src-grey p.catdisc.rk-status{white-space:normal}
main .card.pos-next{margin:0;padding:0 12px;height:64px;box-sizing:border-box;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
.pn-1{margin:0;font-size:16px;line-height:16px;font-weight:700}
.pn-2{display:flex;align-items:center;min-height:24px;margin:0;font-size:12px;line-height:16px;color:#94a3b8}a.pn-2{text-decoration:none}
@media(max-width:599px){a.pn-2{min-height:44px}}
.pos-bench{display:block;white-space:nowrap}.pos-out{white-space:nowrap}.pos-in{white-space:nowrap}
.pos-h{flex:none}.pos-1 .pos-d{white-space:nowrap}
p.pos-mv{margin:0;font-size:12px;line-height:16px;font-weight:400;color:#94a3b8}.pos-mv a{color:#94a3b8;text-decoration:underline}
.pos-chip{display:inline-block;padding:1px 8px;border:1px solid #3b4757;border-radius:999px;background:#111821;color:#94a3b8;font-size:12px;line-height:16px;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.pos-none{border-style:dashed}
@media(max-width:599px){main .card.pos{padding:8px 12px}.pos-1{font-size:20px}}
"""
