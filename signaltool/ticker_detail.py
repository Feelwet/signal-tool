"""Del 2 Ticker-detalj (UxBot låst spec + Spetalen + AnalBot CLEAR 21.12.2026):
- Kun 3 faner: Oversikt, Nøkkeltall, Meldinger.
- Over bretten (Spetalen): Markedsverdi, snitt dagsomsetning (med valuta og periode), relativ utvikling vs OSEBX / S&P 500.
- Grafheader over bretten: «Siden 1. opptak» rett ved siden av «Siden siste inn» (samme prisgrunnlag som grafen).
- Kursgraf med markør for 1. opptak + alle påfølgende inn/ut-runder + papirbok kjøp/salg-markører med 1-linjes årsak.
- Boks «Papirbok-historikk» rett under kursgrafen (kun for tickere som holdes nå eller har blitt solgt).
- Historiske/solgte tickere (ikke aktiv kandidat i dag) merkes tydelig øverst uten falsk «i dag»-status; manglende/avnotert
  kursdata vises som «–» / «Kursdata mangler».
"""
from __future__ import annotations

from html import escape as E

from . import first_entry as FE
from . import paperbook_history as PBH
from . import posisjon as POS
from . import pricechart as PC


def _fmt_big(v: float | None, cur: str = "") -> str:
    if v is None or v <= 0:
        return "–"
    av = abs(v)
    if av >= 1e9:
        s = f"{v / 1e9:.1f} mrd".replace(".", ",")
    elif av >= 1e6:
        s = f"{v / 1e6:.1f} mill".replace(".", ",")
    elif av >= 1e3:
        s = f"{v / 1e3:.0f} k"
    else:
        s = f"{v:.0f}"
    return f"{s} {cur}".strip()


def _avg_turnover_html(e: dict, cur: str) -> tuple[str, str]:
    """Returner (verdi_tekst, undertittel) for snitt dagsomsetning med valuta og periode, eller ('–', 'mangler')."""
    d = e.get("decision") or {}
    # 1) Direkte felt i decision hvis tilgjengelig (ofte USD eller lokal valuta)
    for k, c_hint, per in (
        ("avg_turnover_20d", cur, "20d snitt"),
        ("median_turnover_20d", cur, "20d median"),
        ("avg_vol_usd", "USD", "20d snitt"),
        ("turnover_20d_usd", "USD", "20d snitt"),
    ):
        val = d.get(k)
        if val is not None:
            try:
                fv = float(val)
                if fv == fv and fv > 0:
                    return _fmt_big(fv, c_hint or cur), per
            except (TypeError, ValueError):
                pass
    # 2) Fallback fra decision.avg_volume * siste sluttkurs
    st = e.get("stats") or {}
    av = d.get("avg_volume") or st.get("avg_volume")
    cl = st.get("close")
    if av is not None and cl is not None:
        try:
            fv = float(av) * float(cl)
            if fv == fv and fv > 0:
                return _fmt_big(fv, cur), "snitt"
        except (TypeError, ValueError):
            pass
    return "–", "mangler"


def _rel_vs_bench(ticker: str, px_series, idx_closes: dict | None) -> tuple[str, str, str]:
    """Relativ 20d-utvikling vs OSEBX (norske .OL) eller S&P 500 (USA/øvrige).
    Returner (verdi_tekst, css_klasse, undertekst)."""
    is_no = ticker.endswith(".OL")
    b_sym = "OSEBX.OL" if is_no else "^GSPC"
    b_name = "OSEBX" if is_no else "S&P 500"
    b_ser = (idx_closes or {}).get(b_sym)
    if not px_series or not b_ser:
        return "–", "", f"20d vs {b_name}"
    valid = [(d, v) for d, v in px_series if v is not None and v > 0]
    if len(valid) < 21:
        return "–", "", f"20d vs {b_name}"
    d_end, v_end = valid[-1]
    d_start, v_start = valid[-21]
    b_items = b_ser.items() if isinstance(b_ser, dict) else b_ser
    b_map = {str(d)[:10]: float(v) for d, v in b_items if v is not None and v == v and float(v) > 0}
    # Finn nærmeste handelsdag <= d_end og <= d_start i indeksserien
    b_dates = sorted(b_map)
    bd_end = next((d for d in reversed(b_dates) if d <= d_end), None)
    bd_start = next((d for d in reversed(b_dates) if d <= d_start), None)
    if not bd_end or not bd_start or bd_end == bd_start:
        return "–", "", f"20d vs {b_name}"
    r_tk = (v_end / v_start) - 1.0
    r_bm = (b_map[bd_end] / b_map[bd_start]) - 1.0
    diff_pp = round((r_tk - r_bm) * 100.0, 1)
    if diff_pp == 0.0:
        return "0,0 pp", "", f"20d vs {b_name}"
    cls = "up" if diff_pp > 0 else "down"
    txt = f"+{diff_pp:.1f} pp".replace(".", ",") if diff_pp > 0 else f"−{abs(diff_pp):.1f} pp".replace(".", ",")
    return txt, cls, f"20d vs {b_name}"


