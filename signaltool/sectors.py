"""Oslo-sektorer (eksperimentell): målbare drivere + kandidater screenet med AnalBots CLEAR/FLAG-regler.

Ingen «Kjøp»: CLEAR betyr bare at alle fem nøkkeltall-regler holder i siste tilgjengelige data.
Manglende tall => FLAG på den regelen (vi finner ikke opp tall).
Fundamentaldata hentes med yfinance og lagres i signaltool/sector_fundamentals.json
(oppdater: python3 -m signaltool.sectors).
"""
from __future__ import annotations
import html
import json
import re
from datetime import date
from pathlib import Path

FUND_PATH = Path(__file__).with_name("sector_fundamentals.json")


def _E(x):
    return html.escape("" if x is None else str(x))


def _d(name, source, url, how):
    return {"name": name, "source": source, "url": url, "how": how}


SECTORS: dict[str, dict] = {
    "energi": dict(
        name="Energi / olje og gass", file="sektor_energi",
        drivers=[_d("Brent-pris (USD/fat)", "ICE via Yahoo (BZ=F)", "https://finance.yahoo.com/quote/BZ%3DF", "Månedssnitt og endring 12 mnd."),
                 _d("Gasspris Europa (TTF, EUR/MWh)", "ICE Endex", "https://www.theice.com/products/27996665/Dutch-TTF-Gas-Futures", "Front-måned, endring 12 mnd."),
                 _d("Investeringer på sokkelen (mrd NOK)", "SSB investeringsundersøkelse olje og gass", "https://www.ssb.no/energi-og-industri/olje-og-gass/statistikk/investeringar-i-olje-og-gassverksemd-industri-og-energiforsyning", "Kvartalsvis anslag for neste år vs. i år.")],
        prose=("Inntektene til produsentene følger olje- og gasspris nesten direkte. Leverandørene (rigg, subsea, service) følger heller "
               "investeringene på sokkelen, som henger etter prisene med 1–2 år. Skatteregimet (78 % særskatt) gjør at staten tar mesteparten av en prisoppgang."),
        tickers=["EQNR.OL", "AKRBP.OL", "VAR.OL", "DNO.OL", "OKEA.OL", "SUBC.OL", "TGS.OL", "AKSO.OL", "BWO.OL"]),
    "sjomat": dict(
        name="Sjømat", file="sektor_sjomat",
        drivers=[_d("Laksepris (NOK/kg)", "SSB eksportpris fersk laks, uke", "https://www.ssb.no/jord-skog-jakt-og-fiskeri/fiske/statistikk/eksport-av-laks", "Ukespris vs. samme uke i fjor."),
                 _d("Eksportvolum laks (tonn)", "Sjømatrådet", "https://seafood.no/markedsinnsikt/", "Månedlig volum, endring 12 mnd."),
                 _d("EURNOK", "Norges Bank", "https://www.norges-bank.no/tema/Statistikk/Valutakurser/", "Svakere krone = høyere pris i NOK.")],
        prose=("Lakseprisen bestemmes av tilbud: biologi (lus, dødelighet) og konsesjoner begrenser veksten i volum. "
               "Grunnrenteskatt (25 %) siden 2023 og trafikklyssystemet styrer hvor mye selskapene kan vokse i Norge."),
        tickers=["MOWI.OL", "SALM.OL", "LSG.OL", "GSF.OL", "BAKKA.OL", "AUSS.OL", "NRS.OL"]),
    "shipping": dict(
        name="Shipping", file="sektor_shipping",
        drivers=[_d("Baltic Dry Index", "Baltic Exchange", "https://www.balticexchange.com/", "Daglig indeks, 30-dagers snitt."),
                 _d("Tankrater (VLCC/MR, USD/dag)", "Clarksons / selskapenes kvartalsrapporter", "https://www.clarksons.com/", "Oppnådde rater i kvartalsrapport vs. forrige kvartal."),
                 _d("Ordrebok i % av flåten", "Clarksons / selskapspresentasjoner", "https://www.clarksons.com/", "Høy ordrebok = mer tonnasje om 2–3 år = lavere rater.")],
        prose=("Ratene settes av forholdet mellom etterspørsel (tonn × distanse) og flåtestørrelse. Krig, sanksjoner og omveier (Suez/Rødehavet) øker distansen. "
               "Inntjeningen er svært syklisk; høy utbytte i gode år er ikke et tegn på varig vekst."),
        tickers=["FRO.OL", "HAFNI.OL", "WAWI.OL", "MPCC.OL", "BWLPG.OL", "HAUTO.OL", "OET.OL", "2020.OL"]),
    "forsvar": dict(
        name="Forsvar", file="sektor_forsvar",
        drivers=[_d("NATO-landenes forsvarsutgifter (% av BNP)", "NATO Defence Expenditure", "https://www.nato.int/cps/en/natohq/topics_49198.htm", "Årlig tall; mål 2 % → 3,5 %."),
                 _d("Norsk forsvarsbudsjett (mrd NOK)", "Regjeringen, Prop. 1 S (FD)", "https://www.regjeringen.no/no/dep/fd/", "Vedtatt budsjett vs. i fjor, langtidsplanen."),
                 _d("Ordrereserve", "Selskapenes kvartalsrapporter / Newsweb", "https://newsweb.oslobors.no/", "Ordrereserve vs. 12 mnd. siden.")],
        prose=("Etterspørselen kommer fra statsbudsjetter, som økte etter 2022. Kontrakter er lange og kommer i klumper, så ordrereserven sier mer enn ett kvartal. "
               "Mye av økningen kan allerede være priset inn. Se også temakartet Forsvar."),
        tickers=["KOG.OL", "KIT.OL", "NORBT.OL", "NTI.OL"]),
    "bank": dict(
        name="Bank og finans", file="sektor_bank",
        drivers=[_d("Styringsrenten", "Norges Bank", "https://www.norges-bank.no/tema/pengepolitikk/Styringsrenten/", "Nivå og rentebane fra siste pengepolitiske rapport."),
                 _d("Kredittvekst (K2)", "SSB", "https://www.ssb.no/bank-og-finansmarked/finansinstitusjonar-og-andre-finansielle-foretak/statistikk/kredittindikatoren", "12-måneders vekst."),
                 _d("Tap på utlån / mislighold", "Finanstilsynet, bankenes rapporter", "https://www.finanstilsynet.no/", "Tap i % av utlån per kvartal.")],
        prose=("Bankene tjener på forskjellen mellom utlåns- og innskuddsrente, som øker når styringsrenten er høy. Det motsatte gjelder når renten kuttes. "
               "Kredittap øker ved arbeidsledighet."),
        tickers=["DNB.OL", "STB.OL", "GJF.OL", "SB1NO.OL", "MING.OL", "NONG.OL", "SPOL.OL", "PROT.OL"]),
    "industri": dict(
        name="Industri og teknologi", file="sektor_industri",
        drivers=[_d("Innkjøpssjefsindeks (PMI) Europa/Norge", "S&P Global / NIMA", "https://www.pmi.spglobal.com/", "Månedlig, over/under 50."),
                 _d("Halvlederomsetning", "SIA (Semiconductor Industry Association)", "https://www.semiconductors.org/", "Global omsetning, 3-mnd snitt vs. i fjor."),
                 _d("Ordreinngang i industrien", "SSB", "https://www.ssb.no/energi-og-industri/industri/statistikk/ordrestatistikk", "Kvartalsvis indeks.")],
        prose=("Kontraktsprodusenter og teknologiselskaper følger investeringssyklusen i industri, elektronikk og forsvar. "
               "Lagernedbygging hos kunder gir svingninger selv når langsiktig etterspørsel er stabil."),
        tickers=["KIT.OL", "NOD.OL", "TOM.OL", "AKER.OL", "VEI.OL", "AFG.OL", "SCATC.OL"]),
    "materialer": dict(
        name="Materialer / metaller", file="sektor_materialer",
        drivers=[_d("Aluminiumspris (USD/tonn)", "LME", "https://www.lme.com/en/metals/non-ferrous/lme-aluminium", "Månedssnitt, endring 12 mnd."),
                 _d("Strømpris Norden (NOK/MWh)", "Nord Pool", "https://www.nordpoolgroup.com/", "Systempris; kostnad for kraftkrevende industri."),
                 _d("Gjødselpris (urea)", "Verdensbanken Pink Sheet", "https://www.worldbank.org/en/research/commodity-markets", "Månedlig pris.")],
        prose=("Metall- og gjødselprodusenter tjener på differansen mellom produktpris og kostnad for energi og råvarer. "
               "Norske verk har billig vannkraft på lange kontrakter. Sjeldne jordarter: ingen notert produsent med omsetning på Oslo Børs per i dag (se USAR-diskusjonen)."),
        tickers=["NHY.OL", "YAR.OL", "ELK.OL", "BRG.OL"]),
}

