#!/usr/bin/env python3
"""Rett USD-fyll fra og med 04.12 til Norges Banks USD/NOK for fyllets price_date (AnalBot-FLAG 14.12), og regn NAV-radene på nytt.

Størrelsesregel (rules_v1, portfolio.step): et kjøp har et NOK-beløp (5 % av boka, ev. kuttet til cash/(1+kost)); antall = beløp / (kurs × fx).
  - kjøp uten kutt: nok_value og cost_nok står (beløpet er regelens størrelse), fx = NB, antall regnes på nytt fra beløpet.
  - kjøp kuttet til tilgjengelig cash (nok_value = cash/(1+kost) i den gamle kjeden): beløpet regnes på nytt fra rettet cash, deretter antall.
  - salg: antall = posisjonens (rettede) antall, nok_value = antall × kurs × NB, kost, fx_effect_nok (mot inngangens fx) og pnl_nok regnes på nytt.
  NOK-beløpet 5 %-grunnlaget (verdien av boka ved kjøringen) regnes ikke om: det var regelens beløp ved kjøringen.
Alle endrede felt (fyll og NAV-rader) skrives til logs/portfolio_fill_rettelser.csv: dato, bok, fil, nøkkel, felt, gammel, ny, årsak.
Rører ikke andre rader/felt; linjeskift (CRLF) bevares. Idempotent. Bruk: python3 scripts/fix_fill_fx.py [--logs logs] [--dry] [--date YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from signaltool import portfolio as P  # noqa: E402

FROM = P.NB_FILL_FROM
BOOKS = [("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"),
         ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv")]
LOG_COLS = ["date", "book", "file", "key", "field", "old", "new", "reason"]
LOG_FILE = "portfolio_fill_rettelser.csv"
R_FX = "fill-fx = Norges Banks USD/NOK for fyllets price_date (var kjøretidskursen); AnalBot-FLAG 14.12"
R_SH = "antall regnet på nytt fra NOK-beløpet (nok_value uendret) / (kurs × NB-fx); rules_v1: størrelsen er et NOK-beløp"
R_CUT = "kjøpet var kuttet til tilgjengelig cash; cash endret av rettede salg/fx, kuttet regnet på nytt (cash/(1+kost)), antall fra beløpet"
R_SELL = "salg regnet på nytt: antall × kurs × NB-fx (kost, fx_effect_nok og pnl_nok følger)"
R_NAV = "NAV-rad regnet på nytt (cash/posisjoner/vekter) etter rettede fyll og NB-fx"
R_BENCH = "bench_index kjedet på nytt fra forrige komplette rad med rettede vekter (HR: 07.12-raden var tom da 08.12 ble kjørt, så 08.–11.12 var kjedet fra 04.12)"


def _read_raw(path: Path):
    raw = path.read_bytes().decode()
    crlf = "\r\n" in raw
    rd = csv.reader(io.StringIO(raw, newline=""))
    rows = list(rd)
    return rows[0], [dict(zip(rows[0], r)) for r in rows[1:]], ("\r\n" if crlf else "\n")


def _write_raw(path: Path, header: list[str], rows: list[dict], lt: str) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator=lt)
        w.writerow(header)
        for r in rows:
            w.writerow([r.get(k, "") for k in header])


def _s(v) -> str:
    return str(v)


def correct_trades(book: str, rows: list[dict], nb: dict, changes: list, *, use_logged_fx: bool = False) -> None:
    """Regn fyll på nytt i filrekkefølge. use_logged_fx=True: kontroll av formlene (skal gi loggede tall)."""
    fname = f"portfolio_{book}_trades.csv"
    cash_old = cash_new = P.RULES["start_nok"]
    pos: dict = {}
    for r in rows:
        if r["event"] != "fill":
            continue
        v, c = P._f(r["nok_value"]) or 0.0, P._f(r["cost_nok"]) or 0.0
        before_old = cash_old
        buy = r["side"] == "buy"
        cash_old += -(v + c) if buy else (v - c)
        in_scope = (r["price_date"] or "") >= FROM and r["currency"] == "USD"
        rate = round(c / v, 4) if v else 0.0
        cut = buy and v > 0 and (r["price_date"] or "") >= FROM and abs(v - before_old / (1 + rate)) < 0.02
        new: dict = {}
        if buy and (in_scope or cut):
            px = P._f(r["price"])
            fxn = P._f(r["fx"]) if (use_logged_fx or not in_scope) else nb[r["price_date"]]
            nok = round(cash_new / (1 + rate), 2) if (cut and not use_logged_fx) else v
            sh = round(nok / (px * fxn), 6)
            cost = round(nok * rate, 2) if nok != v else c
            new = {"fx": fxn, "shares": sh, "nok_value": round(nok, 2), "cost_nok": cost}
            reasons = {"fx": R_FX, "shares": R_CUT if (cut and nok != v) else R_SH, "nok_value": R_CUT, "cost_nok": R_CUT}
            pos[r["ticker"]] = {"shares": sh, "fx": fxn, "nok_cost": nok if nok == v else round(nok, 2)}
            pos[r["ticker"]]["nok_cost"] = new["nok_value"] + new["cost_nok"]
            cash_new -= new["nok_value"] + new["cost_nok"]
        elif buy:
            pos[r["ticker"]] = {"shares": P._f(r["shares"]), "fx": P._f(r["fx"]) or 1.0, "nok_cost": v + c}
            cash_new -= v + c
            reasons = {}
        else:
            p = pos.pop(r["ticker"], None)
            if in_scope and p:
                px = P._f(r["price"])
                fxn = P._f(r["fx"]) if use_logged_fx else nb[r["price_date"]]
                nok = p["shares"] * px * fxn
                cost = nok * rate
                fx_eff = p["shares"] * px * (fxn - p["fx"])
                new = {"fx": fxn, "shares": p["shares"], "nok_value": round(nok, 2), "cost_nok": round(cost, 2),
                       "fx_effect_nok": round(fx_eff, 2), "pnl_nok": round(nok - cost - p["nok_cost"], 2)}
                reasons = {k: (R_FX if k == "fx" else R_SELL) for k in new}
                cash_new += new["nok_value"] - new["cost_nok"]
            else:
                cash_new += v - c
                reasons = {}
        for k, nv in new.items():
            ov = r.get(k, "")
            if ov == "" or abs((P._f(ov) or 0.0) - float(nv)) > (5e-7 if k in ("shares", "fx") else 0.0049):
                changes.append({"book": book, "file": fname, "key": r["order_id"], "field": k, "old": ov, "new": _s(nv),
                                "reason": reasons.get(k, R_FX)})
                r[k] = _s(nv)
    return


def correct_nav(book: str, rows: list[dict], trades: list[dict], closes: dict, fxmap: dict, corr: dict, changes: list, start: str = FROM) -> None:
    fname = f"portfolio_{book}_nav.csv"

    def has_bench(r):
        return P._f(r.get("nav")) is not None and P._f(r.get("bench_index")) is not None and P._f(r.get("osebx")) and P._f(r.get("spx"))
    prev = None
    for r in rows:
        if r["date"] < start and has_bench(r):
            prev = r
    for r in rows:
        D = r["date"]
        if D < start or P.HK.is_weekend(D) if hasattr(P, "HK") else D < start:
            continue
        st = P.state(P.fills_to(trades, D), corr)
        nav, pos, missing = P.mark_on(st, closes, D, None, fx=None, fxmap=fxmap, strict_fx=True)
        if missing or nav is None:
            continue
        w_ose, w_us = P._weights(pos, nav)
        bm = P.bench_on(closes, D)
        new = {"cash": round(st["cash"], 2), "n_open": len(st["open"]), "nav": nav, "w_ose": round(w_ose, 4), "w_us": round(w_us, 4)}
        if bm["osebx"] and bm["spx"]:
            new["bench_index"] = P._next_bench(prev, bm, w_ose, w_us)
        for k, nv in new.items():
            ov = r.get(k, "")
            if ov == "" or abs((P._f(ov) or 0.0) - float(nv)) > 0.0049 / (100 if k in ("w_ose", "w_us", "bench_index") else 1):
                changes.append({"book": book, "file": fname, "key": D, "field": k, "old": ov, "new": _s(nv),
                                "reason": R_BENCH if k == "bench_index" else R_NAV})
                r[k] = _s(nv)
        if has_bench(r):
            prev = r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / "logs"))
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--date", default=None)
    a = ap.parse_args()
    logs = Path(a.logs)
    nb = P.fx_rates(logs)
    fxmap, _k = P.fx_series(nb)
    closes = P.close_map(logs / P.CLOSES.name)
    corr = P.load_corrections(logs / P.CORR.name)
    today = a.date or __import__("datetime").date.today().isoformat()
    all_changes: list = []
    for book, nav_n, tr_n in BOOKS:
        th, trows, tlt = _read_raw(logs / tr_n)
        # formelkontroll: med loggede fx skal regnestykket gi loggede tall (ingen endringer)
        chk: list = []
        correct_trades(book, [dict(r) for r in trows], nb, chk, use_logged_fx=True)
        # antall kan avvike ≤ 1e-5 stk fordi nok_value i fila er avrundet til øre (beløpet før avrunding er ikke lagret)
        # og pnl_nok/kost kan avvike ≤ 1–2 øre av samme grunn (kostnaden til posisjonen er lagret avrundet)
        bad = [c for c in chk if c["field"] != "fx" and abs(float(c["new"]) - float(c["old"])) >= (1e-5 if c["field"] == "shares" else 0.0151)]
        assert not bad, f"{book}: formelkontroll feilet {bad[:3]}"
        ch: list = []
        correct_trades(book, trows, nb, ch)
        nh, nrows, nlt = _read_raw(logs / nav_n)
        cn: list = []
        correct_nav(book, nrows, trows, closes, fxmap, corr, cn)
        for c in ch + cn:
            all_changes.append({"date": today, **c})
        if not a.dry:
            if ch:
                _write_raw(logs / tr_n, th, trows, tlt)
            if cn:
                _write_raw(logs / nav_n, nh, nrows, nlt)
        print(f"{book}: {len(ch)} felt i fyll, {len(cn)} felt i NAV-rader; fyll endret: {len({c['key'] for c in ch})}")
    if all_changes and not a.dry:
        lp = logs / LOG_FILE
        old = P._read(lp) if lp.exists() else []
        have = {(r["book"], r["file"], r["key"], r["field"], r["old"], r["new"]) for r in old}
        add = [c for c in all_changes if (c["book"], c["file"], c["key"], c["field"], c["old"], c["new"]) not in have]
        rows = old + add
        with lp.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LOG_COLS, lineterminator="\r\n")
            w.writeheader()
            w.writerows([{k: r.get(k, "") for k in LOG_COLS} for r in rows])
        print(f"rettelseslogg: {lp.name} +{len(add)} rader")
    return 0


if __name__ == "__main__":
    sys.exit(main())
