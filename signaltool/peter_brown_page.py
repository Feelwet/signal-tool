"""Egen Peter Brown-side (site/peter-brown.html), 21.12.2026.

UxBot-oppsett (15.12/21.12) + AnalBots samlede godkjente tekster, statusord og tall (15.12/21.12).
Ingen handelssignaler, ingen farge/pil/«medvind»/«motvind» på RS1M/RS3M.
Mangler data: «–» (aldri oppdiktede tall). Ingen privat data.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import stat
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import sectors as SEC
from . import sector_index as SIDX
from . import themes_no as THNO

OSLO = ZoneInfo("Europe/Oslo")
ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(__file__).with_name("peter_brown_data.json")
VERDEN_LOG = ROOT / "logs" / "verden_overskrifter.json"

N_RS1M = 22
N_RS3M = 63
N_DRV = 22
REFRESH_H = 6
STALE_H_MARKET = 36
STALE_H_VERDEN = 36
STALE_H_FUND = SEC.FUND_STALE_DAYS * 24

E = lambda x: html.escape("" if x is None else str(x), quote=True)

# AnalBot 15.12: godkjente statusord og tall (ordrett).
RULES = [
    {
        "id": "R1",
        "name": "R1 · Sektor-medvind",
        "status": "ikke bestått",
        "period": "1999–2026 (samlet over 5 ETF-er)",
        "n_text": "Medvind 20d: IS n=109, t=−0,67. OOS n=99, t=+0,20. Ingen av de fire testene når |t| ≥ 3,1.",
        "flag": "US-ETF som proxy for Oslo. Ingen bestått regel.",
    },
    {
        "id": "R2",
        "name": "R2 · Råvare og valuta",
        "status": "For få signalmåneder",
        "period": "2013–2026 (OSEBX starter i 2013)",
        "n_text": "1–17 signalmåneder per retning.",
        "flag": "Under 30 signalmåneder per retning; IS 2007–2012 mangler.",
    },
    {
        "id": "R3",
        "name": "R3 · Regnskapsakselerasjon",
        "status": "EPS-delen ikke bestått, omsetningsdelen ikke testet",
        "period": "2006–2026 (bare EPS-delen testet)",
        "n_text": "60d: IS n=9180, t=+6,40. OOS n=12967, t=+2,56, treff 48,9 %, under baseline 50,8 %.",
        "flag": "Overlevelsesskjevhet (dagens S&P 500). Omsetningsdelen krever SEC-data og er ikke testet.",
    },
    {
        "id": "R4",
        "name": "R4 · Balanse- og verdsettelsesvarsel",
        "status": "ikke testet",
        "period": "–",
        "n_text": "n=0.",
        "flag": "Ikke punkt-i-tid (kun siste øyeblikksbilde); kan ikke backtestes.",
    },
    {
        "id": "R5",
        "name": "R5 · Geopolitikk som kontekst",
        "status": "ikke bestått",
        "period": "2022–2026 (tidligere GDELT-test)",
        "n_text": "8 par med 35–50 topper hver, alle p > 0,1.",
        "flag": "Vises bare som oppmerksomhet, ikke som signal.",
    },
]

# AnalBot 21.12: samlet CLEAR-tekst og lenker for «Om metoden» og «Risiko og kostnader».
GS_URL = "https://www.goldmansachs.com/pdfs/insights/podcasts/episodes/09-11-2023-peter-brown-f/transcript.pdf"
BLOOMBERG_URL = "https://web.archive.org/web/20170514081528/https://www.bloomberg.com/news/articles/2016-11-21/how-renaissance-s-medallion-fund-became-finance-s-blackest-box"


def _is_closed_weekday(d: str, now_oslo: datetime) -> bool:
    """Kun lukkede hverdager (ikke helg, ikke inneværende Oslo-dato før børsdag er ferdig)."""
    try:
        dt = datetime.strptime(d[:10], "%Y-%m-%d").date()
    except ValueError:
        return False
    if dt.weekday() >= 5:
        return False
    return dt < now_oslo.date()


def fetch_market(now: datetime | None = None) -> dict | None:
    """Henter daglige sluttkurser (Yahoo Close, auto_adjust=False) og Norges Bank EXR."""
    now = now or datetime.now(timezone.utc)
    now_oslo = now.astimezone(OSLO)
    out_yahoo: dict[str, list[list]] = {}
    out_nb: dict[str, list[list]] = {}
    try:
        import yfinance as yf
        syms = ["SPY", "XLE", "XLB", "XLI", "KBE", "ITA", "BZ=F", "TTF=F"]
        df = yf.download(syms, period="6mo", auto_adjust=False, progress=False, group_by="column")["Close"]
        for s in syms:
            if s not in df.columns:
                continue
            ser = df[s].dropna()
            pts = [[str(k.date()), round(float(v), 4)] for k, v in ser.items() if _is_closed_weekday(str(k.date()), now_oslo)]
            if pts:
                out_yahoo[s] = pts
    except Exception:
        pass
    try:
        import requests
        for key, path in (("EURNOK", "EXR/B.EUR.NOK.SP"), ("USDNOK", "EXR/B.USD.NOK.SP")):
            r = requests.get(
                f"https://data.norges-bank.no/api/data/{path}?format=csv&lastNObservations=45&locale=en",
                headers={"User-Agent": "signal-tool", "Accept": "text/csv"},
                timeout=(10, 20),
            )
            r.raise_for_status()
            rows = [x for x in csv.reader(io.StringIO(r.text), delimiter=";") if x]
            h = rows[0]
            di, vi = h.index("TIME_PERIOD"), h.index("OBS_VALUE")
            pts = [[row[di][:10], round(float(row[vi]), 4)] for row in rows[1:] if row[vi]]
            if pts:
                out_nb[key] = pts
    except Exception:
        pass
    if not out_yahoo and not out_nb:
        return None
    return {
        "fetched": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "source_yahoo": "Yahoo Finance via yfinance (Close, auto_adjust=False)",
        "source_nb": "Norges Bank SDMX",
        "yahoo": out_yahoo,
        "nb": out_nb,
    }


def _cache_path(path: Path | None = None) -> Path:
    """Eksplisitt sti > PETER_BROWN_CACHE > CACHE."""
    if path is not None:
        return Path(path)
    env = os.environ.get("PETER_BROWN_CACHE")
    return Path(env) if env else CACHE


def load_market(path: Path | None = None) -> dict:
    try:
        return json.loads(_cache_path(path).read_text())
    except Exception:
        return {}


def _write_cache(path: Path, doc: dict) -> None:
    """Skriv hele cachen til en midlertidig fil i samme katalog og bytt atomisk."""
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
    tmp = None
    try:
        fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        tmp = Path(name)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
        except FileNotFoundError:
            mode = 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


_REPO_CACHE = CACHE


def refresh_market(path: Path | None = None, now: datetime | None = None) -> dict:
    """Oppdaterer cache ved bygg når den er eldre enn REFRESH_H. PETER_BROWN_FETCH=0 skrur av nett.
    Under pytest hentes aldri fra nett og repoets standardcache skrives aldri uten eksplisitt sti eller PETER_BROWN_CACHE."""
    _is_default = path is None and not os.environ.get("PETER_BROWN_CACHE")
    path = _cache_path(path)
    now = now or datetime.now(timezone.utc)
    doc = load_market(path)
    if os.environ.get("PETER_BROWN_FETCH", "1") == "0":
        return doc
    if _is_default and os.environ.get("PYTEST_CURRENT_TEST") and path.resolve() == _REPO_CACHE.resolve():
        return doc
    try:
        age_ok = bool(doc and (now - datetime.fromisoformat(doc["fetched"])) < timedelta(hours=REFRESH_H))
    except Exception:
        age_ok = False
    if age_ok:
        return doc
    new = fetch_market(now)
    if new:
        _write_cache(path, new)
        return new
    return doc


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    s = str(s).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(OSLO) if dt.tzinfo else dt.replace(tzinfo=OSLO)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:len(fmt)], fmt).replace(tzinfo=OSLO)
        except ValueError:
            continue
    return None


def _fmt_updated(ts: str | None, now_oslo: datetime, stale_hours: int = 36, fallback: str = "–") -> str:
    dt = _parse_dt(ts)
    if not dt:
        return f'<p class="pb-upd">Oppdatert {E(fallback)}</p>'
    txt = dt.strftime("%d.%m kl. %H:%M") if (dt.hour or dt.minute) else dt.strftime("%d.%m.%Y")
    old = (now_oslo - dt).total_seconds() > stale_hours * 3600
    badge = '<span class="stale">utdatert</span>' if old else ""
    return f'<p class="pb-upd">Oppdatert {E(txt)}{badge}</p>'


def _fmt_pct(v: float | None) -> str:
    if v is None:
        return "–"
    pct = v * 100.0
    sign = "+" if pct > 0 else ("\u2212" if pct < 0 else "")
    return f"{sign}{abs(pct):.1f} %".replace(".", ",")


def _fmt_num(v: float | None, dec: int = 2) -> str:
    if v is None:
        return "–"
    return f"{v:.{dec}f}".replace(".", ",")


def _fmt_dm(d: str | None) -> str:
    if not d or len(d) < 10:
        return "–"
    return f"{d[8:10]}.{d[5:7]}.{d[0:4]}"


def _rs_for_etf(etf_pts: list, spy_pts: list) -> dict | None:
    """RS1M (22 sluttkurser) og RS3M (63 sluttkurser) på felles datoer."""
    if not etf_pts or not spy_pts:
        return None
    em = {d: float(v) for d, v in etf_pts if v is not None and float(v) > 0}
    sm = {d: float(v) for d, v in spy_pts if v is not None and float(v) > 0}
    dates = sorted(set(em) & set(sm))
    if len(dates) <= N_RS1M:
        return None
    d_last = dates[-1]
    d22 = dates[-1 - N_RS1M]
    rs1m = (em[d_last] / em[d22]) / (sm[d_last] / sm[d22]) - 1.0
    rs3m = None
    if len(dates) > N_RS3M:
        d63 = dates[-1 - N_RS3M]
        rs3m = (em[d_last] / em[d63]) / (sm[d_last] / sm[d63]) - 1.0
    return {"date": d_last, "rs1m": rs1m, "rs3m": rs3m}


def _driver_22d(pts: list) -> dict | None:
    clean = [(d, float(v)) for d, v in (pts or []) if v is not None and float(v) > 0]
    if len(clean) <= N_DRV:
        return None
    d_last, v_last = clean[-1]
    _, v_prev = clean[-1 - N_DRV]
    return {"date": d_last, "value": v_last, "chg22": v_last / v_prev - 1.0}


def _brent_nok_22d(bz_pts: list, usd_pts: list) -> dict | None:
    if not bz_pts or not usd_pts:
        return None
    bm = {d: float(v) for d, v in bz_pts if v is not None and float(v) > 0}
    um = {d: float(v) for d, v in usd_pts if v is not None and float(v) > 0}
    dates = sorted(set(bm) & set(um))
    if len(dates) <= N_DRV:
        return None
    d_last = dates[-1]
    d_prev = dates[-1 - N_DRV]
    v_last = bm[d_last] * um[d_last]
    v_prev = bm[d_prev] * um[d_prev]
    return {"date": d_last, "value": v_last, "chg22": v_last / v_prev - 1.0}


def _load_verden(snap: dict | None) -> dict:
    if snap and isinstance(snap.get("verden"), dict) and snap["verden"].get("temaer"):
        return snap["verden"]
    try:
        return json.loads(VERDEN_LOG.read_text())
    except Exception:
        return {}


def _sector_rows(mkt: dict) -> list[dict]:
    yahoo = mkt.get("yahoo") or {}
    spy = yahoo.get("SPY") or []
    rows = []
    for key, s in SEC.SECTORS.items():
        etf = SIDX.ETF.get(key)
        if etf:
            rs = _rs_for_etf(yahoo.get(etf) or [], spy)
            rows.append({
                "key": key,
                "name": s["name"],
                "etf": f"{etf} (amerikansk ETF)",
                "rs1m": _fmt_pct(rs["rs1m"]) if rs else "–",
                "rs3m": _fmt_pct(rs["rs3m"]) if rs else "–",
                "date": _fmt_dm(rs["date"]) if rs else "–",
            })
        else:
            rows.append({
                "key": key,
                "name": s["name"],
                "etf": "–",
                "rs1m": "–",
                "rs3m": "–",
                "date": "–",
            })
    return rows


def _drivers(mkt: dict) -> list[dict]:
    yahoo = mkt.get("yahoo") or {}
    nb = mkt.get("nb") or {}
    brent = _brent_nok_22d(yahoo.get("BZ=F") or [], nb.get("USDNOK") or [])
    eurnok = _driver_22d(nb.get("EURNOK") or [])
    ttf = _driver_22d(yahoo.get("TTF=F") or [])
    return [
        {
            "key": "brent_nok",
            "title": "Brent i NOK (22 dager)",
            "value": f"{_fmt_num(brent['value'], 1)} NOK/fat" if brent else "–",
            "chg": _fmt_pct(brent["chg22"]) if brent else "–",
            "date": _fmt_dm(brent["date"]) if brent else "–",
            "source": "Yahoo BZ=F × Norges Bank USD/NOK",
        },
        {
            "key": "eurnok",
            "title": "EURNOK (22 dager)",
            "value": _fmt_num(eurnok["value"], 4) if eurnok else "–",
            "chg": _fmt_pct(eurnok["chg22"]) if eurnok else "–",
            "date": _fmt_dm(eurnok["date"]) if eurnok else "–",
            "source": "Norges Bank EXR/B.EUR.NOK.SP",
        },
        {
            "key": "ttf",
            "title": "TTF-gass (22 dager)",
            "value": f"{_fmt_num(ttf['value'], 2)} EUR/MWh" if ttf else "–",
            "chg": _fmt_pct(ttf["chg22"]) if ttf else "–",
            "date": _fmt_dm(ttf["date"]) if ttf else "–",
            "source": "ICE Endex via Yahoo TTF=F",
        },
    ]


def _load_frozen_clear() -> tuple[str, set[str]]:
    """Leser frosset liste per 24.10.2026 fra logs/sector_forward.json (uten å røre filen)."""
    try:
        doc = json.loads(SEC.FORWARD_PATH.read_text())
        frozen = str(doc.get("frozen") or "2026-10-24")
        tickers = {t for ts in (doc.get("clear") or {}).values() for t in (ts or [])}
        return frozen, tickers
    except Exception:
        return "2026-10-24", set()


def html_page(snap: dict | None = None, *, market: dict | None = None, site_dir: Path | None = None, now: datetime | None = None) -> str:
    now_oslo = (now or datetime.now(OSLO)).astimezone(OSLO)
    mkt = market if market is not None else load_market()
    fund_doc = SEC.load()
    fund_data = fund_doc.get("data") or {}
    verden = _load_verden(snap)
    frozen_iso, frozen_ok = _load_frozen_clear()
    frozen_no = _fmt_dm(frozen_iso) if len(frozen_iso) >= 10 else "24.10.2026"

    sec_rows = _sector_rows(mkt)
    sec_by_key = {r["key"]: r for r in sec_rows}
    drv_list = _drivers(mkt)
    drv_by_key = {d["key"]: d for d in drv_list}

    ticker_pages = {f.stem for f in (site_dir / "ticker").glob("*.html")} if (site_dir and (site_dir / "ticker").exists()) else set()
    tema_pages = {f.stem for f in (site_dir / "tema").glob("*.html")} if (site_dir and (site_dir / "tema").exists()) else set()

    # 1. Toppbar + 3 KPI-kort + 4 faner (UxBot Del 3)
    parts = [
        f"<style>{CSS}</style>",
        '<div class="pb-page">',
        '<div class="pb-topbar"><div><h1>Peter Brown</h1>'
        '<p class="pb-sub">Våre regler, inspirert av Peter Brown. Ikke hans strategi. Ikke råd.</p></div>'
        '<span class="pb-date-pill">AnalBots test · 15.12.2026</span></div>',
        '<section class="pb-kpis" aria-label="Teststatus sammendrag">'
        '<div class="pb-kpi"><span class="pb-kpi-l">Beståtte regler</span><span class="pb-kpi-v pb-v-down">0 av 5</span><span class="pb-kpi-s">Ingen handelssignaler vises</span></div>'
        '<div class="pb-kpi"><span class="pb-kpi-l">Ikke bestått / for få mnd</span><span class="pb-kpi-v pb-v-warn">4 regler</span><span class="pb-kpi-s">R1, R3, R5 ikke bestått · R2 for få mnd</span></div>'
        '<div class="pb-kpi"><span class="pb-kpi-l">Ikke testet</span><span class="pb-kpi-v">1 regel</span><span class="pb-kpi-s">R4 balansevarsel · n=0</span></div>'
        '</section>',
        '<div class="pb-tabs" role="tablist" aria-label="Peter Brown faner">'
        '<button type="button" class="pb-tab active" role="tab" aria-selected="true" data-pbtab="status">Teststatus <span class="pb-tcnt">5</span></button>'
        '<button type="button" class="pb-tab" role="tab" aria-selected="false" data-pbtab="drivere">Sektorer &amp; drivere</button>'
        '<button type="button" class="pb-tab" role="tab" aria-selected="false" data-pbtab="tickere">Tickere</button>'
        '<button type="button" class="pb-tab" role="tab" aria-selected="false" data-pbtab="metode">Metode &amp; kostnader</button>'
        '</div>',
    ]

    # Fane 1: Teststatus (R1–R5)
    cards = []
    for r in RULES:
        st_cls = "pb-st-mut" if r["id"] == "R4" else ("pb-st-warn" if r["id"] == "R2" else "pb-st-down")
        cards.append(
            f'<article class="pb-box pb-rcard">'
            f'<div class="pb-rleft"><h3 class="pb-rname">{E(r["name"])}</h3>'
            f'<span class="pb-rstat {st_cls}">{E(r["status"])}</span>'
            f'<p class="pb-rmeta"><strong>Periode:</strong> {E(r["period"])}</p></div>'
            f'<div class="pb-rright"><p class="pb-rmeta"><strong>Tall:</strong> {E(r["n_text"])}</p>'
            f'<p class="pb-rmeta pb-rnote"><strong>Begrensning:</strong> {E(r["flag"])}</p></div>'
            f'</article>'
        )
    parts.append(
        '<div class="pb-panel active" id="pb-panel-status">'
        '<section class="pb-sec" id="pb-status">'
        '<h2>Teststatus</h2>'
        '<p class="pb-upd">Oppdatert 15.12.2026 · AnalBots test</p>'
        f'<div class="pb-rgrid">{"".join(cards)}</div>'
        '</section>'
        '<div class="pb-caveat"><strong>Risiko og kostnader:</strong> R3 er målt etter 0,2 % kostnad. R1 og R2 er målt uten kostnad, fordi de ikke besto på bruttotall. Ingen av reglene har vist en fordel etter kostnader, så siden viser ingen handelssignaler.</div>'
        '</div>'
    )

    # Fane 4 (DOM-rekkefølge bevarer pb-status < pb-metode < pb-risiko < pb-sektorer < pb-drivere < pb-tickere < pb-geo)
    parts.append(
        '<div class="pb-panel" id="pb-panel-metode">'
        '<section class="pb-sec" id="pb-metode">'
        '<h2>Om metoden</h2>'
        '<p class="pb-upd">Oppdatert 21.12.2026 · Godkjent av AnalBot</p>'
        '<div class="pb-mgrid">'
        '<article class="pb-box pb-mcard">'
        '<h3>Det Brown selv har sagt</h3>'
        '<ul class="pb-list">'
        '<li>Målet er å få mest mulig avkastning til et akseptabelt risikonivå («maximize return, which we call mu, at an acceptable level of risk, which we call sigma»). '
        'De legger ikke egne markedsvurderinger oppå modellen («We don\'t impose our own judgment on how the markets behave»), men kutter risiko i sjeldne tilfeller der modellen ikke fanger den. '
        'Handelskostnader kan spise opp gevinsten («the transaction costs will just eat you alive»). '
        f'<span class="pb-src">Kilde: <a class="pb-lnk" href="{E(GS_URL)}" target="_blank" rel="noopener">Goldman Sachs Exchanges, 2023</a>.</span></li>'
        '<li>På en konferanse i 2013 brukte Brown skydekke i Paris som eksempel på et signal som bare stemte litt over 50 % av gangene: '
        '«if there were signals that made a lot of sense that were very strong, they would have long ago been traded out.» '
        'Poenget er å lete etter mange små signaler. '
        f'<span class="pb-src">Kilde: <a class="pb-lnk" href="{E(BLOOMBERG_URL)}" target="_blank" rel="noopener">Bloomberg Markets, 2016</a>.</span></li>'
        '</ul>'
        '</article>'
        '<article class="pb-box pb-mcard">'
        '<h3>Det andre har skrevet om Renaissance</h3>'
        '<ul class="pb-list">'
        '<li>Jim Simons sa i 2000 at hvert nytt signal må vurderes etter om det faktisk er nytt, eller allerede ligger i det de har '
        '(«Is this really new, or is this somehow embedded in what we\'ve done already?»). '
        'En kilde sier posisjoner holdes fra sekunder til flere sesonger. '
        'Bloomberg skriver også at Renaissance legger stor vekt på handelskostnader og hvordan egen handel påvirker markedet. '
        '<span class="pb-src">Kilde: Bloomberg Markets, 2016.</span></li>'
        '</ul>'
        '</article>'
        '</div>'
        '</section>'
        '<section class="pb-sec" id="pb-risiko">'
        '<h2>Risiko og kostnader</h2>'
        '<p class="pb-upd">Oppdatert 21.12.2026 · Godkjent av AnalBot</p>'
        '<article class="pb-box pb-kcard">'
        '<ul class="pb-list">'
        '<li>R3 er målt etter 0,2 % kostnad. R1 og R2 er målt uten kostnad, fordi de ikke besto på bruttotall. Ingen av reglene har vist en fordel etter kostnader, så siden viser ingen handelssignaler.</li>'
        '<li>Ingen av reglene er målt som en samlet portefølje med risiko. En test av flere svake signaler sammen etter kostnader er ikke kjørt, og startes bare etter ja fra Feelwet.</li>'
        '</ul>'
        '</article>'
        '</section>'
        '</div>'
    )

    # Fane 2: Sektorer & drivere (nøytrale tall i pb-sektorer, ingen up/down/medvind/motvind/sterk)
    sec_trs = []
    sec_mob = []
    for r in sec_rows:
        sec_trs.append(
            f'<tr><td>{E(r["name"])}</td><td>{E(r["etf"])}</td>'
            f'<td class="pb-num">{E(r["rs1m"])}</td><td class="pb-num">{E(r["rs3m"])}</td><td>{E(r["date"])}</td></tr>'
        )
        etf_note = f' · {E(r["etf"])}' if r["etf"] != "–" else ""
        sec_mob.append(
            '<li class="pb-sitem">'
            f'<div class="pb-sline1"><span class="pb-sname">{E(r["name"])}{etf_note}</span><span class="pb-sdate">{E(r["date"])}</span></div>'
            f'<div class="pb-sline2">RS1M {E(r["rs1m"])} · RS3M {E(r["rs3m"])}</div>'
            '</li>'
        )
    drv_cards = []
    for d in drv_list:
        drv_cards.append(
            '<article class="pb-box pb-dcard">'
            f'<h3>{E(d["title"])}</h3>'
            f'<p class="pb-dval">{E(d["value"])}</p>'
            f'<p class="pb-dmeta">22d endring: {E(d["chg"])}</p>'
            f'<p class="pb-dmeta">Dato: {E(d["date"])}</p>'
            f'<p class="pb-dmeta">Kilde: {E(d["source"])}</p>'
            '</article>'
        )
    parts.append(
        '<div class="pb-panel" id="pb-panel-drivere">'
        '<section class="pb-sec" id="pb-sektorer">'
        '<h2>Sektorer</h2>'
        f'{_fmt_updated(mkt.get("fetched"), now_oslo, STALE_H_MARKET)}'
        '<div class="pb-box pb-desk">'
        '<table class="pb-tbl"><thead><tr><th>Sektor</th><th>ETF</th><th>RS1M</th><th>RS3M</th><th>Dato</th></tr></thead>'
        f'<tbody>{"".join(sec_trs)}</tbody></table>'
        '</div>'
        f'<ul class="pb-box pb-mob pb-slist">{"".join(sec_mob)}</ul>'
        '</section>'
        '<section class="pb-sec" id="pb-drivere">'
        '<h2>Drivere</h2>'
        f'{_fmt_updated(mkt.get("fetched"), now_oslo, STALE_H_MARKET)}'
        f'<div class="pb-dgrid">{"".join(drv_cards)}</div>'
        '</section>'
        '</div>'
    )

    # Fane 3: Tickere (frosset liste per 24.10.2026 + 6 av 7; NRS.OL mangler kurs + «Oppfyller krav») + Geopolitikk
    t_trs = []
    t_mob = []
    seen = set()
    for skey, s in SEC.SECTORS.items():
        sinfo = sec_by_key[skey]
        if skey == "energi":
            drv_txt = f'Brent i NOK 22d: {drv_by_key["brent_nok"]["chg"]}'
        elif skey == "sjomat":
            drv_txt = f'EURNOK 22d: {drv_by_key["eurnok"]["chg"]}'
        else:
            drv_txt = "–"
        sec_txt = f'{sinfo["name"]} ({sinfo["etf"]})' if sinfo["etf"] != "–" else (
            "Sjømat (6 av 7; NRS.OL mangler kurs)" if skey == "sjomat" else f'{sinfo["name"]} (–)'
        )
        for t in s["tickers"]:
            if t in seen:
                continue
            seen.add(t)
            frec = fund_data.get(t) or {}
            nm = frec.get("name") or t
            label = f"{nm} ({t})" if nm != t else t
            t_html = f'<a class="pb-tlnk" href="ticker/{E(t)}.html">{E(label)}</a>' if t in ticker_pages else f'<span class="pb-tname">{E(label)}</span>'
            if t == "NRS.OL":
                st_badge = '<span class="pb-b-mut">Mangler kurs</span>'
            elif t in frozen_ok:
                st_badge = '<span class="pb-b-ok">Oppfyller krav</span>'
            else:
                st_badge = '<span class="pb-b-mut">–</span>'
            t_trs.append(
                f'<tr><td>{t_html}</td><td>{E(sec_txt)}</td><td>{st_badge}</td><td>{E(drv_txt)}</td><td>ikke testet</td></tr>'
            )
            t_mob.append(
                '<li class="pb-titem">'
                f'<div class="pb-tline1">{t_html} {st_badge}</div>'
                f'<div class="pb-tline2">{E(sec_txt)} · {E(drv_txt)}</div>'
                '<div class="pb-tline3">R4 balansevarsel: ikke testet</div>'
                '</li>'
            )

    chips = []
    for item in (verden.get("temaer") or []):
        tk = item.get("tema")
        cnt = item.get("antall")
        if not tk:
            continue
        tname = (THNO.NO.get(tk) or {}).get("name") or tk
        href = f"tema/{tk}.html" if tk in tema_pages else "nyheter.html"
        txt = f"{tname} ({cnt})" if cnt is not None else tname
        chips.append(f'<a class="pb-chip" href="{E(href)}">{E(txt)}</a>')
    chip_body = f'<div class="pb-chips">{"".join(chips)}</div>' if chips else '<p class="pb-empty">–</p>'

    parts.append(
        '<div class="pb-panel" id="pb-panel-tickere">'
        '<section class="pb-sec" id="pb-tickere">'
        '<h2>Tickere</h2>'
        f'<p class="pb-upd">Frosset liste per {E(frozen_no)} · Sjømat: 6 av 7; NRS.OL mangler kurs · «Oppfyller krav» er ikke kjøpsråd.</p>'
        f'{_fmt_updated(fund_doc.get("fetched") or fund_doc.get("asof"), now_oslo, STALE_H_FUND)}'
        '<div class="pb-box pb-desk">'
        '<table class="pb-tbl"><thead><tr><th>Ticker</th><th>Sektor</th><th>Frosset 24.10.2026</th><th>Driver (22d)</th><th>R4 balansevarsel</th></tr></thead>'
        f'<tbody>{"".join(t_trs)}</tbody></table>'
        '</div>'
        f'<ul class="pb-box pb-mob pb-tlist">{"".join(t_mob)}</ul>'
        '</section>'
        '<section class="pb-sec" id="pb-geo">'
        '<h2>Geopolitikk</h2>'
        f'{_fmt_updated(verden.get("hentet") or verden.get("dato"), now_oslo, STALE_H_VERDEN)}'
        '<div class="pb-box pb-gcard">'
        '<p class="pb-gnote">Temaer fra «Verden nå» · oppmerksomhet, ikke bevist.</p>'
        f'{chip_body}'
        '</div>'
        '</section>'
        '</div>'
    )

    parts.append('</div>')
    parts.append(
        """<script>(()=>{
document.querySelectorAll('.pb-tab').forEach(b=>b.addEventListener('click',()=>{
  const k=b.getAttribute('data-pbtab');
  document.querySelectorAll('.pb-tab').forEach(x=>{const on=x===b;x.classList.toggle('active',on);x.setAttribute('aria-selected',String(on));});
  document.querySelectorAll('.pb-panel').forEach(p=>p.classList.toggle('active',p.id==='pb-panel-'+k));
}));
})()</script>"""
    )
    return "\n".join(parts)


CSS = """
body.pg-peter-brown main{padding:16px!important}
.pb-page{display:flex;flex-direction:column;gap:16px;max-width:100%;overflow-wrap:anywhere}
.pb-page *{text-overflow:clip}
.pb-topbar{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap}
.pb-topbar h1{margin:0;font-size:24px;line-height:1.2}
.pb-sub{color:var(--mut);margin:4px 0 0;font-size:14px;line-height:1.45}
.pb-date-pill{display:inline-flex;align-items:center;padding:5px 10px;border-radius:999px;border:1px solid var(--line);background:rgba(15,21,36,.72);color:var(--mut);font-size:12px;white-space:nowrap}
.pb-kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.pb-kpi{background:rgba(15,21,36,.72);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:3px;min-width:0}
.pb-kpi-l{font-size:12px;color:var(--mut)}
.pb-kpi-v{font-size:20px;font-weight:700;line-height:1.25;color:var(--ink)}
.pb-v-down{color:var(--down)}.pb-v-warn{color:var(--warn)}
.pb-kpi-s{font-size:12px;color:var(--mut);line-height:1.35}
.pb-tabs{display:flex;gap:8px;flex-wrap:wrap;border-bottom:1px solid var(--line);padding-bottom:10px}
.pb-tab{min-height:38px;padding:6px 14px;border-radius:999px;border:1px solid var(--line);background:rgba(15,21,36,.72);color:var(--ink);font:inherit;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.pb-tab.active{background:rgba(108,182,255,.16);border-color:var(--acc);color:var(--acc);font-weight:600}
.pb-tcnt{font-size:12px;padding:0 6px;border-radius:999px;background:rgba(148,163,184,.16);color:var(--ink)}
.pb-panel{display:none;flex-direction:column;gap:16px}.pb-panel.active{display:flex}
.pb-sec h2{margin:0 0 4px;font-size:18px;line-height:1.3}
.pb-upd{margin:0 0 10px;font-size:12px;line-height:1.4;color:var(--mut)}
.pb-box{background:rgba(15,21,36,.72);border:1px solid var(--line);border-radius:10px;padding:14px}
.pb-rgrid{display:flex;flex-direction:column;gap:10px}
.pb-rcard{display:grid;grid-template-columns:240px minmax(0,1fr);gap:14px;align-items:start}
.pb-rname{margin:0 0 6px;font-size:15px;line-height:1.3}
.pb-rstat{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--line);margin-bottom:6px}
.pb-st-down{color:var(--down);border-color:rgba(248,113,113,.45);background:rgba(248,113,113,.08)}
.pb-st-warn{color:var(--warn);border-color:rgba(251,191,36,.45);background:rgba(251,191,36,.08)}
.pb-st-mut{color:var(--mut)}
.pb-rmeta{margin:0 0 6px;font-size:13px;line-height:1.45;color:var(--ink)}
.pb-rmeta:last-child{margin-bottom:0}
.pb-rnote{color:var(--mut)}
.pb-caveat{padding:12px 14px;border-radius:10px;border:1px solid var(--line);border-left:3px solid var(--warn);background:rgba(251,191,36,.07);font-size:13px;line-height:1.5}
.pb-mgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.pb-mcard h3,.pb-dcard h3{margin:0 0 8px;font-size:15px;line-height:1.35}
.pb-list{margin:0;padding-left:18px;font-size:13px;line-height:1.55;display:flex;flex-direction:column;gap:8px}
.pb-src{display:block;margin-top:4px;font-size:12px;color:var(--mut)}
.pb-dgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.pb-dval{margin:0 0 6px;font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}
.pb-dmeta{margin:0 0 3px;font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}
.pb-desk{margin:0;padding:8px 12px}
.pb-tbl{width:100%;border-collapse:collapse;font-size:13px;line-height:1.4}
.pb-tbl th,.pb-tbl td{padding:8px;border-bottom:1px solid var(--line);text-align:left;white-space:normal;overflow-wrap:anywhere}
.pb-tbl tr:last-child td{border-bottom:0}
.pb-num{color:var(--ink);font-variant-numeric:tabular-nums}
.pb-b-ok{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;color:var(--up);border:1px solid rgba(74,222,128,.45);background:rgba(74,222,128,.1);white-space:nowrap}
.pb-b-mut{font-size:12px;color:var(--mut);white-space:nowrap}
.pb-mob{display:none;list-style:none;margin:0;padding:0 14px}
.pb-sitem,.pb-titem{padding:12px 0;border-bottom:1px solid var(--line)}
.pb-sitem:last-child,.pb-titem:last-child{border-bottom:0}
.pb-sline1{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:14px;line-height:1.35}
.pb-sname{font-weight:600;color:var(--ink)}
.pb-sdate{font-size:12px;color:var(--mut);white-space:nowrap}
.pb-sline2{margin-top:4px;font-size:12px;line-height:1.4;color:var(--ink);font-variant-numeric:tabular-nums}
.pb-tline1{font-size:14px;font-weight:600;line-height:1.35;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pb-tline2,.pb-tline3{margin-top:4px;font-size:12px;line-height:1.4;color:var(--mut)}
.pb-lnk{display:inline-flex;align-items:center;min-height:24px;min-width:24px;font-size:12px;color:var(--acc)}
.pb-tlnk{display:inline-flex;align-items:center;min-height:24px;min-width:24px;color:var(--acc)}
.pb-gnote{margin:0 0 10px;font-size:13px;line-height:1.4;color:var(--mut)}
.pb-chips{display:flex;flex-wrap:wrap;gap:8px}
.pb-chip{display:inline-flex;align-items:center;min-height:24px;min-width:24px;padding:4px 10px;border-radius:8px;background:var(--pill);border:1px solid #333b47;color:var(--ink)!important;text-decoration:none;font-size:13px;line-height:1.35;white-space:normal;overflow-wrap:anywhere}
.pb-chip:hover{border-color:var(--acc)}
.pb-empty{margin:0;font-size:14px;color:var(--mut)}
@media(max-width:768px){
  .pb-kpis{grid-template-columns:1fr}
  .pb-rcard,.pb-mgrid,.pb-dgrid{grid-template-columns:1fr;gap:10px}
  .pb-desk{display:none}
  .pb-mob{display:block}
  .pb-tab,.pb-lnk,.pb-tlnk,.pb-chip{min-height:44px;min-width:44px}
  .pb-chip{padding:8px 12px}
}
"""
