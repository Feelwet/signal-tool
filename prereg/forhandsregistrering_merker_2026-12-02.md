# Forhåndsregistrering: risikomerker Likviditet, Emisjon, Short, Penny (v1)
Låst 02.12.2026 av AnalBot, før første logg. Brukerens ja: Geo-Signal 02.12 10:17.
Endringer etter låsing = ny versjon (v2) med ny startdato; data fra v1 brukes ikke i v2.

## Univers
Oslo-universet i `signaltool/oslo_universe.txt` (samme som oslo_flags), uten ETF/fond og uten `tvangsinnlosning.csv`.
Kun Oslo i v1 (short-registeret er norsk). US-tickere får ingen merker.
Delistede tickere beholdes; utfall = siste sluttkurs før strykning, merket `delistet=1`.

## Merker (verdi beregnes på dag t, kun sluttkurser etter stengetid + 30 min)
| Merke | Definisjon | Terskel | Kilde |
|---|---|---|---|
| Likviditet (lav) | median(Close×Volume) siste 20 handelsdager, NOK | < 2 000 000 | Yahoo dagshistorikk |
| Emisjon | Newsweb-tittel matcher `private placement|rettet emisjon`, ikke `notification of trade|mandatory notification|primary insider` | siste 60 handelsdager | Newsweb |
| Short | aggregert netto short % (siste registrerte) | ≥ 2,0 % | Finanstilsynet SSR |
| Penny | sluttkurs | < 5,00 NOK | Yahoo dagshistorikk |

## Logging
Hver natt én rad per ticker i universet: date, ticker, price_date, close, adv20_nok, likv, emisjon, short_pct, short, penny, delistet.
Fil: `logs/merker_logg.csv`, append-only. Ingen visning på siden.

## Utfall
Primært (per merke): største fall over 20 handelsdager = min(close[t+1..t+20]) / close[t] − 1.
Sekundært (rapporteres, ikke beståttkriterium): 20d avkastning minus OSEBX.

## Test (per merke, separat)
- Daglig serie d_t = snitt(utfall | merket) − snitt(utfall | umerket) på dato t. Bare datoer der t+20 er stengt.
- Standardfeil: Newey-West med lag 19. Krav n_datoer ≥ 76 (lag ≤ n/4). Minst 30 merkede rader totalt.
- Bestått: snitt(d) < 0 og t ≤ −2,5 (4 merker testes, derav strengere enn 2), og samme fortegn i første og andre halvdel av datoene.
- Ellers FLAG: merket vises ikke.
- Kurser: Yahoo-epoker bygges med datetime(..., tzinfo=UTC); kursutslag ≥ 40 % på 20d sjekkes mot annen kilde før bruk.

## Rekkefølge
Likviditet og Emisjon leses først, deretter Short og Penny. Alle logges fra dag 1.
