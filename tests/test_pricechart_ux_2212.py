"""UxBot 22.12 — oppgradert kursgraf på tickersiden:
1. Ren høyre Y-akse i egen marg (60 px PC / 50 px mobil), valuta i aksehodet, 5/4 jevne nivåer, siste-kurs-pille, X-akse under.
2. Kompakt verktøylinje med 50d snitt-, Papirhandler- og Sammenlign-brytere + inline-legend (viser kun aktive lag).
3. Triangelmarkører (▲ under kurven for kjøp, ▼ over kurven for salg) med klynging (×2/×3) innenfor 14 px og popover (maks 260 px),
   uten vertikale stiplede porteføljelinjer eller flytende min/maks-tall oppå grafen.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from signaltool import pricechart as PC


def _series(n: int = 80, start_px: float = 12.0, step: float = 0.08):
    d = date(2026, 8, 3)
    out = []
    for i in range(n):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), round(start_px + i * step, 2)))
        d += timedelta(days=1)
    return out


def test_right_y_axis_last_price_pill_currency_and_x_axis():
    ser = _series(80, 11.80, 0.075)
    bm = _series(80, 1400.0, 2.5)
    h = PC.html("DFENS.OL", ser, None, ser[-1][0], None, bench=("OSEBX", bm), currency="NOK")

    # Ingen gamle flytende min/maks-tall oppå grafen
    assert 'class="hi"' not in h and 'class="lo"' not in h

    # Egen høyre Y-akse med valuta, siste-kurs-pille og jevne nivåer (5 PC / 4 mobil)
    assert '<span class="pcy-cur">NOK</span>' in h
    assert '<span class="pcy-last"' in h
    assert PC._fmt_price(ser[-1][1], pill=True) in h

    pane_px = re.search(r'<div class="pcp" data-p="6M"[^>]*>.*?<div class="pcv pcv-px">(.*?)</div><div class="pcv pcv-cmp"', h, re.S)
    assert pane_px
    px_html = pane_px.group(1)
    assert 4 <= len(re.findall(r'class="pcy-tk pcy-d"', px_html)) <= 5
    assert 3 <= len(re.findall(r'class="pcy-tk pcy-m"', px_html)) <= 4
    assert len(re.findall(r'class="pcg pcg-d"', px_html)) == 5
    assert len(re.findall(r'class="pcg pcg-m"', px_html)) == 4

    # X-akse under grafen: 5 datoer på PC, 4 på mobil
    assert len(re.findall(r'class="pcx-tk pcx-d', px_html)) == 5
    assert len(re.findall(r'class="pcx-tk pcx-m', px_html)) == 4

    # Indeks-sammenligning har %-akse, stiplet 0 %-linje og %-pille med ekte minustegn ved negativ utvikling
    neg_ser = _series(60, 100.0, -0.4)
    neg_bm = _series(60, 1000.0, 1.0)
    h_neg = PC.html("DFENS.OL", neg_ser, None, neg_ser[-1][0], None, bench=("OSEBX", neg_bm), currency="NOK")
    assert '<span class="pcy-cur">%</span>' in h_neg
    assert 'class="pczero"' in h_neg
    cmp_m = re.search(r'<div class="pcv pcv-cmp" hidden>(.*?)</div></div>', h_neg, re.S)
    assert cmp_m
    assert "−" in cmp_m.group(1)  # ekte minustegn U+2212 i %-akse og siste-%-pille

    # CSS-krav for marger, skillelinje, hjelpelinjer og blå siste-kurs-pille
    css = PC.CSS
    assert "grid-template-columns:minmax(0,1fr) 60px" in css
    assert "grid-template-columns:minmax(0,1fr) 50px" in css
    assert "grid-template-rows:240px 22px" in css
    assert "border-left:1px solid rgba(148,163,184,.12)" in css
    assert "background:#2563eb;color:#fff" in css
    assert "stroke=\"rgba(148,163,184,0.08)\"" in h


def test_toolbar_toggles_and_inline_legend():
    ser = _series(60, 100.0, 0.5)
    bm = _series(60, 1000.0, 2.0)
    periods = [{"inn": ser[10][0], "ut": None, "tip": "På lista nå", "lead": "Inn · på lista nå", "why": ""}]
    markers = [
        {"kind": "Kjøp", "date": ser[15][0], "book": "Høy risiko", "reason": "Høy risiko: Kjøpt · Grunn"},
        {"kind": "Salg", "date": ser[40][0], "book": "Høy risiko", "reason": "Høy risiko: Solgt · Grunn"},
    ]

    # Med papirhandler og indeks
    h = PC.html("DFENS.OL", ser, None, ser[-1][0], periods, paper_markers=markers, bench=("OSEBX", bm), currency="NOK")
    assert 'class="pctog pctog-sma" aria-pressed="true"' in h and "50d snitt" in h
    assert 'class="pctog pctog-pb" aria-pressed="true"' in h and "Papirhandler" in h
    assert 'class="pccmp" aria-pressed="false"' in h and "Sammenlign med OSEBX" in h
    assert 'title="Kun i kursmodus"' in h  # JS deaktiverer 50d snitt i indeks-modus

    # Inline-legend med aktive lag
    assert 'class="pcileg"' in h
    assert ">Kurs<" in h and ">50d snitt<" in h and ">På lista<" in h and ">Kjøp<" in h and ">Salg<" in h and ">OSEBX<" in h

    # Uten papirhandler: Papirhandler-bryteren og Kjøp/Salg i legend skal være skjult (ikke rendret)
    h_nopb = PC.html("NVDA", ser, None, ser[-1][0], None, paper_markers=[], bench=("S&P 500", bm), currency="USD")
    assert 'class="pctog pctog-pb"' not in h_nopb
    assert "Papirhandler" not in h_nopb
    assert "pcil-buy" not in h_nopb and "pcil-sell" not in h_nopb and "pcil-band" not in h_nopb
    assert "pctog-sma" in h_nopb


def test_triangle_markers_clustering_and_no_vertical_portfolio_lines():
    ser = _series(80, 15.0, 0.05)
    # 2 kjøp på samme dato + 1 kjøp dagen etter (innenfor 14 px) -> skal klynges til ×3
    # 1 salg på SAMME dato som kjøpene -> skal IKKE klynges med kjøpene (egen ▼ over kurven)
    # 1 frittstående kjøp langt unna -> egen ▲ uten ×-teller
    d_same = ser[30][0]
    d_near = ser[31][0]
    d_far = ser[65][0]
    markers = [
        {"kind": "Kjøp", "date": d_same, "book": "Høy risiko", "reason": "Høy risiko: Kjøpt · Topp 10"},
        {"kind": "Kjøp", "date": d_same, "book": "Signal-bok", "reason": "Signal-bok: Kjøpt · Utbrudd"},
        {"kind": "Kjøp", "date": d_near, "book": "Kontroll", "reason": "Kontroll: Kjøpt · Trukket"},
        {"kind": "Salg", "date": d_same, "book": "Høy risiko", "reason": "Høy risiko: Solgt · Stop-loss"},
        {"kind": "Kjøp", "date": d_far, "book": "Signal-bok", "reason": "Signal-bok: Kjøpt · Nytt signal"},
    ]

    h = PC.html("DFENS.OL", ser, None, ser[-1][0], None, paper_markers=markers, currency="NOK")
    pane = re.search(r'<div class="pcp" data-p="6M"[^>]*>(.*?)<div class="pcp" data-p="1Å"', h, re.S)
    assert pane
    p_html = pane.group(1)

    # Ingen vertikale grønne/røde stiplede linjer eller gamle pcmk-etiketter
    assert "pcmk" not in h
    assert "border-left:2px dashed" not in PC.CSS

    # Klynging: 2 kjøp-klynger (×3 og ×1) og 1 salg-klynge (×1)
    buys = re.findall(r'class="pcpb pcpb-buy[^"]*" data-k="Kjøp" data-n="(\d+)"', p_html)
    sells = re.findall(r'class="pcpb pcpb-sell[^"]*" data-k="Salg" data-n="(\d+)"', p_html)
    assert buys == ["3", "1"]
    assert sells == ["1"]
    assert '<span class="pcpb-cnt">×3</span>' in p_html

    # Grønn ▲ under kurven (#22c55e) og rød ▼ over kurven (#ef4444), begge med mørk 1,5 px kant (#0d1117)
    assert 'fill="#22c55e" stroke="#0d1117" stroke-width="1.5"' in p_html
    assert 'fill="#ef4444" stroke="#0d1117" stroke-width="1.5"' in p_html

    # Popover inneholder alle 3 kjøpshandlene på hver sin linje i klyngen
    assert p_html.count('class="pcpb-row"') == 5
    assert "Høy risiko: Kjøpt · Topp 10" in p_html
    assert "Signal-bok: Kjøpt · Utbrudd" in p_html
    assert "Kontroll: Kjøpt · Trukket" in p_html
    assert "Høy risiko: Solgt · Stop-loss" in p_html

    # Kjøp (▲) er plassert under salg (▼) på samme dato (større top-% enn salg)
    m_buy = re.search(r'class="pcpb pcpb-buy[^"]*" data-k="Kjøp" data-n="3"[^>]*style="left:([\d.]+)%;top:([\d.]+)%"', p_html)
    m_sell = re.search(r'class="pcpb pcpb-sell[^"]*" data-k="Salg" data-n="1"[^>]*style="left:([\d.]+)%;top:([\d.]+)%"', p_html)
    assert m_buy and m_sell
    assert float(m_buy.group(2)) > float(m_sell.group(2))
