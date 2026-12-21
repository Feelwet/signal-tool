"""Kursgraf på tickersiden: daglige sluttkurser (Yahoo, ekte historikk) + stiplet 50-dagers snitt, grått innkurspunkt for
gjeldende listeperiode (entry_point), grå Inn/Ut-markører og bånd for listeperiodene, samt valgfri sammenligning mot
hjemmebørsens hovedindeks (rebasert til 0,0 % i valgt periode). Ingen prognoser eller trendlinjer; hull i dataene blir hull i linja. Én farge (#58a6ff)."""
from __future__ import annotations
import json, math
from datetime import date
from html import escape as E

PERIODS = [("1M", 22), ("6M", 126), ("1Å", 252), ("5Å", 1260)]
DEFAULT = "6M"
COL = "#58a6ff"
BENCH_COL = "#94a3b8"
_CACHE: dict = {}


def download(tickers: list[str]) -> dict:
    """{ticker: [(YYYY-MM-DD, close|None), ...]} for 5 år, ett samlet Yahoo-kall. Feil: tomt (grafen utelates)."""
    want = sorted(set(tickers or ()))
    if "v" in _CACHE:
        tried = _CACHE.setdefault("tried", set(_CACHE["v"].keys()))
        missing = [t for t in want if t not in _CACHE["v"] and t not in tried]
        if not missing:
            return _CACHE["v"]
        want = missing
    else:
        _CACHE["v"] = {}
        _CACHE["tried"] = set()
    if not want:
        return _CACHE["v"]
    out = _CACHE["v"]
    try:
        import yfinance as yf
        d = yf.download(want, period="5y", auto_adjust=False, progress=False, group_by="column")["Close"]
        if hasattr(d, "to_frame") and not hasattr(d, "columns"):
            d = d.to_frame(want[0])
        d = d.dropna(how="all")
        for t in d.columns:
            ser = d[t]
            first = ser.first_valid_index()
            if first is None:
                continue
            ser = ser.loc[first:]
            out[str(t)] = [(str(k.date()), None if v != v else round(float(v), 4)) for k, v in ser.items()]
    except Exception:
        pass
    _CACHE["tried"].update(want)
    _CACHE["date"] = date.today().isoformat()
    return out


def _sma(vals, n=50):
    """50-dagers snitt over de siste 50 handelsdagene MED kurs (manglende dager hoppes over, ikke fylt inn)."""
    out, win = [], []
    for v in vals:
        if v is None:
            out.append(None)
            continue
        win.append(v)
        if len(win) > n:
            win.pop(0)
        out.append(sum(win) / n if len(win) == n else None)
    return out


def _path(xs, ys, fx, fy):
    d, pen = [], False
    for x, y in zip(xs, ys):
        if y is None:
            pen = False
            continue
        d.append(f'{"L" if pen else "M"}{fx(x):.1f},{fy(y):.1f}')
        pen = True
    return "".join(d)


def _fmt_pct(v: float, *, signed: bool = True) -> str:
    """Formater prosentverdi på norsk med komma og ekte minustegn U+2212."""
    r = round(float(v), 1)
    if r == 0.0:
        return "0,0\u00a0%"
    if r < 0:
        return f"−{abs(r):.1f}\u00a0%".replace(".", ",")
    pref = "+" if signed else ""
    return f"{pref}{r:.1f}\u00a0%".replace(".", ",")


def _fmt_pp(v: float) -> str:
    """Formater prosentpoengforskjell med komma og ekte minustegn U+2212."""
    r = round(float(v), 1)
    if r == 0.0:
        return "0,0\u00a0pp"
    if r < 0:
        return f"−{abs(r):.1f}\u00a0pp".replace(".", ",")
    return f"+{r:.1f}\u00a0pp".replace(".", ",")


def _bench_map(bench_series) -> dict[str, float]:
    """Konverter indeksserie (liste av (dato, kurs) eller {dato: kurs}) til {YYYY-MM-DD: close} for gyldige lukkede kurser."""
    if not bench_series:
        return {}
    items = bench_series.items() if isinstance(bench_series, dict) else bench_series
    out: dict[str, float] = {}
    for d, v in items:
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv) and fv > 0:
            out[str(d)[:10]] = fv
    return out


