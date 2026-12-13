#!/usr/bin/env python3
"""Regn ut `nav`, referanseindeksen og `bench_index` i papirportefølje-loggene på nytt fra fyllingene (uten nett).

Kurskilder (kun lagrede filer):
  logs/portfolio_closes.csv           date, ticker, close, price_date, source (snapshot|yahoo); eksisterende rader vinner
  logs/portfolio_closes_backfill.csv  hull fylt av scripts/backfill_closes.py (yahoo_backfill_0712 | market_closed, ref_date)
  Kurs for en rad = close der price_date == raddatoen. Er børsen stengt den dagen (signaltool/handelskalender.py, f.eks. NYSE 26.11.2026
  Thanksgiving) brukes forrige åpne dags sluttkurs, merket market_closed. Ellers ingen kurs: tom nav og FLAG. Ingen eldre kurs, ingen dikting.

Fyllinger: logs/portfolio_*_trades.csv (event=fill), korreksjoner i logs/portfolio_corrections.csv. Kostnader og handelsregler røres ikke.

Utledede dager (portfolio.DERIVE_DAYS: 12.11, 13.11, 16.11, 19.11, 20.11 – nattkjøringen feilet, ingen rad i loggen): for hoy_risiko_v1 og
kontroll_tilfeldig_v1 lages en NAV-rad med kilde=utledet fra fyllingene (price_date, f.eks. SCANA.OL solgt fra 12.11) og Yahoo-sluttkurser
for datoen (backfill). Mangler kurs: tom nav + FLAG. Ingen signaler, ordre eller fyllinger fylles inn. rules_v1 får ingen utledede rader.

USDNOK: `usdnok` på raden = Norges Banks offisielle USD/NOK for raddatoen (logs/portfolio_fx_norgesbank.csv, hentet av
scripts/fetch_norgesbank_fx.py), `fx_kilde` = norges_bank, eller fx_forrige når Norges Bank ikke publiserte for datoen (norsk helligdag: forrige
publiserte kurs). Gammel kjøretidskurs ligger i `usdnok_v0`. USD-posisjoner verdsettes med kursen (strict); fills beholder sin fill-fx
(kontantene). Mangler kurs for datoen (etter siste publiserte): tom nav + FLAG (pending_close).

Hopp: dagsbevegelse ≥ 40 % mellom påfølgende sluttkurser (alle tickere fra 29.10) skrives som FLAG (kind jump_ge40) i flaggfilen.

For hver NAV-rad:
  - helg (lørdag/søndag): raden fjernes fra loggen og flyttes til logs/archive/portfolio_nav_helgerader_0712.csv (med nav_v0)
  - nav_v0 settes til den gamle nav-verdien hvis nav_v0 mangler (idempotent)
  - nav = kontanter + Σ antall × sluttkurs for raddatoen; mangler kurs for en åpen posisjon: tom nav (FLAG i logs/portfolio_nav_flags.csv)
  - osebx/spx = sluttkurs for raddatoen (OSEBX.OL, ^GSPC); mangler den: tomt felt og tom bench_index. Gamle bench-verdier arkiveres i
    logs/archive/portfolio_bench_v0_0712.csv (feilen var «siste bar» = T−1 eller eldre)
  - bench_index kjedes fra forrige rad med nav og bench, vektet som porteføljen var dagen før.

Kjøring (fra repo-roten, uten nett):  python3 scripts/recompute_nav.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from signaltool import handelskalender as HK  # noqa: E402
from signaltool import portfolio as P  # noqa: E402

LOGS = ROOT / "logs"
ARCH = LOGS / "archive"
WEEKEND_ARCH = ARCH / "portfolio_nav_helgerader_0712.csv"
BENCH_ARCH = ARCH / "portfolio_bench_v0_0712.csv"
FLAGS = LOGS / "portfolio_nav_flags.csv"
FLAG_COLS = ["date", "book", "kind", "tickers", "n_open", "nav_v0"]
DERIVE_BOOKS = ("hoy_risiko_v1", "kontroll_tilfeldig_v1")
JUMP = 0.40
NAV_V0_UNTIL = "2026-12-08"   # rader fra og med denne datoen får ikke nav_v0 (07.12 beholder det som sto der; AnalBot 14.12)
BOOKS = [
    ("hoy_risiko_v1", LOGS / "portfolio_hoy_risiko_v1_nav.csv", LOGS / "portfolio_hoy_risiko_v1_trades.csv"),
    ("kontroll_tilfeldig_v1", LOGS / "portfolio_kontroll_tilfeldig_v1_nav.csv", LOGS / "portfolio_kontroll_tilfeldig_v1_trades.csv"),
    ("rules_v1", LOGS / "portfolio_nav.csv", LOGS / "portfolio_trades.csv"),
]


def _archive(path: Path, cols: list[str], rows: list[dict], key=("book", "date")) -> int:
    old = {tuple(r.get(k) for k in key) for r in P._read(path)}
    new = [r for r in rows if tuple(r.get(k) for k in key) not in old]
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        P._append(path, cols, new)
    return len(new)


def recompute_book(book: str, nav_path: Path, trades_path: Path, closes: dict, corr: dict, fxmap: dict, last_data_day: str,
                   fxkind: dict | None = None) -> dict:
    fxkind = fxkind or {}
    raw = P._read(nav_path)
    trades = P._read(trades_path) if trades_path.exists() else []
    weekend = [r for r in raw if HK.is_weekend(r["date"])]
    rows_in = [r for r in raw if not HK.is_weekend(r["date"])]
    if book in DERIVE_BOOKS:     # dager uten kjøring: tom rad som regnes ut under (kilde=utledet)
        have = {r["date"] for r in rows_in}
        rows_in += [{"rules_version": book, "date": D, "kilde": "utledet"} for D in P.DERIVE_DAYS if D not in have]
        rows_in.sort(key=lambda r: r["date"])
    _archive(WEEKEND_ARCH, ["book"] + P.N_COLS, [{"book": book, **{k: r.get(k, "") for k in P.N_COLS}} for r in weekend])
    _archive(BENCH_ARCH, ["book", "date", "osebx_v0", "spx_v0", "bench_index_v0"],
             [{"book": book, "date": r["date"], "osebx_v0": r.get("osebx", ""), "spx_v0": r.get("spx", ""),
               "bench_index_v0": r.get("bench_index", "")} for r in raw if r.get("kilde") != "utledet"])
    out_rows, flags, changed = [], [], 0
    prev = None
    for r in rows_in:
        D = r["date"]
        derived = r.get("kilde") == "utledet"
        nav_v0 = r.get("nav_v0")
        # nav_v0 = gammel kjøretids-nav, bare for rader som fantes før nav_v0-kolonnen (a40f2dc). Nye rader (fra 07.12) skal ha
        # tom nav_v0: ikke fyll den med radens egen nav (AnalBot 07.12).
        if nav_v0 in (None, "") and not derived and D < NAV_V0_UNTIL:
            nav_v0 = r.get("nav", "")
        usd_v0 = r.get("usdnok_v0")
        if usd_v0 in (None, "") and not derived:
            usd_v0 = r.get("usdnok", "")          # kjøretidskursen som sto der før 07.12 (flyttes, endres ikke)
        st = P.state(P.fills_to(trades, D), corr)
        nav, pos, missing = P.mark_on(st, closes, D, None, fx=None, fxmap=fxmap, strict_fx=True)
        bm = P.bench_on(closes, D)
        row = {k: r.get(k, "") for k in P.N_COLS}
        row.update({"nav_v0": nav_v0 or "", "usdnok_v0": usd_v0 or "", "usdnok": fxmap.get(D, ""), "fx_kilde": fxkind.get(D, ""), "kilde": r.get("kilde", "") or "",
                    "cash": round(st["cash"], 2), "n_open": len(st["open"]),
                    "osebx": bm["osebx"] if bm["osebx"] else "", "spx": bm["spx"] if bm["spx"] else ""})
        if missing or nav is None:
            row.update({"nav": "", "w_ose": "", "w_us": "", "bench_index": ""})
            kind = "pending_close" if D > last_data_day else "missing_close"
            flags.append({"date": D, "book": book, "kind": kind, "tickers": "|".join(missing), "n_open": len(st["open"]),
                          "nav_v0": nav_v0})
        else:
            w_ose, w_us = P._weights(pos, nav)
            row.update({"nav": nav, "w_ose": round(w_ose, 4), "w_us": round(w_us, 4), "bench_index": ""})
            if bm["osebx"] and bm["spx"]:
                row["bench_index"] = P._next_bench(prev, bm, w_ose, w_us)
                prev = row
        if str(row.get("nav")) != str(r.get("nav")):
            changed += 1
        out_rows.append(row)
    with nav_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=P.N_COLS, lineterminator="\n")
        w.writeheader()
        for row in out_rows:
            w.writerow({k: "" if row.get(k) is None else row.get(k) for k in P.N_COLS})
    return {"n_in": len(raw), "n": len(out_rows), "weekend": [r["date"] for r in weekend], "changed": changed, "flags": flags, "derived": len([r for r in out_rows if r.get("kilde") == "utledet"])}


def jump_flags(closes: dict, start: str = "2026-10-29") -> list[dict]:
    """FLAG for dagsbevegelse ≥ 40 % mellom påfølgende sluttkurser (ticker, dato). Ingen endring av nav."""
    out = []
    for t, m in sorted(closes.items()):
        ds = sorted(d for d in m if d >= start)
        for a, b in zip(ds, ds[1:]):
            if m[a] and abs(m[b] / m[a] - 1) >= JUMP:
                out.append({"date": b, "book": "alle", "kind": "jump_ge40", "tickers": f"{t} {100 * (m[b] / m[a] - 1):+.1f}% ({a}→{b})",
                            "n_open": "", "nav_v0": ""})
    return out


def main() -> int:
    closes = P.close_map(LOGS / "portfolio_closes.csv")
    corr = P.load_corrections(LOGS / "portfolio_corrections.csv")
    fxmap, fxkind = P.fx_series(P.fx_rates(LOGS))
    last_data_day = min(max(closes.get("OSEBX.OL", {"": ""})), max(closes.get("^GSPC", {"": ""})))
    print("Kurskilde: logs/portfolio_closes.csv + logs/portfolio_closes_backfill.csv (close der price_date == raddato; market_closed på stengte børsdager). Ingen nett.")
    print(f"unike tickere: {len(closes)}, siste dato med indeks-sluttkurs: {last_data_day}")
    all_flags = []
    jf = jump_flags(closes)
    print(f"hopp ≥ 40 %: {len(jf)} (KOG.OL: {[f['tickers'] for f in jf if f['tickers'].startswith('KOG.OL')] or 'ingen'})")
    for book, nav_p, tr_p in BOOKS:
        if not nav_p.exists():
            print(f"{book}: mangler {nav_p.name}, hopper over")
            continue
        res = recompute_book(book, nav_p, tr_p, closes, corr, fxmap, last_data_day, fxkind)
        all_flags += res["flags"]
        miss = [f for f in res["flags"] if f["kind"] == "missing_close"]
        pend = [f for f in res["flags"] if f["kind"] == "pending_close"]
        print(f"{book}: {res['n_in']} rader inn, {res['derived']} utledet, {len(res['weekend'])} helgerader flyttet til arkiv, {res['n']} igjen, "
              f"{res['changed']} med endret nav, {len(miss)} FLAG (mangler kurs), {len(pend)} venter på dagens sluttkurs")
        for f in res["flags"]:
            print(f"  {f['date']} {f['kind']}: tom nav, åpne={f['n_open']}, mangler: {f['tickers'] or '(ingen)'}, nav_v0={f['nav_v0']}")
    all_flags += jf
    kinds = [r.get("fx_kilde") for _b, nav_p, _t in BOOKS if nav_p.exists() for r in P._read(nav_p)]
    print(f"fx_kilde: norges_bank {kinds.count('norges_bank')}, fx_forrige {kinds.count('fx_forrige')} rader (alle bøker)")
    FLAGS.parent.mkdir(parents=True, exist_ok=True)
    with FLAGS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FLAG_COLS, lineterminator="\n")
        w.writeheader()
        for fl in all_flags:
            w.writerow(fl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
