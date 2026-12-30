"""Felles visning av poengsum i hovedlista og i «Fortsatt aktiv, utenfor topp 60» på Tickere.

Avrundingsregel (UxBot og AnalBot CLEAR 30.12):
- Råverdien avrundes direkte til én desimal, uten mellomliggende avrunding.
- Bruker desimalverdien slik den er skrevet (str) og ROUND_HALF_UP: en halv tiende avrundes bort fra null.
  Eksempel: 1,44 -> «1,4», 1,45 -> «1,5», 1,25 -> «1,3».
- Alltid én desimal og desimalkomma. Negativt tall vises med sant minustegn (−); −0,0 vises som «0,0».
- Bare visning: sortering bruker alltid den uavrundede råverdien.
"""
from decimal import Decimal, ROUND_HALF_UP


def fmt_poeng(value) -> str:
    d = Decimal(str(float(value))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if d == 0:
        d = Decimal("0.0")
    return f"{d:.1f}".replace(".", ",").replace("-", "−")