def rebase_compare(series, bench_series, n: int) -> dict | None:
    """Rebaser aksje og hjemmebørs-indeks til 0,0 % på første felles handelsdag i vinduet s = series[-n:].
    Bare ekte lukkede kurser alignet på eksakt dato; ingen oppdiktede/interpolerte tall. Returnerer None ved < 2 felles dager."""
    if not series or not bench_series:
        return None
    s = series[-n:]
    if len(s) < 2:
        return None
    bmap = _bench_map(bench_series)
    if not bmap:
        return None
    i0 = None
    v0 = b0 = 0.0
    for i, (d, v) in enumerate(s):
        dd = str(d)[:10]
        if v is not None and math.isfinite(v) and v > 0 and dd in bmap:
            i0, v0, b0 = i, float(v), bmap[dd]
            break
    if i0 is None:
        return None
    dates = [str(d)[:10] for d, _ in s]
    tk: list[float | None] = []
    bm: list[float | None] = []
    common = 0
    for i, (d, v) in enumerate(s):
        if i < i0:
            tk.append(None)
            bm.append(None)
            continue
        dd = dates[i]
        tv = round((float(v) / v0 - 1.0) * 100.0, 2) if (v is not None and math.isfinite(v) and v > 0) else None
        bv = round((bmap[dd] / b0 - 1.0) * 100.0, 2) if dd in bmap else None
        if tv is not None and bv is not None:
            common += 1
        tk.append(tv)
        bm.append(bv)
    if common < 2:
        return None
    # Finn siste dag med både aksje og indeks for oppsummeringslinjen
    last_i = next((i for i in range(len(s) - 1, -1, -1) if tk[i] is not None and bm[i] is not None), i0)
    last_tk = tk[last_i]
    last_bm = bm[last_i]
    return {
        "dates": dates,
        "tk": tk,
        "bm": bm,
        "i0": i0,
        "base_date": dates[i0],
        "last_date": dates[last_i],
        "last_tk": last_tk,
        "last_bm": last_bm,
        "last_diff": round(last_tk - last_bm, 2) if (last_tk is not None and last_bm is not None) else None,
    }


def svg(series, n, mark_date=None, W=600, H=240, bands=None, *, first_entry_date=None, paper_markers=None):
    full = series
    sm = _sma([v for _, v in full])
    s, m = full[-n:], sm[-n:]
    vals = [v for _, v in s if v is not None] + [v for v in m if v is not None]
    if len([v for _, v in s if v is not None]) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1
    pad, L = 6, len(s)
    fx = lambda i: pad + i * (W - 2 * pad) / max(1, L - 1)
    fy = lambda v: pad + (hi - v) * (H - 2 * pad) / (hi - lo)
    xs = range(L)
    p1 = _path(xs, [v for _, v in s], fx, fy)
    p2 = _path(xs, m, fx, fy)
    mk, ov = "", ""
    if mark_date and bands:   # AnalBot 11.11: grått innkurspunkt uten tekst, bare for gjeldende periode (velges i entry_point)
        for i, (dd, v) in enumerate(s):
            if dd == mark_date and v is not None:
                ov = f'<span class="pcdot" aria-hidden="true" style="left:{fx(i) / W * 100:.2f}%;top:{fy(v) / H * 100:.2f}%"></span>'
    bd, gp, ov2 = _bands(s, bands, fx, W, H, first_entry_date=first_entry_date, paper_markers=paper_markers)
    ov += ov2
    fmt = lambda v: f"{v:,.2f}".replace(",", " ").replace(".", ",")
    okv = [v for _, v in s if v is not None]
    lab = f'<span class="hi">{fmt(max(okv))}</span><span class="lo">{fmt(min(okv))}</span>{ov}'
    return (f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Sluttkurs siste {n} handelsdager">'
            f'{bd}{gp}'
            f'<path d="{p2}" fill="none" stroke="{COL}" stroke-width="1.2" stroke-dasharray="4 3" opacity=".7" vector-effect="non-scaling-stroke"/>'
            f'<path d="{p1}" fill="none" stroke="{COL}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>{mk}</svg>'
            f'<div class="pcl">{lab}</div>')


