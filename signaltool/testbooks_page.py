"""Signal-boka: «Testporteføljer (under måling)» (bruker 02.11.2026; AnalBots veto 02.11 innarbeidet).

Per bok: kjøringer, «X av 30 lukkede», åpne, univers, manglende kjøringer, «uten kurs» og regelboks. Ingen grafer, ingen NAV-tall og
ingen tall mot referansen før 30 lukkede. GS-indeksen: bare «Skjult til 60 handelsdager (n av 60)» + regelboks; gs_with_tech vises
aldri. Alle tall leses fra loggene; ingenting fylles inn. Usikkerhet står synlig (aldri i ⓘ). Regeltekst leses fra konfigurasjonen."""
from __future__ import annotations

from html import escape as E
from pathlib import Path

from . import gs_index as G
from . import portfolio as P
from . import portfolio_books as B
from .config import LOGS
from .portfolio_rules import RULES

MIN_CLOSED = RULES["min_closed_for_returns"]
# AnalBot 02.11, ordrett i regelboksene for alle tre bøkene
NO_PRICE_RULE = "Mangler sluttkurs for en åpen posisjon, står den som «uten kurs» og selges første dag kursen finnes, til den kursen. Innkurs brukes aldri som verdi."
# Kjente hull med kjent årsak (dato -> årsak). Ukjente hull vises uten årsak.
KNOWN_GAPS = {("kontroll_tilfeldig_v1", "2026-10-31"): "programfeil (posisjon utenfor lista), rettet 02.11",
              ("kontroll_tilfeldig_v1", "2026-11-01"): "programfeil (posisjon utenfor lista), rettet 02.11",
              ("kontroll_tilfeldig_v1", "2026-11-02"): "programfeil (posisjon utenfor lista), rettet 02.11"}
BOOK_TITLES = {
    "rules_v1": "Signal-boka",
    "signal_stoploss_v1": "Signal-boka med stop loss",
    "hypotese1_v1": "Hypotese 1: hendelse og likviditet",
    "hoy_risiko_v1": "Høy risiko",
    "kontroll_tilfeldig_v1": "Kontroll: tilfeldige kjøp",
}
BOOK_SUBTITLES = {
    "rules_v1": "Standard · ingen stop loss",
    "signal_stoploss_v1": "Selger ved −12 % fra topp eller −10 % fra kjøp (kun risikostyring)",
    "hypotese1_v1": "Eksperimentell testbok under måling · kontrakt eller kvartalstall, høy likviditet og stop loss",
    "hoy_risiko_v1": "Topp 10 etter score · 20 handelsdager",
    "kontroll_tilfeldig_v1": "Tilfeldig utvalg fra samme univers · sammenligning",
}

CSS = """
.tb-sec{margin:0 0 14px}.tb-sec>h2{margin:0 0 4px;font-size:18px}.tb-sec>.tb-lead{margin:0 0 10px;font-size:13px;line-height:18px;color:#cbd5e1}.tb-sec>.tb-when{padding-left:18px}
.tb-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:10px}
@media(min-width:900px){.tb-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.tb-card{background:#1c2430;border:1px solid #3b4757;border-top:3px solid #58a6ff;border-radius:12px;padding:12px;min-width:0;box-sizing:border-box}
.tb-h{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}.tb-h b{font-size:16px}.tb-h code{font-size:12px;color:#94a3b8}.tb-h a{margin-left:auto;font-size:12px}
.tb-k{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:8px 0}
.tb-k>div{background:#111821;border-radius:6px;padding:8px;min-width:0}.tb-k .l{display:block;font-size:12px;line-height:16px;text-transform:uppercase;color:#cbd5e1}
.tb-sub{margin:4px 0 0;font-size:12px;line-height:16px;color:#cbd5e1}
.tb-k .v{display:block;font-size:20px;line-height:24px;font-weight:600;overflow-wrap:anywhere}.tb-k .s{display:block;font-size:12px;line-height:16px;color:#94a3b8}
.tb-u{margin:6px 0 0;font-size:12px;line-height:16px;color:#cbd5e1}
.tb-open{display:inline-flex;align-items:center;min-height:44px;font-size:13px}
.tb-rules ul{margin:0 0 8px;padding-left:18px}.tb-rules li{margin:0 0 4px}
@media(max-width:599px){.tb-k .v{font-size:16px;line-height:20px}.tb-k>div{padding:6px}}
"""


def _n(x: float, d: int = 2) -> str:
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",").replace("-", "\u2212")


def _dt(d: str) -> str:
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}" if d and len(d) >= 10 else "–"


