"""Faste data for snapshot-tid (30.12) og synkronisering av logger ved site_only."""
import copy
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from signaltool import site, since as SN, ov_changes as CHG

ROOT = Path(__file__).resolve().parents[1]
OSLO = ZoneInfo("Europe/Oslo")

# 2026-12-29 er tirsdag. Oslo stenger 16:25, sluttkursen er bekreftet 16:55.
SERIES = {
    "NY.OL": [("2026-12-18", 100.0), ("2026-12-28", 104.0), ("2026-12-29", 110.0)],
    "GAMMEL.OL": [("2026-12-18", 200.0), ("2026-12-28", 210.0), ("2026-12-29", 220.0)],
}


REAL_DT = dt.datetime
REAL_D = dt.date


class _Clock:
    now = REAL_DT(2026, 12, 29, 16, 54, tzinfo=OSLO)


class FrozenDatetime(REAL_DT):
    @classmethod
    def now(cls, tz=None):
        return _Clock.now.astimezone(tz) if tz is not None else _Clock.now.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return _Clock.now.astimezone(dt.timezone.utc).replace(tzinfo=None)


class FrozenDate(REAL_D):
    @classmethod
    def today(cls):
        return _Clock.now.date()


def freeze(monkeypatch, hh, mm):
    """Frys veggklokka i alle innlastede signaltool-moduler til 29.12.2026 hh:mm Oslo-tid."""
    _Clock.now = REAL_DT(2026, 12, 29, hh, mm, tzinfo=OSLO)
    for mod in [dt] + [m for n, m in list(sys.modules.items())
                      if (n == "signaltool" or n.startswith("signaltool.")) and m is not None]:
        for attr, val in list(vars(mod).items()):
            if val is REAL_DT:
                monkeypatch.setattr(mod, attr, FrozenDatetime)
            elif val is REAL_D:
                monkeypatch.setattr(mod, attr, FrozenDate)


@pytest.fixture(autouse=True)
def _restore_clock():
    yield
    # Moduler importert mens klokka var fryst kan ha tatt med seg den fryste klassen.
    for name, mod in [("datetime", dt)] + list(sys.modules.items()):
        if not (name == "datetime" or name == "signaltool" or name.startswith("signaltool.")) or mod is None:
            continue
        for attr, val in list(vars(mod).items()):
            if val is FrozenDatetime:
                setattr(mod, attr, REAL_DT)
            elif val is FrozenDate:
                setattr(mod, attr, REAL_D)


@pytest.fixture
def fixed_site(monkeypatch):
    from signaltool import risk
    import signaltool.portfolio  # last moduler før klokka fryses

    rows = [
        {"date": "2026-12-18", "ticker": "GAMMEL.OL", "category": "watch", "price": "200", "price_date": "2026-12-18"},
        {"date": "2026-12-29", "ticker": "GAMMEL.OL", "category": "watch", "price": "110", "price_date": "2026-12-29"},
        {"date": "2026-12-29", "ticker": "NY.OL", "category": "watch", "price": "110", "price_date": "2026-12-29"},
    ]
    by = {"2026-12-18": {"GAMMEL.OL"}, "2026-12-28": {"GAMMEL.OL"}, "2026-12-29": {"GAMMEL.OL", "NY.OL"}}
    monkeypatch.setattr(SN, "load", lambda *a, **k: copy.deepcopy(rows))
    monkeypatch.setattr(SN, "seen_dates", lambda *a, **k: {})
    monkeypatch.setattr(CHG, "by_date", lambda *a, **k: copy.deepcopy(by))
    monkeypatch.setattr(site.PC, "download", lambda tickers, *a, **k: copy.deepcopy(SERIES))
    monkeypatch.setattr(site.PC, "STALE", None)
    monkeypatch.setattr(site, "_index_closes", lambda *a, **k: {})
    monkeypatch.setattr(site.AN, "load", lambda *a, **k: {})
    monkeypatch.setattr(site.TL, "flag_map", lambda *a, **k: {})
    monkeypatch.setattr(risk, "refresh", lambda *a, **k: {})
    monkeypatch.setattr(site.EXD, "load_latest_risk", lambda *a, **k: {})
    monkeypatch.setattr(site.CG, "rows_for", lambda *a, **k: [])
    monkeypatch.setattr(site.SS, "line", lambda *a, **k: "")
    return {
        "date": "2026-12-29", "generated": "2026-12-29 16:50", "themes": [], "calendar": [],
        "tickers": [
            {"ticker": t, "name": t, "score": 1, "points": {}, "themes": [], "evidence": [], "flags": [],
             "why": "", "risks": "", "stats": {"close": None, "last_date": "2026-12-29"}}
            for t in SERIES
        ],
    }




