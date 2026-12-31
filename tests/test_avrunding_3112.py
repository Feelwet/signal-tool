"""Faste data: porteføljetabellen og tooltip avrunder rå prosent direkte til én desimal (ROUND_HALF_UP)."""
import math
import re
import shutil
import subprocess
import json
from decimal import Decimal

import pytest

from signaltool import graf0612 as G
from signaltool import portfolio_detail as D
from signaltool.poengformat import fmt_poeng

NAVH = "rules_version,date,nav,cash,n_open,usdnok,osebx,spx,w_ose,w_us,bench_index\n"
CASES = [
    ("-1.1516", "−1,2"),
    ("-1.15", "−1,2"),
    ("-1.05", "−1,1"),
    ("1.15", "+1,2"),
    ("0.0", "0,0"),
]


def _text(s):
    return s + "\u00a0%"


def _build(tmp_path, pct):
    # Eksakte desimalverdier i loggene; ingen dagens data og ingen nett.
    level = Decimal(100) + Decimal(pct)
    nav = str(level * 10000)
    for book, name in [
        ("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv"),
        ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv"),
        ("rules_v1", "portfolio_nav.csv"),
    ]:
        (tmp_path / name).write_text(
            NAVH
            + f"{book},{G.PF_START},1000000,1000000,0,0,0,0,0,0,100\n"
            + f"{book},2026-10-30,{nav},{nav},0,0,0,0,0,0,{level}\n"
        )
    return G.portfolio_data(tmp_path)


def _js(values):
    m = re.search(r"const (pc=v=>\{if\(v==null\).*?;)\n", G.PF_JS, re.S)
    assert m, "Fant ikke tooltip-funksjonen pc"
    node = shutil.which("node")
    if node:
        script = "const " + m.group(1) + "\nconsole.log(JSON.stringify(" + json.dumps(values) + ".map(pc)));"
        out = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True, timeout=10)
        return json.loads(out.stdout)

    expr = "const pc=v=>{if(v==null)return'–';const r=Math.sign(v)*Math.round(Math.abs(v)*10)/10;"
    assert m.group(1).startswith(expr)
    result = []
    for v in values:
        if v is None:
            result.append("–")
            continue
        x = abs(v) * 10
        r = ((v > 0) - (v < 0)) * math.floor(x + 0.5) / 10
        result.append("0,0\u00a0%" if r == 0 else _text(("+" if r > 0 else "−") + f"{abs(r):.1f}".replace(".", ",")))
    return result


@pytest.mark.parametrize("pct,expected", CASES)
def test_tabell_og_tooltip_en_direkte_avrunding(tmp_path, pct, expected):
    d = _build(tmp_path, pct)
    h = G.portfolio_html(d, "30.10 19:00")
    tab = h[h.index('<table class="pf6-t">'):]
    rows = re.findall(r"<tbody>(.*?)</tbody>", tab, re.S)[0]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", rows, re.S)
    assert len(rows) == 5  # to bøker, to indekser og signal-boka

    v = float(pct)
    want = _text(expected)
    cls = "pf6-up" if expected.startswith("+") else "pf6-dn" if expected.startswith("−") else "pf6-z"
    assert G.pct_signed(v) == (want, cls)
    direct = fmt_poeng(v)
    assert _text(("+" if v > 0 and direct != "0,0" else "") + direct) == want

    series = [d["bøker"]["hoy_risiko_v1"], d["bøker"]["kontroll_tilfeldig_v1"],
              d["indeks"], d["indeks"]["kontroll"], d["rules_v1"]]
    fall = want if v <= 0 else _text("0,0")
    for row, data in zip(rows, series):
        cells = [re.sub("<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        assert cells[2] == want, (cells, data)
        assert cells[3] == fall, (cells, data)
        assert data["siden_start_pct"] == pytest.approx(v, abs=1e-10)
        assert data["storste_fall_pct"] == pytest.approx(min(v, 0.0), abs=1e-10)

    assert _js([v, min(v, 0.0), None]) == [want, fall, "–"]


def test_faktisk_indeksverdi_fra_3112(tmp_path):
    d = _build(tmp_path, "0.0")
    p = tmp_path / "portfolio_hoy_risiko_v1_nav.csv"
    p.write_text(NAVH
                 + f"hoy_risiko_v1,{G.PF_START},1000000,1000000,0,0,0,0,0,0,100\n"
                 + "hoy_risiko_v1,2026-12-30,1000000,1000000,0,0,0,0,0,0,98.8484\n")
    # Bare en ekstra dag i samme datamengde: flytt de andre bøkene til samme sluttdato.
    for name in ["portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"]:
        q = tmp_path / name
        q.write_text(q.read_text().replace("2026-10-30", "2026-12-30"))
    d = G.portfolio_data(tmp_path)
    h = G.portfolio_html(d, "31.12 00:00")
    rows = re.findall(r'<tr class="pf6-ix"[^>]*>(.*?)</tr>', h, re.S)
    assert "−1,2\u00a0%" in re.sub("<[^>]+>", "", rows[0])
    assert "−1,1\u00a0%" not in re.sub("<[^>]+>", "", rows[0])


@pytest.mark.parametrize("pct,expected", CASES)
def test_detaljsiden_samme_tekst_som_tabellen(tmp_path, pct, expected):
    d = _build(tmp_path, pct)
    h = G.portfolio_html(d, "30.10 19:00")
    tab = h[h.index('<table class="pf6-t">'):]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", re.findall(r"<tbody>(.*?)</tbody>", tab, re.S)[0], re.S)
    cells = [re.sub("<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", rows[0], re.S)]
    want = _text(expected)
    assert cells[2] == want
    detail, cls = D.signed(d["bøker"]["hoy_risiko_v1"]["siden_start_pct"])
    assert detail == cells[2] == want
    assert cls == ("up" if expected.startswith("+") else "down" if expected.startswith("−") else "")
    fall = d["bøker"]["hoy_risiko_v1"]["storste_fall_pct"]
    assert D.signed(fall)[0] == cells[3]
