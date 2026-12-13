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

from signaltool import handelskalender as HK
from signaltool import logmerge as LM
from signaltool import portfolio as P
from signaltool import portfolio_books as PB

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "logs"
FROZEN = Path(__file__).resolve().parent / "data" / "logs_0712"     # 07.12 ventende (tom nav, 10 ufylte ordrer fra 05.12)
BOOKS = (("hoy_risiko_v1", "portfolio_hoy_risiko_v1_nav.csv", "portfolio_hoy_risiko_v1_trades.csv"),
         ("kontroll_tilfeldig_v1", "portfolio_kontroll_tilfeldig_v1_nav.csv", "portfolio_kontroll_tilfeldig_v1_trades.csv"),
         ("rules_v1", "portfolio_nav.csv", "portfolio_trades.csv"))


def _as_of() -> str:
    """Siste dato som skal være ferdig: i går (dagens nattkjøring har ikke gått når testene kjører)."""
    return (date.today() - timedelta(days=1)).isoformat()


def _rows(p):
    return list(csv.DictReader(open(p, newline=""))) if Path(p).exists() else []


def _copy_logs(dst: Path, src: Path = LIVE) -> Path:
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
def test_nav_v0_tom_paa_rader_etter_0712_i_alle_boeker():
    for _b, n, _t in BOOKS:
        for r in _rows(LIVE / n):
            if r["date"] > "2026-12-07":
                assert r["nav_v0"] == "", (n, r["date"], r["nav_v0"])


def test_recompute_fyller_ikke_nav_v0_paa_nye_rader(tmp_path):
    root = tmp_path
    shutil.copytree(ROOT / "logs", root / "logs")
    shutil.copytree(ROOT / "scripts", root / "scripts")
    (root / "signaltool").symlink_to(ROOT / "signaltool")
    subprocess.run([sys.executable, "scripts/recompute_nav.py"], cwd=root, check=True, capture_output=True)
    for _b, n, _t in BOOKS:
        for r in _rows(root / "logs" / n):
            if r["date"] > "2026-12-07":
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


def _snap_bench(day, logs, price_day):
    cl = _close_on(LIVE, list(LIVE.glob("portfolio_*trades.csv")), price_day)
    held = set()
    for tp in logs.glob("portfolio_*trades.csv"):
        s = P.state(P._read(tp))
        held |= set(s["open"]) | {o["ticker"] for o in s["pending"].values()}
    snap = {"date": day, "generated": f"{day} 23:00",
            "tickers": [{"ticker": t, "category": "kjop", "score": 1.0, "cat_flags": {},
                         "stats": {"close": cl.get(t), "last_date": price_day}} for t in sorted(held) if cl.get(t)]}
    bench = {"osebx": cl.get("OSEBX.OL"), "spx": cl.get("^GSPC"), "fx_nb": {},
             "hist": {"OSEBX.OL": {price_day: cl.get("OSEBX.OL")}, "^GSPC": {price_day: cl.get("^GSPC")}}}
    return snap, bench


def _run(logs, day, price_day, usd=9.86):
    snap, bench = _snap_bench(day, logs, price_day)
    PB.run(snap, {}, usd, bench, logs=logs, fx={})


def _pending_0712(tmp_path) -> Path:
    d = tmp_path / "logs"
    shutil.copytree(FROZEN, d)
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv"):
        shutil.copy(LIVE / n, d / n)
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
        assert len(r) == 1 and P.complete_row(r[0]) and r[0]["nav_v0"] == "", (book, r)
    after = {f.name: f.read_bytes() for f in d.glob("portfolio_*")}
    _run(d, "2026-12-07", "2026-12-07")                          # ny kjøring samme dag: ingenting dupliseres
    assert {f.name: f.read_bytes() for f in d.glob("portfolio_*")} == after


def test_step_beholder_linjeskift_i_nav_og_kursloggen_noekles_paa_ticker_og_price_date(tmp_path):
    d = _copy_logs(tmp_path / "logs")
    for n in ("portfolio_closes_backfill.csv", "portfolio_fx_norgesbank.csv", "portfolio_corrections.csv", "portfolio_closes.csv"):
        shutil.copy(LIVE / n, d / n)
    crlf = {n: b"\r\n" in (d / n).read_bytes() for _b, n, _t in BOOKS}
    _run(d, "2026-12-14", "2026-12-11")
    for _b, n, _t in BOOKS:
        b = (d / n).read_bytes()
        assert (b"\r\n" in b) == crlf[n] and (b.count(b"\r\n") in (0, b.count(b"\n"))), n          # ikke blandet, ikke endret
    keys = [(r["ticker"], r["price_date"]) for r in _rows(d / "portfolio_closes.csv")]
    new = keys[len(_rows(LIVE / "portfolio_closes.csv")):]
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
    live_nav, live_tr = (LIVE / n).read_text(), (LIVE / t).read_text()
    rows = _rows(LIVE / n)
    stale = live_nav.replace("1025156.07", "1025156.00")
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
        shutil.copy(LIVE / n, d / n)
    _run(d, "2026-12-14", "2026-12-11")
    for book, n, t in BOOKS:
        old = [l for l in (origin / n).read_bytes().split(b"\n") if l]
        new = [l for l in (d / n).read_bytes().split(b"\n") if l]
        assert new[:len(old)] == old, f"{book}: endelige rader endret"              # alt som fantes er uendret (byte for byte)
        tb = (origin / t).read_bytes() if (origin / t).exists() else b""
        if tb:
            assert (d / t).read_bytes().startswith(tb)
    work = _copy_logs(tmp_path / "work")
    assert LM.resolve_books(d, origin, work) == []
    for _b, n, t in BOOKS:
        assert (work / n).read_bytes() == (d / n).read_bytes()
        if (d / t).exists():
            assert (work / t).read_bytes() == (d / t).read_bytes()
