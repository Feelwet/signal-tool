"""Faste data: intradagskurs brukes aldri som sluttkurs, og Flyt-advarsel kommer bare ved endret antall eller 0."""
import copy
import datetime as dt
from pathlib import Path

import pytest
import yaml

from test_kodefiks_3012 import fixed_site, flyt_live, _restore_clock  # noqa: F401  (faste fixtures)
from signaltool import site, since as SN, ov_changes as CHG

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("generated", ["2026-11-10 14:29", "2026-11-10 16:25", "2026-11-10 16:54"])
def test_intradagskurs_i_snapshot_vises_aldri_som_sluttkurs(fixed_site, monkeypatch, generated):
    t = "SCANA.OL"
    series = {t: [("2026-11-02", 1.20), ("2026-11-09", 1.40), ("2026-11-10", 1.44)]}
    e = {"ticker": t, "name": t, "score": 1, "points": {}, "themes": [], "evidence": [], "flags": [],
         "why": "", "risks": "", "stats": {"close": 1.46, "last_date": "2026-11-10"}}
    gen = site._gen_time({"generated": generated})
    assert site._last_closed(e, series, gen) == (1.40, "2026-11-09")

    rows = [
        {"date": "2026-11-02", "ticker": t, "category": "watch", "price": "1.20", "price_date": "2026-11-02"},
        {"date": "2026-11-10", "ticker": t, "category": "watch", "price": "1.46", "price_date": "2026-11-10"},
    ]
    monkeypatch.setattr(SN, "load", lambda *a, **k: copy.deepcopy(rows))
    monkeypatch.setattr(CHG, "by_date", lambda *a, **k: {"2026-11-02": {t}, "2026-11-09": {t}, "2026-11-10": {t}})
    monkeypatch.setattr(site.PC, "download", lambda *a, **k: copy.deepcopy(series))
    snap = {**copy.deepcopy(fixed_site), "date": "2026-11-10", "generated": generated, "tickers": [copy.deepcopy(e)]}
    out = site._prep(snap)["tickers"][0]
    assert out["_ret"]["last"] == "2026-11-09"
    assert out["_since"]["price"] == 1.20
    assert out["_ret"]["r"] == pytest.approx(1.40 / 1.20 - 1)
    html = SN.ret_cell(out["_ret"], out["_since"])
    assert 'data-last="2026-11-09"' in html
    assert "1,46" not in html and "1.46" not in html


def test_flyt_varsel_bare_ved_endret_antall_eller_null(flyt_live, monkeypatch, tmp_path):
    from signaltool import sitecheck as C

    root, logs, out = flyt_live
    original = C.flyt_warnings
    monkeypatch.setattr(C, "flyt_warnings", lambda s: original(s, root=root, logs=logs))
    paths = (tmp_path / "state" / "logs" / "flyt_varsel.csv", tmp_path / "state" / "cache" / "flyt_varsel.csv")
    clock = iter(range(1, 100))

    def run(tickers, p=paths):
        (logs / "list_members.csv").write_text("date,ticker\n" + "".join(f"2026-12-29,{t}\n" for t in tickers))
        now = dt.datetime(2026, 12, 30, 1, 0, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=next(clock))
        return C.run_flyt_warnings(out, paths=p, persist=True, now=now)

    # Første kjøring lagrer utgangspunktet uten å varsle.
    assert run(["INN.OL"]) == []
    assert [C.parse_flyt_state(p.read_text())[1] for p in paths] == [1, 1]
    saved = [p.read_text() for p in paths]

    # Uendret antall: ingen advarsel, også om andre selskaper står utenfor lista.
    assert run(["INN.OL"]) == []
    assert run(["INN.OL", "ANNEN.OL"]) == []
    assert [p.read_text() for p in paths] == saved

    w = run(["INN.OL", "UTE.OL"])
    assert w and "endret fra 1 til 2" in w[0]
    assert run(["INN.OL", "UTE.OL"]) == []

    # 0 varsler hver gang.
    w = run(["ANNEN.OL"])
    assert any("endret fra 2 til 0" in x for x in w)
    w = run(["ANNEN.OL"])
    assert any("ingen rangert ticker har publisert selskapskant" in x for x in w)

    w = run(["INN.OL"])
    assert any("endret fra 0 til 1" in x for x in w)

    # site_only lagret bare cachen: nyeste av de to lagrene brukes.
    git_old = paths[0].read_text()
    assert any("endret fra 1 til 2" in x for x in run(["INN.OL", "UTE.OL"], p=(paths[1],)))
    paths[0].write_text(git_old)
    assert run(["INN.OL", "UTE.OL"]) == []
    assert C.parse_flyt_state(paths[0].read_text())[1] == 2

    # Mangler eller ødelagt den ene kopien: den andre brukes.
    paths[1].write_text("ødelagt")
    assert run(["INN.OL", "UTE.OL"]) == []
    assert C.parse_flyt_state(paths[1].read_text())[1] == 2
    paths[0].unlink()
    assert any("endret fra 2 til 1" in x for x in run(["INN.OL"]))


def test_skrivefeil_for_flyt_antall_stopper_ikke_check_site(flyt_live, monkeypatch, tmp_path, capsys):
    from signaltool import cli, config, sitecheck as C

    root, logs, out = flyt_live
    blocked = tmp_path / "fil"
    blocked.write_text("ikke en mappe")
    original = C.flyt_warnings
    monkeypatch.setattr(C, "flyt_warnings", lambda s: original(s, root=root, logs=logs))
    monkeypatch.setattr(C, "flyt_state_files", lambda: (blocked / "a.csv", blocked / "b.csv"))
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(C, "check", lambda *a, **k: [])
    monkeypatch.setenv("SIGNAL_FLYT_PERSIST", "1")
    with pytest.raises(SystemExit) as ex:
        cli.main(["check-site"])
    assert ex.value.code == 0
    text = capsys.readouterr().out
    assert "kunne ikke lagre forrige Flyt-antall" in text
    assert "site check: OK" in text


def test_flyt_antall_lagres_i_workflow_og_flettes():
    from signaltool.logmerge import merge

    steps = yaml.safe_load((ROOT / ".github/workflows/nightly.yml").read_text())["jobs"]["build"]["steps"]
    names = [s.get("name") for s in steps]
    i = names.index("Sanity check site before deploy")
    assert names[i - 1] == "Hent forrige Flyt-antall"
    assert names[i + 1] == "Lagre Flyt-antall"
    assert steps[i]["env"]["SIGNAL_FLYT_PERSIST"] == "1"
    assert steps[i - 1]["continue-on-error"] is True and steps[i + 1]["continue-on-error"] is True
    assert steps[i - 1]["with"]["path"] == steps[i + 1]["with"]["path"] == ".flyt-varsel-cache"
    commit = next(s for s in steps if s.get("name") == "Commit forward log")
    files = commit["run"].split('FILES="', 1)[1].split('"', 1)[0].split()
    assert "logs/flyt_varsel.csv" in files

    old = "key,count,checked_at\nflyt,1,2026-12-29T18:00:00+00:00\n"
    new = "key,count,checked_at\nflyt,0,2026-12-30T01:00:00+00:00\n"
    assert merge(new, old, "logs/flyt_varsel.csv") == new
    assert merge(old, new, "logs/flyt_varsel.csv") == new
    assert merge("ødelagt", old, "logs/flyt_varsel.csv") == old