SAME_DAY_TXT = "– (samme dag)"


def _same_day_round(per: dict, pos_data: dict | None) -> bool:
    """Lukket runde med 0 handelsdager: inn- og utdato er like, eller begge bruker samme kursdato."""
    if per.get("ut") and str(per.get("inn") or "")[:10] == str(per["ut"])[:10]:
        return True
    a = ((pos_data or {}).get("inn") or {}).get("px_date")
    b = ((pos_data or {}).get("ut") or {}).get("px_date")
    return bool(a and b and a == b)


def _since_last_in_tile(ticker: str, px_series, periods, cur: str, since_dict: dict | None, ret_dict: dict | None) -> str:
    """KPI-flis 'Siden siste inn' rett ved siden av 'Siden 1. opptak' (samme prisgrunnlag som grafen)."""
    cur_per = periods[-1] if periods else None
    is_open = bool(cur_per and cur_per.get("ut") is None)
    # Hent fra posisjon.py når mulig for eksakt samsvar med grafen
    pos_data = None
    try:
        pos_data = POS.compute(ticker, px_series, periods, cur)
    except Exception:
        pos_data = None

    val_txt, val_cls = "–", ""
    sub1, sub2 = "Ingen aktiv periode", ""

    _pr = (pos_data or {}).get("ret")
    _pv = _pr.get("value") if isinstance(_pr, dict) else _pr
    _inn_pd = ((pos_data or {}).get("inn") or {}).get("px_date")
    _end_pd = ((pos_data or {}).get("end") or {}).get("date")
    if is_open and ((pos_data or {}).get("inn") or {}).get("price") is not None and FE.is_day1(_inn_pd, _end_pd):
        val_txt, val_cls = FE.DAY1_TXT, ""   # AnalBot + UxBot CLEAR 22.12: 0 handelsdager målt
    elif cur_per and not is_open and _same_day_round(cur_per, pos_data):
        val_txt, val_cls = SAME_DAY_TXT, ""   # AnalBot CLEAR 22.12: lukket runde med 0 handelsdager
    elif _pv is not None:
        val_txt, val_cls = FE.fmt_pct(_pv)
    elif ret_dict and ret_dict.get("r") is not None and not ret_dict.get("new"):
        val_txt, val_cls = FE.fmt_pct(ret_dict["r"])

    if cur_per:
        inn_d = str(cur_per.get("inn") or "")
        ut_d = cur_per.get("ut")
        if is_open:
            sub1 = f"Inn {FE._dmy(inn_d)}"
            ep = ((pos_data or {}).get("inn") or {}).get("price") or (since_dict or {}).get("price")
            lp = ((pos_data or {}).get("end") or {}).get("price")
            if ep is not None and lp is not None:
                sub2 = f"{FE._px_str(ep, cur)} → {FE._px_str(lp, cur)}"
            elif (ret_dict or {}).get("new"):
                sub2 = "Inntatt i dag · venter på sluttkurs"
            else:
                sub2 = "Samme prisgrunnlag som grafen"
        else:
            sub1 = f"Siste runde {FE._dm(inn_d)}–{FE._dm(ut_d)}"
            sub2 = "Ute av kandidatlista nå"

    return (
        '<div class="td-kpi td-kpi-last">'
        '<div class="td-kpi-top"><span class="td-kpi-lbl">Siden siste inn</span></div>'
        f'<div class="td-kpi-val {val_cls}">{E(val_txt)}</div>'
        f'<div class="td-kpi-sub">{E(sub1)}</div>'
        + (f'<div class="td-kpi-sub">{E(sub2)}</div>' if sub2 else "")
        + '</div>'
    )