def svg_compare(series, bench_series, bench_name: str, n: int, mark_date=None, W=600, H=240, bands=None, *,
                first_entry_date=None, paper_markers=None, ticker: str = "") -> str:
    """SVG for sammenligningsmodus: aksje og hjemmebørs-indeks rebasert til 0,0 % i valgt periode, med %-akse, null-linje
    og kompakt forklaringslinje som oppdateres ved hover/klikk."""
    cmp = rebase_compare(series, bench_series, n)
    if not cmp:
        return ""
    s = series[-n:]
    tk, bm, dates = cmp["tk"], cmp["bm"], cmp["dates"]
    vals = [v for v in tk if v is not None] + [v for v in bm if v is not None] + [0.0]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi, lo = lo + 1.0, lo - 1.0
    pad, L = 6, len(s)
    fx = lambda i: pad + i * (W - 2 * pad) / max(1, L - 1)
    fy = lambda v: pad + (hi - v) * (H - 2 * pad) / (hi - lo)
    xs = range(L)
    p_tk = _path(xs, tk, fx, fy)
    p_bm = _path(xs, bm, fx, fy)
    y0 = fy(0.0)
    zline = (f'<line class="pczero" x1="{pad}" x2="{W - pad}" y1="{y0:.1f}" y2="{y0:.1f}" '
             f'stroke="#8b949e" stroke-width="1" stroke-dasharray="2 3" opacity=".55" vector-effect="non-scaling-stroke"/>')
    ov = ""
    if mark_date and bands:
        for i, (dd, _) in enumerate(s):
            if dd == mark_date and tk[i] is not None:
                ov = f'<span class="pcdot" aria-hidden="true" style="left:{fx(i) / W * 100:.2f}%;top:{fy(tk[i]) / H * 100:.2f}%"></span>'
    bd, gp, ov2 = _bands(s, bands, fx, W, H, first_entry_date=first_entry_date, paper_markers=paper_markers)
    ov += ov2
    y0_pct = y0 / H * 100.0
    zlab = f'<span class="zero" style="top:{y0_pct:.2f}%">0\u00a0%</span>' if 12.0 <= y0_pct <= 88.0 else ""
    lab = (f'<span class="hi">{_fmt_pct(hi)}</span>{zlab}<span class="lo">{_fmt_pct(lo)}</span>'
           f'<span class="pcxh" aria-hidden="true" hidden></span>{ov}')
    ld = cmp["last_date"]
    ld_no = f"{ld[8:10]}.{ld[5:7]}.{ld[:4]}"
    d_tk = _fmt_pct(cmp["last_tk"]) if cmp["last_tk"] is not None else "–"
    d_bm = _fmt_pct(cmp["last_bm"]) if cmp["last_bm"] is not None else "–"
    d_pp = _fmt_pp(cmp["last_diff"]) if cmp["last_diff"] is not None else "–"
    default_ro = f"{ld_no} · {d_tk} mot {bench_name} {d_bm} ({d_pp})"
    payload = E(json.dumps({"n": bench_name, "t": ticker, "d": dates, "a": tk, "b": bm, "r": default_ro}, separators=(",", ":")))
    leg = (f'<div class="pcleg" data-cmp="{payload}">'
           f'<span class="pcsw"><i class="pcsw-tk"></i>{E(ticker or "Aksje")}</span>'
           f'<span class="pcsw"><i class="pcsw-bm"></i>{E(bench_name)}</span>'
           f'<span class="pcro">{E(default_ro)}</span></div>')
    return (f'{leg}<div class="pcplot">'
            f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Utvikling i prosent mot {E(bench_name)} siste {n} handelsdager">'
            f'{bd}{gp}{zline}'
            f'<path class="pcbm" d="{p_bm}" fill="none" stroke="{BENCH_COL}" stroke-width="1.5" stroke-dasharray="5 3" opacity=".9" vector-effect="non-scaling-stroke"/>'
            f'<path class="pctk" d="{p_tk}" fill="none" stroke="{COL}" stroke-width="1.8" vector-effect="non-scaling-stroke"/></svg>'
            f'<div class="pcl">{lab}</div></div>')