def test_to_bygg_med_samme_snapshot_er_like_1654_og_1656(fixed_site, monkeypatch, tmp_path):
    """To fulle bygg før og etter 16:55: samme snapshot gir samme innkurs, siste kurs og tickersider."""
    from signaltool import sector_index, site_quality as Q

    monkeypatch.setattr(sector_index, "refresh", lambda *a, **k: None)
    monkeypatch.setattr(Q, "SECTION_OK", tmp_path / "ok.json")
    monkeypatch.setattr(site.FE, "_load_cat_rows", lambda *a, **k: [])
    monkeypatch.setattr(site.PBH, "all_traded_tickers", lambda *a, **k: set())
    generated = "2026-12-29 16:50"
    snap = {**copy.deepcopy(fixed_site), "generated": generated, "status": {}}
    results = []
    for i, (hh, mm) in enumerate(((16, 54), (16, 56))):
        freeze(monkeypatch, hh, mm)
        outdir = tmp_path / f"bygg{i}"
        monkeypatch.setattr(site, "SITE", outdir)
        s = copy.deepcopy(snap)
        site.build(s)
        tickers = {e["ticker"]: e for e in s["tickers"]}
        results.append({
            "prices": {t: {k: e.get(k) for k in ("_since", "_ret", "_px")} for t, e in tickers.items()},
            "html": {t: site.ticker_row(e) for t, e in tickers.items()},
            "chart": {t: json.loads((outdir / "data" / "kurs" / f"{site.slug(t)}.json").read_text()) for t in tickers},
        })

    assert results[0] == results[1]
    prices = results[0]["prices"]
    assert prices["NY.OL"]["_since"]["price"] is None
    assert prices["NY.OL"]["_since"]["entry_state"] == SN.WAIT
    assert prices["GAMMEL.OL"]["_ret"]["last"] == "2026-12-28"
    assert prices["GAMMEL.OL"]["_ret"]["r"] == pytest.approx(210.0 / 200.0 - 1)


@pytest.mark.parametrize("generated,expected_entry,expected_last", [
    ("2026-12-29 16:54", None, "2026-12-28"),
    ("2026-12-29 16:55", 110.0, "2026-12-29"),
    ("2026-12-29 17:00", 110.0, "2026-12-29"),
])
def test_innkurs_og_siste_kurs_kommer_fra_generated(fixed_site, monkeypatch, generated, expected_entry, expected_last):
    outputs = []
    for hh, mm in ((16, 54), (16, 56), (23, 30)):
        freeze(monkeypatch, hh, mm)
        s = site._prep(copy.deepcopy({**fixed_site, "generated": generated}))
        outputs.append([(e["_since"], e["_ret"]) for e in s["tickers"]])
    assert outputs[0] == outputs[1] == outputs[2]
    by = {t: v for t, v in zip(SERIES, outputs[0])}
    assert by["NY.OL"][0]["price"] == expected_entry
    assert by["GAMMEL.OL"][1]["last"] == expected_last


@pytest.mark.parametrize("hh,mm,closed", [(16, 54, False), (16, 56, True)])
def test_uten_generated_brukes_vanlig_klokke(fixed_site, monkeypatch, hh, mm, closed):
    freeze(monkeypatch, hh, mm)
    s = site._prep(copy.deepcopy({**fixed_site, "generated": ""}))
    assert (s["_sin"]["NY.OL"]["price"] == 110.0) is closed
    px = {"GAMMEL.OL": SERIES["GAMMEL.OL"]}
    last = site._last_closed({"ticker": "GAMMEL.OL", "stats": {}}, px, None)
    assert last[1] == ("2026-12-29" if closed else "2026-12-28")


SYNC = "Synkroniser logger fra origin/master"


def workflow_steps():
    return yaml.safe_load((ROOT / ".github/workflows/nightly.yml").read_text())["jobs"]["build"]["steps"]


