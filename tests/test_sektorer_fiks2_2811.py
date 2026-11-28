"""AnalBot 28.11 17:33 S1: sektor-driverdato for Brent og TTF er datoen for siste brukte sluttkurs, ikke hentetidspunktet."""
import sys
import types
from datetime import date
import pandas as pd
from signaltool import sectors as S


def test_s1_driverdato_er_siste_rad_i_dagsserien(monkeypatch):
    idx = pd.to_datetime(["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"])
    close = pd.Series([90.10, 91.00, 92.20, 95.44], index=idx)

    class _T:
        def __init__(self, sym):
            self.sym = sym

        def history(self, period="15d"):
            return pd.DataFrame({"Close": close})

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_T))
    # hentetidspunktet er 28.11; siste sluttkurs i serien er 27.11
    assert date.today() != date(2026, 11, 27)
    for sym in ("BZ=F", "TTF=F"):
        out = S._driver_yahoo(sym)
        assert out["date"] == str(close.dropna().index[-1].date()) == "2026-11-27"
        assert out["value"] == 95.44
        assert out["date"] != date.today().isoformat()
        assert out["series"] == f"Yahoo {sym}"

    d, v = S.driver_date_from_series(close)
    assert (d, v) == ("2026-11-27", 95.44)