RULES = [  # (key, kolonneoverskrift med grense, langtekst)
    ("growth", "Vekst >10 %/år", "Omsetningsvekst > 10 %/år (3 år)"),
    ("fcf", "FCF >0", "Positiv fri kontantstrøm"),
    ("roic", "ROIC >10 %", "ROIC > 10 % (grovt anslag)"),
    ("dilution", "Utvanning <3 %/år", "Aksjeøkning < 3 %/år"),
    ("debt", "Gjeld/EBITDA <3", "Netto gjeld / EBITDA < 3"),
]
BANK_RULES = [
    ("roe", "ROE >10 %", "Egenkapitalavkastning > 10 %"),
    ("cost_income", "Kost/inntekt <50 %", "Kostnad / inntekt < 50 %"),
    ("loan_loss", "Utlånstap <0,3 %", "Utlånstap < 0,3 % av utlån (kvartalsrapport)"),
    ("cet1", "CET1 ≥ krav+1pp", "Ren kjernekapital minst 1 pp over kravet (kvartalsrapport)"),
    ("dilution", "Utvanning <3 %/år", "Aksjeøkning < 3 %/år"),
]
QUARTERLY = {"loan_loss", "cet1"}
ROUGH = {"roic"}


def rules_for(key: str):
    return BANK_RULES if key == "bank" else RULES


def evaluate(f: dict | None, bank: bool = False) -> dict:
    """CLEAR bare hvis ALLE regler har tall OG består. Ett brudd => FAIL. Ellers manglende tall => MISSING.
    Returns {'status': 'CLEAR'|'FAIL'|'MISSING', 'failed', 'missing', 'checks'}."""
    f = f or {}
    def chk(v, ok):
        return None if v is None else bool(ok(v))
    if bank:
        cet1 = None if f.get("cet1") is None or f.get("cet1_req") is None else f["cet1"] - f["cet1_req"]
        checks = {
            "roe": chk(f.get("roe"), lambda v: v > 0.10),
            "cost_income": chk(f.get("cost_income"), lambda v: v < 0.50),
            "loan_loss": chk(f.get("loan_loss"), lambda v: v < 0.003),
            "cet1": chk(cet1, lambda v: v >= 0.01),
            "dilution": chk(f.get("shares_cagr3"), lambda v: v < 0.03),
        }
    else:
        nde = f.get("net_debt_ebitda")
        if nde is None and f.get("net_debt") is not None and f["net_debt"] <= 0:
            nde = 0.0                                     # netto kontanter: oppfyller gjeldsregelen
        checks = {
            "growth": chk(f.get("rev_cagr3"), lambda v: v > 0.10),
            "fcf": chk(f.get("fcf"), lambda v: v > 0),
            "roic": chk(f.get("roic"), lambda v: v > 0.10),
            "dilution": chk(f.get("shares_cagr3"), lambda v: v < 0.03),
            "debt": chk(nde, lambda v: v < 3),
        }
    failed = [k for k, v in checks.items() if v is False]
    missing = [k for k, v in checks.items() if v is None]
    status = "FAIL" if failed else ("MISSING" if missing else "CLEAR")
    return {"status": status, "failed": failed, "missing": missing, "checks": checks}


# ---------------- fetch (yfinance) ----------------
def _row(df, *names):
    for n in names:
        if df is not None and n in df.index:
            s = df.loc[n].dropna()
            if len(s):
                return s.sort_index()
    return None


def fetch_one(t: str) -> dict:
    import yfinance as yf
    tk = yf.Ticker(t)
    inc, cf, bs = tk.income_stmt, tk.cashflow, tk.balance_sheet
    out = {"ticker": t, "name": None}
    try:
        out["name"] = (tk.info or {}).get("shortName")
    except Exception:
        pass
    rev = _row(inc, "Total Revenue", "Operating Revenue")
    if rev is not None and len(rev) >= 4 and rev.iloc[-4] > 0 and rev.iloc[-1] > 0:
        out["rev_cagr3"] = float((rev.iloc[-1] / rev.iloc[-4]) ** (1 / 3) - 1)
    fcf = _row(cf, "Free Cash Flow")
    if fcf is not None:
        out["fcf"] = float(fcf.iloc[-1])
    ebit, tax_rate = _row(inc, "EBIT", "Operating Income"), _row(inc, "Tax Rate For Calcs")
    eq, debt, cash = _row(bs, "Stockholders Equity"), _row(bs, "Total Debt"), _row(bs, "Cash And Cash Equivalents")
    if ebit is not None and eq is not None:
        ic = float(eq.iloc[-1]) + (float(debt.iloc[-1]) if debt is not None else 0) - (float(cash.iloc[-1]) if cash is not None else 0)
        tr = float(tax_rate.iloc[-1]) if tax_rate is not None else 0.22
        if ic > 0:
            out["roic"] = float(ebit.iloc[-1]) * (1 - tr) / ic
    sh = _row(inc, "Diluted Average Shares", "Basic Average Shares")
    if sh is None:
        sh = _row(bs, "Ordinary Shares Number", "Share Issued")
    if sh is not None and len(sh) >= 2 and sh.iloc[0] > 0:
        n = min(3, len(sh) - 1)
        out["shares_cagr3"] = float((sh.iloc[-1] / sh.iloc[-1 - n]) ** (1 / n) - 1)
    ebitda = _row(inc, "EBITDA", "Normalized EBITDA")
    if debt is not None:
        nd = float(debt.iloc[-1]) - (float(cash.iloc[-1]) if cash is not None else 0)
        out["net_debt"] = nd
        if ebitda is not None and float(ebitda.iloc[-1]) > 0:
            out["net_debt_ebitda"] = nd / float(ebitda.iloc[-1])
    ni = _row(inc, "Net Income", "Net Income Common Stockholders")
    if ni is not None and eq is not None and float(eq.iloc[-1]) > 0:
        out["roe"] = float(ni.iloc[-1]) / float(eq.iloc[-1])
    opx = _row(inc, "Operating Expense", "Selling General And Administration")
    if opx is not None and rev is not None and float(rev.iloc[-1]) > 0 and t in SECTORS["bank"]["tickers"]:
        out["cost_income"] = float(opx.iloc[-1]) / float(rev.iloc[-1])
    if rev is not None:
        out["fy"] = str(rev.index[-1])[:10]
    return out


