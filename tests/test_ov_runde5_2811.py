"""Oversikt-runde 5 (UxBot 20:49): Hovedsignal egen rad ved 390 uten ellipse; ⚠ i .ill minst 12 px."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from signaltool import overview as OV
from signaltool import since as SN
from signaltool import verdikjeder as VK

from tests.test_ov_runde4_2811 import (
    CARD_JS,
    M_JS,
    OVERLAP_JS,
    _chrome,
    _inline,
    _launch,
    _six_snap,
    _stub_days,
    _tk,
    _verden_block,
    r4_snap,
)

SHOTS = Path("/workspace/oversikt-investor-2811/r5-shots")

# Lange Hovedsignal-titler som ble kappet live (TTWO, EQVA, TSM).
_PTS = {
    "TSM": {"pead": 2.0},
    "NVDA": {"theme_attention": 1.5},
    "MU": {"unusual_volume": 1.2},
    "NOD.OL": {"ose_contracts": 1.5},
    "EQNR.OL": {"unusual_volume": 1.1},
    "ASML": {"pead": 1.8},
    "TTWO": {"pead": 2.2},
    "EQVA.OL": {"ose_contracts": 1.7},
}


def _r5_snap():
    snap = _six_snap()
    snap["tickers"].extend([
        _tk("TTWO", "Take-Two Interactive", 2.8, "Lav"),
        _tk("EQVA.OL", "Eqva", 2.5, "Middels"),
    ])
    # TSM har «Risiko: ikke vurdert» live; behold AnalBots tekst, men gi TSM et kjent nivå i fiksturen
    # pluss de lange titlene. «ikke vurdert» eies av AnalBot og endres ikke her.
    for e in snap["tickers"]:
        e["points"] = dict(_PTS.get(e["ticker"], {"theme_attention": 1.0}))
    return snap


def _pages_r5(snap=None):
    """Oversikt, Trender, Tickere og Sektorer med ekte full_css, inkl. ⚠ i .ill på Tickere."""
    from signaltool import sectors as SEC
    from signaltool import site as S
    from signaltool import site_risk as RK
    from signaltool import trender as TR
    from tests.test_layout_390_1111 import _e
    snap = snap or _r5_snap()
    ov = _inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap))
    tr = _inline(S.page("Trender", TR.html(snap=snap), 0, snap))
    rows = "".join(
        S.ticker_row(_e(t, n, ret=ret))
        for t, n, ret in (
            ("TSM", "TSMC", None),
            ("NOD.OL", "Nordic Semiconductor", None),
            ("EQNR.OL", "Equinor ASA",
             {"r": 0.138, "ex": 0.152, "bench": "OSEBX", "last": "2026-11-10", "illiquid": True}),
        )
    )
    tk = _inline(S.page("Tickere", '<h1>Tickere</h1><div id="tf-table">' + RK.status() + '<div class="card"><div class="tw"><table>'
                        + S.TICKER_HEAD + rows + "</table></div></div></div>", 0, snap))
    sec = _inline(S.page("Sektorer", SEC.index_html({"asof": "2026-11-28", "data": {}}), 0, snap))
    return {"oversikt": ov, "trender": tr, "tickere": tk, "sektorer": sec}


def _ctx(browser, w, h, mobile=False):
    """Ekte vindu: window-size + viewport like store (390×844 / 1280×800)."""
    kw = {"viewport": {"width": w, "height": h}}
    if mobile:
        kw.update(is_mobile=True, has_touch=True)
    return browser.new_context(**kw)


def _launch_win(p, w, h):
    args = [f"--window-size={w},{h}", "--no-sandbox"]
    ch = "chrome" if shutil.which("google-chrome") else None
    return p.chromium.launch(channel=ch, args=args)


HS_JS = """() => {
  const vis = e => {
    if (!e) return false;
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return false;
    const b = e.getBoundingClientRect();
    return b.width > 0 && b.height > 0;
  };
  const rows = [...document.querySelectorAll('.ov-ct tbody tr')].filter(r => !r.hidden && vis(r));
  return rows.map(r => {
    const sgn = r.querySelector('.sgn');
    const sgs = r.querySelector('.sgs');
    const rk = r.querySelector('td.rkc .rk, td.rkc');
    const fl = r.querySelector('td.fl');
    const sgt = r.querySelector('td.sgt');
    const box = e => {
      if (!vis(e)) return null;
      const b = e.getBoundingClientRect();
      return {t:+b.top.toFixed(1), bot:+b.bottom.toFixed(1), l:+b.left.toFixed(1), r:+b.right.toFixed(1),
              w:+b.width.toFixed(1), h:+b.height.toFixed(1)};
    };
    const cs = sgn ? getComputedStyle(sgn) : null;
    const lh = cs ? parseFloat(cs.lineHeight) : null;
    const rb = (() => {
      if (!sgn) return null;
      const rg = document.createRange(); rg.selectNodeContents(sgn);
      return rg.getBoundingClientRect();
    })();
    const lines = (rb && lh) ? +(rb.height / lh).toFixed(2) : null;
    const trunc = !!(sgn && (sgn.scrollWidth > sgn.clientWidth + 1 || sgn.scrollHeight > sgn.clientHeight + 1));
    const gapRkFl = (vis(rk) && vis(fl))
      ? +(fl.getBoundingClientRect().left - rk.getBoundingClientRect().right).toFixed(1) : null;
    const gapTitleStatus = (vis(sgn) && vis(sgs) && Math.abs(sgn.getBoundingClientRect().top - sgs.getBoundingClientRect().top) < lh * 0.6)
      ? +(sgs.getBoundingClientRect().left - sgn.getBoundingClientRect().right).toFixed(1) : null;
    const sameRow = gapTitleStatus !== null;
    return {
      tk: (r.querySelector('.tn .tk') || {}).textContent,
      title: sgn ? sgn.textContent : null,
      status: sgs ? sgs.textContent.trim() : null,
      overflow: cs ? cs.textOverflow : null,
      whiteSpace: cs ? cs.whiteSpace : null,
      fontSize: cs ? +parseFloat(cs.fontSize).toFixed(2) : null,
      lineHeight: lh,
      lines, trunc,
      scrollW: sgn ? sgn.scrollWidth : null,
      clientW: sgn ? sgn.clientWidth : null,
      sgn: box(sgn), sgs: box(sgs), sgt: box(sgt), rk: box(rk), fl: box(fl),
      gapRkFl, gapTitleStatus, sameRow,
      cardH: +r.getBoundingClientRect().height.toFixed(1),
    };
  });
}"""


ILL_JS = """() => {
  const vis = e => {
    if (!e) return false;
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return false;
    const b = e.getBoundingClientRect();
    return b.width > 0 && b.height > 0;
  };
  const ill = [...document.querySelectorAll('.ill')].filter(vis).map(e => {
    const cs = getComputedStyle(e), b = e.getBoundingClientRect();
    return {text: e.textContent.trim(), fontSize: +parseFloat(cs.fontSize).toFixed(2),
            w:+b.width.toFixed(1), h:+b.height.toFixed(1)};
  });
  return {ill};
}"""


def test_css_r5_hovedsignal_own_row_no_ellipsis_ill_12():
    """Låser UxBot 20:49: Hovedsignal egen rad uten ellipse ved 390; .ill minst 12 px."""
    parts = OV.CSS.split("@media(max-width:699px){")
    mob = parts[-1]  # siste 390-blokk (kandidatkortene)
    assert '"rk fl . ."' in mob
    assert '"sg sg sg sg"' in mob
    assert '"rk fl sg sg"' not in mob
    assert ".ov-ct .sgn{display:inline;font-size:13px;line-height:18px" in mob
    assert "white-space:normal;overflow:visible;text-overflow:clip" in mob
    assert ".ov-ct .sgn{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}" not in OV.CSS
    assert ".ov-ct td.sgt{display:block;width:100%" in mob
    assert ".ov-ct .sgs{display:inline-flex;vertical-align:baseline;margin-left:8px}" in mob
    # skrivebord (r4c / investor): navn 15/20 uendret
    assert ".ov-ct .sgn{display:block;font-size:15px;line-height:20px;white-space:normal}" in OV.CSS
    assert ".ill{font-size:12px;line-height:16px}" in SN.CSS
    assert ".ill{font-size:.8em}" not in SN.CSS
    # score og kurs fortsatt egne rader; dato-skjuling uendret
    assert '"sc sc sc sc"' in mob and '"rt rt rt rt"' in mob
    assert "td.dg:not(:has(.dgl)){display:none}" in mob
    assert '"sc sc sc rt rt"' not in mob


@pytest.mark.skip(reason="Erstattet av UxBot 21.12 forside-spec (test_ux_redesign_2112.py)")
def test_hovedsignal_no_ellipsis_all_visible_cards_390_and_r4c_1280(tmp_path, monkeypatch):
    """Playwright i ekte vindu 390×844 og 1280×800: ingen Hovedsignal-ellipse; r4c holder ved 1280."""
    pw = pytest.importorskip("playwright.sync_api")
    from signaltool import site as S
    _stub_days(monkeypatch)
    snap = _r5_snap()
    SHOTS.mkdir(parents=True, exist_ok=True)
    pages = _pages_r5(snap)
    files = {}
    for k, h in pages.items():
        f = tmp_path / f"{k}.html"
        f.write_text(h)
        files[k] = f
    # Oversikt med og uten kjede, for +44
    with_link = tmp_path / "ov-with.html"
    with_link.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))
    monkeypatch.setattr(VK, "approved", lambda chain="halvledere", base=None: False)
    without = tmp_path / "ov-without.html"
    without.write_text(_inline(S.page("Oversikt", S.overview_html(snap) + _verden_block(), 0, snap)))

    measures = {}
    with pw.sync_playwright() as p:
        # --- 390×844 ---
        b = _launch_win(p, 390, 844)
        ctx = _ctx(b, 390, 844, mobile=True)
        # utvid «Vis alle» slik at alle kort i tabellen er synlige
        pg = ctx.new_page()
        pg.goto(with_link.as_uri())
        more = pg.locator(".ov-more")
        if more.count() and more.first.is_visible():
            more.first.click()
            pg.wait_for_timeout(200)
        hs = pg.evaluate(HS_JS)
        ov390 = pg.evaluate(M_JS)
        overlap390 = pg.evaluate(OVERLAP_JS)
        cards390 = pg.evaluate(CARD_JS)
        press390 = pg.evaluate("""() => { const bx = s => { const e = [...document.querySelectorAll(s)].find(x => x.getBoundingClientRect().height); if (!e) return null; const b = e.getBoundingClientRect(); return {w: +b.width.toFixed(1), h: +b.height.toFixed(1)}; };
            return {ak: bx('a.ov-ak'), kj: bx('a.ov-kj'), tv: bx('a.tv'), alle: bx('a.ov-all'), visalle: bx('.vn-more > summary'), vnl: bx('a.vn-l')}; }""")
        pg.screenshot(path=str(SHOTS / "oversikt_390.png"))
        pg.locator("#kandidater").screenshot(path=str(SHOTS / "kandidater_390.png"))
        pg.close()

        pg = ctx.new_page()
        pg.goto(without.as_uri())
        more = pg.locator(".ov-more")
        if more.count() and more.first.is_visible():
            more.first.click()
            pg.wait_for_timeout(200)
        cards390_wo = pg.evaluate(CARD_JS)
        pg.close()

        fonts390 = {}
        ill390 = None
        for k, f in files.items():
            pg = ctx.new_page()
            pg.goto(f.as_uri())
            fonts390[k] = pg.evaluate(M_JS)
            if k == "tickere":
                ill390 = pg.evaluate(ILL_JS)
                pg.screenshot(path=str(SHOTS / "tickere_390.png"))
            pg.close()
        ctx.close()
        b.close()

        # --- 1280×800 ---
        b = _launch_win(p, 1280, 800)
        ctx = _ctx(b, 1280, 800, mobile=False)
        pg = ctx.new_page()
        pg.goto(with_link.as_uri())
        hs1280 = pg.evaluate(HS_JS)
        ov1280 = pg.evaluate(M_JS)
        overlap1280 = pg.evaluate(OVERLAP_JS)
        cards1280 = pg.evaluate(CARD_JS)
        press1280 = pg.evaluate("""() => { const bx = s => { const e = [...document.querySelectorAll(s)].find(x => x.getBoundingClientRect().height); if (!e) return null; const b = e.getBoundingClientRect(); return {w: +b.width.toFixed(1), h: +b.height.toFixed(1)}; };
            return {ak: bx('a.ov-ak'), kj: bx('a.ov-kj'), tv: bx('a.tv'), alle: bx('a.ov-all'), visalle: bx('.vn-more > summary'), vnl: bx('a.vn-l')}; }""")
        pg.screenshot(path=str(SHOTS / "oversikt_1280.png"))
        pg.locator("#kandidater").screenshot(path=str(SHOTS / "kandidater_1280.png"))
        pg.close()
        fonts1280 = {}
        for k, f in files.items():
            pg = ctx.new_page()
            pg.goto(f.as_uri())
            fonts1280[k] = pg.evaluate(M_JS)
            if k == "tickere":
                pg.screenshot(path=str(SHOTS / "tickere_1280.png"))
            pg.close()
        ctx.close()
        b.close()

    measures = {
        "hs390": hs, "hs1280": hs1280,
        "fonts390": fonts390, "fonts1280": fonts1280,
        "ov390": ov390, "ov1280": ov1280,
        "overlap390": overlap390, "overlap1280": overlap1280,
        "cards390": cards390, "cards390_wo": cards390_wo, "cards1280": cards1280,
        "press390": press390, "press1280": press1280,
        "ill390": ill390,
    }
    (SHOTS / "measures-r5.json").write_text(json.dumps(measures, indent=2, ensure_ascii=False))

    # 6. Ingen Hovedsignal-tittel har ellipse / avkuttet tekst ved 390, alle synlige kort
    assert hs, "ingen synlige kort"
    for c in hs:
        if not c["title"] or c["title"] == "–":
            continue
        assert c["overflow"] != "ellipsis", c
        assert c["trunc"] is False, c
        assert c["whiteSpace"] != "nowrap" or c["overflow"] == "clip", c
        assert c["fontSize"] == pytest.approx(13, abs=0.1), c
        assert c["lineHeight"] == pytest.approx(18, abs=0.1), c
        assert c["lines"] is not None and c["lines"] <= 2.05, c
        # egen rad under risiko, hele bredden
        assert c["sgt"] is not None
        if c["rk"] or c["fl"]:
            top = max(x["bot"] for x in (c["rk"], c["fl"]) if x)
            assert c["sgt"]["t"] >= top - 0.5, c
        # risiko-rad: minst 8 px mellom pille og «ikke sjekket»/flagg
        if c["gapRkFl"] is not None:
            assert c["gapRkFl"] >= 8 - 0.5, c
        # status på samme rad bare når minst 8 px luft
        if c["sameRow"] and c["gapTitleStatus"] is not None:
            assert c["gapTitleStatus"] >= 8 - 0.5, c

    # 5. Kort med kjede høyst 44 px høyere enn samme kort uten
    wl = {r["tk"]: r for r in cards390}
    wo = {r["tk"]: r for r in cards390_wo}
    for sym in ("TSM", "NVDA", "MU", "NOD.OL"):
        if sym in wl and sym in wo and wl[sym]["kj"]:
            assert wl[sym]["h"] - wo[sym]["h"] <= 44.01, (sym, wl[sym]["h"], wo[sym]["h"])

    # dato egen rad, score og Kurs 5d/20d på hver sin linje (390)
    for r in cards390:
        if r["dg"] is not None and r["ak"] is not None:
            assert r["dg"]["t"] >= r["ak"]["t"] + 20 - 0.5, r
        if r["sc"] and r["rt"]:
            assert r["sc"]["bot"] <= r["rt"]["t"] + 0.5, r

    # trykkflater 44, hscroll 0, minLeft 16 ved 390
    assert ov390["hscroll"] == 0, ov390
    assert ov390["minLeft"] is not None and ov390["minLeft"] >= 15.5, ov390
    for k, pr in press390.items():
        assert pr is not None and pr["h"] >= 44 - 0.5, (k, pr)
    assert press390["tv"]["w"] >= 43.5

    # 7. ⚠ i .ill minst 12; ingen synlig font under 12 på de fire sidene ved 390
    assert ill390 and ill390["ill"], ill390
    for it in ill390["ill"]:
        assert it["fontSize"] >= 11.95, it
    for k in ("oversikt", "trender", "tickere", "sektorer"):
        assert fonts390[k]["hscroll"] == 0, (k, fonts390[k]["hscroll"])
        assert fonts390[k]["small"] == [], (k, fonts390[k]["small"])
        assert fonts390[k]["minLeft"] is not None and fonts390[k]["minLeft"] >= 15.5, (k, fonts390[k]["minLeft"])

    # 1280×800: r4c holder – hscroll 0, minLeft 16, trykk 44, ingen overlapp, ingen Hovedsignal-ellipse
    assert ov1280["hscroll"] == 0, ov1280
    for row in overlap1280:
        assert row["hits"] == [], row
    for c in hs1280:
        if not c["title"] or c["title"] == "–":
            continue
        assert c["overflow"] != "ellipsis", c
        assert c["trunc"] is False, c
    for k in ("oversikt", "trender", "tickere", "sektorer"):
        assert fonts1280[k]["hscroll"] == 0, (k, fonts1280[k]["hscroll"])
    for k, pr in press1280.items():
        if pr is None:
            continue
        assert pr["h"] >= 44 - 0.5, (k, pr)

    # ingen overlapp i kortene ved 390
    for row in overlap390:
        assert row["hits"] == [], row