def _last_universe(book: str, logs: Path) -> tuple[str | None, int | None]:
    """Univers fra siste fullførte kjøring (NAV-rad). Kandidatrad uten kjøring (16.11) teller ikke."""
    navs = {r["date"] for r in P.run_rows(B.paths(book, logs)[1])}
    rs = [r for r in P._read(logs / B.CANDS.name) if r.get("book_id") == book and r.get("date") in navs]
    return (rs[-1]["date"], int(rs[-1]["universe_n"])) if rs and str(rs[-1].get("universe_n") or "").isdigit() else (None, None)


def book_data(book: str, logs: Path = LOGS, snap: dict | None = None) -> dict:
    tp, npth = (logs / "portfolio_trades.csv", logs / "portfolio_nav.csv") if book == "rules_v1" else B.paths(book, logs)
    navs, trades = P.run_rows(npth), P._read(tp)       # utledede dager (kilde=utledet) er ikke kjøringer
    s = P.state(trades)
    if book in ("rules_v1", "signal_stoploss_v1"):   # universet = tickere i Kjøp i dagens liste
        udate = (snap or {}).get("date")
        un = sum(1 for e in (snap or {}).get("tickers", []) if e.get("category") == RULES["buy_category"]) if snap else None
    elif book == "hypotese1_v1":
        udate = (snap or {}).get("date")
        un = len(B.hyp1_candidates(snap)) if snap else None
    else:
        udate, un = _last_universe(book, logs)
    miss = [r for r in P._read(logs / P.MISSING.name) if r.get("book_id") == book]
    last_run = navs[-1]["date"] if navs else None
    no_px = sorted({r["ticker"] for r in miss if r["date"] == last_run and r.get("status") == "åpen"})
    return {"book": book, "dates": [r["date"] for r in navs], "open": len(s["open"]), "closed": len(s["closed"]),
            "pending": len(s["pending"]), "fills": len([r for r in trades if r["event"] == "fill"]),
            "start": navs[0]["date"] if navs else None, "universe_n": un, "universe_date": udate, "no_price": no_px}


def no_run_dates(d: dict, today: str | None = None) -> list[str]:
    """AnalBot 16.11: dagene i portfolio_books.NO_RUN_DATES uten egen kjøring, bare datoer før i dag (dagens kjøring kan komme)."""
    from datetime import date
    today = today or date.today().isoformat()
    own = set(d["dates"])
    if not d["start"]:
        return []
    return [x for x in B.NO_RUN_DATES if x < today and x not in own and x > d["start"]]


def cash_line(book: str = "rules_v1", logs: Path = LOGS) -> str:
    """AnalBot/UxBot 28.11 (5c): statuslinje «100 % kontanter» + grunnen fra regelloggen (siste handelsrad med «reason»).
    Står boka ikke i kontanter, eller loggen har ingen grunn: ingen linje (tom streng)."""
    tp, npth = (logs / "portfolio_trades.csv", logs / "portfolio_nav.csv") if book == "rules_v1" else B.paths(book, logs)
    last = P.last_complete(P._read(npth))     # siste komplette rad (en ventende rad uten sluttkurs/kurs skal ikke tømme linjen)
    try:
        nav, cash = float(last["nav"]), float(last["cash"])
    except (TypeError, KeyError, ValueError):
        return ""
    if not nav or cash / nav < 0.995:
        return ""
    why = next((str(r.get("reason") or "").strip() for r in reversed(P._read(tp)) if str(r.get("reason") or "").strip()), "")
    if not why:
        return ""
    return f'<p class="tb-cash" style="font-size:13px;line-height:18px;color:var(--mut);margin:4px 0">100 % kontanter: {E(why)}</p>'