# AnalBot 28.11 runde 3 (4): hver driver får datoen til siste observasjon fra kilden. Bare drivere med en maskinlesbar, gratis kilde
# hentes; resten har ingen dato og står som «Mangler data» (vi finner ikke opp datoer).
NB_UA = {"User-Agent": "Mozilla/5.0 (signal-tool; github.com/Feelwet/signal-tool)", "Accept": "text/csv"}
DRIVER_SOURCES: dict[str, tuple] = {   # "sektor:indeks" → (type, id)
    "energi:0": ("yahoo", "BZ=F"),      # Brent
    "energi:1": ("yahoo", "TTF=F"),     # TTF-gass (ICE Endex via Yahoo)
    "sjomat:2": ("norgesbank", "EXR/B.EUR.NOK.SP"),   # EURNOK, Norges Bank
    "bank:0": ("norgesbank", "IR/B.KPRA.SD."),        # styringsrenten, Norges Bank
}


def driver_date_from_series(h):
    """Dato og verdi fra siste sluttkurs i dagsserien, ikke fra hentetidspunktet."""
    import pandas as pd
    s = h.dropna()
    if getattr(s, "empty", len(s) == 0):
        raise ValueError("ingen kurser")
    idx = s.index[-1]
    d = idx.date() if hasattr(idx, "date") else pd.Timestamp(idx).date()
    return str(d), float(s.iloc[-1])


def _driver_yahoo(sym: str) -> dict:
    import yfinance as yf
    d, v = driver_date_from_series(yf.Ticker(sym).history(period="15d")["Close"])
    return {"date": d, "value": v, "series": f"Yahoo {sym}"}


def _driver_norgesbank(path: str) -> dict:
    import csv
    import io
    import requests
    r = requests.get(f"https://data.norges-bank.no/api/data/{path}?format=csv&lastNObservations=1&locale=en", headers=NB_UA, timeout=(10, 25))
    r.raise_for_status()
    rows = [x for x in csv.reader(io.StringIO(r.text), delimiter=";") if x]
    head, last = rows[0], rows[-1]
    return {"date": last[head.index("TIME_PERIOD")][:10], "value": float(last[head.index("OBS_VALUE")]), "series": f"Norges Bank {path}"}


def fetch_drivers(prev: dict | None = None, fetchers: dict | None = None) -> dict:
    """{'sektor:i': {'date','value','series'}}. Feiler en kilde, beholdes forrige hentede verdi med sin egen (gamle) dato; finnes ingen, utelates den."""
    f = {"yahoo": _driver_yahoo, "norgesbank": _driver_norgesbank, **(fetchers or {})}
    out = dict(prev or {})
    for k, (typ, ident) in DRIVER_SOURCES.items():
        try:
            out[k] = f[typ](ident)
        except Exception:
            pass
    return out


def fetch_all(path: Path = FUND_PATH, fetchers: dict | None = None) -> dict:
    tickers = sorted({t for S in SECTORS.values() for t in S["tickers"]})
    data = {}
    for t in tickers:
        try:
            data[t] = fetch_one(t)
        except Exception as ex:
            data[t] = {"ticker": t, "error": str(ex)[:120]}
    from datetime import datetime
    prev = load(path).get("drivers") or {}
    doc = {"asof": date.today().isoformat(), "fetched": datetime.now().strftime("%Y-%m-%d %H:%M"), "source": "Yahoo Finance via yfinance (årsregnskap)",
           "drivers": fetch_drivers(prev, fetchers), "data": data}
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    return doc


def load(path: Path = FUND_PATH) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {"asof": None, "data": {}}


# ---------------- html ----------------
DISCLAIMER = ("Eksperimentelt utvalg: illustrerer eksponering mot sektoren, ikke investeringsråd. «Oppfyller krav» ≠ Kjøp, og tema alene ≠ Kjøp. "
              "Reglene er ikke bakovertestet; listen ble frosset 24.10.2026 for framovertest med første måling i januar 2027.")
FORWARD_PATH = Path(__file__).resolve().parent.parent / "logs" / "sector_forward.json"
FORWARD_TXT = "Framovertest: Frosset 24.10.2026, første måling jan 2027"
PE_FOOTNOTE = "Kilde: Yahoo trailing P/E (beregnet kun over selskaper med P/E > 0; viser «–» ved færre enn 3 gyldige)."
BASKET_NOTES = {
    "shipping": "Oslo-kurv (NOK) · 8 aksjer",
    "sjomat": "Oslo-kurv (NOK) · 6 av 7; NRS.OL mangler kurs",
}
CSS = """<style>
.sec-top{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 14px}
.sec-top h1{margin:0;font-size:24px;line-height:1.2}
.sec-tag{color:var(--mut);font-size:13px;margin:4px 0 0}
.sec-pill-date{display:inline-flex;align-items:center;padding:5px 10px;border-radius:999px;border:1px solid var(--line);background:rgba(15,21,36,.72);color:var(--mut);font-size:12px;white-space:nowrap}
.sec-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0 0 14px}
.sec-kpi{background:rgba(15,21,36,.72);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:3px;min-width:0}
.sec-kpi-l{font-size:12px;color:var(--mut)}
.sec-kpi-v{font-size:19px;font-weight:700;line-height:1.25;font-variant-numeric:tabular-nums;color:var(--ink)}
.sec-kpi-v.up{color:var(--up)}.sec-kpi-v.down{color:var(--down)}
.sec-kpi-s{font-size:12px;color:var(--mut);line-height:1.35}
.sec-ctrl{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:0 0 14px}
.sec-pills,.sec-tf{display:flex;gap:6px;flex-wrap:wrap}
.sec-pills button,.sec-tf button,.sec-tabs button{min-height:36px;padding:6px 12px;border-radius:999px;border:1px solid var(--line);background:rgba(15,21,36,.72);color:var(--ink);font:inherit;font-size:13px;cursor:pointer}
.sec-pills button.active,.sec-tf button.active,.sec-tabs button.active{background:rgba(108,182,255,.16);border-color:var(--acc);color:var(--acc);font-weight:600}
.sec-tabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px;border-bottom:1px solid var(--line);padding-bottom:10px}
.sec-panel{display:none}.sec-panel.active{display:block}
.scards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.scard{display:flex;flex-direction:column;gap:6px;text-decoration:none;color:inherit;border:1px solid var(--line);border-radius:10px;padding:14px;background:rgba(15,21,36,.72);min-width:0}
.scard:hover,.scard:focus-within{border-color:var(--acc)}
.scard-head{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}
.scard-head h3{margin:0;font-size:16px;line-height:1.3}
.scard-l{color:inherit;text-decoration:none;display:block}
.scard-src{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;line-height:1.35;white-space:nowrap;border:1px solid var(--line);color:var(--mut)}
.scard-src.etf{border-color:rgba(108,182,255,.35);color:var(--acc);background:rgba(108,182,255,.1)}
.scard-src.basket{border-color:rgba(251,191,36,.35);color:#fbbf24;background:rgba(251,191,36,.1)}
.sec-spark-wrap{margin:2px 0 4px}
.sec-spark-row{display:flex;justify-content:space-between;align-items:baseline;font-size:12px;color:var(--mut);margin-bottom:4px;font-variant-numeric:tabular-nums}
.sec-spark-pct{font-weight:700;font-size:13px}.sec-spark-pct.up{color:var(--up)}.sec-spark-pct.down{color:var(--down)}
.sec-spark-svg{width:100%;height:54px;display:block}
.scard-drv{margin:4px 0 8px;padding-left:16px;font-size:12px;line-height:1.45}
.scard-badges{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:6px}
.sb{display:inline-block;border-radius:999px;padding:2px 8px;font-size:12px;line-height:1.35;font-weight:600;border:1px solid;white-space:nowrap;background:transparent}
.sb.clear{color:var(--up);border-color:rgba(74,222,128,.45);background:rgba(74,222,128,.1)}
.sb.fail{color:var(--down);border-color:rgba(248,113,113,.45);background:rgba(248,113,113,.08)}
.sb.miss{font-size:12px;line-height:1.35;color:var(--mut);border:1px dashed var(--line)}
.ok{color:var(--up)}.no{color:var(--down)}.na{color:var(--mut)}.rough{border-bottom:1px dotted;cursor:help}
.flt{margin:10px 0;display:flex;flex-wrap:wrap;gap:6px}.flt button{min-height:36px;padding:5px 12px;border:1px solid var(--line);border-radius:999px;background:rgba(15,21,36,.72);color:inherit;cursor:pointer;font:inherit;font-size:13px}
.flt button[aria-pressed=true]{background:rgba(108,182,255,.16);border-color:var(--acc);color:var(--acc);font-weight:600}
.src{font-size:12px;color:var(--mut)}
.sec-back{display:inline-flex;align-items:center;gap:6px;min-height:36px;color:var(--acc);text-decoration:none;font-size:13px;margin-bottom:8px}
.sec-back:hover{text-decoration:underline}
.sec-caveat{margin-top:14px;padding:12px 14px;border-radius:10px;border:1px solid var(--line);border-left:3px solid var(--warn);background:rgba(251,191,36,.07);font-size:13px;line-height:1.5;color:var(--ink)}
.sec-foot{margin:8px 0 0;font-size:12px;color:var(--mut);line-height:1.45}
.sec-mob-cards{display:none;flex-direction:column;gap:10px;margin-top:10px}
.sec-mcard{border:1px solid var(--line);border-radius:10px;padding:12px;background:rgba(15,21,36,.72)}
.sec-mcard-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:6px}
.sec-mcard-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 10px;font-size:12px}
.sec-mcard-grid dt{color:var(--mut)}.sec-mcard-grid dd{margin:0;font-variant-numeric:tabular-nums}
.tv{color:var(--acc,#6cb6ff);text-decoration:none;white-space:nowrap}.tv:hover,.tv:focus{text-decoration:underline}
.tvcell{min-height:44px;height:44px}
.tscroll{overflow-x:auto;-webkit-overflow-scrolling:touch}.tscroll table{min-width:680px;width:100%}
.tscroll td:first-child,.tscroll th:first-child{position:sticky;left:0;background:var(--card,#151a24);z-index:1}
.sec-med-row td{background:rgba(108,182,255,.08);font-weight:600}
@media(max-width:1024px){.scards{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:768px){
  .sec-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
  .scards{grid-template-columns:1fr}
  .sec-pills button,.sec-tf button,.sec-tabs button,.flt button,.sec-back{min-height:44px;min-width:44px}
  .sec-desk-tbl{display:none}
  .sec-mob-cards{display:flex}
  .tvcell a,.scard-head a.scard-l,.sec-mcard a.tv{display:inline-flex;align-items:center;min-height:44px;min-width:44px}
}
</style>"""
from .sector_index import CSS as _SIDX_CSS
CSS = CSS.replace("</style>", _SIDX_CSS + "</style>")
INFO_JS = ""  # felles TIP_JS i site.page
FILTER_JS = """<script>(()=>{
document.querySelectorAll('.flt button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('.flt button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  const f=b.dataset.f;
  document.querySelectorAll('[data-st]').forEach(r=>{r.style.display=(f==='all'||r.dataset.st===f)?'':'none';});
});
document.querySelectorAll('.sec-tabs button').forEach(b=>b.onclick=()=>{
  const t=b.dataset.tab;
  document.querySelectorAll('.sec-tabs button').forEach(x=>{const on=x===b;x.classList.toggle('active',on);x.setAttribute('aria-selected',String(on));});
  document.querySelectorAll('.sec-panel').forEach(p=>p.classList.toggle('active',p.id==='sec-panel-'+t));
});
})()</script>"""
LABEL = {"CLEAR": "Oppfyller krav", "FAIL": "Består ikke", "MISSING": "Mangler data"}
CLS = {"CLEAR": "clear", "FAIL": "fail", "MISSING": "miss"}

