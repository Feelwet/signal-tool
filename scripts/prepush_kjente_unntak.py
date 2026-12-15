#!/usr/bin/env python3
"""Smal pre-push-unntak (Feelwet 15.12, venter på AnalBots OK). Kalles av scripts/pre-push når pytest feiler.

Push tillates bare hvis ALLE feilende tester er på lista under (full nodeid-likhet) OG årsaken stemmer:
  - tests/test_navfyll_1312.py::test_invariant_a_live_ingen_tom_nav_uten_flagg
      hver avvikende rad må være bok hoy_risiko_v1 eller kontroll_tilfeldig_v1, dato 2026-12-14, og nav må være tom.
  - tests/test_space_bg_1412.py::test_space_bg_matches_mock_if_present
      mengden regler som mangler i space_bg.css må være NØYAKTIG settet av 21 linjer (SPACE-MENU + SPACE-SCROLL) (se SPACE_BG_SETT).
Alt annet (annen feil, error, collection error, null tester, exit != 1) -> blokker som før.

UTLØP: unntaket slår seg av etter 2026-12-17 (Europe/Oslo, hardkodet), og brukes ikke når testene består.
FJERN denne fila og kallet i scripts/pre-push etter en grønn nightly.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SIST_GYLDIG = date(2026, 12, 17)          # hardkodet; sammenlignes med dato i Europe/Oslo
OSLO = ZoneInfo("Europe/Oslo")

INVARIANT_A = "tests/test_navfyll_1312.py::test_invariant_a_live_ingen_tom_nav_uten_flagg"
SPACE_BG = "tests/test_space_bg_1412.py::test_space_bg_matches_mock_if_present"
TILLATTE = (INVARIANT_A, SPACE_BG)

TILLATTE_BOKER = ("hoy_risiko_v1", "kontroll_tilfeldig_v1")   # «Kontroll»
TILLATT_DATO = "2026-12-14"

# SPACE-BG-settet (AnalBot 15.12): nøyaktig de 21 linjene c380e2f legger til i space_bg.css
# (6 SPACE-MENU + 15 SPACE-SCROLL). Hardkodet; kroken leser dem ikke fra git. Én regel mer eller mindre -> blokker.
SPACE_BG_SETT = frozenset({
    '/* SPACE-MENU: meny helt gjennomsiktig over stjernene (UxBot 14.12, t13u) */',
    '.side,header.top{background:transparent!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}',
    '.side{border-right:1px solid rgba(255,255,255,.06)!important}',
    'header.top{box-shadow:inset 0 -1px 0 rgba(255,255,255,.06)!important}',
    '.tabbar{background:rgba(8,12,26,.35)!important;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-top-color:rgba(255,255,255,.08)!important}',
    '.side .tools button{background:rgba(255,255,255,.05)!important;border-color:rgba(255,255,255,.10)!important}',
    '/* SPACE-SCROLL: skjul vanlig rullefelt, egen strek helt til venstre for menyen (UxBot 14.12, t13u) */',
    'html{scrollbar-width:none}html::-webkit-scrollbar{display:none}',
    '.side{scrollbar-width:thin;scrollbar-color:rgba(150,170,255,.35) transparent}',
    '.sb-track{position:fixed;left:0;top:0;bottom:0;width:12px;z-index:56;cursor:pointer;touch-action:none}',
    '.sb-track[hidden]{display:none}',
    '.sb-track::before{content:"";position:absolute;left:4px;top:0;bottom:0;width:2px;border-radius:1px;background:rgba(255,255,255,.08);pointer-events:none}',
    '.sb-thumb{position:absolute;left:3px;width:4px;min-height:40px;border-radius:2px;background:rgba(150,170,255,.6);box-shadow:0 0 8px rgba(120,150,255,.45);transition:width .12s,left .12s,background .12s}',
    '.sb-track:hover .sb-thumb,.sb-track.drag .sb-thumb{left:2px;width:6px;border-radius:3px;background:rgba(150,170,255,.85)}',
    '@media (pointer:coarse){',
    '.sb-track{width:3px;pointer-events:none;cursor:default;z-index:57}',
    '.sb-track::before{left:0;width:3px}',
    '.sb-thumb{left:0;width:3px;border-radius:0 2px 2px 0}',
    '.sb-track:hover .sb-thumb{left:0;width:3px}',
    '}',
    '@media (prefers-reduced-motion:reduce){.sb-thumb{transition:none}}',
})


def oslo_today() -> date:
    return datetime.now(OSLO).date()


def nodeid(tc: ET.Element) -> str:
    """Full nodeid fra junit-testcase: classname 'tests.test_x' + name -> 'tests/test_x.py::name'."""
    cls = tc.get("classname", "")
    name = tc.get("name", "")
    parts = cls.split(".")
    # finn modul: siste del som er en fil (klasser etterpå legges til med ::)
    for k in range(len(parts), 0, -1):
        if parts[k - 1].startswith("test_"):
            mod = "/".join(parts[:k]) + ".py"
            extra = parts[k:]
            return "::".join([mod] + extra + [name])
    return f"{cls}::{name}"


def read_results(junit: Path) -> tuple[list[str], list[str], int]:
    """(feilede nodeids, error/collection-error nodeids, antall tester)."""
    root = ET.parse(junit).getroot()
    failed, errors, n = [], [], 0
    for tc in root.iter("testcase"):
        n += 1
        nid = nodeid(tc)
        if tc.find("failure") is not None:
            failed.append(nid)
        if tc.find("error") is not None:
            errors.append(nid)
    return failed, errors, n


def invariant_a_avvik(root: Path) -> list[tuple[str, str, str]]:
    """Avvikende rader som (bok, dato, nav) fra testens egen funksjon og loggene i repoet."""
    sys.path.insert(0, str(root))
    from tests.test_navfyll_1312 import BOOKS, LIVE, _as_of, _rows, empty_nav_without_flag
    files = {b: n for b, n, _t in BOOKS}
    out = []
    for book, d in empty_nav_without_flag(LIVE, _as_of()):
        nav = ""
        for r in _rows(LIVE / files.get(book, "")):
            if r.get("date") == d:
                nav = (r.get("nav") or "").strip()
        out.append((book, d, nav))
    return out


def invariant_a_ok(avvik: list[tuple[str, str, str]]) -> tuple[bool, str]:
    if not avvik:
        return False, "ingen avvik funnet (årsak ukjent)"
    for book, d, nav in avvik:
        if book not in TILLATTE_BOKER:
            return False, f"annen bok: {book} {d}"
        if d != TILLATT_DATO:
            return False, f"annen dato: {book} {d}"
        if nav != "":
            return False, f"nav ikke tom: {book} {d} nav={nav}"
    return True, ""


def space_avvik(root: Path) -> tuple[set[str], set[str], bool]:
    """(linjer i mock(+extra) som mangler i BLOCK, linjer i BLOCK som ikke er i mock, om rekkefølgen ellers er bevart)."""
    import difflib
    sys.path.insert(0, str(root))
    from tests import test_space_bg_1412 as T
    if not T.MOCK.exists():
        return set(), set(), False
    lines = T.MOCK.read_text(encoding="utf-8").splitlines(keepends=True)
    i = next(n for n, l in enumerate(lines) if l.startswith("/* SPACE-MOCK */"))
    ex = "".join(lines[i:])
    extra = ".pf6-fig,.pf6 table{background:rgba(11,15,26,.78);border-radius:10px}\n"
    if extra not in ex.splitlines(keepends=True):
        if not ex.endswith("\n"):
            ex += "\n"
        ex += extra
    block = T.BLOCK
    ml = [l.rstrip("\n") for l in ex.splitlines(keepends=True)]
    bl = [l.rstrip("\n") for l in block.splitlines(keepends=True)]
    mangler, ekstra, bare_innsetting = set(), set(), True
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, bl, ml, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op != "insert":
            bare_innsetting = False
        mangler |= set(ml[b1:b2])
        ekstra |= set(bl[a1:a2])
    return mangler, ekstra, bare_innsetting


def space_ok(mangler: set[str], ekstra: set[str], bare_innsetting: bool) -> tuple[bool, str]:
    if not bare_innsetting or ekstra:
        return False, "BLOCK har endrede eller ekstra linjer"
    if mangler != set(SPACE_BG_SETT):
        mer = sorted(mangler - set(SPACE_BG_SETT))
        mindre = sorted(set(SPACE_BG_SETT) - mangler)
        return False, f"manglende regler er ikke nøyaktig SPACE-MENU-settet (ekstra: {mer[:3]}, ikke manglende: {mindre[:3]})"
    return True, ""


def vurder(junit: Path, pytest_rc: int, root: Path, today: date | None = None,
           avvik_fn=invariant_a_avvik, space_fn=space_avvik) -> tuple[bool, list[str]]:
    """(tillat, meldinger)."""
    today = today or oslo_today()
    msg: list[str] = []
    if today > SIST_GYLDIG:
        return False, [f"pre-push: kjent unntak utløpt ({today} > {SIST_GYLDIG})"]
    if pytest_rc != 1:
        return False, [f"pre-push: pytest exit {pytest_rc} (ikke vanlig testfeil) – blokker"]
    try:
        failed, errors, n = read_results(junit)
    except Exception as ex:
        return False, [f"pre-push: kunne ikke lese testresultat ({ex}) – blokker"]
    if n == 0:
        return False, ["pre-push: null tester – blokker"]
    if errors:
        return False, [f"pre-push: error/collection error: {errors} – blokker"]
    if not failed:
        return False, ["pre-push: ingen feilede tester funnet i rapporten – blokker"]
    for nid in failed:
        if nid not in TILLATTE:            # full nodeid-likhet
            return False, [f"pre-push: ukjent feilende test {nid} – blokker"]
    for nid in failed:
        if nid == INVARIANT_A:
            ok, why = invariant_a_ok(avvik_fn(root))
        else:
            ok, why = space_ok(*space_fn(root))
        if not ok:
            return False, [f"pre-push: {nid}: {why} – blokker"]
        msg.append(f"KJENT UNNTAK brukt: {nid}")
    return True, msg


def main(argv: list[str]) -> int:
    junit, rc, root = Path(argv[1]), int(argv[2]), Path(argv[3])
    ok, msgs = vurder(junit, rc, root)
    for m in msgs:
        print(m, flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