def book_card(d: dict, all_dates: list[str], today: str | None = None, logs: Path | None = None, href: str | None = None) -> str:
    """AnalBot 02.11: ingen grafer, ingen NAV-tall, ingen tall mot referansen. Kjøringer, åpne/lukkede, univers, hull, regler."""
    book = d["book"]
    own = set(d["dates"])
    gaps = [x for x in all_dates if d["start"] and x > d["start"] and x not in own and x not in B.NO_RUN_DATES]
    un = "–" if d["universe_n"] is None else str(d["universe_n"])
    k = (f'<div class="tb-k"><div><span class="l">Kjøringer</span><span class="v">{len(d["dates"])}</span><span class="s">fra {E(_dt(d["start"]))}</span></div>'
         f'<div><span class="l">Handler</span><span class="v">{d["closed"]} av {MIN_CLOSED}</span><span class="s">lukkede · {d["open"]} åpne</span></div>'
         f'<div><span class="l">Univers</span><span class="v">{E(un)}</span><span class="s">{"Kjøp i dag" if book in ("rules_v1", "signal_stoploss_v1") else "aksjer"}'
         f'{" " + E(_dt(d["universe_date"])[:5]) if d["universe_date"] else ""}</span></div></div>')
    u = [f"Få dager med data. {d['closed']} av {MIN_CLOSED} lukkede handler, resultater sier ingenting før {MIN_CLOSED} lukkede."]
    if book == "rules_v1" and not d["fills"]:
        u.append("0 handler: ingen aksjer har oppfylt Kjøp-reglene ennå, så kontoen står i kontanter.")
    if book == "hoy_risiko_v1":
        u.append("Eksperimentell. Teller bare hvis den slår kontrollporteføljen.")
    if book == "kontroll_tilfeldig_v1":
        u.append("Sammenligningsgrunnlag for Høy risiko: tilfeldige kjøp fra samme utvalg.")
    if gaps:
        why = {KNOWN_GAPS.get((book, g)) for g in gaps} - {None}
        u.append(f"Mangler kjøring {', '.join(_dt(g)[:5] for g in gaps)}" + (f" ({'; '.join(sorted(why))})" if why else "")
                 + ". Dagene fylles ikke inn i etterkant.")
    nr = no_run_dates(d, today)
    if nr:
        u.append(f"Ingen kjøring {', '.join(_dt(g)[:5] for g in nr)} ({B.NO_RUN_WHY}). Dagene fylles ikke inn i etterkant.")
    if d["no_price"]:
        u.append(f"Uten kurs siste kjøring: {', '.join(d['no_price'])}. Selges første dag det finnes kurs.")
    sub = BOOK_SUBTITLES.get(book)
    sub_h = f'<p class="tb-sub">{E(sub)}</p>' if sub else ""
    return (f'<div class="tb-card" id="tb-{E(book)}"><div class="tb-h"><b>{E(BOOK_TITLES.get(book, book))}</b>'
            f'<a href="#{"regler" if book == "rules_v1" else "regler-" + E(book)}">Regler</a></div>{sub_h}'
            f'{cash_line(book, logs) if logs and book == "rules_v1" else ""}{k}'
            + "".join(f'<p class="tb-u">{E(x)}</p>' for x in u)
            + (f'<a class="tb-open" href="{E(href)}">Se porteføljen ›</a>' if href else "") + "</div>")


def gs_card(path: Path = G.OUT) -> str:
    """AnalBot 02.11: bare «Skjult til 60 handelsdager (n av 60)» + regelboks. gs_with_tech vises aldri."""
    n = len(G.read(path))
    return (f'<div class="tb-card" id="tb-gs"><div class="tb-h"><b>GS-indeksen</b><a href="#regler-gs">Regler</a></div>'
            f'<p class="tb-u">Skjult til {G.MIN_DAYS_PUBLIC} handelsdager ({min(n, G.MIN_DAYS_PUBLIC)} av {G.MIN_DAYS_PUBLIC}).</p></div>')


def _pct(x: float) -> str:
    return f"{x * 100:.1f}".rstrip("0").rstrip(",.").replace(".", ",") + " %"


def result_rules(n_eval: int = MIN_CLOSED) -> list[str]:
    """AnalBot 22.12 (CLEAR): skiller løpende sporing fra statistisk vurdering. Samme grenser som portefølje-detaljsidene
    (portfolio_detail.MIN_DAYS_FALL = 20 og MIN_CLOSED_KPI = 10; låst i tests/test_chart_indicators_2212.py)."""
    return [
        "Løpende avkastning og maks fall: vises fra dag 2 («–» på oppstartsdagen), merket kort historikk under 20 handelsdager.",
        "Treffrate og snitt gevinst/tap: vises fra 10 lukkede handler. Under 10 vises «–» og bare antall vunnet og tapt.",
        f"Vurdering mot kontroll og indeks: krever minst {n_eval} lukkede handler. Tall under {n_eval} er bare tidlig sporing, ikke en konklusjon om effekt.",
    ]