def above_fold_strip(e: dict, cur: str, idx_closes: dict | None = None) -> str:
    """Spetalen over-bretten stripe: Markedsverdi, snitt dagsomsetning (valuta + periode), relativ utvikling vs OSEBX / S&P 500."""
    nk = e.get("_nk") or {}
    mcap_val = "–"
    mcap_sub = "Børsverdi"
    _flds = nk.get("fields") or []
    if isinstance(_flds, list):
        for _fl in _flds:
            if isinstance(_fl, dict) and _fl.get("key") == "mcap" and _fl.get("value") and _fl.get("value") != "–":
                mcap_val = str(_fl["value"])
                break
    if mcap_val == "–":
        raw_mc = (e.get("decision") or {}).get("market_cap")
        if raw_mc:
            try:
                mcap_val = _fmt_big(float(raw_mc), cur)
            except (TypeError, ValueError):
                pass

    turn_val, turn_sub = _avg_turnover_html(e, cur)
    rel_val, rel_cls, rel_sub = _rel_vs_bench(e["ticker"], e.get("_px"), idx_closes)

    return (
        '<div class="td-strip" aria-label="Nøkkeltall over bretten">'
        f'<div class="td-st-box"><span class="td-st-lbl">Markedsverdi</span><strong class="td-st-v">{E(mcap_val)}</strong><span class="td-st-s">{E(mcap_sub)}</span></div>'
        f'<div class="td-st-box"><span class="td-st-lbl">Snitt dagsomsetning</span><strong class="td-st-v">{E(turn_val)}</strong><span class="td-st-s">{E(turn_sub)}</span></div>'
        f'<div class="td-st-box"><span class="td-st-lbl">Relativ utvikling</span><strong class="td-st-v {rel_cls}">{E(rel_val)}</strong><span class="td-st-s">{E(rel_sub)}</span></div>'
        '</div>'
    )


def price_head_html(ticker: str, fe: dict | None, px_series, periods, cur: str) -> str:
    """UxBot 22.12 (Feelwet-godkjent): siste sluttkurs + statuspille + «Hvorfor inn»-piller i toppen over grafen
    (erstatter den dupliserte «Posisjon»-boksen under grafen). Mangler kurs: «–»."""
    try:
        d = POS.compute(ticker, px_series, periods, cur)
    except Exception:
        d = {}
    now = d.get("now")
    c = d.get("cur") or cur
    if now:
        px = (f'<span class="td-hd-px">{E(POS._px(now[0], c))}</span>'
              f'<span class="td-hd-d">sluttkurs {E(POS._dm(now[1]))}</span>')
    else:
        px = '<span class="td-hd-px td-hd-na" title="ingen lukket sluttkurs i Yahoo-serien">–</span>'
    p = d.get("period")
    if fe is not None:
        on = bool(fe.get("on_list"))
    else:
        on = bool(p and p.get("ut") is None)
    st = (f'<span class="td-st {"td-st-on" if on else "td-st-off"}">{"På lista nå" if on else "Ute av lista"}</span>'
          if (p or fe) else "")
    why = ""
    w = d.get("why_in")
    if p and w:
        why = f'<span class="td-hd-why"><span class="td-hd-wl">Hvorfor inn</span>{POS._chips(w)}</span>'
    return f'<div class="td-hd" aria-label="Siste kurs og status">{px}{st}{why}</div>'


def chart_header_html(ticker: str, fe: dict | None, px_series, periods, cur: str, since_dict: dict | None = None, ret_dict: dict | None = None) -> str:
    """Grafheader over bretten: kurs + status + «Hvorfor inn» øverst, så «Siden 1. opptak» og (ved 2+ runder) «Siden siste inn».
    UxBot 22.12: ved 1 runde (1. opptak == siste inn) vises ett kompakt nøkkelkort."""
    head = price_head_html(ticker, fe, px_series, periods, cur)
    t1 = FE.kpi_tile_html(fe, cur, show_status=False)
    n_rounds = max(len(periods or []), int((fe or {}).get("rounds") or 0))
    if n_rounds >= 2:
        t2 = _since_last_in_tile(ticker, px_series, periods, cur, since_dict, ret_dict)
        return f'{head}<div class="td-kpis" aria-label="Kursutvikling på kandidatlista">{t1}{t2}</div>'
    return f'{head}<div class="td-kpis td-kpis-1" aria-label="Kursutvikling på kandidatlista">{t1}</div>'


