"""AnalBot 28.11 runde 3 (4): ukentlig henting, driverdatoer fra kilden, 8-dagers varsel, frossen liste urørt."""
import pytest
import hashlib, json
from datetime import date
from pathlib import Path
from signaltool import sectors as S

ROOT = Path(__file__).resolve().parent.parent
FORWARD = ROOT / "logs" / "sector_forward.json"
# md5 av frosset liste (frosset 2026-10-24, logs/sector_forward.json). Endres den, feiler testen – den skal aldri røres.
FORWARD_MD5 = "f325984b61fce56ed668d4ef71fd178a"


@pytest.mark.live_logs
def test_frossen_liste_urort():
    assert hashlib.md5(FORWARD.read_bytes()).hexdigest() == FORWARD_MD5
    doc = json.loads(FORWARD.read_text())
    assert doc["frozen"] == "2026-10-24" and doc["clear"]


@pytest.mark.live_logs
def test_fetch_all_rorer_ikke_frysingen(tmp_path, monkeypatch):
    before = FORWARD.read_bytes()
    monkeypatch.setattr(S, "fetch_one", lambda t: {"ticker": t, "name": t})
    doc = S.fetch_all(tmp_path / "f.json", fetchers={"yahoo": lambda i: {"date": "2026-11-27", "value": 1.0, "series": i},
                                                     "norgesbank": lambda i: {"date": "2026-11-26", "value": 2.0, "series": i}})
    assert FORWARD.read_bytes() == before
    assert doc["drivers"]["energi:0"]["date"] == "2026-11-27" and doc["drivers"]["bank:0"]["date"] == "2026-11-26"
    # freeze_forward skriver aldri over en eksisterende frysing
    assert S.freeze_forward({"asof": "2099-01-01", "data": {}}, path=FORWARD) == json.loads(before)
    assert FORWARD.read_bytes() == before


def test_driverdato_fra_kilden_og_mangler_data():
    fund = {"asof": "2026-11-28", "fetched": "2026-11-28 18:00", "drivers": {"energi:0": {"date": "2026-11-27"}}, "data": {}}
    h = S.sector_html("energi", fund)
    assert "dato: 2026-11-27" in h and "2026-10-24</div>" not in h
    assert h.count("dato: Mangler data") == 2           # TTF (ikke hentet i fixture) og investeringer: ingen dato diktes opp
    assert "drivers_asof" not in Path(S.__file__).read_text()


def test_feilende_kilde_beholder_forrige_dato_eller_utelater():
    def boom(i):
        raise RuntimeError("nede")
    out = S.fetch_drivers({"energi:0": {"date": "2026-11-20", "value": 9}}, {"yahoo": boom, "norgesbank": boom})
    assert out == {"energi:0": {"date": "2026-11-20", "value": 9}}      # gammel dato beholdt, ingenting nytt diktet opp


def test_varsel_over_8_dager():
    t = date(2026, 11, 28)
    assert not S.fund_stale("2026-11-20", t) and S.fund_stale("2026-11-19", t) and S.fund_stale(None, t)
    assert S.FUND_STALE_DAYS == 8


def test_ukentlig_workflow_finnes():
    y = (ROOT / ".github" / "workflows" / "sektorer_ukentlig.yml").read_text()
    assert "cron" in y and "python3 -m signaltool.sectors" in y and "signaltool/sector_fundamentals.json" in y
    assert "sector_forward" not in y.replace("# ", "") or "git add signaltool/sector_fundamentals.json" in y
    assert "git add -A" not in y and "git add ." not in y
