"""AnalBot 07.12 / GSbot 13.12: ventende NAV-rader, fylldato og invarianter mot de faktiske loggene.
  (a) ingen tom nav på åpen handelsdag før as_of uten FLAG, (b) ingen ufylt ordre med fylldato til og med as_of,
  (c) cash i nav = cash regnet fra fills. Hver har en negativ test. Dessuten: step() på en ventende dag, nav_v0 tom på nye rader,
  logmerge (ventende rader, endelige rader, kobling trades/nav) og simulert nattkjøring."""
import csv
import io
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from signaltool import handelskalender as HK
from signaltool import logmerge as LM
from signaltool import portfolio as P
from signaltool import portfolio_books as PB

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "logs"
FROZEN = Path(__file__).resolve().parent / "data" / "logs_0712"     # 07.12 ventende (tom nav, 10 ufylte ordrer fra 05.12)
FROZEN_1412 = Path(__file__).resolve().parent / "data" / "logs_1412"   # loggene etter fill-fx-rettelsen, før natt 14.12 (frosset; negative tester og simulering)
live = pytest.mark.live_logs   # tester mot de faktiske loggene: kjøres etter pipelinen i nightly.yml, ikke i «Tests» før den
BOOKS = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"),
         ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv"),
         ("rules_v1", "portfolio_nav.csv", "portfolio_trades.csv"))


def _as_of() -> str:
    """Siste dato som skal være ferdig: i går (dagens nattkjøring har ikke gått når testene kjører)."""
    return (date.today() - timedelta(days=1)).isoformat()


def _rows(p):
    return list(csv.DictReader(open(p, newline=""))) if Path(p).exists() else []


def _copy_logs(dst: Path, src: Path = FROZEN_1412) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.glob("portfolio_*"):
        if f.is_file():
            shutil.copy(f, dst / f.name)
    return dst


# ----------------------------------------------------------------- (a) tom nav på åpen handelsdag uten FLAG
def empty_nav_without_flag(logs: Path, as_of: str) -> list[tuple[str, str]]:
    flags = {(f["book"], f["date"]) for f in _rows(logs / "portfolio_nav_flags.csv")}
    bad = []
    for book, n, _t in BOOKS:
        for r in _rows(logs / n):
            D = r["date"]
            if D > as_of or HK.is_weekend(D) or (HK.closed_reason("OSLO", D) and HK.closed_reason("US", D)):
                continue
            if P._f(r.get("nav")) is None and (book, D) not in flags:
                bad.append((book, D))
    return bad


@live
def test_invariant_a_live_ingen_tom_nav_uten_flagg():
    assert empty_nav_without_flag(LIVE, _as_of()) == []


