"""AnalBot CLEAR 30.12.2026: spådomsloggene skal ha fullstendige overskrifter."""
import csv
from pathlib import Path

import pytest

from signaltool import spaadom

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name,cols", [
    ("spaadom.csv", spaadom.S_COLS),
    ("spaadom_utfall.csv", spaadom.U_COLS),
])
def test_spaadom_log_header_and_row_widths(name, cols):
    with open(ROOT / "logs" / name, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows, f"{name} er tom"
    header = rows[0]
    assert header == cols
    for i, row in enumerate(rows[1:], start=2):
        assert len(row) == len(header), f"{name}, CSV-rad {i}: {len(row)} felt, forventet {len(header)}"