def _idx_ge(s, d):
    return next((i for i, (dd, _) in enumerate(s) if dd >= d), None)


def _pct(x, W):
    return f"{x / W * 100:.2f}"


def events(s, bands) -> list[tuple]:
    """(type, dato, periode) for Inn/Ut innenfor vinduet s. «på lista fra før» (loggstart) er ingen Inn-hendelse."""
    if not s:
        return []
    lo, hi = s[0][0], s[-1][0]
    out = []
    for b in bands or ():
        if not b.get("first") and lo <= b["inn"] <= hi:
            out.append(("Inn", b["inn"], b))
        if b.get("ut") and lo <= b["ut"] <= hi:
            out.append(("Ut", b["ut"], b))
    return sorted(out, key=lambda e: e[1])


def _bands(s, bands, fx, W, H, *, first_entry_date=None, paper_markers=None):
    """UxBot/AnalBot 11.11: grått bånd per periode (gjennom datahull), grå strek + «Inn»/«Ut» med dato under for hver hendelse
    i vinduet, stiplet 1 px grå kant over båndet på hulldagene. Verktøytips på hover og fokus (tabindex)."""
    bd, gp, ov = "", "", ""
    for b in bands or ():
        ix = [i for i, (dd, _) in enumerate(s) if dd >= b["inn"] and (b["ut"] is None or dd < b["ut"])]
        tip = E(b.get("tip") or b.get("title") or "")
        if ix:
            x0, x1 = fx(ix[0]), fx(ix[-1])
            if x1 - x0 < 2:
                x0, x1 = x0 - 1, x1 + 1
            bd += f'<rect class="pcband" x="{x0:.1f}" y="0" width="{x1 - x0:.1f}" height="{H}" fill="#8b949e" fill-opacity=".14"/>'
            ov += (f'<span class="pcbd" tabindex="0" aria-label="{tip}" style="left:{_pct(x0, W)}%;width:{_pct(x1 - x0, W)}%">'
                   f'<span class="tip">{tip}</span></span>')
        for g0, g1 in b.get("gap_ranges") or ():
            gi = [i for i, (dd, _) in enumerate(s) if g0 <= dd <= g1]
            if gi:
                x0, x1 = fx(gi[0]) - 2, fx(gi[-1]) + 2
            else:   # hull bare på dager uten handel: kort stykke ved overgangen
                j = _idx_ge(s, g0)
                if j is None or j == 0 or not (s[0][0] <= g0 <= s[-1][0]):
                    continue
                xm = (fx(j - 1) + fx(j)) / 2
                x0, x1 = xm - 3, xm + 3
            gp += (f'<line class="pcgap" x1="{x0:.1f}" x2="{x1:.1f}" y1="0.5" y2="0.5" stroke="#8b949e" stroke-width="1" '
                   f'stroke-dasharray="3 2" vector-effect="non-scaling-stroke"/>')
    lo_d, hi_d = s[0][0], s[-1][0]
    if first_entry_date and lo_d <= first_entry_date <= hi_d:
        jf = _idx_ge(s, first_entry_date)
        if jf is not None:
            xf = fx(jf)
            ftip = f"1. opptak på lista {first_entry_date[8:10]}.{first_entry_date[5:7]}.{first_entry_date[:4]}"
            ov += (f'<span class="pcmk pcmk-first{" r" if xf / W > .85 else ""}" data-k="1. opptak" tabindex="0" '
                   f'aria-label="{E(ftip)}" style="left:{_pct(xf, W)}%">'
                   f'<span class="pcml">1. opptak {first_entry_date[8:10]}.{first_entry_date[5:7]}</span><span class="tip">{E(ftip)}</span></span>')
    for pm in paper_markers or ():
        pd_ = str(pm.get("date") or "")[:10]
        if not pd_ or not (lo_d <= pd_ <= hi_d):
            continue
        jp = _idx_ge(s, pd_)
        if jp is None:
            continue
        xp = fx(jp)
        pkind = pm.get("kind") or "Kjøp"
        pcls = "pcmk-buy" if pkind == "Kjøp" else "pcmk-sell"
        ptip = E(pm.get("reason") or f"{pkind} {pd_[8:10]}.{pd_[5:7]}")
        ov += (f'<span class="pcmk pcmk-pb {pcls}{" r" if xp / W > .85 else ""}" data-k="{E(pkind)}" tabindex="0" '
               f'aria-label="{ptip}" style="left:{_pct(xp, W)}%">'
               f'<span class="pcml">{E(pkind)} {pd_[8:10]}.{pd_[5:7]}</span><span class="tip">{ptip}</span></span>')
    for kind, d, b in events(s, bands):
        j = _idx_ge(s, d)
        if j is None:
            continue
        x = fx(j)
        tip = E(b.get("tip") or b.get("title") or "")
        ov += (f'<span class="pcmk{" r" if x / W > .85 else ""}" data-k="{kind}" tabindex="0" aria-label="{E(kind)} {d[8:10]}.{d[5:7]}. {tip}" '
               f'style="left:{_pct(x, W)}%"><span class="pcml">{kind} {d[8:10]}.{d[5:7]}</span><span class="tip">{tip}</span></span>')
    return bd, gp, ov