def test_invariant_a_negativ_tom_rad_uten_flagg(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_hoy_risiko_v1_nav.csv"
    rows = _rows(p)
    cols = list(rows[0])
    rows.append({**{k: "" for k in cols}, "rules_version": "hoy_risiko_v1", "date": "2026-12-14"})
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    assert ("hoy_risiko_v1", "2026-12-14") in empty_nav_without_flag(d, "2026-12-15")
    assert empty_nav_without_flag(d, "2026-12-13") == []                    # etter as_of: ikke med


# ----------------------------------------------------------------- (b) ufylt ordre med fylldato <= as_of
def unfilled_due(logs: Path, as_of: str) -> list[tuple]:
    closes = P.close_map(logs / "portfolio_closes.csv")
    out = []
    for book, _n, t in BOOKS:
        for o in P.due_unfilled(_rows(logs / t), as_of, closes):
            out.append((book, o["order_id"], o["ticker"], P.order_fill_date(o)))
    return sorted(out)


def test_fylldato_er_neste_aapne_boersdag_etter_ordrens_kursdato():
    assert P.order_fill_date({"ticker": "LLY", "price_date": "2026-12-04"}) == "2026-12-07"       # fredag -> mandag
    assert P.order_fill_date({"ticker": "DFENS.OL", "price_date": "2026-12-03"}) == "2026-12-04"
    assert P.order_fill_date({"ticker": "KOG.OL", "price_date": "2026-12-23"}) == "2026-12-28"    # julaften/1. juledag stengt på Oslo? (24., 25.)


@live
def test_invariant_b_live_ingen_ufylt_ordre_med_fylldato_til_og_med_as_of():
    assert unfilled_due(LIVE, _as_of()) == []


def test_invariant_b_kjop_uten_kurs_i_loggene_venter_til_den_kanselleres():
    """Kontroll 2026-12-10-0183 DFENS.OL (kjøp): tickeren falt ut av snapshotet 11.12, ingen kurs etter 09.12 i loggene. Regelen:
    ordren venter og kanselleres etter 5 kjøringer («ingen kurs»). Salg og kjøp med nyere kurs i loggene er IKKE unntatt."""
    tr = [{"event": "order", "order_id": "x1", "ticker": "AAA", "side": "buy", "price_date": "2026-12-09", "run_date": "2026-12-10", "signal_date": "2026-12-10"},
          {"event": "order", "order_id": "x2", "ticker": "AAA", "side": "sell", "price_date": "2026-12-09", "run_date": "2026-12-10", "signal_date": "2026-12-10"}]
    assert [o["order_id"] for o in P.due_unfilled(tr, "2026-12-11", {"AAA": {"2026-12-09": 1.0}})] == ["x2"]
    assert [o["order_id"] for o in P.due_unfilled(tr, "2026-12-11", {"AAA": {"2026-12-09": 1.0, "2026-12-10": 1.1}})] == ["x1", "x2"]


def test_invariant_b_negativ_ufylt_ordre(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    cols = list(_rows(p)[0])
    with p.open("a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=cols).writerow({**{k: "" for k in cols}, "rules_version": "kontroll_tilfeldig_v1", "event": "order",
                                                      "order_id": "2026-12-04-9999", "run_date": "2026-12-04", "signal_date": "2026-12-04",
                                                      "ticker": "GILD", "side": "buy", "price_date": "2026-12-04"})
    assert ("kontroll_tilfeldig_v1", "2026-12-04-9999", "GILD", "2026-12-07") in unfilled_due(d, "2026-12-07")
    assert unfilled_due(d, "2026-12-04") == []                                                      # fylldato 07.12 > as_of 04.12


# ----------------------------------------------------------------- (c) cash i nav = cash fra fills
def cash_mismatch(logs: Path, as_of: str) -> list[tuple]:
    corr = P.load_corrections(logs / "portfolio_corrections.csv")
    bad = []
    for book, n, t in BOOKS:
        tr = _rows(logs / t)
        for r in _rows(logs / n):
            if r["date"] > as_of:
                continue
            st = P.state(P.fills_to(tr, r["date"]), corr)
            c = P._f(r.get("cash"))
            if c is None or abs(c - round(st["cash"], 2)) > 0.015 or int(P._f(r.get("n_open")) or 0) != len(st["open"]):
                bad.append((book, r["date"], r.get("cash"), round(st["cash"], 2), r.get("n_open"), len(st["open"])))
    return bad


@live
def test_invariant_c_live_cash_i_nav_lik_cash_fra_fills():
    assert cash_mismatch(LIVE, _as_of()) == []


def test_invariant_c_negativ_endret_cash(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_hoy_risiko_v1_nav.csv"
    lines = p.read_bytes().split(b"\n")
    for i, l in enumerate(lines):
        if b",2026-12-07," in l:
            parts = l.split(b",")
            parts[4] = b"266689.22"                                                                 # gammel (ufylt) cash, slik raden sto før
            lines[i] = b",".join(parts)
    p.write_bytes(b"\n".join(lines))
    assert [x[:2] for x in cash_mismatch(d, "2026-12-11")] == [("hoy_risiko_v1", "2026-12-07")]


# ----------------------------------------------------------------- nav_v0 tom på nye rader
@live
def test_nav_v0_tom_paa_rader_fra_og_med_0812_i_alle_boeker():
    """AnalBot 14.12: nav_v0 på Kontroll 07.12 og rules_v1 07.12 får stå; invarianten gjelder fra og med 08.12."""
    for _b, n, _t in BOOKS:
        for r in _rows(LIVE / n):
            if r["date"] >= "2026-12-08":
                assert r["nav_v0"] == "", (n, r["date"], r["nav_v0"])
    k = {r["date"]: r for r in _rows(LIVE / "portfolio_kontroll_tilfeldig_v1_nav.csv")}
    assert k["2026-12-07"]["nav_v0"] == "1001117.87"                                      # står


def test_recompute_fyller_ikke_nav_v0_paa_nye_rader(tmp_path):
    root = tmp_path
    shutil.copytree(FROZEN_1412, root / "logs")
    shutil.copytree(ROOT / "scripts", root / "scripts")
    (root / "signaltool").symlink_to(ROOT / "signaltool")
    subprocess.run([sys.executable, "scripts/recompute_nav.py"], cwd=root, check=True, capture_output=True)
    for _b, n, _t in BOOKS:
        for r in _rows(root / "logs" / n):
            if r["date"] >= "2026-12-08":
                assert r["nav_v0"] == "", (n, r["date"])


# ----------------------------------------------------------------- step(): ventende dag
def _close_on(logs: Path, trades: list[Path], D: str) -> dict:
    """Sluttkurser for D: closes + backfill, og (for papirsolgte tickere uten loggkurs) fills med price_date D (kurser verifisert mot Yahoo 13.12)."""
    cm = P.close_map(logs / "portfolio_closes.csv")
    out = {t: m[D] for t, m in cm.items() if D in m}
    for tp in trades:
        for r in _rows(tp):
            if r["event"] == "fill" and r["price_date"] == D and r["ticker"] not in out:
                out[r["ticker"]] = float(r["price"])
    return out


def _snap_bench(day, logs, price_day, fx_nb=None):
    cl = _close_on(FROZEN_1412, list(FROZEN_1412.glob("portfolio_*trades.csv")), price_day)
    held = set()
    for tp in logs.glob("portfolio_*trades.csv"):
        s = P.state(P._read(tp))
        held |= set(s["open"]) | {o["ticker"] for o in s["pending"].values()}
    snap = {"date": day, "generated": f"{day} 23:00",
            "tickers": [{"ticker": t, "category": "kjop", "score": 1.0, "cat_flags": {},
                         "stats": {"close": cl.get(t), "last_date": price_day}} for t in sorted(held) if cl.get(t)]}
    bench = {"osebx": cl.get("OSEBX.OL"), "spx": cl.get("^GSPC"), "fx_nb": fx_nb or {},
             "hist": {"OSEBX.OL": {price_day: cl.get("OSEBX.OL")}, "^GSPC": {price_day: cl.get("^GSPC")}}}
    return snap, bench


def _run(logs, day, price_day, usd=9.86, fx_nb=None):
    snap, bench = _snap_bench(day, logs, price_day, fx_nb)
    PB.run(snap, {}, usd, bench, logs=logs, fx={})


def _pending_0712(tmp_path) -> Path:
    d = tmp_path / "logs"
    shutil.copytree(FROZEN, d)
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv"):
        shutil.copy(FROZEN_1412 / n, d / n)
    return d


def test_step_fyller_ventende_dag_uten_nye_ordre_og_uten_duplikat(tmp_path):
    d = _pending_0712(tmp_path)
    before_tr = {f.name: f.read_bytes() for f in d.glob("portfolio_*trades.csv")}
    n_unf = {t: len(P.unfilled_orders(_rows(d / t))) for _b, _n, t in BOOKS[:2]}
    assert all(v > 0 for v in n_unf.values())
    _run(d, "2026-12-07", "2026-12-07")                          # dagen er allerede kjørt (rad finnes): ufylte ordrer fylles likevel
    for book, n, t in BOOKS[:2]:
        now = (d / t).read_bytes()
        assert now.startswith(before_tr[(d / t).name])
        added = [l for l in now[len(before_tr[t]):].decode().splitlines() if l]
        assert added and all(l.split(",")[1] == "fill" for l in added), (book, added)           # bare fyllinger, ingen nye ordre
        assert P.unfilled_orders(_rows(d / t)) == [], book
        r = [x for x in _rows(d / n) if x["date"] == "2026-12-07"]
        assert len(r) == 1 and P.complete_row(r[0]), (book, r)       # nav_v0 på 07.12 får stå (AnalBot 14.12)
    after = {f.name: f.read_bytes() for f in d.glob("portfolio_*")}
    _run(d, "2026-12-07", "2026-12-07")                          # ny kjøring samme dag: ingenting dupliseres
    assert {f.name: f.read_bytes() for f in d.glob("portfolio_*")} == after


def test_step_beholder_linjeskift_i_nav_og_kursloggen_noekles_paa_ticker_og_price_date(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv", "portfolio_corrections.csv", "portfolio_closes.csv"):
        shutil.copy(FROZEN_1412 / n, d / n)
    crlf = {n: b"\r\n" in (d / n).read_bytes() for _b, n, _t in BOOKS}
    _run(d, "2026-12-14", "2026-12-11")
    for _b, n, _t in BOOKS:
        b = (d / n).read_bytes()
        assert (b"\r\n" in b) == crlf[n] and (b.count(b"\r\n") in (0, b.count(b"\n"))), n          # ikke blandet, ikke endret
    keys = [(r["ticker"], r["price_date"]) for r in _rows(d / "portfolio_closes.csv")]
    new = keys[len(_rows(FROZEN_1412 / "portfolio_closes.csv")):]
    assert len(new) == len(set(new)) and not set(new) & set(keys[:len(keys) - len(new)])           # ingen (ticker, price_date) to ganger


# ----------------------------------------------------------------- logmerge
def test_logmerge_ventende_rad_slippes_gjennom_endelig_avvises(tmp_path):
    d = _pending_0712(tmp_path)
    for book, n, t in BOOKS[:2]:
        pend_nav = (d / n).read_text()                                  # 07.12 tom nav
        _run(d, "2026-12-07", "2026-12-07")
        filled_nav = (d / n).read_text()
        assert LM.continues(filled_nav, pend_nav)                       # tom nav fylt inn: ventende, slippes gjennom
    # ufylt ordre med fylldato <= raddato gjør en rad med nav ventende (bare når bokas trades gis med)
    n, t = BOOKS[0][1], BOOKS[0][2]
    live_nav, live_tr = (FROZEN_1412 / n).read_text(), (FROZEN_1412 / t).read_text()
    rows = _rows(FROZEN_1412 / n)
    stale = live_nav.replace("1025285.53", "1025285.00")
    assert stale != live_nav
    assert not LM.continues(live_nav, stale)                            # uten ufylte ordrer: 07.12 er endelig (nav fylt)
    pend_tr = (FROZEN / t).read_text()                                  # trades med ufylte ordrer fra 05.12 (fylldato 07.12)
    assert LM.continues(live_nav, stale, origin_trades=pend_tr)
    # endret endelig rad (04.12) avvises uansett
    changed = live_nav.replace("1028461.03", "1028461.04")
    assert changed != live_nav and not LM.continues(changed, live_nav, origin_trades=pend_tr) and not LM.continues(changed, live_nav, origin_trades=live_tr)
    assert rows


def test_logmerge_books_kobler_trades_og_nav(tmp_path):
    origin = _copy_logs(tmp_path / "origin")
    ours = _copy_logs(tmp_path / "ours")
    work = _copy_logs(tmp_path / "work")
    t, n = "portfolio_hoy_risiko_v1_trades.csv", "portfolio_hoy_risiko_v1_nav.csv"
    # vår kopi: trades får en ny rad (lovlig tillegg), men nav endrer en endelig rad (04.12) -> begge fra origin
    with (ours / t).open("ab") as fh:
        fh.write(b"hoy_risiko_v1,order,2026-12-14-9999,2026-12-14,2026-12-14,AAPL,buy,x,2026-12-11,,USD,,,,,,,,,,,,,,,,\r\n")
    (ours / n).write_text((ours / n).read_text().replace("1028461.03", "1028461.99"))
    msgs = LM.resolve_books(ours, origin, work)
    assert any("koblet" in m for m in msgs)
    assert (work / t).read_bytes() == (origin / t).read_bytes() and (work / n).read_bytes() == (origin / n).read_bytes()
    # omvendt: nav lovlig, trades endrer en eksisterende rad -> begge fra origin
    ours = _copy_logs(tmp_path / "ours2")
    work = _copy_logs(tmp_path / "work2")
    (ours / t).write_bytes((ours / t).read_bytes().replace(b"DFENS.OL,buy", b"DFENS.OL,BUY", 1))
    with (ours / n).open("ab") as fh:
        fh.write(b"hoy_risiko_v1,2026-12-14,,,3142.6,20,,,,,,,,,\r\n")
    LM.resolve_books(ours, origin, work)
    assert (work / t).read_bytes() == (origin / t).read_bytes() and (work / n).read_bytes() == (origin / n).read_bytes()
    # begge lovlige -> begge fra ours
    ours = _copy_logs(tmp_path / "ours3")
    work = _copy_logs(tmp_path / "work3")
    with (ours / n).open("ab") as fh:
        fh.write(b"hoy_risiko_v1,2026-12-14,,,3142.6,20,,,,,,,,,\r\n")
    assert LM.resolve_books(ours, origin, work) == []
    assert (work / n).read_bytes() == (ours / n).read_bytes()


# ----------------------------------------------------------------- simulert nattkjøring (14.12 morgen, siste lukkede bar = 11.12)
def test_nattkjoring_1412_endrer_ikke_endelige_rader_og_logmerge_godtar(tmp_path):
    origin = _copy_logs(tmp_path / "origin")
    d = _copy_logs(tmp_path / "logs")
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv", "portfolio_corrections.csv", "portfolio_closes.csv",
              "portfolio_nav_flags.csv"):
        shutil.copy(FROZEN_1412 / n, d / n)
    _run(d, "2026-12-14", "2026-12-11")
    for book, n, t in BOOKS:
        old = [l for l in (origin / n).read_bytes().split(b"\n") if l]
        new = [l for l in (d / n).read_bytes().split(b"\n") if l]
        assert new[:len(old)] == old, f"{book}: endelige rader endret"              # alt som fantes er uendret (byte for byte)
        tb = (origin / t).read_bytes() if (origin / t).exists() else b""
        if tb:
            assert (d / t).read_bytes().startswith(tb)
    assert fill_fx_mismatch(d, "2026-12-14") == []                                  # evt. nye fyll bruker NB for price_date
    work = _copy_logs(tmp_path / "work")
    assert LM.resolve_books(d, origin, work) == []
    for _b, n, t in BOOKS:
        assert (work / n).read_bytes() == (d / n).read_bytes()
        if (d / t).exists():
            assert (work / t).read_bytes() == (d / t).read_bytes()


# ----------------------------------------------------------------- (d) fx i USD-fyll = Norges Bank for price_date (AnalBot-FLAG 14.12)
def fill_fx_mismatch(logs: Path, as_of: str) -> list[tuple]:
    """USD-fyll fra og med NB_FILL_FROM: fx == Norges Banks kurs for price_date, eller NBs siste publiserte kurs før price_date når fx_kilde
    sier NB_forrige:<dato> (helligdag/dag uten NB-kurs). fx_kilde må stemme med kursen: NB <=> kurs for price_date. Alle fyll:
    nok_value == antall × kurs × fx (±0,05). Fyll før 04.12 og ikke-USD-rader skal ha tom fx_kilde."""
    nb = P.fx_rates(logs)
    bad = []
    for book, _n, t in BOOKS:
        for r in _rows(logs / t):
            pdt = r.get("price_date") or ""
            kilde = r.get("fx_kilde") or ""
            usd_fill = r["event"] == "fill" and r["currency"] == "USD" and pdt >= P.NB_FILL_FROM
            if not usd_fill:
                if kilde:
                    bad.append((book, r["order_id"], r["ticker"], "fx_kilde skal være tom", kilde))
                continue
            if pdt > as_of:
                continue
            fx, px, sh, nok = P._f(r["fx"]), P._f(r["price"]), P._f(r["shares"]), P._f(r["nok_value"])
            if pdt in nb:
                want, want_k = nb[pdt], "NB"
            else:
                prev = [d for d in nb if d < pdt]
                allowed = prev and (not P.nb_bank_day(pdt) or pdt < max(nb))
                want, want_k = (nb[max(prev)], f"NB_forrige:{max(prev)}") if allowed else (None, None)
            if want is None or fx is None or abs(fx - want) > 1e-9:
                bad.append((book, r["order_id"], r["ticker"], "fx", r["fx"], want))
            elif kilde != want_k:
                bad.append((book, r["order_id"], r["ticker"], "fx_kilde", kilde, want_k))
            elif None in (px, sh, nok) or abs(sh * px * fx - nok) > 0.05:
                bad.append((book, r["order_id"], r["ticker"], "størrelse", sh and px and fx and round(sh * px * fx, 2), nok))
    return bad


@live
def test_invariant_d_live_fx_i_usd_fyll_er_norges_bank_for_price_date():
    assert fill_fx_mismatch(LIVE, _as_of()) == []


def test_invariant_d_negativ_fyll_med_kjoeretidskurs_og_feil_antall(tmp_path):
    assert fill_fx_mismatch(FROZEN_1412, "2026-12-11") == []                                  # frosset tilstand er rett
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    b = p.read_bytes()
    assert b"9.8093,38.166848" in b                                                           # VST 10.12 (NB 9.8093)
    p.write_bytes(b.replace(b"9.8093,38.166848", b"9.942049980163574,38.166848", 1))          # kjøretidskursen som før
    bad = fill_fx_mismatch(d, "2026-12-11")
    assert [(x[1], x[3]) for x in bad] == [("2026-12-10-0186", "fx")]
    p.write_bytes(b.replace(b"9.8093,38.166848", b"9.8093,37.657232", 1))                     # riktig fx, gammelt antall
    assert [(x[1], x[3]) for x in fill_fx_mismatch(d, "2026-12-11")] == [("2026-12-10-0186", "størrelse")]
    assert fill_fx_mismatch(d, "2026-12-09") == [] or all(x[1] != "2026-12-10-0186" for x in fill_fx_mismatch(d, "2026-12-09"))   # etter as_of: ikke med


# ----------------------------------------------------------------- bench_index-kjeden (HR 08.–11.12 rettet; Kontroll sjekket)
def bench_chain_mismatch(logs: Path, as_of: str, start: str = "2026-12-04") -> list[tuple]:
    bad = []
    for book, n, _t in BOOKS:
        prev = None
        for r in _rows(logs / n):
            if r["date"] > as_of or P._f(r.get("nav")) is None or P._f(r.get("bench_index")) is None or not (P._f(r.get("osebx")) and P._f(r.get("spx"))):
                continue
            if prev is not None and r["date"] >= start:
                want = P._next_bench(prev, {"osebx": P._f(r["osebx"]), "spx": P._f(r["spx"])}, 0.0, 0.0)
                if abs(want - P._f(r["bench_index"])) > 1e-4:
                    bad.append((book, r["date"], r["bench_index"], want))
            prev = r
    return bad


@live
def test_bench_index_kjeden_i_alle_boeker_live():
    assert bench_chain_mismatch(LIVE, _as_of()) == []


def test_bench_index_kjeden_negativ_og_rettet_hr_0812(tmp_path):
    assert bench_chain_mismatch(FROZEN_1412, "2026-12-11") == []
    hr = {r["date"]: r for r in _rows(FROZEN_1412 / "portfolio_hoy_risiko_v1_nav.csv")}
    assert [hr[d]["bench_index"] for d in ("2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11")] == ["97.2488", "97.4524", "95.3225", "94.6168"]
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_hoy_risiko_v1_nav.csv"
    p.write_bytes(p.read_bytes().replace(b",97.2488,", b",97.1438,", 1))                      # gammel (feil) kjede
    assert [x[:2] for x in bench_chain_mismatch(d, "2026-12-11")][:1] == [("hoy_risiko_v1", "2026-12-08")]


# ----------------------------------------------------------------- bench-kjeden går via forrige rad i filen (GSbot 15.12, nightly 14.12 feilet)
def _hr_1412_logs(tmp_path: Path) -> Path:
    """Frosset logg (HR siste rad 11.12) + syntetiske sluttkurser for 14.12 (11.12-kurs, OSEBX +1 %, SPX -1 %; bare testdata)."""
    d = _copy_logs(tmp_path / "logs")
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv", "portfolio_corrections.csv", "portfolio_closes.csv", "portfolio_nav_flags.csv"):
        shutil.copy(FROZEN_1412 / n, d / n)
    cm = P.close_map(d / "portfolio_closes.csv")
    add = [{"date": "2026-12-14", "ticker": t, "close": m["2026-12-11"] * (1.01 if t == "OSEBX.OL" else 0.99 if t == "^GSPC" else 1.0),
            "price_date": "2026-12-14", "source": "yahoo"} for t, m in sorted(cm.items()) if "2026-12-11" in m]
    P._append(d / "portfolio_closes.csv", P.C_COLS, add)
    return d


def _step_hr_1412(d: Path) -> None:
    cm = P.close_map(d / "portfolio_closes.csv")
    bench = {"osebx": cm["OSEBX.OL"]["2026-12-14"], "spx": cm["^GSPC"]["2026-12-14"], "fx_nb": {"2026-12-14": 10.0144},
             "hist": {"OSEBX.OL": {"2026-12-14": cm["OSEBX.OL"]["2026-12-14"]}, "^GSPC": {"2026-12-14": cm["^GSPC"]["2026-12-14"]}}}
    tp, npth = PB.paths("hoy_risiko_v1", d)
    P.step({"date": "2026-12-14", "tickers": []}, 10.0144, bench, tp, npth, rules=PB.BOOKS["hoy_risiko_v1"], picks=[], why_buy="x",
           cols=PB.B_COLS, logs=d, fx={}, closed={})


def test_step_bench_kjeden_bruker_forrige_rad_i_filen_ogsaa_naar_den_ikke_er_kandidat(tmp_path):
    """Nightly 14.12: 11.12 er komplett men ikke fyll-/tom-/dagens dato. Steget brukte 10.12 som forrige rad (94,2128) i stedet for 11.12."""
    d = _hr_1412_logs(tmp_path)
    p = d / "portfolio_hoy_risiko_v1_nav.csv"
    rows = {r["date"]: r for r in _rows(p)}
    assert "2026-12-14" not in rows and P.complete_row(rows["2026-12-11"]) and rows["2026-12-11"]["bench_index"] == "94.6168"
    _step_hr_1412(d)
    new = {r["date"]: r for r in _rows(p)}
    assert P.complete_row(new["2026-12-14"])
    r11, r14 = new["2026-12-11"], new["2026-12-14"]
    want = P._next_bench(r11, {"osebx": P._f(r14["osebx"]), "spx": P._f(r14["spx"])}, 0.0, 0.0)
    assert P._f(r14["bench_index"]) == want, (r14["bench_index"], want)
    r10 = new["2026-12-10"]
    assert want != P._next_bench(r10, {"osebx": P._f(r14["osebx"]), "spx": P._f(r14["spx"])}, 0.0, 0.0)     # testen skiller 11.12 fra 10.12
    assert bench_chain_mismatch(d, "2026-12-14") == []
    assert {k: v for k, v in new.items() if k != "2026-12-14"} == {r["date"]: r for r in _rows(FROZEN_1412 / "portfolio_hoy_risiko_v1_nav.csv")}   # tidligere rader uendret


def test_bench_kjeden_feiler_hvis_tidligere_rad_endres_etter_at_senere_bench_er_regnet(tmp_path):
    d = _hr_1412_logs(tmp_path)
    _step_hr_1412(d)
    assert bench_chain_mismatch(d, "2026-12-14") == []
    p = d / "portfolio_hoy_risiko_v1_nav.csv"
    raw = p.read_bytes()
    assert b",94.6168," in raw
    p.write_bytes(raw.replace(b",94.6168,", b",94.6225,", 1))                  # 11.12 regnet om etter at 14.12 var regnet
    assert ("hoy_risiko_v1", "2026-12-14") in [x[:2] for x in bench_chain_mismatch(d, "2026-12-14")]       # senere rad står igjen med gammel bench


# ----------------------------------------------------------------- fremtidige fyll bruker NB for price_date; manglende NB = ventende
def _usd_fills(d: Path):
    out = []
    for _b, _n, t in BOOKS[:2]:
        out += [r for r in _rows(d / t) if r["event"] == "fill" and r["currency"] == "USD" and r["price_date"] == "2026-12-07"]
    return out


def _add_fxk_column(d: Path) -> None:
    for _b, _n, t in BOOKS[:2]:
        p = d / t
        raw = p.read_bytes().decode()
        lt = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.split(lt)
        if lines[0].endswith(",fx_kilde"):
            continue
        out = [lines[0] + ",fx_kilde"] + [l + "," for l in lines[1:] if l]
        p.write_bytes((lt.join(out) + lt).encode())


def test_step_usd_fyll_bruker_norges_bank_for_price_date_ikke_kjoeretidskursen(tmp_path):
    d = _pending_0712(tmp_path)
    _add_fxk_column(d)                                                 # som loggene etter 14.12 (kolonnen fx_kilde)
    _run(d, "2026-12-07", "2026-12-07", usd=9.86)                      # kjøretidskurs 9.86; NB 07.12 = 9.8886
    f = _usd_fills(d)
    assert len(f) == 6 and {x["fx"] for x in f} == {"9.8886"}, [x["fx"] for x in f]
    assert {x["fx_kilde"] for x in f} == {"NB"}
    assert not [x for x in fill_fx_mismatch(d, "2026-12-07") if x[1] in {r["order_id"] for r in f}]       # (04.12-fyllet i frosset 07.12-logg er fra før rettelsen)


def test_step_uten_nb_for_price_date_blir_fyllet_ventende_ikke_kjoeretidskurs(tmp_path):
    d = _pending_0712(tmp_path)
    nbp = d / "portfolio_fx_norgesbank.csv"
    keep = [l for l in nbp.read_bytes().splitlines(keepends=True) if not l.startswith(b"2026-12-07,") and not any(l.startswith(f"2026-12-{x:02d},".encode()) for x in (8, 9, 10, 11, 12))]
    nbp.write_bytes(b"".join(keep))
    assert P.fx_lookup(P.fx_rates(d), "2026-12-07")[0] is None
    _run(d, "2026-12-07", "2026-12-07", usd=9.86)                      # NB 07.12 finnes ikke ennå
    assert _usd_fills(d) == []                                         # ingen USD-fyll med 9.86
    for _b, _n, t in BOOKS[:2]:
        rows = _rows(d / t)
        assert not [r for r in rows if r["event"] == "cancel" and r["run_date"] == "2026-12-07"]       # ingen kansellering
        assert any(o["currency"] == "USD" for o in P.unfilled_orders(rows)), t                          # USD-ordrene står ventende
    assert [o["ticker"] for _b, _n, t in BOOKS[:1] for o in P.unfilled_orders(_rows(d / t))]            # og pending_nav_dates ser dem:
    assert "2026-12-07" in P.pending_nav_dates(_rows(d / BOOKS[0][1]), _rows(d / BOOKS[0][2]), "2026-12-07")
    _run(d, "2026-12-07", "2026-12-07", usd=9.86, fx_nb={"2026-12-07": 9.8886})                         # NB publisert: fyllene går
    f = _usd_fills(d)
    assert len(f) == 6 and {x["fx"] for x in f} == {"9.8886"}


# ----------------------------------------------------------------- kjøp uten kurs: kanselleres etter 5 kjøringer med årsak; salg aldri
def _mini_book(tmp: Path, extra_rows: list[dict]) -> tuple[Path, Path]:
    tp, np_ = tmp / "t.csv", tmp / "n.csv"
    P._append(tp, P.T_COLS, extra_rows)
    return tp, np_


def test_kjop_uten_kurs_kanselleres_etter_5_kjoringer_med_aarsak_og_salg_aldri(tmp_path):
    order = lambda oid, side: {"rules_version": "rules_v1", "event": "order", "order_id": oid, "run_date": "2026-12-07", "signal_date": "2026-12-07",
                               "ticker": "ZZZ.OL", "side": side, "reason": "x", "price_date": "2026-12-04", "currency": "NOK"}
    buy_fill = {"rules_version": "rules_v1", "event": "fill", "order_id": "2026-12-01-0001", "run_date": "2026-12-02", "signal_date": "2026-12-01",
                "ticker": "QQQ.OL", "side": "buy", "reason": "x", "price_date": "2026-12-02", "price": 10.0, "currency": "NOK", "fx": 1.0,
                "shares": 100, "nok_value": 1000.0, "cost_nok": 2.0}
    tp, np_ = _mini_book(tmp_path, [order("2026-12-07-0001", "buy"), buy_fill, {**order("2026-12-07-0002", "sell"), "ticker": "QQQ.OL"}])
    days = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15"]
    cancelled_on = None
    for day in days:
        P.step({"date": day, "tickers": []}, 9.9, {}, trades_path=tp, nav_path=np_, logs=tmp_path)
        canc = [r for r in _rows(tp) if r["event"] == "cancel"]
        if canc and cancelled_on is None:
            cancelled_on = day
        assert not [c for c in canc if c["side"] == "sell"], "salg kanselleres aldri"
    assert cancelled_on == "2026-12-14"                                # 5. kjøring etter ordren (08., 09., 10., 11., 14.)
    c = [r for r in _rows(tp) if r["event"] == "cancel"]
    assert len(c) == 1 and c[0]["order_id"] == "2026-12-07-0001" and c[0]["reason"] == "ingen kurs" and c[0]["run_date"] == "2026-12-14"
    assert [o["order_id"] for o in P.unfilled_orders(_rows(tp))] == ["2026-12-07-0002"]                 # salget venter fortsatt


# ----------------------------------------------------------------- nightly.yml: invariantene mot de faktiske loggene etter pipelinen
def _nightly():
    import yaml
    return yaml.safe_load((ROOT / ".github" / "workflows" / "nightly.yml").read_text())


def test_nightly_yml_live_invarianter_etter_pipelinen_foer_commit_og_deploy():
    wf = _nightly()
    steps = wf["jobs"]["build"]["steps"]
    names = [s.get("name", s.get("uses", "")) for s in steps]
    tests = next(s for s in steps if s.get("name") == "Tests")
    assert "-m" in tests["run"] and "not live_logs" in tests["run"]                       # vanlig pytest før pipelinen kjører ikke live-testene
    inv = next(s for s in steps if s.get("id") == "invariants")
    assert "live_logs" in inv["run"] and "not live_logs" not in inv["run"]
    assert "continue-on-error" not in inv and inv.get("if") in (None, "success()")        # brudd = exit ≠ 0, ingen continue-on-error
    i_run = names.index("Run pipeline (collect, score, report, build site)")
    i_inv = names.index(inv["name"])
    i_commit = names.index("Commit forward log")
    i_art = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/upload-pages-artifact"))
    assert i_run < i_inv < i_commit and i_inv < i_art                                      # etter pipelinen, før commit og deploy
    commit = steps[i_commit]
    assert "steps.invariants.outcome" in str(commit.get("if")) and "failure" in str(commit.get("if"))   # brudd stopper commit
    assert wf["jobs"]["deploy"]["needs"] in ("build", ["build"])                           # build feiler -> ingen deploy, siden står med gårsdagens tall


def test_live_tester_er_merket_og_utelatt_fra_vanlig_pytest():
    base = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", str(Path(__file__))]
    live_ = subprocess.run(base + ["-m", "live_logs"], capture_output=True, text=True, cwd=ROOT).stdout
    rest = subprocess.run(base + ["-m", "not live_logs"], capture_output=True, text=True, cwd=ROOT).stdout
    for n in ("invariant_a_live", "invariant_b_live", "invariant_c_live", "invariant_d_live", "bench_index_kjeden_i_alle_boeker_live", "nav_v0_tom_paa_rader_fra_og_med_0812"):
        assert n in live_ and n not in rest, n
    assert "invariant_d_negativ" in rest                                                   # negative tester kjører alltid


# ----------------------------------------------------------------- fx_kilde-kolonnen og NB-forrige på helligdager (AnalBot 14.12)
def _edit_fill(p: Path, order_id: str, **vals) -> None:
    rows = _rows(p)
    cols = list(rows[0])
    hit = 0
    for r in rows:
        if r["order_id"] == order_id and r["event"] == "fill":
            r.update(vals)
            hit += 1
    assert hit == 1
    lt = "\r\n" if b"\r\n" in p.read_bytes() else "\n"
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator=lt)
        w.writeheader()
        w.writerows(rows)


def test_fx_kilde_kolonnen_i_begge_boeker_og_tom_foer_0412():
    for _b, _n, t in BOOKS[:2]:
        rows = _rows(LIVE / t)
        assert list(rows[0])[-1] == "fx_kilde", t
        usd = [r for r in rows if r["event"] == "fill" and r["currency"] == "USD" and r["price_date"] >= "2026-12-04"]
        assert usd and all(r["fx_kilde"] == "NB" for r in usd), t
        assert all(r["fx_kilde"] == "" for r in rows if r not in usd), t
    assert (LIVE / "portfolio_trades.csv").exists() is False or "fx_kilde" in (LIVE / "portfolio_trades.csv").read_text().splitlines()[0]


def test_invariant_d_negativ_fx_kilde_nb_men_feil_kurs(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    assert fill_fx_mismatch(d, "2026-12-11") == []
    _edit_fill(p, "2026-12-10-0186", fx="9.942049980163574")                      # fx_kilde NB, men kjøretidskursen
    assert [(x[1], x[3]) for x in fill_fx_mismatch(d, "2026-12-11")] == [("2026-12-10-0186", "fx")]
    d = _copy_logs(tmp_path / "logs2")
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    _edit_fill(p, "2026-12-10-0186", fx_kilde="")                                  # riktig kurs, men fx_kilde mangler
    assert [(x[1], x[3]) for x in fill_fx_mismatch(d, "2026-12-11")] == [("2026-12-10-0186", "fx_kilde")]
    d = _copy_logs(tmp_path / "logs3")
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    _edit_fill(p, "2026-12-04-0155", fx_kilde="NB")                                # VRT 04.12 er fra 04.12 ... bruk et fyll før 04.12 i stedet
    rows = _rows(p)
    early = [r for r in rows if r["event"] == "fill" and r["currency"] == "USD" and r["price_date"] < "2026-12-04"][0]
    _edit_fill(p, "2026-12-04-0155", fx_kilde="NB")
    d2 = _copy_logs(tmp_path / "logs4")
    _edit_fill(d2 / "portfolio_kontroll_tilfeldig_v1_trades.csv", early["order_id"], fx_kilde="NB")
    assert any(x[3] == "fx_kilde skal være tom" for x in fill_fx_mismatch(d2, "2026-12-11"))


def _holiday_logs(tmp_path, name, nb_rows):
    d = _copy_logs(tmp_path / name)
    p = d / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    _edit_fill(p, "2026-12-10-0186", price_date="2026-12-24")                      # julaften: ingen NB-kurs
    fxnb = d / "portfolio_fx_norgesbank.csv"
    lt = "\r\n" if b"\r\n" in fxnb.read_bytes() else "\n"
    fxnb.write_bytes((lt.join(["date,usdnok,source,series,fetched"] + nb_rows) + lt).encode())
    return d, p


def test_invariant_d_nb_forrige_paa_helligdag_og_negativ(tmp_path):
    base = [l for l in (FROZEN_1412 / "portfolio_fx_norgesbank.csv").read_text().splitlines()[1:] if l]
    d, p = _holiday_logs(tmp_path, "h1", base)
    prev = max(r["date"] for r in _rows(d / "portfolio_fx_norgesbank.csv"))
    rate = P.fx_rates(d)[prev]
    assert not P.nb_bank_day("2026-12-24") and prev == "2026-12-11"
    _edit_fill(p, "2026-12-10-0186", fx=repr(rate), fx_kilde=f"NB_forrige:{prev}", shares="", nok_value="")
    r = [x for x in _rows(p) if x["order_id"] == "2026-12-10-0186" and x["event"] == "fill"][0]
    _edit_fill(p, "2026-12-10-0186", shares=r["shares"] or "1", nok_value=r["nok_value"] or "1")
    bad = [x for x in fill_fx_mismatch(d, "2026-12-31") if x[1] == "2026-12-10-0186"]
    assert [x[3] for x in bad] in ([], ["størrelse"]), bad                          # kurs og fx_kilde godtas (størrelse ikke tema her)
    _edit_fill(p, "2026-12-10-0186", fx_kilde="NB")                                 # sier NB, men 24.12 har ingen NB-kurs
    assert [x[3] for x in fill_fx_mismatch(d, "2026-12-31") if x[1] == "2026-12-10-0186"] == ["fx_kilde"]
    _edit_fill(p, "2026-12-10-0186", fx_kilde=f"NB_forrige:{prev}", fx="9.0")       # sier forrige, men feil kurs
    assert [x[3] for x in fill_fx_mismatch(d, "2026-12-31") if x[1] == "2026-12-10-0186"] == ["fx"]
    # vanlig bankdag uten publisert kurs ennå: ingen forrige-kurs er lov
    d2 = _copy_logs(tmp_path / "h2")
    p2 = d2 / "portfolio_kontroll_tilfeldig_v1_trades.csv"
    _edit_fill(p2, "2026-12-10-0186", price_date="2026-12-14", fx_kilde="NB_forrige:2026-12-11", fx="9.9131")
    assert [x[3] for x in fill_fx_mismatch(d2, "2026-12-31") if x[1] == "2026-12-10-0186"] == ["fx"]


def test_step_helligdag_bruker_nb_forrige_men_bankdag_uten_publisert_kurs_venter(tmp_path):
    assert P.fill_fx_source("USD", "2026-12-24", None, None, {"2026-12-23": 9.9}) == (9.9, "NB_forrige:2026-12-23")
    assert P.fill_fx_source("USD", "2026-12-25", None, None, {"2026-12-23": 9.9}) == (9.9, "NB_forrige:2026-12-23")
    assert P.fill_fx_source("USD", "2026-12-28", None, None, {"2026-12-23": 9.9}) == (None, "")          # bankdag, ikke publisert ennå
    assert P.fill_fx_source("USD", "2026-12-23", None, None, {"2026-12-23": 9.9}) == (9.9, "NB")
    assert P.fill_fx_source("USD", "2026-12-24", None, None, {"2026-12-23": 9.9, "2026-12-28": 9.7}) == (9.9, "NB_forrige:2026-12-23")
    assert P.fill_fx_source("NOK", "2026-12-24", None, None, {"2026-12-23": 9.9}) == (1.0, "")


def test_logmerge_godtar_fx_kilde_lagt_til_paa_slutten_men_ikke_endrede_rader(tmp_path):
    origin = tmp_path / "o.csv"
    ours = tmp_path / "u.csv"
    g = b"a,b\r\n1,2\r\n"
    origin.write_bytes(g)
    ours.write_bytes(b"a,b,fx_kilde\r\n1,2,\r\n3,4,NB\r\n")
    assert LM.trades_continues(ours.read_bytes(), g)
    ours.write_bytes(b"a,b,fx_kilde\r\n1,9,\r\n")
    assert not LM.trades_continues(ours.read_bytes(), g)
    ours.write_bytes(b"a,b,annet\r\n1,2,\r\n")
    assert not LM.trades_continues(ours.read_bytes(), g)


# ----------------------------------------------------------------- logmerge: rettede rader overstyrer origin fra gammel kode (AnalBot 14.12)
def _merge_case(tmp_path, origin_ref: str, mutate=None):
    import subprocess
    base = tmp_path / origin_ref
    ours, origin, work = base / "ours", base / "origin", base / "work"
    # «ours» = våre rettede logger før natt 14.12 (frosset kopi). De ekte loggene har fått origins ventende 14.12-rader
    # etter rebasen, og ville kollidere med testenes egne 14.12-rader.
    _copy_logs(ours, FROZEN_1412)
    shutil.copy(FROZEN_1412 / "portfolio_fill_rettelser.csv", ours / "portfolio_fill_rettelser.csv")
    origin.mkdir(parents=True)
    for f in ("portfolio_hoy_risiko_v1_trades.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv", "portfolio_hoy_risiko_v1_nav.csv",
              "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_nav.csv"):
        origin.joinpath(f).write_bytes(subprocess.check_output(["git", "show", f"{origin_ref}:logs/{f}"], cwd=ROOT))
    if mutate:
        mutate(origin)
    shutil.copytree(origin, work)
    msgs = LM.resolve_books(ours, origin, work)
    return ours, origin, work, msgs


def _same(a: Path, b: Path, f: str) -> bool:
    return (a / f).read_bytes() == (b / f).read_bytes()


BOOKFILES = ("portfolio_hoy_risiko_v1_trades.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv", "portfolio_hoy_risiko_v1_nav.csv",
             "portfolio_kontroll_tilfeldig_v1_nav.csv")


def test_logmerge_rettede_rader_overstyrer_origin_fra_gammel_kode(tmp_path):
    try:
        subprocess.run(["git", "cat-file", "-e", "3bf2874^{commit}"], cwd=ROOT, check=True, capture_output=True)
    except Exception:
        pytest.skip("3bf2874 ikke tilgjengelig")
    for ref in ("3bf2874", "5e2a4b2", "59cf622", "52596f2"):
        try:
            subprocess.run(["git", "cat-file", "-e", f"{ref}^{{commit}}"], cwd=ROOT, check=True, capture_output=True)
        except Exception:
            continue
        ours, origin, work, msgs = _merge_case(tmp_path, ref)
        for f in BOOKFILES:
            assert _same(work, ours, f), (ref, f)                        # de rettede radene vinner
        assert msgs and all("overstyrer origin" in m for m in msgs), (ref, msgs)


def test_logmerge_overstyring_negativ_andre_origin_rader_bevares(tmp_path):
    try:
        subprocess.run(["git", "cat-file", "-e", "3bf2874^{commit}"], cwd=ROOT, check=True, capture_output=True)
    except Exception:
        pytest.skip("3bf2874 ikke tilgjengelig")

    def change_other_nav(origin):
        p = origin / "portfolio_kontroll_tilfeldig_v1_nav.csv"
        b = p.read_bytes()
        assert b"kontroll_tilfeldig_v1,2026-12-02,1004603.24" in b
        p.write_bytes(b.replace(b"kontroll_tilfeldig_v1,2026-12-02,1004603.24", b"kontroll_tilfeldig_v1,2026-12-02,1004603.25", 1))

    ours, origin, work, msgs = _merge_case(tmp_path, "3bf2874", change_other_nav)
    for f in ("portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv"):
        assert _same(work, origin, f), f                                 # en annen origin-rad er endret: origin beholdes for boka
    assert any("origin beholdes" in m for m in msgs)

    def change_logged_field_to_unknown(origin):
        p = origin / "portfolio_hoy_risiko_v1_nav.csv"
        b = p.read_bytes()
        assert b",97.1438," in b
        p.write_bytes(b.replace(b",97.1438,", b",97.9999,", 1))            # HR 08.12 bench_index: verken gammel eller ny verdi

    ours, origin, work, msgs = _merge_case(tmp_path / "b", "3bf2874", change_logged_field_to_unknown)
    for f in ("portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"):
        assert _same(work, origin, f), f


def test_logmerge_overstyring_beholder_nye_origin_rader(tmp_path):
    try:
        subprocess.run(["git", "cat-file", "-e", "3bf2874^{commit}"], cwd=ROOT, check=True, capture_output=True)
    except Exception:
        pytest.skip("3bf2874 ikke tilgjengelig")

    def add_rows(origin):
        p = origin / "portfolio_kontroll_tilfeldig_v1_nav.csv"
        p.write_bytes(p.read_bytes() + b"kontroll_tilfeldig_v1,2026-12-14,,,149935.5,17,,,,,,,,,\r\n")
        t = origin / "portfolio_kontroll_tilfeldig_v1_trades.csv"
        t.write_bytes(t.read_bytes() + b"kontroll_tilfeldig_v1,order,2026-12-14-9999,2026-12-14,2026-12-14,AAPL,buy,x,2026-12-11,,USD,,,,,,,,,,,,,,,,\r\n")

    ours, origin, work, msgs = _merge_case(tmp_path, "3bf2874", add_rows)
    nav = (work / "portfolio_kontroll_tilfeldig_v1_nav.csv").read_bytes()
    tr = (work / "portfolio_kontroll_tilfeldig_v1_trades.csv").read_bytes()
    assert b"2026-12-14,,,149935.5" in nav and b"2026-12-14-9999" in tr           # origin-rader som bare finnes der beholdes
    assert b"980336.78" in nav                                                    # rettet rad fra oss
    assert b"384.8999938964844" in tr
