#!/usr/bin/env python3
"""Henter Norges Banks offisielle USD/NOK (EXR B.USD.NOK.SP) til logs/portfolio_fx_norgesbank.csv (krever nett).

Filen er den lagrede kilden for `usdnok` på NAV-radene (scripts/recompute_nav.py og testene leser bare den, uten nett).
Eksisterende datoer endres aldri (Norges Bank reviderer ikke publiserte kurser); nye datoer legges til. Kolonner:
date, usdnok, source (norges_bank), series, fetched (dato for henting).
Bruk:  python3 scripts/fetch_norgesbank_fx.py [startPeriod] [endPeriod]   (standard 2026-10-01 … i dag)
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from signaltool import norgesbank as NB  # noqa: E402
from signaltool import portfolio as P  # noqa: E402


def main(argv: list[str]) -> int:
    start = argv[1] if len(argv) > 1 else "2026-10-01"
    end = argv[2] if len(argv) > 2 else date.today().isoformat()
    path = ROOT / "logs" / P.FX_FILE
    rates = NB.fetch(start, end)
    have = {r["date"] for r in P._read(path)}
    new = [{"date": d, "usdnok": repr(v), "source": "norges_bank", "series": NB.SERIES, "fetched": date.today().isoformat()}
           for d, v in sorted(rates.items()) if d not in have]
    P._append(path, P.FX_COLS, new)
    allr = P.fx_rates(ROOT / "logs")
    print(f"Norges Bank {NB.SERIES} {start}…{end}: {len(rates)} kurser hentet, {len(new)} nye lagt til; filen har {len(allr)} "
          f"({min(allr)} … {max(allr)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