def entry_point(series, periods, entry_date=None):
    """AnalBot 11.11: innkurspunktet = innkursens price_date i GJELDENDE listeperiode (samme som avkastningen i Siden-raden,
    since.from_period). Ikke på lista nå / ingen perioder / price_date uten sluttkurs i serien: None (ingen punkt, aldri flyttet)."""
    if not periods or periods[-1].get("ut") is not None or not series or not entry_date:
        return None
    d = str(entry_date)[:10]
    return d if d in {x for x, v in series if v is not None} else None


def html(ticker: str, series, mark_date=None, upd: str | None = None, periods=None, *, first_entry_date=None,
         paper_markers=None, header_html: str = "", note_html: str = "", bench: tuple[str, list] | None = None) -> str:
    if not series:
        return ""
    mark_date = entry_point(series, periods, mark_date)
    b_name, b_ser = (bench[0], bench[1]) if (bench and len(bench) == 2 and bench[0] and bench[1]) else (None, None)
    rows = []
    has_cmp = False
    for lab, n in PERIODS:
        g = svg(series, n, mark_date, bands=periods, first_entry_date=first_entry_date, paper_markers=paper_markers)
        if not g:
            continue
        gc = (svg_compare(series, b_ser, b_name, n, mark_date, bands=periods, first_entry_date=first_entry_date,
                          paper_markers=paper_markers, ticker=ticker) if b_name and b_ser else "")
        if gc:
            has_cmp = True
        rows.append((lab, g, gc))
    if not rows:
        return ""
    panes, btns = [], []
    for lab, g, gc in rows:
        on = lab == DEFAULT
        btns.append(f'<button type="button" class="pcb" aria-pressed="{"true" if on else "false"}" data-p="{lab}">{lab}</button>')
        if has_cmp:
            cmp_body = gc or '<p class="mut pcnocmp">Indeksdata mangler for denne perioden.</p>'
            inner = f'<div class="pcv pcv-px">{g}</div><div class="pcv pcv-cmp" hidden>{cmp_body}</div>'
        else:
            inner = g
        panes.append(f'<div class="pcp" data-p="{lab}"{"" if on else " hidden"}>{inner}</div>')
    if not any(b for b in btns if 'aria-pressed="true"' in b):
        btns[-1] = btns[-1].replace('aria-pressed="false"', 'aria-pressed="true"')
        panes[-1] = panes[-1].replace(" hidden", "", 1)
    cmp_btn = (f'<button type="button" class="pccmp" aria-pressed="false" data-bench="{E(b_name)}">'
               f'Sammenlign med {E(b_name)}</button>') if has_cmp else ""
    u = f" · {upd[8:10]}.{upd[5:7]}" if upd else ""
    full = f"Kilde: Yahoo Finance, daglige sluttkurser{' · oppdatert ' + upd[8:10] + '.' + upd[5:7] if upd else ''}"
    cmp_js = (
        'const cb=c.querySelector(".pccmp");'
        'if(cb){cb.addEventListener("click",()=>{const on=cb.getAttribute("aria-pressed")!=="true";'
        'cb.setAttribute("aria-pressed",on?"true":"false");c.classList.toggle("cmp-on",on);'
        'c.querySelectorAll(".pcv-px").forEach(v=>v.hidden=on);'
        'c.querySelectorAll(".pcv-cmp").forEach(v=>v.hidden=!on);lab()});'
        'const fP=v=>v==null?"–":(Math.abs(Math.round(v*10)/10)===0?"0,0\\u00a0%":(v<0?"\\u2212":"+")+(Math.abs(v).toFixed(1).replace(".",","))+"\\u00a0%");'
        'const fD=v=>v==null?"–":(Math.abs(Math.round(v*10)/10)===0?"0,0\\u00a0pp":(v<0?"\\u2212":"+")+(Math.abs(v).toFixed(1).replace(".",","))+"\\u00a0pp");'
        'c.querySelectorAll(".pcv-cmp").forEach(v=>{const lg=v.querySelector(".pcleg"),pl=v.querySelector(".pcplot");'
        'if(!lg||!pl)return;let D;try{D=JSON.parse(lg.dataset.cmp)}catch{return}'
        'const ro=lg.querySelector(".pcro"),xh=pl.querySelector(".pcxh"),L=D.d.length;'
        'const upd=ev=>{const R=pl.getBoundingClientRect();if(!R.width||L<2)return;'
        'const rx=Math.max(0,Math.min(1,(ev.clientX-R.left)/R.width)),i=Math.round(rx*(L-1));'
        'const dd=D.d[i],a=D.a[i],b=D.b[i];if(!dd)return;'
        'if(xh){xh.hidden=false;xh.style.left=(i/(L-1)*100).toFixed(2)+"%"}'
        'const dno=dd.slice(8,10)+"."+dd.slice(5,7)+"."+dd.slice(0,4);'
        'const diff=(a!=null&&b!=null)?a-b:null;'
        'ro.textContent=dno+" · "+fP(a)+" mot "+D.n+" "+fP(b)+" ("+fD(diff)+")"};'
        'const rst=()=>{if(xh)xh.hidden=true;ro.textContent=D.r};'
        'pl.addEventListener("pointermove",upd);pl.addEventListener("click",upd);pl.addEventListener("pointerleave",rst)})}'
    ) if has_cmp else ""
    return (f'<div class="card pc nofold" id="kursgraf">{header_html}<div class="pch"><h2 class="pct">Kurs</h2><div class="pcbs" role="group" aria-label="Periode">{"".join(btns)}</div>{cmp_btn}</div>{"".join(panes)}'
            f'{_periods_html(periods)}{note_html}<p class="mut pcs">Yahoo{u} <span class="ri" tabindex="0" aria-expanded="false" aria-label="{full}">ⓘ<span class="tip">{full}</span></span></p>'
            '<script>(()=>{const c=document.getElementById("kursgraf");c.querySelectorAll(".pcb").forEach(b=>b.addEventListener("click",()=>{'
            'c.querySelectorAll(".pcb").forEach(x=>x.setAttribute("aria-pressed",x===b?"true":"false"));'
            'c.querySelectorAll(".pcp").forEach(p=>p.hidden=p.dataset.p!==b.dataset.p);lab()}));'
            # UxBot 11.11: etikettrad 16 px øverst; fra nyeste til eldste, vis bare med ≥ 28 px til forrige viste og uten overlapp
            + LAY_JS + MEASURE_JS + TIP_JS +
            'function lab(){c.querySelectorAll(".pcp:not([hidden])").forEach(p=>{const box=p.querySelector(".pcv:not([hidden])")||p;'
            'const W=box.getBoundingClientRect().width||c.clientWidth,'
            'k=[...box.querySelectorAll(".pcmk")],ls=k.map(x=>x.querySelector(".pcml"));ls.forEach(l=>{if(l)l.hidden=false});'
            'const o=pcLay(k.map((x,i)=>({x:parseFloat(x.style.left)*W/100,w:pcW(ls[i])})),W);'
            'k.forEach((x,i)=>{if(ls[i])ls[i].hidden=!o[i].show;x.classList.toggle("r",!!o[i].rt)})})}'
            + cmp_js +
            'c.querySelectorAll(".pcmk,.pcbd").forEach(x=>{x.addEventListener("pointerenter",pcTip);x.addEventListener("focus",pcTip);x.addEventListener("click",pcTip)});'
            'lab();addEventListener("resize",lab,{passive:true})})()<\/script></div>')