def rules_items(book: str, start: str | None) -> list[str]:
    """Regeltekst lest fra konfigurasjonen (portfolio_books.BOOKS). Endrer ingen regler."""
    R = B.BOOKS[book]
    if book == "signal_stoploss_v1":
        sl = _pct(abs(R["stop_loss"]))
        tsl = _pct(abs(R["trailing_stop_loss"]))
        return [
            "Kjøper nøyaktig de samme aksjene som Signal-boka (kun kategorien Kjøp), til sluttkurs dagen etter signalet.",
            f"Hver posisjon er {_pct(R['position_pct'])} av kontoverdien når den kjøpes, maks {R['max_positions']} posisjoner. "
            + ("Det kjøpes ikke mer i en posisjon som allerede eies. " if not R["add_to_position"] else "")
            + f"Kontanter gir {_pct(R['cash_rate'])} rente.",
            f"Salg skjer på neste sluttkurs ved sluttkurs −{sl} eller lavere fra kjøpskurs (fast gulv), "
            f"sluttkurs −{tsl} eller lavere fra høyeste sluttkurs etter kjøp (glidende stop loss), "
            f"rødt flagg, kategorifall til Følg eller lavere, eller maks {R['hold_trading_days']} handelsdager.",
            "Risikostyring for å begrense enkelttap (halverte største enkelttap i historisk test), ikke dokumentert høyere avkastning.",
            NO_PRICE_RULE,
            f"Kostnad {_pct(R['cost_each_way'])} hver vei, {_pct(R['cost_each_way_illiquid'])} for lite omsatte aksjer. "
            "Utenlandske aksjer regnes om til NOK med dagskurs.",
            f"Kjøpsordre uten kurs i {R['order_expiry_runs']} kjøringer kanselleres. Salgsordre kanselleres aldri.",
            *result_rules(R["min_closed_for_returns"]), f"Start: {_dt(start)}.",
        ]
    if book == "hypotese1_v1":
        sl = _pct(abs(R["stop_loss"]))
        tsl = _pct(abs(R["trailing_stop_loss"]))
        return [
            "Eksperimentell testbok under måling. Kjøper kun aksjer med konkret hendelsessignal: kontrakt (inkludert offentlige kontrakter) eller kvartalstall – aldri ren temaoppmerksomhet.",
            "Inntakskrav (alle må være oppfylt): ingen røde flagg, kurs over 50-dagers glidende snitt og sterkere enn indeks siste 20 handelsdager (uten 200-dagerskrav).",
            "Likviditetskrav: daglig medianomsetning siste 20 handelsdager på minst 5 mill. NOK på Oslo Børs eller minst 20 mill. USD i USA.",
            f"Kjøp skjer til sluttkurs dagen etter signalet. Hver posisjon er {_pct(R['position_pct'])} av kontoverdien ved kjøp, maks {R['max_positions']} åpne posisjoner, og det kjøpes ikke mer i en aksje som allerede eies. Kontanter gir {_pct(R['cash_rate'])} rente.",
            f"Salg skjer på neste sluttkurs ved sluttkurs −{sl} eller lavere fra kjøpskurs (fast stop loss), sluttkurs −{tsl} eller lavere fra høyeste sluttkurs etter kjøp (glidende stop loss), ved rødt flagg, eller etter maks {R['hold_trading_days']} handelsdager.",
            "Hver handel logges med marked (Oslo eller USA) og om kursen var strukket eller ikke-strukket ved kjøp, slik at disse kan måles hver for seg.",
            NO_PRICE_RULE,
            f"Handelskostnad {_pct(R['cost_each_way'])} hver vei (samme kostnadsmodell som øvrige bøker). Utenlandske aksjer regnes om til NOK med dagskurs.",
            f"Kjøpsordre uten kurs i {R['order_expiry_runs']} kjøringer kanselleres. Salgsordre kanselleres aldri.",
            *result_rules(R["min_closed_for_returns"]), f"Start: {_dt(start)}.",
        ]
    if book == "hoy_risiko_v1":
        buy = (f"Hver kjøring velges topp {R['top_n']} etter score blant Følg og Hold der 20-dagers avkastning er over 0. "
               "Tema er ute. Kjøp skjer til sluttkurs dagen etter signalet.")
    else:
        buy = ("Hver kjøring trekkes like mange tickere som Høy risiko velger samme dag, tilfeldig fra nøyaktig samme utvalg "
               "(Følg og Hold med score og 20-dagers avkastning over 0). Trekningen bruker et fast tall per dato, så den kan etterprøves. "
               "Kjøp skjer til sluttkurs dagen etter signalet.")
    return [
        buy,
        f"Hver posisjon er {_pct(R['position_pct'])} av kontoverdien når den kjøpes, maks {R['max_positions']} posisjoner. "
        + ("Det kjøpes ikke mer i en posisjon som allerede eies. " if not R["add_to_position"] else "")
        + f"Kontanter gir {_pct(R['cash_rate'])} rente.",
        f"Salg etter {R['hold_trading_days']} handelsdager eller ved rødt flagg. "
        + ("Ingen salg på kategori. " if not R["sell_on_folg_or_lower"] else "")
        + ("Ingen kursmål eller stopp-loss. " if R["price_target"] is None and R["stop_loss"] is None else "")
        + "Faller en aksje ut av lista, hentes sluttkursen likevel, og holdetiden telles videre.",
        NO_PRICE_RULE,
        f"Hver handel koster {_pct(R['cost_each_way'])} hver vei, {_pct(R['cost_each_way_illiquid'])} for lite omsatte aksjer. "
        "Amerikanske aksjer regnes om til NOK med dagskurs. "
        f"Kjøpsordre som ikke får kurs innen {R['order_expiry_runs']} kjøringer, kanselleres. Salgsordre kanselleres aldri.",
        "Referanse: OSEBX og S&P 500 vektet slik porteføljen faktisk er investert. Kontanter teller 0.",
        f"Start: {_dt(start)} med {_n(R['start_nok'], 0)} kr i fiktive penger.",
        *result_rules(R["min_closed_for_returns"]),
    ] + (["Eksperimentell. Teller bare hvis den slår kontrollporteføljen."] if book == "hoy_risiko_v1" else [])