from urllib.parse import quote


def tv_symbol(ticker: str, exchange: str | None = None) -> str | None:
    """TradingView-symbol for en ticker, eller None hvis vi ikke kjenner børsen (da ingen lenke).
    US (ingen suffiks): EXCHANGE:SYM hvis børs er kjent i data, ellers bart symbol (TradingView løser selv)."""
    t = (ticker or "").strip().upper()
    if t.endswith(".OL"):
        base = t[:-3]
        return f"OSL:{base}" if base else None
    if t.endswith(".L"):
        base = t[:-2]
        return f"LSE:{base.replace('-', '.')}" if base else None
    if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", t):
        sym = t.replace("-", ".")
        ex = (exchange or "").strip().upper()
        return f"{ex}:{sym}" if ex else sym
    return None   # andre suffikser/ukjente: ingen lenke, vi gjetter ikke


def tv_url(ticker: str) -> str | None:
    s = tv_symbol(ticker)
    return f"https://www.tradingview.com/chart/?symbol={quote(s, safe='')}" if s else None


def tv_ext(ticker: str) -> str:
    """Ren ekstern TradingView-lenke til bruk inne på tickersiden (hvor tickersiden ikke skal lenke til seg selv)."""
    u = tv_url(ticker)
    if not u:
        return ""
    return (f'<a class="tv" href="{_E(u)}" target="_blank" rel="noopener" '
            f'aria-label="{_E(ticker)} – åpne graf på TradingView (ny fane)">Åpne graf på TradingView ↗</a>')


def tv_ticker(ticker: str) -> str:
    """Ticker-tekst i sektor- og tabellvisning: lenker til TradingView (ny fane) når børsen er kjent, ellers ren tekst."""
    u = tv_url(ticker)
    if not u:
        return f"<b>{_E(ticker)}</b>"
    return (f'<a class="tv" href="{_E(u)}" target="_blank" rel="noopener" title="Graf på TradingView" '
            f'aria-label="{_E(ticker)} – åpne graf på TradingView (ny fane)"><b>{_E(ticker)}</b> ↗</a>')


INFO = {
    "ticker": ("Selskap", "Klikk tickeren for ticker-detalj eller graf på TradingView."),
    "status": ("Status", "«Oppfyller krav» betyr at alle reglene har tall og er bestått, og det er ikke det samme som kjøp. «Består ikke» betyr at minst én regel er brutt, og «Mangler data» betyr at et tall mangler."),
    "fe": ("Siden 1. opptak", "Ren kursutvikling siden første dag på kandidatlista (uten kostnader/stop-loss), ikke porteføljeavkastning. «–» når tickeren ikke har vært på lista eller kursen mangler/holdes tilbake."),
    "pe": ("P/E (TTM)", "Yahoo trailing P/E (siste 12 mnd). Kun positive verdier (P/E > 0) inngår i sektormedianen."),
    "growth": ("Vekst 3 år", "Hvor mye omsetningen har økt per år de siste tre årene. Grensen er over 10 % i året."),
    "fcf": ("FCF", "Fri kontantstrøm er pengene selskapet sitter igjen med etter drift og investeringer. Den må være positiv."),
    "roic": ("ROIC", "Avkastning på kapitalen etter skatt viser hvor mye selskapet tjener på pengene som er investert i det. ≈ betyr grovt anslag. Grensen er over 10 %."),
    "dilution": ("Utvanning", "Hvor mye antall aksjer øker per år. Mange nye aksjer gjør eierandelen din mindre. Grensen er under 3 %."),
    "debt": ("Gjeld/EBITDA", "Netto gjeld (gjeld minus kontanter) delt på driftsresultat før avskrivninger. Under 3 består, og selskaper med mer kontanter enn gjeld består alltid."),
    "roe": ("ROE", "Egenkapitalavkastning er overskuddet delt på eiernes egne penger i banken. Grensen er over 10 %."),
    "cost_income": ("Kostnad/inntekt", "Andelen av inntektene som går til drift. Lavere er bedre, og grensen er under 50 %."),
    "loan_loss": ("Utlånstap", "Tap på lån i prosent av alle utlån. Grensen er under 0,3 %."),
    "cet1": ("CET1", "Ren kjernekapital er bankens buffer mot tap. Den må ligge minst 1 prosentpoeng over myndighetskravet."),
}