def test_site_only_synkroniserer_logger_rett_for_fallback_bygg():
    steps = workflow_steps()
    names = [s.get("name") for s in steps]
    i = names.index(SYNC)
    assert names.index("Restore state cache") < i
    assert names[i + 1] == "Fallback site build"
    assert i < names.index("Fyll eller flagg ventende NAV-rader") < names.index("Invarianter mot loggene")
    assert names.index("Invarianter mot loggene") < names.index("Sanity check site before deploy")
    assert steps[i]["if"] == "inputs.site_only == true"
    assert not steps[i].get("continue-on-error")
    check = steps[names.index("Sanity check site before deploy")]
    assert check["run"] == "python -m signaltool check-site"
    assert not check.get("continue-on-error") and "if" not in check


def _clean_git_env():
    """Pre-push i en git-worktree setter GIT_DIR o.l. Testrepoene skal aldri berøre det ekte repoet."""
    local = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
             "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE", "GIT_CONFIG_PARAMETERS",
             "GIT_CONFIG_COUNT"}
    env = {k: v for k, v in os.environ.items() if k not in local and not k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.test",
                "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.test"})
    return env


def _git(cwd, *args):
    env = _clean_git_env()
    cwd = Path(cwd).resolve()
    env["GIT_CEILING_DIRECTORIES"] = str(cwd.parent)
    if args and args[0] not in ("init", "clone"):
        top = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=cwd, env=env, text=True).strip()
        assert Path(top).resolve() == cwd, (top, cwd)
    return subprocess.check_output(["git", *args], cwd=cwd, env=env, text=True, stderr=subprocess.STDOUT).strip()


def test_synkronisering_og_check_site_med_nyere_snapshot(tmp_path, monkeypatch, capsys):
    from signaltool import cli, sitecheck, config

    remote = tmp_path / "remote"
    remote.mkdir()
    _git(remote, "init", "-q", "-b", "master")
    _git(remote, "config", "user.name", "Test")
    _git(remote, "config", "user.email", "test@example.test")
    _git(remote, "config", "commit.gpgsign", "false")
    (remote / "logs").mkdir()
    header = "date,ticker,category\n"
    (remote / "logs/categories.csv").write_text(header + "2026-12-22,AAA.OL,watch\n")
    (remote / "logs/fjernet.csv").write_text("x\n")
    (remote / "kode.txt").write_text("original\n")
    _git(remote, "add", ".")
    _git(remote, "commit", "-qm", "gammel")

    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(remote), str(work))

    (remote / "logs/categories.csv").write_text(header + "2026-12-22,AAA.OL,watch\n2026-12-22,GEV,watch\n2026-12-22,JAREN.OL,watch\n")
    (remote / "logs/fjernet.csv").unlink()
    (remote / "logs/ny.csv").write_text("ny\n")
    (remote / "kode.txt").write_text("annen kode\n")
    _git(remote, "add", "-A")
    _git(remote, "commit", "-qm", "ny")

    out = work / "site"
    (out / "ticker").mkdir(parents=True)
    for t in ("AAA_OL", "GEV", "JAREN_OL"):
        (out / "ticker" / f"{t}.html").write_text("x")
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps({"date": "2026-12-22", "generated": "2026-12-22 14:00", "tickers": []}))
    log = work / "logs/categories.csv"

    before = sitecheck.log_page_problems(out, log, snap)
    assert before == [
        "ticker/GEV.html finnes, men tickeren er ikke i loggen 2026-12-22",
        "ticker/JAREN_OL.html finnes, men tickeren er ikke i loggen 2026-12-22",
    ]

    step = next(s for s in workflow_steps() if s.get("name") == SYNC)
    env = {**_clean_git_env(), "GIT_CEILING_DIRECTORIES": str(work.parent),
           "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")}
    assert _git(work, "rev-parse", "--show-toplevel") == str(work.resolve())
    run = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=work, env=env, text=True, capture_output=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert log.read_text() == (remote / "logs/categories.csv").read_text()
    assert (work / "logs/ny.csv").exists()
    assert not (work / "logs/fjernet.csv").exists()
    assert (work / "kode.txt").read_text().strip() == "original"
    assert sitecheck.log_page_problems(out, log, snap) == []

    # En side uten grunnlag stopper fortsatt deploy, og feilen viser snapshotets tidspunkt.
    (out / "ticker/STRAY.html").write_text("x")
    problems = sitecheck.log_page_problems(out, log, snap)
    assert problems == ["ticker/STRAY.html finnes, men tickeren er ikke i loggen 2026-12-22"]
    monkeypatch.setattr(config, "ROOT", work)
    monkeypatch.setattr(sitecheck, "check", lambda *a, **k: problems)
    monkeypatch.setattr(sitecheck, "_snap_path", lambda snap_arg: snap)
    monkeypatch.setattr(sitecheck, "print_flyt_warnings", lambda *a, **k: None)
    with pytest.raises(SystemExit) as ex:
        cli.main(["check-site"])
    assert ex.value.code == 1
    assert "snapshot generated=2026-12-22 14:00" in capsys.readouterr().out