def tabs_wrap(oversikt_html: str, nokkeltall_html: str, meldinger_html: str, *, n_meld: int = 0) -> str:
    """Kun 3 faner: Oversikt, Nøkkeltall, Meldinger."""
    mc = f' <span class="td-tcnt">{n_meld}</span>' if n_meld > 0 else ""
    return (
        '<div class="td-tabs-root" id="td-tabs-root">'
        '<nav class="td-tabs" role="tablist" aria-label="Seksjoner for aksjen">'
        '<button type="button" class="td-tab is-on" role="tab" aria-selected="true" aria-controls="td-p-oversikt" data-tab="oversikt">Oversikt</button>'
        '<button type="button" class="td-tab" role="tab" aria-selected="false" aria-controls="td-p-nokkeltall" data-tab="nokkeltall">Nøkkeltall</button>'
        f'<button type="button" class="td-tab" role="tab" aria-selected="false" aria-controls="td-p-meldinger" data-tab="meldinger">Meldinger{mc}</button>'
        '</nav>'
        f'<div class="td-panel" id="td-p-oversikt" role="tabpanel" data-tab="oversikt">{oversikt_html}</div>'
        f'<div class="td-panel" id="td-p-nokkeltall" role="tabpanel" data-tab="nokkeltall" hidden>{nokkeltall_html}</div>'
        f'<div class="td-panel" id="td-p-meldinger" role="tabpanel" data-tab="meldinger" hidden>{meldinger_html}</div>'
        '</div>'
        + TABS_JS
    )


def missing_chart_html(header_html: str, note_html: str) -> str:
    """Vises når kursdata mangler eller tickeren er avnotert (aldri 0 eller falsk gammel kurs)."""
    return (
        f'<div class="card pc nofold td-nodata" id="kursgraf">{header_html}'
        '<p class="td-nodata-msg"><strong>Kursdata mangler</strong> (avnotert eller utilgjengelig hos datakilden). '
        'Siste kurs: <strong>–</strong>.</p>'
        f'{note_html}</div>'
    )


def stats_from_px(px_series, vol_series=None) -> dict:
    """Beregn ekte siste kurs, 1d/5d/20d-endring, 5d-z, volumratio og 20d snitt dagsomsetning fra kurs-/volumserie."""
    import math
    valid = []
    for d, v in (px_series or ()):
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if fv == fv and fv > 0:
            valid.append((str(d)[:10], fv))
    if not valid:
        return {}
    last_d, close = valid[-1]
    out: dict = {"close": close, "last_date": last_d}
    if len(valid) >= 2:
        out["ret_1d"] = (close / valid[-2][1]) - 1.0
    if len(valid) >= 6:
        out["ret_5d"] = (close / valid[-6][1]) - 1.0
        r5 = [(valid[i][1] / valid[i - 5][1]) - 1.0 for i in range(5, len(valid))]
        hist5 = r5[-260:-5]
        if len(hist5) > 50:
            mu = sum(hist5) / len(hist5)
            var = sum((x - mu) ** 2 for x in hist5) / (len(hist5) - 1)
            if var > 0:
                out["ret5_z"] = (r5[-1] - mu) / math.sqrt(var)
    if len(valid) >= 21:
        out["ret_20d"] = (close / valid[-21][1]) - 1.0
    if vol_series:
        vmap: dict[str, float] = {}
        pos_v: list[float] = []
        for d, v in vol_series:
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if fv == fv and fv >= 0:
                ds = str(d)[:10]
                vmap[ds] = fv
                if fv > 0:
                    pos_v.append(fv)
        if len(pos_v) > 70:
            lv = [math.log(x) for x in pos_v]
            base = lv[-66:-6]
            recent = sum(lv[-5:]) / 5.0
            out["vol_ratio_5d"] = math.exp(recent - (sum(base) / len(base)))
        dvs = [px * vmap[d] for d, px in valid[-20:] if d in vmap and vmap[d] >= 0]
        if len(dvs) >= 10:
            out["avg_turnover_20d"] = sum(dvs) / len(dvs)
            s_dvs = sorted(dvs)
            mid = len(s_dvs) // 2
            out["median_turnover_20d"] = s_dvs[mid] if len(s_dvs) % 2 else (s_dvs[mid - 1] + s_dvs[mid]) / 2.0
    return out


def historical_banner_html(ticker: str, *, has_pb: bool = True, last_exit: str | None = None) -> str:
    """AnalBot krav #2: tydelig merking øverst på utgått eller historisk handlet ticker som ikke er aktiv kandidat i dag."""
    if has_pb:
        extra = f" (ut av kandidatlista {FE._dmy(last_exit)})" if last_exit else ""
        return (
            '<div class="td-hist-banner" role="note">'
            '<span class="td-hist-pill">Historisk handel</span>'
            f'<span><strong>{E(ticker)}</strong> er ikke en aktiv kandidat i dag — siden vises fordi aksjen er handlet i en papirportefølje{E(extra)}.</span>'
            '</div>'
        )
    since_txt = f" siden {FE._dmy(last_exit)}" if last_exit else ""
    return (
        '<div class="td-hist-banner" role="note">'
        '<span class="td-hist-pill">Ute nå</span>'
        f'<span><strong>{E(ticker)}</strong> er ikke en aktiv kandidat i dag — ute av kandidatlista{E(since_txt)}.</span>'
        '</div>'
    )