def sector_median_pe(values) -> tuple[float | None, int]:
    """AnalBot 21.12: sektormedian P/E beregnes kun over selskaper med P/E > 0. Returnerer (None, n) hvis n < 3."""
    valid = []
    for v in values or []:
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if x == x and x > 0:
            valid.append(x)
    n = len(valid)
    if n < 3:
        return None, n
    valid.sort()
    mid = n // 2
    med = valid[mid] if n % 2 == 1 else (valid[mid - 1] + valid[mid]) / 2.0
    return med, n


def fmt_pe(v: float | None) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "–"
    if not (x == x and x > 0):
        return "–"
    return f"{x:.1f}x".replace(".", ",")


def _fmt_signed_pct(v: float | None) -> tuple[str, str]:
    if v is None:
        return "–", ""
    p = round(v * 100.0, 1)
    if p == 0.0:
        return "0,0 %", ""
    sign = "+" if p > 0 else "\u2212"
    cls = "up" if p > 0 else "down"
    return f"{sign}{abs(p):.1f} %".replace(".", ","), cls


def _fmt_mcap_nok(v) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "–"
    if not (x == x and x > 0):
        return "–"
    if x >= 1e9:
        return f"{x / 1e9:.1f} mrd".replace(".", ",")
    return f"{x / 1e6:.0f} mill"


def _th(label: str, key: str, uid: str) -> str:
    name, text = INFO[key]
    from .site_layout import info_tip
    return f'<th>{_E(label)} {info_tip(text, name)}</th>'


def _pct(v):
    if v is None:
        return "–"
    p = v * 100.0
    if p < 0:
        return f"\u2212{abs(p):.1f} %".replace(".", ",")
    return f"{p:.1f} %".replace(".", ",")


def _badge(st, extra=""):
    return f'<span class="sb {CLS[st]}">{LABEL[st]}{extra}</span>'


def _status_badge(r):
    if r["status"] == "FAIL":
        return _badge("FAIL", f' · {len(r["failed"])} brudd')
    if r["status"] == "MISSING":
        return _badge("MISSING", f' · {len(r["missing"])} mangler')
    return _badge("CLEAR")


FUND_STALE_DAYS = 8   # AnalBot 28.11: sektordata hentes ukentlig; eldre enn 8 dager = varsel


def fund_stale(asof: str | None, today: date | None = None) -> bool:
    """Sektordataene (fetch_all) er eldre enn 8 dager, eller har ingen dato."""
    if not asof:
        return True
    try:
        return ((today or date.today()) - date.fromisoformat(str(asof)[:10])).days > FUND_STALE_DAYS
    except ValueError:
        return True


def is_stale(asof: str | None, today: date | None = None) -> bool:
    """Eldre enn ett kvartal (92 dager)."""
    if not asof:
        return True
    try:
        return ((today or date.today()) - date.fromisoformat(asof[:10])).days > 92
    except ValueError:
        return True


def _value(k, f):
    if k == "debt":
        nde = f.get("net_debt_ebitda")
        if nde is None and f.get("net_debt") is not None and f["net_debt"] <= 0:
            return "netto kontanter"
        return None if nde is None else f"{nde:.1f}x".replace(".", ",")
    if k == "fcf":
        return None if f.get("fcf") is None else ("positiv" if f["fcf"] > 0 else "negativ")
    if k == "cet1":
        return None if f.get("cet1") is None or f.get("cet1_req") is None else f"{(f['cet1']-f['cet1_req'])*100:+.1f} pp".replace("-", "\u2212").replace(".", ",")
    src = {"growth": "rev_cagr3", "dilution": "shares_cagr3", "loan_loss": "loan_loss"}.get(k, k)
    return None if f.get(src) is None else _pct(f[src])


def _cell(k, ok, f):
    v = _value(k, f)
    if ok is None:
        why = "kvartalsrapport" if k in QUARTERLY else "mangler data"
        return f'<td class="na">{why}</td>'
    v = _E(v)
    if k in ROUGH:
        v = f'<span class="rough" tabindex="0" title="Grovt anslag: EBIT×(1−skatt) / (egenkapital + gjeld − kontanter), siste årsregnskap">≈ {v}</span>'
    return f'<td class="{"ok" if ok else "no"}">{"✓" if ok else "✕"} {v}</td>'


def sector_rows(key: str, fund: dict) -> list[dict]:
    d = (fund or {}).get("data", {})
    return [{"ticker": t, "name": (d.get(t) or {}).get("name") or "", "f": d.get(t) or {}, **evaluate(d.get(t), key == "bank")}
            for t in SECTORS[key]["tickers"]]


def counts(key: str, fund: dict) -> dict:
    r = sector_rows(key, fund)
    return {st: sum(x["status"] == st for x in r) for st in ("CLEAR", "FAIL", "MISSING")} | {"n": len(r)}


def clear_list(fund: dict) -> dict:
    return {k: [r["ticker"] for r in sector_rows(k, fund) if r["status"] == "CLEAR"] for k in SECTORS}


def freeze_forward(fund: dict, frozen: str = "2026-10-24", path: Path = FORWARD_PATH) -> dict:
    """Fryser listen én gang (skriver ikke over en eksisterende frysing)."""
    if path.exists():
        return json.loads(path.read_text())
    doc = {"frozen": frozen, "first_measurement": "2027-01", "benchmark": ["sektorsnitt", "OSEBX"],
           "data_asof": fund.get("asof"), "clear": clear_list(fund),
           "note": "Framovertest: listen er frosset og måles hvert kvartal mot sektorsnitt og OSEBX. Ikke bakovertestet."}
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    return doc


def _dsrc(x, asof):
    """asof = datoen til siste observasjon fra kilden (fund['drivers']); ingen dato = «Mangler data» (aldri en hardkodet dato)."""
    stale = ' · <b>⏱ Utdatert</b>' if asof and is_stale(asof) else ""
    return f'<a href="{_E(x["url"])}">{_E(x["source"])}</a><div class="src">dato: {_E(asof or "Mangler data")}{stale}</div>'


def _sector_basis(key: str) -> tuple[str, str]:
    """Returner (type_slug, merke) med tydelig skille mellom US-ETF (USD) og Oslo-kurv (NOK)."""
    from . import sector_index as SI
    etf = SI.ETF.get(key)
    if etf:
        return "etf", f"US-ETF (USD) · {etf}"
    return "basket", BASKET_NOTES.get(key, f"Oslo-kurv (NOK) · {len(SECTORS[key]['tickers'])} aksjer")