def gs_rules_items(start: str | None, n_old: int = 0, n_days: int = 0) -> list[str]:
    return [
        "Medlemmer: aksjene på lista i kategoriene Kjøp, Hold, Følg og Tema som er rangert, slik lista faktisk så ut hver dag.",
        "Inngang og utgang på sluttkurs første handelsdag etter at lista er kjent. Lik vekt, rebalansert hver dag.",
        f"Kostnad per handel er vektendringen ganger {_pct(RULES['cost_each_way'])}, {_pct(RULES['cost_each_way_illiquid'])} for lite omsatte aksjer (samme satser som Signal-boka).",
        f"Dagsbevegelser over {_pct(G.MAX_DAY_MOVE)} uten kjent splitt regnes som ugyldige og tas ut av dagens avkastning. Mangler kurs, er aksjen ute den dagen. Ingen kurser fylles inn.",
        "Referanse: OSEBX, Nasdaq Composite og NYSE Composite vektet etter listas børsfordeling samme dag, uten kostnader.",
        "TECH.OL er holdt utenfor til årsaken til kurshoppet er bekreftet.",
        f"Start: 100 på {_dt(start)}.",
    ] + ([f"{n_old} av {n_days} dager bygger på lister fra før rangeringsfeltet fantes, så urangerte aksjer kan være med de dagene."]
         if n_old else [])


def _fold(fid: str, title: str, code: str, items: list[str]) -> str:
    return (f'<details class="fold tb-rules" id="{E(fid)}"><summary><h2>{E(title)}</h2></summary><div class="fold-body"><ul>'
            + "".join(f"<li>{E(x)}</li>" for x in items) + f'</ul><p class="mut">Fiktive penger. Ikke investeringsråd. Teknisk ID: <code>{E(code)}</code></p></div></details>')


def rules_html(logs: Path = LOGS, gs_path: Path = G.OUT) -> str:
    out = []
    for book in ("signal_stoploss_v1", "hypotese1_v1", "hoy_risiko_v1", "kontroll_tilfeldig_v1"):
        d = book_data(book, logs)
        out.append(_fold(f"regler-{book}", f"Regler {BOOK_TITLES[book]}", book, rules_items(book, d["start"])))
    rs = G.read(gs_path)
    out.append(_fold("regler-gs", "Regler GS-indeksen", "gs_index",
                     gs_rules_items(rs[0]["date"] if rs else None, sum(1 for r in rs if r.get("flag")), len(rs))))
    return "".join(out)


def section_html(logs: Path = LOGS, gs_path: Path = G.OUT, snap: dict | None = None) -> str:
    data = [book_data(b, logs, snap) for b in ("rules_v1", "signal_stoploss_v1", "hoy_risiko_v1", "kontroll_tilfeldig_v1", "hypotese1_v1")]
    all_dates = sorted({x for d in data for x in d["dates"]})
    cards = [book_card(d, all_dates, logs=logs, href=((snap or {}).get("_pf_links") or {}).get(d["book"])) for d in data if d["dates"] or d["book"] in ("signal_stoploss_v1", "hypotese1_v1")] + [gs_card(gs_path)]
    return (f'<style>{CSS}</style><section class="tb-sec" id="testportefoljer"><h2>Testporteføljer (under måling)</h2>'
            '<p class="tb-lead">Papirporteføljer med fiktive 1 000 000 kr. Ikke investeringsråd.</p>'
            '<ul class="tb-lead tb-when">' + "".join(f"<li>{E(x)}</li>" for x in result_rules()) + '</ul>'
            f'<div class="tb-grid">{"".join(c for c in cards if c)}</div></section>')