@pytest.fixture
def flyt_live(tmp_path):
    root = tmp_path / "root"
    (root / "flyt").mkdir(parents=True)
    logs = root / "logs"
    logs.mkdir()
    nodes = [
        {"id": "INN.OL", "type": "ticker", "ticker": "INN.OL"},
        {"id": "UTE.OL", "type": "ticker", "ticker": "UTE.OL"},
        {"id": "vare", "type": "vare"},
    ]
    edges = [{"fra": t, "til": "vare", "lag": "selskap", "publisert": True} for t in ("INN.OL", "UTE.OL")]
    (root / "flyt/noder.json").write_text(json.dumps(nodes))
    (root / "flyt/kanter.json").write_text(json.dumps(edges))
    (logs / "list_members.csv").write_text("date,ticker\n2026-12-29,INN.OL\n")
    snap = root / "data/snapshots/latest.json"
    snap.parent.mkdir(parents=True)
    snap.write_text(json.dumps({"date": "2026-12-29", "generated": "2026-12-29 18:00"}))
    out = root / "site"
    (out / "ticker").mkdir(parents=True)
    (out / "ticker/INN_OL.html").write_text('<p class="flyt-jump"><a class="flyt-l" href="../flyt.html?fokus=INN.OL">Flyt</a></p>')
    (out / "ticker/UTE_OL.html").write_text('<p class="flyt-jump"></p>')
    return root, logs, out


def test_flyt_advarsel_ved_avvik_mellom_graf_og_liste(flyt_live):
    from signaltool.sitecheck import flyt_warnings
    root, logs, out = flyt_live

    w = flyt_warnings(out, root=root, logs=logs)
    assert len(w) == 1 and "UTE.OL" in w[0]
    assert not any("ingen rangert ticker" in x for x in w)

    (logs / "list_members.csv").write_text("date,ticker\n2026-12-29,ANNEN.OL\n")
    w = flyt_warnings(out, root=root, logs=logs)
    assert any("ingen rangert ticker har publisert selskapskant" in x for x in w)
    assert any("Flyt-lenker" in x and "INN_OL" in x for x in w)

    (logs / "list_members.csv").write_text("date,ticker\n2026-12-28,INN.OL\n2026-12-28,UTE.OL\n")
    edges = json.loads((root / "flyt/kanter.json").read_text())
    edges.append({"fra": "INN.OL", "til": "mangler", "publisert": True})
    (root / "flyt/kanter.json").write_text(json.dumps(edges))
    w = flyt_warnings(out, root=root, logs=logs)
    assert any("lista er fra 2026-12-28" in x for x in w)
    assert any("noder som mangler" in x for x in w)
    assert any("Flyt-lenker" in x and "UTE_OL" in x for x in w)


@pytest.mark.parametrize("broken", [False, True])
def test_flyt_advarsel_stopper_aldri_check_site(flyt_live, monkeypatch, capsys, broken):
    from signaltool import cli, config, sitecheck
    root, logs, out = flyt_live
    (logs / "list_members.csv").write_text("date,ticker\n2026-12-29,ANNEN.OL\n")
    if broken:
        (root / "flyt/noder.json").write_text("ikke json")
    original = sitecheck.flyt_warnings
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(sitecheck, "flyt_warnings", lambda s: original(s, root=root, logs=logs))
    monkeypatch.setattr(sitecheck, "check", lambda *a, **k: [])
    with pytest.raises(SystemExit) as ex:
        cli.main(["check-site"])
    assert ex.value.code == 0
    text = capsys.readouterr().out
    assert "::warning::site check flyt:" in text
    assert "site check: OK" in text
