#!/usr/bin/env python3
"""Rett to forsinkede fyll til regelens dato (AnalBot 14.12): gamle bars gjorde at fyllet kom en dag for sent.
  Kontroll 2026-12-03-0147 KOG.OL salg: price_date 04.12 -> 03.12 (Yahoo-sluttkurs 03.12)
  HR       2026-12-08-0167 DFENS.OL kjøp: price_date 09.12 -> 08.12 (Yahoo-sluttkurs 08.12)
Deretter regnes berørte fyll (kuttede kjøp, senere salg av samme posisjon) og NAV-radene 03.–11.12 på nytt.
Størrelsesregel som scripts/fix_fill_fx.py (rules_v1): kjøp har et NOK-beløp; kuttet kjøp = cash/(1+kost); antall = beløp/(kurs×fx).
run_date endres ikke (kjøringsdatoen da fyllet ble ført). Kursen for DFENS.OL 08.12 legges i logs/portfolio_closes_backfill.csv (yahoo_backfill_1412).
Alle endrede felt logges i logs/portfolio_fill_rettelser.csv med årsak «forsinket fyll: gamle bars, regelens dato». Idempotent.
Bruk: python3 scripts/fix_delayed_fills.py [--logs logs] [--dry]"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import fix_fill_fx as F  # noqa: E402
from signaltool import portfolio as P  # noqa: E402

REASON = "forsinket fyll: gamle bars, regelens dato"
REASON_DEP = "følge av forsinket fyll (gamle bars, regelens dato): "
REASON_BF = "forsinket fyll: gamle bars, regelens dato; Yahoo-sluttkurs for DFENS.OL 08.12 manglet i kursloggen"
FIXES = [  # book, order_id, ny price_date, Yahoo-sluttkurs på ny dato, første nav-rad som påvirkes
    ("kontroll_tilfeldig_v1", "2026-12-03-0147", "2026-12-03", 384.8999938964844, "2026-12-03"),
    ("hoy_risiko_v1", "2026-12-08-0167", "2026-12-08", 14.800000190734863, "2026-12-08"),
]
BACKFILL_ROW = {"date": "2026-12-14", "ticker": "DFENS.OL", "close": "14.800000190734863", "price_date": "2026-12-08",
                "source": "yahoo_backfill_1412", "ref_date": "2026-12-08", "replaces": ""}
COST = 0.002


def fix_book(book: str, rows: list[dict], changes: list) -> None:
    fname = f"portfolio_{book}_trades.csv"
    fixes = {oid: (nd, px) for b, oid, nd, px, _s in FIXES if b == book}
    if not fixes:
        return

    def add(r, field, new, why):
        old = r.get(field, "")
        if old != str(new) and not (old and _num(old) and abs(float(old) - float(new)) <= (5e-7 if field in ("shares", "price") else 0.0049)):
            changes.append({"book": book, "file": fname, "key": r["order_id"], "field": field, "old": old, "new": str(new), "reason": why})
            r[field] = str(new)

    # 1) flytt de forsinkede fyllene
    moved = set()
    for r in rows:
        if r["event"] == "fill" and r["order_id"] in fixes:
            nd, px = fixes[r["order_id"]]
            if r["price_date"] != nd:
                add(r, "price_date", nd, REASON)
                add(r, "price", px, REASON)
                moved.add(r["order_id"])
    # 2) replay i price_date-rekkefølge (stabil: filrekkefølge innen samme dato)
    fills = [(i, r) for i, r in enumerate(rows) if r["event"] == "fill"]
    order = sorted(fills, key=lambda x: (x[1]["price_date"], x[0]))
    cash = P.RULES["start_nok"]
    pos: dict = {}
    for _i, r in order:
        v, c = P._f(r["nok_value"]) or 0.0, P._f(r["cost_nok"]) or 0.0
        rate = round(c / v, 4) if v else COST
        if r["side"] == "buy":
            nok, sh = v, P._f(r["shares"])
            if r["order_id"] in fixes and r["order_id"] in moved or (r["order_id"] in fixes and abs((P._f(r["price"]) or 0) - fixes[r["order_id"]][1]) < 1e-9 and r["price_date"] == fixes[r["order_id"]][0]):
                # kjøpet selv: NOK-beløpet står (ikke kuttet her), antall fra beløpet og ny kurs
                fx = P._f(r["fx"]) or 1.0
                sh = round(v / (P._f(r["price"]) * fx), 6)
                add(r, "shares", sh, REASON)
            elif (r["price_date"] or "") >= "2026-12-03":
                # kuttet kjøp? kuttet hvis beløpet = cash/(1+kost) i den gamle kjeden; her: beløpet er mindre enn 5 % og cash før kjøpet er lite
                if _is_cut(book, r):
                    nok2 = round(cash / (1 + rate), 2)
                    if abs(nok2 - v) > 0.0049:
                        fx = P._f(r["fx"]) or 1.0
                        sh = round(nok2 / (P._f(r["price"]) * fx), 6)
                        add(r, "nok_value", nok2, REASON_DEP + "kjøpet var kuttet til tilgjengelig cash; kuttet regnet på nytt")
                        add(r, "cost_nok", round(nok2 * rate, 2), REASON_DEP + "kost følger beløpet")
                        add(r, "shares", sh, REASON_DEP + "antall fra nytt beløp")
                        nok = nok2
            c2 = P._f(r["cost_nok"]) or 0.0
            pos[r["ticker"]] = {"shares": sh, "fx": P._f(r["fx"]) or 1.0, "nok_cost": nok + c2}
            cash -= nok + c2
        else:
            p = pos.pop(r["ticker"], None)
            nok = v
            if p and (r["price_date"] or "") >= "2026-12-03":
                px, fx = P._f(r["price"]), P._f(r["fx"]) or 1.0
                if r["order_id"] in fixes:
                    nok2 = p["shares"] * px * fx
                    cost2 = nok2 * rate
                    add(r, "nok_value", round(nok2, 2), REASON)
                    add(r, "cost_nok", round(cost2, 2), REASON)
                    add(r, "pnl_nok", round(nok2 - cost2 - p["nok_cost"], 2), REASON)
                    nok = round(nok2, 2)
                    c = round(cost2, 2)
                elif abs(p["shares"] - (P._f(r["shares"]) or 0)) > 5e-7:
                    nok2 = p["shares"] * px * fx
                    cost2 = nok2 * rate
                    fx_eff = p["shares"] * px * (fx - p["fx"]) if r["currency"] != "NOK" else 0.0
                    add(r, "shares", p["shares"], REASON_DEP + "antall = posisjonens rettede antall")
                    add(r, "nok_value", round(nok2, 2), REASON_DEP + "antall × kurs × fx")
                    add(r, "cost_nok", round(cost2, 2), REASON_DEP + "kost følger beløpet")
                    if r["currency"] != "NOK":
                        add(r, "fx_effect_nok", round(fx_eff, 2), REASON_DEP + "fx_effect følger antall")
                    add(r, "pnl_nok", round(nok2 - cost2 - p["nok_cost"], 2), REASON_DEP + "pnl følger")
                    nok, c = round(nok2, 2), round(cost2, 2)
            cash += nok - c


CUT_IDS = {("kontroll_tilfeldig_v1", "2026-12-08-0168")}   # AFL-kjøpet 08.12 var kuttet til tilgjengelig cash (cash 0 etterpå)


def _is_cut(book, r) -> bool:
    return (book, r["order_id"]) in CUT_IDS


def _num(s) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / "logs"))
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    logs = Path(a.logs)
    all_changes: list = []
    # backfill-kurs
    bp = logs / "portfolio_closes_backfill.csv"
    have = {(r["ticker"], r["price_date"]) for r in P._read(bp)}
    if (BACKFILL_ROW["ticker"], BACKFILL_ROW["price_date"]) not in have:
        if not a.dry:
            raw = bp.read_bytes()
            with bp.open("a", newline="") as f:
                csv.DictWriter(f, fieldnames=P.BF_COLS, lineterminator="\r\n" if b"\r\n" in raw else "\n").writerow(BACKFILL_ROW)
        all_changes.append({"book": "alle", "file": bp.name, "key": "DFENS.OL 2026-12-08", "field": "close", "old": "",
                            "new": BACKFILL_ROW["close"], "reason": REASON_BF})
    nb = P.fx_rates(logs)
    fxmap, _k = P.fx_series(nb)
    closes = P.close_map(logs / P.CLOSES.name)
    corr = P.load_corrections(logs / P.CORR.name)
    for book, nav_n, tr_n in F.BOOKS:
        th, trows, tlt = F._read_raw(logs / tr_n)
        ch: list = []
        fix_book(book, trows, ch)
        nh, nrows, nlt = F._read_raw(logs / nav_n)
        cn: list = []
        F.correct_nav(book, nrows, trows, closes, fxmap, corr, cn, start=min(s for b, _o, _n, _p, s in FIXES if b == book))
        start = min(s for b, _o, _n, _p, s in FIXES if b == book)
        cn = [c for c in cn if c["key"] >= start]
        for c in cn:
            c["reason"] = REASON_DEP + c["reason"]
        all_changes += ch + cn
        if not a.dry:
            if ch:
                F._write_raw(logs / tr_n, th, trows, tlt)
            if cn:
                F._write_raw(logs / nav_n, nh, nrows, nlt)
        print(f"{book}: {len(ch)} felt i fyll, {len(cn)} felt i NAV-rader")
    if all_changes and not a.dry:
        lp = logs / F.LOG_FILE
        old = P._read(lp)
        have = {(r["book"], r["file"], r["key"], r["field"], r["old"], r["new"]) for r in old}
        add = [{"date": "2026-12-14", **c} for c in all_changes if (c["book"], c["file"], c["key"], c["field"], c["old"], c["new"]) not in have]
        with lp.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=F.LOG_COLS, lineterminator="\r\n")
            w.writeheader()
            w.writerows([{k: r.get(k, "") for k in F.LOG_COLS} for r in old + add])
        print(f"rettelseslogg: +{len(add)} rader")
    return 0


if __name__ == "__main__":
    sys.exit(main())