def _spark_series(idx_doc: dict, key: str) -> dict:
    """Bygg 1M / 3M / 1Å-serier fra lukkede kurser i sector_index_closes.json (kun ekte data, aldri diktet opp)."""
    from . import sector_index as SI
    etf = SI.ETF.get(key)
    if not etf:
        return {}
    pts = SI.closed(idx_doc, etf)
    if len(pts) < 2:
        return {}
    out = {}
    for tf, steps in (("1M", 22), ("3M", 63), ("1Y", 252)):
        sl = pts if len(pts) <= steps else pts[-(steps + 1):]
        if len(sl) < 2 or not sl[0][1]:
            continue
        base = float(sl[0][1])
        pct = (float(sl[-1][1]) / base - 1.0) * 100.0
        step = max(1, len(sl) // 45)
        sampled = sl[::step]
        if sampled[-1] != sl[-1]:
            sampled.append(sl[-1])
        out[tf] = {
            "pct": round(pct, 1),
            "start": sl[0][0],
            "end": sl[-1][0],
            "vals": [round((float(v) / base - 1.0) * 100.0, 2) for _, v in sampled],
        }
    return out


def _svg_spark(vals: list[float], pct: float) -> str:
    if len(vals) < 2:
        return ""
    w, h, pad = 260, 52, 4
    mn, mx = min(vals), max(vals)
    span = max(1.0, mx - mn)
    sx = lambda i: pad + (i / (len(vals) - 1)) * (w - 2 * pad)
    sy = lambda v: pad + (1.0 - (v - mn) / span) * (h - 2 * pad)
    pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(vals))
    color = "#4ade80" if pct >= 0 else "#f87171"
    z_line = ""
    if mn <= 0 <= mx:
        zy = sy(0.0)
        z_line = f'<line x1="{pad}" y1="{zy:.1f}" x2="{w - pad}" y2="{zy:.1f}" stroke="rgba(148,163,184,0.22)" stroke-dasharray="3 3"/>'
    return (f'<svg class="sec-spark-svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'{z_line}<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/></svg>')


def _snap_decisions(snap: dict | None) -> dict[str, dict]:
    out = {}
    for e in (snap or {}).get("tickers") or []:
        t = e.get("ticker")
        if t:
            out[t] = e.get("decision") or {}
    return out


def _ticker_link_detail(ticker: str, ticker_pages: set[str] | None) -> str:
    from .site import slug
    if ticker_pages and slug(ticker) in ticker_pages:
        return f'<a class="tv" href="../ticker/{_E(slug(ticker))}.html"><b>{_E(ticker)}</b></a>'
    return tv_ticker(ticker)


def sector_html(key: str, fund: dict | None = None, *, snap: dict | None = None, fe_map: dict | None = None, ticker_pages: set[str] | None = None) -> str:
    fund = fund if fund is not None else load()
    S, R, asof = SECTORS[key], rules_for(key), fund.get("asof")
    dd = (fund or {}).get("drivers") or {}
    basis_type, basis_label = _sector_basis(key)
    dec_map = _snap_decisions(snap)
    fe_map = fe_map or {}
    from . import first_entry as FE
    from . import sector_index as SI
    idx = SI.load()
    sp = _spark_series(idx, key)
    y1 = sp.get("1Y")

    pe_vals = [dec_map[t].get("trailingPE") for t in S["tickers"] if t in dec_map and dec_map[t].get("trailingPE") is not None]
    med_pe, n_pe = sector_median_pe(pe_vals)
    med_pe_txt = fmt_pe(med_pe) if med_pe is not None else "–"
    med_pe_sub = f"n={n_pe} gyldige (Yahoo trailing P/E)" if n_pe >= 3 else f"n={n_pe} (< 3 gyldige · viser «–»)"

    c = counts(key, fund)
    drv = "".join(f'<tr><td>{_E(x["name"])}</td><td>{_dsrc(x, (dd.get(f"{key}:{i}") or {}).get("date"))}</td><td class="mut">{_E(x["how"])}</td></tr>' for i, x in enumerate(S["drivers"]))

    order_rank = {"CLEAR": 0, "MISSING": 1, "FAIL": 2}
    rows_sorted = sorted(sector_rows(key, fund), key=lambda x: (order_rank.get(x["status"], 9), x["ticker"]))

    trs, mob_cards, val_trs, rows_src = [], [], [], []
    for r in rows_sorted:
        t = r["ticker"]
        f = r["f"]
        d = dec_map.get(t) or {}
        fy = f.get("fy")
        old = bool(fy) and is_stale((date.fromisoformat(fy[:10]).replace(year=date.fromisoformat(fy[:10]).year + 1)).isoformat())
        src = f'Yahoo/yfinance, årsregnskap {_E(fy or "–")}' + (" · ⏱ Utdatert" if old or not fy else "")
        rows_src.append(src)
        cells = "".join(_cell(k, r["checks"][k], f) for k, _, _ in R)
        fe_rec = fe_map.get(t)
        fe_txt, fe_cls = FE.fmt_pct(fe_rec.get("ret") if fe_rec else None)
        fe_sub = f'siden {FE._dm(fe_rec.get("first_date"))}' if fe_rec and fe_rec.get("first_date") else ""
        pe_txt = fmt_pe(d.get("trailingPE"))
        fpe_txt = fmt_pe(d.get("forwardPE"))
        ev_eb = fmt_pe(d.get("enterpriseToEbitda"))
        pb_txt = fmt_pe(d.get("priceToBook"))
        div_y = d.get("dividendYield")
        div_txt = f"{float(div_y)*100:.1f} %".replace(".", ",") if isinstance(div_y, (int, float)) and div_y > 0 else "–"
        mcap_txt = _fmt_mcap_nok(d.get("marketCap"))
        tlink = _ticker_link_detail(t, ticker_pages)
        trs.append((r, cells, src, tlink, fe_txt, fe_cls, fe_sub, pe_txt))
        mob_cards.append(
            f'<article class="sec-mcard" data-st="{r["status"]}">'
            f'<div class="sec-mcard-top"><div>{tlink}<div class="src">{_E(r["name"])}</div></div>{_status_badge(r)}</div>'
            f'<dl class="sec-mcard-grid">'
            f'<div><dt>Siden 1. opptak</dt><dd class="{fe_cls}">{_E(fe_txt)}{(" · " + _E(fe_sub)) if fe_sub else ""}</dd></div>'
            f'<div><dt>P/E (TTM)</dt><dd>{_E(pe_txt)}</dd></div>'
            + "".join(f'<div><dt>{_E(h)}</dt><dd>{_E(_value(k, f) or "–")}</dd></div>' for k, h, _ in R[:4])
            + '</dl></article>'
        )
        val_trs.append(
            f'<tr><td class="tvcell">{tlink}<div class="src">{_E(r["name"])}</div></td>'
            f'<td>{_status_badge(r)}</td><td class="num">{_E(pe_txt)}</td><td class="num">{_E(fpe_txt)}</td>'
            f'<td class="num">{_E(ev_eb)}</td><td class="num">{_E(pb_txt)}</td><td class="num">{_E(div_txt)}</td><td class="num">{_E(mcap_txt)}</td></tr>'
        )

    from collections import Counter
    common = Counter(rows_src).most_common(1)[0][0] if rows_src else ""
    tr_html = [
        f'<tr data-st="{r["status"]}"><td class="tvcell">{tlink}<div class="src">{_E(r["name"])}</div>'
        + (f'<div class="src">{src}</div>' if src != common else "")
        + f'</td><td>{_status_badge(r)}</td>'
        + f'<td class="num {fe_cls}">{_E(fe_txt)}' + (f'<div class="src">{_E(fe_sub)}</div>' if fe_sub else "") + '</td>'
        + f'<td class="num">{_E(pe_txt)}</td>{cells}</tr>'
        for r, cells, src, tlink, fe_txt, fe_cls, fe_sub, pe_txt in trs
    ]

    head = "".join(_th(h, k, key) for k, h, _ in R)
    rules = "".join(f"<li>{_E(l)}</li>" for _, _, l in R)
    stale = " · <b>⏱ Utdatert</b>" if fund_stale(asof) else ""
    bank_note = ('<p class="mut">Bank: ROIC, fri kontantstrøm og gjeld/EBITDA gir lite mening og er erstattet med bankregler. Vekstkrav gjelder ikke. '
                 'Utlånstap og CET1 må hentes fra kvartalsrapportene og står som «Mangler data» inntil videre – da oppfyller ingen bank alle kravene ennå.</p>') if key == "bank" else ""
    flt = '<div class="flt" role="group" aria-label="Filter">' + "".join(
        f'<button data-f="{f}" aria-pressed="{str(f=="all").lower()}">{l}</button>' for f, l in
        [("all", "Alle"), ("CLEAR", "Oppfyller krav"), ("FAIL", "Består ikke"), ("MISSING", "Mangler data")]) + "</div>"

    y1_txt, y1_cls = _fmt_signed_pct(y1["pct"] / 100.0) if y1 else ("–", "")
    y1_sub = f"{basis_label} · t.o.m. {y1['end'][8:10]}.{y1['end'][5:7]}" if y1 else f"{basis_label} · ingen kurshistorikk"
    med_row = (
        f'<tr class="sec-med-row"><td>Sektormedian (P/E &gt; 0)</td><td>n={n_pe}</td>'
        f'<td class="num">{_E(med_pe_txt)}</td><td class="num">–</td><td class="num">–</td><td class="num">–</td><td class="num">–</td><td class="num">–</td></tr>'
    )

    return (
        f'{CSS}<a class="sec-back" href="../sektorer.html">← Tilbake til Sektorer</a>'
        f'<div class="sec-top"><div><h1>Sektor: {_E(S["name"])}</h1>'
        f'<p class="sec-tag">{_E(basis_label)} · {c["n"]} selskaper · framovertest, ikke kjøpsråd</p></div>'
        f'<span class="scard-src {basis_type}">{_E(basis_label)}</span></div>'
        f'<section class="sec-kpis" aria-label="Sektornøkkeltall">'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Sektorutvikling (1Å)</span><span class="sec-kpi-v {y1_cls}">{_E(y1_txt)}</span><span class="sec-kpi-s">{_E(y1_sub)}</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Sektormedian P/E</span><span class="sec-kpi-v">{_E(med_pe_txt)}</span><span class="sec-kpi-s">{_E(med_pe_sub)}</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Oppfyller krav</span><span class="sec-kpi-v up">{c["CLEAR"]} av {c["n"]}</span><span class="sec-kpi-s">Består ikke: {c["FAIL"]} · Mangler: {c["MISSING"]}</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Framovertest</span><span class="sec-kpi-v">Jan 2027</span><span class="sec-kpi-s">Frosset 24.10.2026</span></div>'
        f'</section>'
        f'<div class="sec-tabs" role="tablist" aria-label="Sektorfaner">'
        f'<button type="button" class="active" role="tab" aria-selected="true" data-tab="oversikt">Oversikt</button>'
        f'<button type="button" role="tab" aria-selected="false" data-tab="prising">Prising (P/E)</button>'
        f'<button type="button" role="tab" aria-selected="false" data-tab="drivere">Drivere &amp; regler</button>'
        f'</div>'
        f'<section class="sec-panel active" id="sec-panel-oversikt">'
        f'<div class="card tw"><h2 style="margin-top:0">Rangert selskapsliste ({c["n"]} aksjer)</h2>{flt}'
        f'<div class="tscroll sec-desk-tbl"><table><tr>{_th("Selskap", "ticker", key)}{_th("Status", "status", key)}<th class="num">Siden 1. opptak</th><th class="num">P/E</th>{head}</tr>{"".join(tr_html)}</table></div>'
        f'<div class="sec-mob-cards">{"".join(mob_cards)}</div>'
        f'<p class="sec-foot">{_E(FE.FOOTNOTE)}</p>'
        f'<p class="sec-foot">{_E(PE_FOOTNOTE)}</p>'
        f'<p class="src">Kilde: {common}</p></div>'
        f'</section>'
        f'<section class="sec-panel" id="sec-panel-prising">'
        f'<div class="card tw"><h2 style="margin-top:0">Prising og multipler (P/E)</h2>'
        f'<div class="tscroll"><table><tr><th>Selskap</th><th>Status</th><th class="num">P/E (TTM)</th><th class="num">Forv. P/E</th><th class="num">EV/EBITDA</th><th class="num">P/B</th><th class="num">Utbytte</th><th class="num">Børsverdi</th></tr>{med_row}{"".join(val_trs)}</table></div>'
        f'<p class="sec-foot">{_E(PE_FOOTNOTE)}</p></div>'
        f'</section>'
        f'<section class="sec-panel" id="sec-panel-drivere">'
        f'<div class="card"><h2 style="margin-top:0">Hva driver sektoren</h2><p>{_E(S["prose"])}</p></div>'
        f'<div class="card tw"><h2 style="margin-top:0">Målbare drivere</h2><div class="tscroll"><table><tr><th>Driver</th><th>Kilde og dato</th><th>Slik måles den</th></tr>{drv}</table></div></div>'
        f'<div class="card"><h2 style="margin-top:0">Krav for «Oppfyller krav»</h2><ul>{rules}</ul>'
        f'<p class="mut">Ett brudd gir «Består ikke». Mangler et tall (og ingen brudd), blir status «Mangler data» – vi finner ikke opp tall. '
        f'Data: {_E(fund.get("source") or "–")}, hentet {_E(fund.get("fetched") or asof or "–")}{stale}. Ikke bakovertestet. Tema alene er ikke grunn til å kjøpe.</p>{bank_note}'
        f'<p><b>{_E(FORWARD_TXT)}</b> (mot sektorsnitt og OSEBX).</p></div>'
        f'</section>'
        f'<div class="sec-caveat">{_E(DISCLAIMER)}</div>{FILTER_JS}{INFO_JS}'
    )


def index_html(fund: dict | None = None) -> str:
    fund = fund if fund is not None else load()
    from . import sector_index as SI
    idx = SI.load()
    cards = []
    meta_js = {}
    tot_n, tot_clear, clear_parts = 0, 0, []
    etf_cnt, basket_cnt, low_cnt, has_clear_cnt = 0, 0, 0, 0
    best_1y = None

    for k, S in SECTORS.items():
        c = counts(k, fund)
        tot_n += c["n"]
        tot_clear += c["CLEAR"]
        if c["CLEAR"] > 0:
            has_clear_cnt += 1
            clear_parts.append(f'{S["name"].split("/")[0].strip()} {c["CLEAR"]}')
        basis_type, basis_label = _sector_basis(k)
        if basis_type == "etf":
            etf_cnt += 1
        else:
            basket_cnt += 1
        low_n = c["n"] < 5
        if low_n:
            low_cnt += 1
        sp = _spark_series(idx, k)
        y1 = sp.get("1Y")
        if y1 and (best_1y is None or y1["pct"] > best_1y[1]):
            best_1y = (S["name"].split("/")[0].strip(), y1["pct"], basis_label)

        meta_js[k] = {"type": basis_type, "clear": c["CLEAR"] > 0, "low": low_n, "name": S["name"], "basis": basis_label, "sp": sp}
        flag = f'<span class="sb miss">For få (n={c["n"]})</span>' if low_n else ""
        drv = "".join(f"<li>{_E(x['name'])}</li>" for x in S["drivers"])
        u = f'tema/{S["file"]}.html'

        if y1:
            p_txt, p_cls = _fmt_signed_pct(y1["pct"] / 100.0)
            spark_html = (
                f'<div class="sec-spark-wrap" data-sp="{k}">'
                f'<div class="sec-spark-row"><span class="sec-spark-lbl">Trend 1Å</span><span class="sec-spark-pct {p_cls}">{_E(p_txt)}</span></div>'
                f'{_svg_spark(y1["vals"], y1["pct"])}</div>'
            )
        else:
            spark_html = (
                f'<div class="sec-spark-wrap" data-sp="{k}">'
                f'<div class="sec-spark-row"><span class="sec-spark-lbl">Trend ({_E("Oslo-kurv (NOK)" if basis_type == "basket" else "US-ETF (USD)")})</span><span class="sec-spark-pct">–</span></div>'
                f'</div>'
            )

        n_txt = "6 av 7; NRS.OL mangler kurs" if k == "sjomat" else (flag or f'n={c["n"]} aksjer')
        cards.append(
            f'<div class="scard" id="{k}">'
            f'<div class="scard-head"><h3><a class="scard-l" href="{u}">{_E(S["name"])}</a></h3>'
            f'<span class="scard-src {basis_type}">{_E("US-ETF (USD)" if basis_type == "etf" else "Oslo-kurv (NOK)")}</span></div>'
            f'{SI.block(k, idx)}'
            f'{spark_html}'
            f'<a class="scard-l" href="{u}" tabindex="-1" aria-hidden="true">'
            f'<ul class="mut scard-drv">{drv}</ul>'
            f'<div class="scard-badges">' + " ".join(_badge(st, f" {c[st]}") for st in ("CLEAR", "FAIL", "MISSING")) + '</div>'
            f'<div class="src">{n_txt}</div></a></div>'
        )

    stale = " · <b>⏱ Utdatert</b>" if fund_stale(fund.get("asof")) else ""
    asof_s = fund.get("asof") or ""
    date_pill = f"Yahoo Finance t.o.m. {asof_s[8:10]}.{asof_s[5:7]}.{asof_s[:4]}" if len(asof_s) >= 10 else "Yahoo Finance"
    if best_1y:
        b_txt, b_cls = _fmt_signed_pct(best_1y[1] / 100.0)
        top_val = f"{best_1y[0]} {b_txt}"
        top_sub = best_1y[2]
    else:
        b_cls, top_val, top_sub = "", "–", "Ingen kursserier lastet"

    idx_js = (
        f'<script id="sec-meta" type="application/json">{json.dumps(meta_js, ensure_ascii=False)}</script>'
        + """<script>(()=>{
const M=JSON.parse(document.getElementById('sec-meta').textContent);
let curF='all', curTf='1Y';
const fmt=v=>(v>0?'+':(v<0?'\u2212':''))+Math.abs(v).toFixed(1).replace('.',',')+' %';
const tfLbl={'1M':'1M','3M':'3M','1Y':'1Å'};
function svg(vals,pct){
  if(!vals||vals.length<2)return '';
  const w=260,h=52,p=4,mn=Math.min(...vals),mx=Math.max(...vals),sp=Math.max(1,mx-mn);
  const sx=i=>p+(i/(vals.length-1))*(w-2*p),sy=v=>p+(1-(v-mn)/sp)*(h-2*p);
  const pts=vals.map((v,i)=>sx(i).toFixed(1)+','+sy(v).toFixed(1)).join(' ');
  const col=pct>=0?'#4ade80':'#f87171';
  const z=(mn<=0&&mx>=0)?'<line x1="'+p+'" y1="'+sy(0).toFixed(1)+'" x2="'+(w-p)+'" y2="'+sy(0).toFixed(1)+'" stroke="rgba(148,163,184,0.22)" stroke-dasharray="3 3"/>':'';
  return '<svg class="sec-spark-svg" viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="none" aria-hidden="true">'+z+'<polyline points="'+pts+'" fill="none" stroke="'+col+'" stroke-width="2"/></svg>';
}
function apply(){
  let best=null;
  Object.keys(M).forEach(k=>{
    const m=M[k], el=document.getElementById(k);
    if(!el)return;
    const show=curF==='all'||(curF==='clear'&&m.clear)||(curF==='etf'&&m.type==='etf')||(curF==='basket'&&m.type==='basket')||(curF==='low'&&m.low);
    el.style.display=show?'':'none';
    const w=el.querySelector('[data-sp="'+k+'"]');
    const s=m.sp&&m.sp[curTf];
    if(w&&s){
      const cls=s.pct>0?'up':(s.pct<0?'down':'');
      w.innerHTML='<div class="sec-spark-row"><span class="sec-spark-lbl">Trend '+tfLbl[curTf]+'</span><span class="sec-spark-pct '+cls+'">'+fmt(s.pct)+'</span></div>'+svg(s.vals,s.pct);
      if(!best||s.pct>best.pct)best={name:m.name.split('/')[0].trim(),pct:s.pct,basis:m.basis};
    }
  });
  const kl=document.getElementById('secTopLbl'),kv=document.getElementById('secTopVal'),ks=document.getElementById('secTopSub');
  if(kl&&kv&&ks&&best){
    kl.textContent='Sterkeste US-ETF ('+tfLbl[curTf]+')';
    kv.textContent=best.name+' '+fmt(best.pct);
    kv.className='sec-kpi-v '+(best.pct>=0?'up':'down');
    ks.textContent=best.basis;
  }
}
document.querySelectorAll('.sec-pills button').forEach(b=>b.onclick=()=>{
  curF=b.dataset.f;
  document.querySelectorAll('.sec-pills button').forEach(x=>x.classList.toggle('active',x===b));
  apply();
});
document.querySelectorAll('.sec-tf button').forEach(b=>b.onclick=()=>{
  curTf=b.dataset.tf;
  document.querySelectorAll('.sec-tf button').forEach(x=>x.classList.toggle('active',x===b));
  apply();
});
})()</script>"""
    )

    return (
        f'{CSS}<div class="sec-top"><div><h1>Sektorer</h1>'
        f'<p class="sec-tag">Oslo-sektorer med trendgrafer, drivere og utvalg i framovertest · ikke kjøpsråd{stale}</p></div>'
        f'<span class="sec-pill-date">{_E(date_pill)}</span></div>'
        + __import__("signaltool.site_intro", fromlist=["html"]).html("Sektorer")
        + f'<section class="sec-kpis" aria-label="Sektoroversikt">'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Oslo-sektorer</span><span class="sec-kpi-v">{len(SECTORS)}</span><span class="sec-kpi-s">{tot_n} selskaper totalt</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Oppfyller krav</span><span class="sec-kpi-v up">{tot_clear}</span><span class="sec-kpi-s">{_E(" · ".join(clear_parts) or "Ingen")}</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l" id="secTopLbl">Sterkeste US-ETF (1Å)</span><span class="sec-kpi-v {b_cls}" id="secTopVal">{_E(top_val)}</span><span class="sec-kpi-s" id="secTopSub">{_E(top_sub)}</span></div>'
        f'<div class="sec-kpi"><span class="sec-kpi-l">Framovertest</span><span class="sec-kpi-v">Jan 2027</span><span class="sec-kpi-s">Frosset 24.10.2026</span></div>'
        f'</section>'
        f'<div class="sec-ctrl">'
        f'<div class="sec-pills" role="group" aria-label="Filtrer sektorer">'
        f'<button type="button" class="active" data-f="all">Alle ({len(SECTORS)})</button>'
        f'<button type="button" data-f="clear">Oppfyller krav ({has_clear_cnt})</button>'
        f'<button type="button" data-f="etf">US-ETF (USD) ({etf_cnt})</button>'
        f'<button type="button" data-f="basket">Oslo-kurv (NOK) ({basket_cnt})</button>'
        f'<button type="button" data-f="low">For få n ({low_cnt})</button>'
        f'</div>'
        f'<div class="sec-tf" role="group" aria-label="Velg tidsrom for trendgrafer">'
        f'<button type="button" data-tf="1M">1M</button>'
        f'<button type="button" data-tf="3M">3M</button>'
        f'<button type="button" class="active" data-tf="1Y">1Å</button>'
        f'</div></div>'
        f'<div class="scards">{"".join(cards)}</div>'
        f'<div class="sec-caveat"><strong>Eksperimentelt utvalg:</strong> {_E(DISCLAIMER)} '
        f'Shipping (8 aksjer) og Sjømat (6 av 7; NRS.OL mangler kurs) bruker Oslo-kurv (NOK) i mangel av US-ETF (USD).</div>'
        f'{idx_js}'
    )


if __name__ == "__main__":
    doc = fetch_all()
    for k in SECTORS:
        print(k, counts(k, doc))


def key_for(ticker: str) -> str | None:
    """Dokumentert kobling ticker -> sektor (SECTORS[...]["tickers"]). None hvis tickeren ikke står der."""
    for k, S in SECTORS.items():
        if ticker in S["tickers"]:
            return k
    return None