# Etikettoppsett (samme funksjon brukes i testen via node): ms = [{x, w}] i px fra venstre, W = grafbredde, w = MÅLT
# etikettbredde (nettleseren: getBoundingClientRect, ellers canvas measureText; node-testen: 6,6 px/tegn + 20 %).
# Nyeste (størst x) først; etiketten står til høyre for streken (3 px), eller til venstre når den ellers går utenfor grafen.
# UxBot 11.11: vises bare når avstanden til forrige viste markør er ≥ 28 px OG det er ≥ 28 px luft mellom etikettboksene.
LAY_GAP = 28
LAY_JS = ('function pcLay(ms,W){const G=28,o=ms.map(()=>({show:false})),ix=ms.map((m,i)=>i).sort((a,b)=>ms[b].x-ms[a].x);let px=null;const bx=[];'
          'for(const i of ix){const m=ms[i];let l=m.x+3,r=l+m.w,rt=false;if(r>W){r=m.x-3;l=r-m.w;rt=true}if(l<0){l=0;r=m.w}'
          'const ok=(px===null||px-m.x>=G)&&bx.every(b=>r+G<=b[0]||l>=b[1]+G);o[i]={show:ok,l:l,r:r,rt:rt};if(ok){px=m.x;bx.push([l,r])}}return o}')