TABS_JS = (
    '<script>(()=>{const r=document.getElementById("td-tabs-root");if(!r)return;'
    'const bs=[...r.querySelectorAll(".td-tab")],ps=[...r.querySelectorAll(".td-panel")];'
    'function sel(k){bs.forEach(b=>{const on=b.dataset.tab===k;b.classList.toggle("is-on",on);b.setAttribute("aria-selected",on?"true":"false")});'
    'ps.forEach(p=>{p.hidden=p.dataset.tab!==k});}'
    'bs.forEach(b=>b.addEventListener("click",()=>sel(b.dataset.tab)));'
    '})()</script>'
)

CSS = """
/* Del 2 Ticker-detalj: 3 faner, Spetalen over-bretten stripe, Siden 1. opptak + Siden siste inn */
.td-hist-banner{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:10px 12px;margin:8px 0 10px;border-radius:8px;border:1px solid rgba(251,191,36,0.42);background:rgba(251,191,36,0.10);color:#e6edf3;font-size:13px;line-height:18px}
.td-hist-pill{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700;background:rgba(251,191,36,0.22);color:#fbbf24;white-space:nowrap}
.td-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:8px 0 10px}
.td-st-box{background:var(--card,#161b22);border:1px solid rgba(148,163,184,0.22);border-radius:8px;padding:8px 10px;display:flex;flex-direction:column;gap:2px;min-width:0}
.td-st-lbl{font-size:12px;line-height:16px;color:#94a3b8}
.td-st-v{font-size:15px;line-height:20px;font-weight:700;color:#e6edf3;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.td-st-v.up{color:#4ade80}.td-st-v.down{color:#f87171}
.td-st-s{font-size:12px;line-height:16px;color:#94a3b8}
.td-tabs{display:flex;gap:4px;border-bottom:1px solid rgba(148,163,184,0.22);margin:10px 0 12px;overflow-x:auto;scrollbar-width:none}
.td-tabs::-webkit-scrollbar{display:none}
.td-tab{flex:none;display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:0 14px;border:0;border-bottom:2px solid transparent;background:none;color:#94a3b8;font:600 14px/20px inherit;cursor:pointer;white-space:nowrap}
.td-tab:hover{color:#e6edf3}
.td-tab.is-on{color:#6cb6ff;border-bottom-color:#6cb6ff}
.td-tcnt{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 6px;border-radius:999px;font-size:12px;background:rgba(148,163,184,0.16);color:#cbd5e1}
.td-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0 0 10px}
.td-kpi{background:rgba(15,23,42,0.55);border:1px solid rgba(148,163,184,0.2);border-radius:8px;padding:8px 10px;min-width:0}
.td-kpi-top{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.td-kpi-lbl{font-size:12px;line-height:16px;color:#94a3b8;font-weight:600}
.td-kpi-val{font-size:18px;line-height:24px;font-weight:700;color:#e6edf3;font-variant-numeric:tabular-nums;margin:2px 0}
.td-kpi-val.up{color:#4ade80}.td-kpi-val.down{color:#f87171}
.td-kpi-sub{font-size:12px;line-height:16px;color:#94a3b8;overflow-wrap:anywhere}
.td-st{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.td-st-on{background:rgba(74,222,128,0.16);color:#4ade80;border:1px solid rgba(74,222,128,0.35)}
.td-st-off{background:rgba(148,163,184,0.14);color:#cbd5e1;border:1px solid rgba(148,163,184,0.28)}
.td-hd{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;margin:0 0 8px}
.td-hd-px{font-size:20px;line-height:26px;font-weight:700;color:#e6edf3;font-variant-numeric:tabular-nums;white-space:nowrap}
.td-hd-d{font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap}
.td-hd-why{display:inline-flex;align-items:center;flex-wrap:wrap;gap:4px 6px;font-size:12px;line-height:16px;color:#94a3b8}
.td-hd-wl{font-weight:600}
.td-hd .pos-chip{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;font-size:12px;line-height:16px;background:rgba(148,163,184,0.14);color:#cbd5e1;border:1px solid rgba(148,163,184,0.28);white-space:nowrap}
.td-kpis.td-kpis-1{grid-template-columns:minmax(0,1fr)}
.td-nodata-msg{margin:8px 0;font-size:14px;line-height:20px;color:#cbd5e1}
@media(max-width:640px){
  .td-strip{grid-template-columns:1fr}
  .td-kpis{grid-template-columns:1fr}
}
"""
