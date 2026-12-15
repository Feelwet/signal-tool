"""Pre-push-unntaket (scripts/prepush_kjente_unntak.py): smalt, med negative tester. Ingen full suite."""
import importlib.util

import pytest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("kjente_unntak", ROOT / "scripts" / "prepush_kjente_unntak.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)

DAG = date(2026, 12, 15)
INV_OK = [("hoy_risiko_v1", "2026-12-14", ""), ("kontroll_tilfeldig_v1", "2026-12-14", "")]
SPACE_OK = (set(K.SPACE_BG_SETT), set(), True)


def _junit(tmp_path, cases):
    """cases: [(classname, name, 'failure'|'error'|None)]"""
    body = ""
    for cls, name, kind in cases:
        inner = f"<{kind} message='x'/>" if kind else ""
        body += f"<testcase classname='{cls}' name='{name}'>{inner}</testcase>"
    p = tmp_path / "j.xml"
    p.write_text(f"<testsuites><testsuite tests='{len(cases)}'>{body}</testsuite></testsuites>")
    return p


INV = ("tests.test_navfyll_1312", "test_invariant_a_live_ingen_tom_nav_uten_flagg", "failure")
SPC = ("tests.test_space_bg_1412", "test_space_bg_matches_mock_if_present", "failure")


def _v(tmp_path, cases, rc=1, today=DAG, inv=INV_OK, space=SPACE_OK):
    return K.vurder(_junit(tmp_path, cases), rc, ROOT, today=today, avvik_fn=lambda r: inv, space_fn=lambda r: space)


def test_positiv_to_kjente_feil_slipper_gjennom(tmp_path):
    ok, msg = _v(tmp_path, [INV, SPC])
    assert ok, msg
    assert msg == [f"KJENT UNNTAK brukt: {K.INVARIANT_A}", f"KJENT UNNTAK brukt: {K.SPACE_BG}"]


def test_positiv_ekte_data_invariant_a_er_bare_tom_1412_hr_og_kontroll():
    ok, why = K.invariant_a_ok(K.invariant_a_avvik(ROOT))
    assert ok, why


@pytest.mark.prehook_local
def test_positiv_ekte_data_space_bg(tmp_path):
    """De to kjente feilene mot ekte data. Blokkerer hvis manglende regler ikke er nøyaktig SPACE-MENU-settet."""
    ok, msg = K.vurder(_junit(tmp_path, [INV, SPC]), 1, ROOT, today=DAG)
    assert ok, msg


def test_negativ_ukjent_feilende_test_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [INV, SPC, ("tests.test_annet", "test_noe", "failure")])
    assert not ok


def test_negativ_liknende_navn_er_ikke_nodeid_likhet(tmp_path):
    ok, _ = _v(tmp_path, [("tests.test_navfyll_1312", "test_invariant_a_live_ingen_tom_nav_uten_flagg_x", "failure")])
    assert not ok


def test_negativ_invariant_a_annen_bok_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [INV], inv=INV_OK + [("rules_v1", "2026-12-14", "")])
    assert not ok


def test_negativ_invariant_a_annen_dato_1512_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [INV], inv=[("hoy_risiko_v1", "2026-12-15", "")])
    assert not ok


def test_negativ_invariant_a_nav_ikke_tom_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [INV], inv=[("hoy_risiko_v1", "2026-12-14", "1000.0")])
    assert not ok


def test_negativ_space_bg_ekstra_regel_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [SPC], space=(set(K.SPACE_BG_SETT) | {".sb-track{position:fixed}"}, set(), True))
    assert not ok


def test_negativ_space_bg_endret_linje_blokkerer(tmp_path):
    ok, _ = _v(tmp_path, [SPC], space=(set(K.SPACE_BG_SETT), {"x"}, False))
    assert not ok


def test_negativ_utlopt_1812_blokkerer(tmp_path):
    assert _v(tmp_path, [INV, SPC], today=date(2026, 12, 17))[0]
    assert not _v(tmp_path, [INV, SPC], today=date(2026, 12, 18))[0]


def test_negativ_error_collection_error_og_null_tester_blokkerer(tmp_path):
    assert not _v(tmp_path, [INV, ("tests.test_x", "test_y", "error")])[0]
    assert not _v(tmp_path, [INV, SPC], rc=2)[0]
    assert not _v(tmp_path, [INV, SPC], rc=5)[0]
    assert not _v(tmp_path, [])[0]


SCROLL_LINJE = ".sb-track[hidden]{display:none}"


def _c380e2f_lagte_linjer() -> set[str]:
    import subprocess
    r = subprocess.run(["git", "show", "c380e2f", "--", "signaltool/space_bg.css"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, f"c380e2f finnes ikke eller kan ikke leses: {r.stderr.strip()}"   # feiler, hoppes ikke over
    return {l[1:] for l in r.stdout.splitlines() if l.startswith("+") and not l.startswith("+++")}


@pytest.mark.prehook_local
def test_space_bg_settet_er_noyaktig_linjene_c380e2f_legger_til():
    lagt = _c380e2f_lagte_linjer()
    assert len(lagt) == 21
    assert set(K.SPACE_BG_SETT) == lagt


def test_negativ_space_bg_en_space_scroll_linje_for_lite_blokkerer(tmp_path):
    assert SCROLL_LINJE in K.SPACE_BG_SETT
    ok, _ = _v(tmp_path, [SPC], space=(set(K.SPACE_BG_SETT) - {SCROLL_LINJE}, set(), True))
    assert not ok


def test_prehook_local_star_pa_noyaktig_to_tester():
    """AST-skann av tests/: markøren prehook_local skal stå på nøyaktig 2 tester, og bare de to avtalte."""
    import ast
    merket = []
    for f in sorted((ROOT / "tests").rglob("test_*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in node.decorator_list:
                    if ast.unparse(d) in ("pytest.mark.prehook_local", "prehook_local"):
                        merket.append(f"{f.name}::{node.name}")
    assert sorted(merket) == ["test_prepush_kjente_unntak.py::test_positiv_ekte_data_space_bg",
                              "test_prepush_kjente_unntak.py::test_space_bg_settet_er_noyaktig_linjene_c380e2f_legger_til"], merket