# Målt bredde: synlig etikett -> getBoundingClientRect; ellers (0 px, f.eks. skjult rute) canvas measureText med etikettens font.
MEASURE_JS = ('function pcW(l){if(!l)return 0;const r=l.getBoundingClientRect().width;if(r>0)return r;const cs=getComputedStyle(l),'
              'cv=pcW.c||(pcW.c=document.createElement("canvas")).getContext("2d");cv.font=cs.font||"11px sans-serif";return cv.measureText(l.textContent).width}')
# UxBot 11.11: verktøytips maks 240 px med bryting; går det forbi grafens høyrekant legges det til venstre for markøren;
# alltid klemt innenfor grafboksen [0, W].
TIP_JS = ('function pcTip(e){const el=e.currentTarget,t=el.querySelector(".tip"),p=el.closest(".pcp");if(!t||!p)return;'
          'const W=p.getBoundingClientRect().width,a=el.getBoundingClientRect(),P=p.getBoundingClientRect();t.style.maxWidth=Math.min(240,W)+"px";'
          't.style.left="0px";t.style.right="auto";const tw=Math.min(t.getBoundingClientRect().width||240,W),x0=a.left-P.left,'
          'cx=el.classList.contains("pcmk")?x0+a.width/2:x0;let L=cx;if(L+tw>W)L=cx-tw;L=Math.max(0,Math.min(L,W-tw));t.style.left=(L-x0)+"px"}')
LABEL_ROW = 16


def _periods_html(periods) -> str:
    from .ov_changes import periods_html
    return periods_html(periods or [])


