"""UxBot 22.12 — oppgradert kursgraf på tickersiden:
1. Ren høyre Y-akse i egen marg (60 px PC / 50 px mobil), valuta i aksehodet, 5/4 jevne nivåer, siste-kurs-pille, X-akse under.
2. Kompakt verktøylinje med Indikatorer-, Papirhandler- og Sammenlign-brytere + inline-legend (viser kun aktive lag).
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

    # X-akse under grafen: adaptiv (UxBot 22.12), 6-9 merker på PC og høyst 5 på mobil
    assert 6 <= len(re.findall(r'class="pcx-tk pcx-d', px_html)) <= 9
    assert 3 <= len(re.findall(r'class="pcx-tk pcx-m', px_html)) <= 5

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
    assert "grid-template-rows:var(--ph) var(--xh)" in css and ".pc{--ph:360px;--sh:84px;--xh:22px" in css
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
    assert 'class="pctog pctog-ind"' in h and ">Indikatorer</span>" in h and "pctog-sma" not in h
    assert 'class="pctog pctog-pb" aria-pressed="true"' in h and "Papirhandler" in h
    assert 'class="pccmp" aria-pressed="false"' in h and "Sammenlign med OSEBX" in h
    assert '"Kun i kursmodus"' in h  # JS deaktiverer D/U/M i indeks-modus

    # Inline-legend med aktive lag
    assert 'class="pcileg"' in h
    assert ">Kurs<" in h and ">50d snitt<" not in h and ">På lista<" in h and ">Kjøp<" in h and ">Salg<" in h and ">OSEBX<" in h

    # Uten papirhandler: Papirhandler-bryteren og Kjøp/Salg i legend skal være skjult (ikke rendret)
    h_nopb = PC.html("NVDA", ser, None, ser[-1][0], None, paper_markers=[], bench=("S&P 500", bm), currency="USD")
    assert 'class="pctog pctog-pb"' not in h_nopb
    assert "Papirhandler" not in h_nopb
    assert "pcil-buy" not in h_nopb and "pcil-sell" not in h_nopb and "pcil-band" not in h_nopb
    assert "pctog-ind" in h_nopb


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


def test_weekend_fre_to_man_stays_solid_blue_without_gap_icon():
    """(a) Vanlig helg fre → man skal aldri gi stiplet kurslinje eller (i)-ikon."""
    # 10 sammenhengende hverdager over 2 vanlige helger (ingen helligdager i aug 2026)
    ser = _series(15, 100.0, 1.0)
    h = PC.html("DFENS.OL", ser, None, ser[-1][0], None, currency="NOK")
    assert 'class="pcpx"' in h
    assert 'class="pcpx-gap"' not in h
    assert 'class="pcgap-i' not in h


def test_weekday_holiday_oslo_and_us_dashed_blue_and_info_popover():
    """(b) Hverdags-helligdag på .OL og US -> blå stiplet linje (stroke-dasharray="4 4") + (i)-ikon med helligdagsnavn + periode."""
    # Oslo Børs: påske 2026 (Skjærtorsdag 02.04, Langfredag 03.04, 2. påskedag 06.04)
    oslo_ser = [
        ("2026-03-30", 10.0), ("2026-03-31", 10.5), ("2026-04-01", 11.0),
        # 02.04 (tor), 03.04 (fre), 06.04 (man) mangler (påske)
        ("2026-04-07", 11.4), ("2026-04-08", 11.8), ("2026-04-09", 12.0),
    ]
    h_ol = PC.html("DFENS.OL", oslo_ser, None, "2026-04-09", None, currency="NOK")
    assert 'class="pcpx-gap"' in h_ol
    assert 'stroke="#58a6ff" stroke-width="1.8" stroke-dasharray="4 4"' in h_ol
    assert 'class="pcgap-i' in h_ol and '<span class="pcgap-dot" aria-hidden="true">i</span>' in h_ol
    assert "Oslo Børs stengt — Påske" in h_ol
    assert "02.04–06.04.2026" in h_ol

    # USA (NYSE/Nasdaq): Thanksgiving torsdag 26.11.2026
    us_ser = [
        ("2026-11-23", 120.0), ("2026-11-24", 122.0), ("2026-11-25", 123.0),
        # 26.11.2026 (tor) mangler (Thanksgiving)
        ("2026-11-27", 125.0), ("2026-11-30", 126.0),
    ]
    h_us = PC.html("NVDA", us_ser, None, "2026-11-30", None, currency="USD")
    assert 'class="pcpx-gap"' in h_us
    assert 'stroke="#58a6ff" stroke-width="1.8" stroke-dasharray="4 4"' in h_us
    assert "NYSE/Nasdaq stengt — Thanksgiving" in h_us
    assert "26.11.2026" in h_us
    # Mobil trykkflate >= 44 px og synlig 18 px sirkel i CSS
    assert ".pcgap-i{width:44px;height:44px;margin:-22px 0 0 -22px}" in PC.CSS
    assert "width:18px;height:18px;border-radius:50%" in PC.CSS


def test_unknown_weekday_gap_and_other_exchange_uses_neutral_fallback():
    """(c) Ukjent hverdags-gap på .OL/US eller annen børs uten kalender -> AnalBots bindende nøytrale fallback."""
    # Vanlig onsdag 19.08.2026 mangler for .OL (ingen helligdag) -> aldri gjettet helligdag
    ol_unknown = [
        ("2026-08-17", 50.0), ("2026-08-18", 51.0),
        # 19.08.2026 (ons) mangler
        ("2026-08-20", 52.0), ("2026-08-21", 53.0),
    ]
    h_u = PC.html("DFENS.OL", ol_unknown, None, "2026-08-21", None, currency="NOK")
    assert 'class="pcpx-gap"' in h_u
    assert "Ingen handel / kursdata mangler" in h_u
    assert "19.08.2026" in h_u
    assert "Oslo Børs stengt" not in h_u

    # Annen børs (.L / London) på Thanksgiving eller 17. mai -> ingen kalender -> nøytral fallback
    uk_gap = [
        ("2026-11-24", 10.0), ("2026-11-25", 10.2),
        # 26.11 mangler
        ("2026-11-27", 10.5),
    ]
    h_uk = PC.html("BA.L", uk_gap, None, "2026-11-27", None, currency="GBp")
    assert 'class="pcpx-gap"' in h_uk
    assert "Ingen handel / kursdata mangler" in h_uk
    assert "26.11.2026" in h_uk
    assert "Thanksgiving" not in h_uk
