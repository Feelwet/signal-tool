"""Engangsskript (AnalBot CLEAR 28.11 17:25): utfallsrad per YoY-merket kant i flyt/utkast_2811/yoy_logg.csv.

De 174 opprinnelige radene («merket, forblir upublisert») står uendret. For hver kant som nå står som
publisert i flyt/kanter.json legges det til én utfallsrad om at kanten er publisert etter a9d511c
(begge årene kontrollert mot SSB), slik at loggen stemmer med det som er live. Idempotent.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGG = ROOT / "flyt" / "utkast_2811" / "yoy_logg.csv"
KANTER = ROOT / "flyt" / "kanter.json"
FELT = ["kant_id", "hs_kode", "merke", "for_2024_tonn", "etter_2025_tonn", "yoy_pct", "publisert_for", "publisert_etter", "handling"]
UTFALL = "publisert etter a9d511c (begge årene kontrollert mot SSB)"
OPPRINNELIG = "merket, forblir upublisert"


def main() -> int:
    raw = json.loads(KANTER.read_text(encoding="utf-8"))
    kanter = raw["kanter"] if isinstance(raw, dict) else raw
    publisert = {e["id"] for e in kanter if e.get("publisert") is True}
    rows = list(csv.DictReader(LOGG.open(encoding="utf-8", newline="")))
    orig = [r for r in rows if r["handling"] == OPPRINNELIG]
    har = {r["kant_id"] for r in rows if r["handling"] == UTFALL}
    ny = []
    for r in orig:
        if r["kant_id"] in publisert and r["kant_id"] not in har:
            ny.append({**r, "publisert_for": "False", "publisert_etter": "True", "handling": UTFALL})
    with LOGG.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FELT, lineterminator="\r\n")
        for r in ny:
            w.writerow(r)
    print(f"opprinnelige rader: {len(orig)}; nye utfallsrader: {len(ny)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