CSS = """.pc{padding-top:8px;padding-bottom:8px}.pch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:6px}.pcbs{display:flex;gap:6px;margin-bottom:0}.pcb{height:32px;min-width:44px;padding:0 10px;border:1px solid #30363d;border-radius:6px;background:none;color:inherit;font:inherit;cursor:pointer}
.pcb[aria-pressed=true]{border-color:#58a6ff;color:#58a6ff}.pccmp{height:32px;padding:0 10px;border:1px solid #30363d;border-radius:6px;background:none;color:#cbd5e1;font:inherit;font-size:13px;cursor:pointer;white-space:nowrap}.pccmp[aria-pressed=true]{border-color:#58a6ff;color:#58a6ff;background:rgba(88,166,255,.12)}.pcp{position:relative;padding-top:16px;overflow-x:clip}.pcl{position:absolute;left:0;right:0;top:16px;bottom:0}.pcplot{position:relative;padding-top:16px}.pcplot .pcl{top:16px}.cmp-on .pcp{padding-top:0}.pcv-cmp{position:relative}.pcleg{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;margin:0 0 4px;font-size:12px;line-height:16px;color:#cbd5e1}.pcsw{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.pcsw-tk{display:inline-block;width:14px;height:0;border-top:2px solid #58a6ff}.pcsw-bm{display:inline-block;width:14px;height:0;border-top:2px dashed #94a3b8}.pcro{color:#94a3b8;font-variant-numeric:tabular-nums}.pcnocmp{font-size:13px;margin:8px 0}.pcp svg{display:block;width:100%;height:240px}.pcdot{position:absolute;z-index:3;width:6px;height:6px;margin:-3px 0 0 -3px;border-radius:50%;background:#94a3b8;box-shadow:0 0 0 1.5px #0d1117;pointer-events:none}
.pcl .hi,.pcl .lo{position:absolute;right:4px;font-size:12px;line-height:16.5px;color:#8b949e;font-variant-numeric:tabular-nums}.pcl .hi{top:2px}.pcl .lo{bottom:0}.pcl .zero{position:absolute;right:4px;transform:translateY(-50%);font-size:12px;line-height:16px;color:#8b949e;font-variant-numeric:tabular-nums;pointer-events:none}.pcxh{position:absolute;top:0;bottom:0;width:1px;background:rgba(203,213,225,.45);pointer-events:none;z-index:2}
.pcs{font-size:12px;margin:4px 0 0;line-height:16.5px;text-align:right}.pct{display:none}
.pcbd{position:absolute;top:0;bottom:0;z-index:1;outline-offset:-2px}.pcmk{position:absolute;top:-16px;bottom:0;z-index:4;width:12px;margin-left:-6px;outline-offset:-2px;pointer-events:auto;cursor:default}
.pcmk::before{content:"";position:absolute;left:6px;top:16px;bottom:0;border-left:1px solid #8b949e;pointer-events:none}
.pcmk-first::before{border-left:2px solid #6cb6ff}.pcmk-first .pcml{color:#6cb6ff;font-weight:600}
.pcmk-buy::before{border-left:2px dashed #4ade80}.pcmk-buy .pcml{color:#4ade80;font-weight:600}
.pcmk-sell::before{border-left:2px dashed #f87171}.pcmk-sell .pcml{color:#f87171;font-weight:600}.pcml{position:absolute;top:0;left:9px;height:16px;font-size:12px;line-height:16px;color:#94a3b8;white-space:nowrap}.pcmk.r .pcml{left:auto;right:9px;text-align:right}.pcml[hidden]{display:none}
.pcbd .tip,.pcmk .tip{display:none;position:absolute;top:32px;left:0;z-index:6;width:max-content;max-width:240px;white-space:pre-line;overflow-wrap:anywhere;box-sizing:border-box;font-size:13px;line-height:18px;color:#cbd5e1;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:6px 8px}.pcmk.r .tip{left:auto;right:0}
.pcbd:hover .tip,.pcbd:focus .tip,.pcmk:hover .tip,.pcmk:focus .tip{display:block}
@media(max-width:599px){.card.pc{padding:3px 10px;margin:0 0 12px}
.pch{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;height:auto;gap:6px;margin-bottom:4px}.pct{display:block;font-size:14px;margin:0}
.pcbs{margin:0;gap:4px}.pcb{min-height:44px;height:44px;min-width:44px;padding:0 10px;font-size:13px}.pccmp{min-height:44px;height:44px;padding:0 12px;font-size:13px}.pcp svg{height:150px}.pcs{font-size:12px;margin:4px 0 0;line-height:13.2px}}"""


def write_json(ticker, series, path, upd=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ticker": ticker, "source": "Yahoo Finance", "updated": upd, "close": series}, separators=(",", ":")))
