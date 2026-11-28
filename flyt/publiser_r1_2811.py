"""Publiserer råvarelaget fra flyt/utkast_2811 til offisielle flyt/noder.json og flyt/kanter.json.

AnalBot CLEAR 28.11 15:40 (rapport_r1.md): 345 landkanter, 8 totalkanter og 9 selskapskanter
får publisert: true. Alt annet i de offisielle filene er uendret (kun tillegg på slutten).
Kjøres én gang; avbryter hvis idene allerede finnes.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UT = ROOT / "utkast_2811"
NOTE_OLD = "Noden er opprettet fordi Norge hadde eksport hit i 2025. Offisiell flyt/noder.json er ikke endret."
NOTE_NEW = "Noden er opprettet fordi Norge hadde eksport hit i 2025 (SSB tabell 08801, kun norsk rapportering)."


def main() -> None:
    noder = json.loads((ROOT / "noder.json").read_text(encoding="utf-8"))
    kanter = json.loads((ROOT / "kanter.json").read_text(encoding="utf-8"))
    un = json.loads((UT / "noder.json").read_text(encoding="utf-8"))
    uk = json.loads((UT / "kanter.json").read_text(encoding="utf-8"))
    ids = {n["id"] for n in noder} | {e["id"] for e in kanter}
    assert not ids & ({n["id"] for n in un} | {e["id"] for e in uk}), "idene finnes allerede"
    assert not any("testdata" in json.dumps(x, ensure_ascii=False).lower() for x in un + uk)
    assert len(uk) == 362 and all(e.get("publisert") is False for e in uk)
    for n in un:
        if n.get("merknad") == NOTE_OLD:
            n["merknad"] = NOTE_NEW
    for e in uk:
        e["publisert"] = True
    noder += un
    kanter += uk
    (ROOT / "noder.json").write_text(json.dumps(noder, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "kanter.json").write_text(json.dumps(kanter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
