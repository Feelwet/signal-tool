"""Faste testdata (30.12 r3): felles poengvisning og sortering på råverdi."""
import csv
import re
import shutil

import pytest

from signaltool import since, site
from signaltool import utenfor_topp60 as U60
from signaltool.poengformat import fmt_poeng


def _exits(tmp_path, scores):
    p = tmp_path / "list_exits.csv"
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "ticker", "code", "old_score", "new_score"])
        for t, v in scores:
            w.writerow(["2026-12-23", t, "out_of_top60", "3.0", str(v)])
    return p


@pytest.mark.parametrize("value,expected", [
    (1.44, "1,4"), (1.45, "1,5"), (1.25, "1,3"), (1.4499, "1,4"),
    (2, "2,0"), (0, "0,0"), (-1.44, "−1,4"), (-0.01, "0,0"),
])
def test_rounding_rule(value, expected):
    assert fmt_poeng(value) == expected


@pytest.mark.parametrize("value", [1.5, 1.54, 1.55, 1.849, 2.25, 3.96])
def test_same_ticker_identical_in_list_and_section(tmp_path, value):
    row = site.ticker_row({"ticker": "FAST.OL", "name": "Fast AS", "points": {}, "score": value, "stats": {}})
    sec = U60.section_html(listed=[], ref_date="2026-12-30", page_tickers={"FAST.OL"},
                           slug_fn=lambda t: "fast_ol", name_fn=lambda t: "Fast AS",
                           exits_path=_exits(tmp_path, [("FAST.OL", value)]))
    shown = re.search(r'<span class="sv">(.*?)</span>', row).group(1)
    assert shown == re.search(r'<span class="o60-sc">(.*?)</span>', sec).group(1) == fmt_poeng(value)
    assert re.fullmatch(r"\d+,\d", shown)
    assert f"Poeng {shown} ved uttak" in sec
    assert f'data-score-raw="{float(value)}"' in row


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="ingen headless Chrome")
def test_sorting_uses_raw_values_when_display_is_equal(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    vals = [("LOW.OL", 1.81), ("HIGH.OL", 1.84), ("MID.OL", 1.83)]
    rows = "".join(site.ticker_row({"ticker": t, "name": "Fast AS", "points": {}, "score": v, "stats": {}}) for t, v in vals)
    assert re.findall(r'<span class="sv">(.*?)</span>', rows) == ["1,8", "1,8", "1,8"]
    html = ('<!doctype html><html><body><div id="tf-table"><table class="n6t">' + site.TICKER_HEAD
            + "<tbody>" + rows + "</tbody></table></div>" + since.JS + "</body></html>")

    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        try:
            pg = b.new_page()
            pg.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html))
            pg.goto("http://localhost/tickere.html?sort=dato_desc")
            got = pg.evaluate("""()=>[...document.querySelectorAll('#tf-table tr.rowlink')].map(r=>r.dataset.t)""")
            # Fjern datoene slik at tie-break etter poeng avgjør hele rekkefølgen.
            pg.evaluate("""()=>{document.querySelectorAll('#tf-table td.since-c').forEach(c=>c.dataset.sort='');
                document.querySelector('#tf-table th.since-h').click();}""")
            raw_order = pg.evaluate("""()=>[...document.querySelectorAll('#tf-table tr.rowlink')].map(r=>r.dataset.t)""")
            raw = pg.evaluate("""()=>Object.fromEntries([...document.querySelectorAll('#tf-table tr.rowlink')].map(r=>[r.dataset.t,r.querySelector('.score').getAttribute('data-score-raw')]))""")
        finally:
            b.close()
    assert got == raw_order == ["HIGH.OL", "MID.OL", "LOW.OL"]
    assert raw == {"LOW.OL": "1.81", "HIGH.OL": "1.84", "MID.OL": "1.83"}

    sec = U60.section_html(listed=[], ref_date="2026-12-30", page_tickers=set(), slug_fn=lambda t: t.lower(),
                           name_fn=lambda t: "Fast AS", exits_path=_exits(tmp_path, vals))
    assert re.findall(r'<div class="o60-row" data-t="([^"]+)"', sec) == ["HIGH.OL", "MID.OL", "LOW.OL"]
    assert re.findall(r'<span class="o60-sc">(.*?)</span>', sec) == ["1,8", "1,8", "1,8"]
