# Ukentlig atferdsoppsummering (intern logg)

- **Per dato (`as_of`):** 2026-12-21
- **Generert (UTC):** 2026-12-21T16:38:47Z
- **Samlet inntaksstatus:** FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1))
- **Samlet utgangsstatus:** FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1))

## Nøkkeltall

- **Unike inntakshendelser:** `n_events=285`, `n_tickers=268`, `n_dates=34`, ikke-overlappende 20d-vinduer=1
- **Rød-flagg-andel (inntak, logget separat):** 110 av 285 hendelser (38.6 %); 110 av 259 sjekket i `categories.csv` (42.5 %)
- **Utganger (`list_exits.csv` + kanonisk `learn_exits.csv`):** `n_events=445`, `n_tickers=242`, `n_dates=42`, ikke-overlappende 20d-vinduer=1
- **Manglende kurser (`missing_price_count`):** totalt **19** (inntak: 6, utganger: 13)

## Definisjoner og bøtteterskler

- **Unikt inntak:** Første dag en ticker kommer inn i kanonisk `learn_raw.csv`, eller tilbake etter minst 20 åpne handelsdager ute av listen.
- **Entry og horisonter:** Entry er `t+1` sluttkurs (første handelsdag etter hendelsesdato). `t+5`, `t+10` og `t+20` måles 5, 10 og 20 handelsdager etter entry. Maks fall måles på aksjens egen sluttkurs fra `t+1` entry. Meravkastning måles mot `OSEBX.OL` (`.OL`) og `SPY` (USA/øvrige).
- **Automatisk FLAG:** Utløses når `n_events < 30` ELLER færre enn 3 ikke-overlappende 20-dagersvinduer.
- **Bøtter 5d:** `rett opp` (ret ≥ +3 %, maks fall > −3 %), `fall-og-henting` (maks fall ≤ −3 % og ret ≥ 0 %), `fallende kniv` (ret ≤ −3 %), `øvrig` (alle andre).
- **Bøtter 20d:** `rett opp` (ret ≥ +5 %, maks fall > −5 %), `fall-og-henting` (maks fall ≤ −5 % og ret ≥ 0 %), `fallende kniv` (ret ≤ −5 %), `øvrig` (alle andre).

## Inntak – avkastning og meravkastning

### Horisont 5d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Samlet | 285 | 268 | 34 | 1 | 257 | -0.71 % | -0.53 % | -0.29 % | -0.09 % | -2.50 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 130 | 118 | 33 | 1 | 116 | -0.17 % | +0.70 % | -0.13 % | +0.40 % | -1.79 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 151 | 146 | 27 | 1 | 137 | -1.28 % | -1.28 % | -0.54 % | -0.67 % | -3.15 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Øvrige børser (vs SPY) | 4 | 4 | 3 | 1 | 4 | +3.06 % | +1.90 % | +3.70 % | +3.74 % | -1.52 % | FLAG (n_events < 30 (4); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

### Horisont 10d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Samlet | 285 | 268 | 34 | 1 | 237 | -1.62 % | -1.04 % | +0.05 % | +0.67 % | -4.24 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 130 | 118 | 33 | 1 | 109 | -0.60 % | +0.48 % | -0.02 % | +1.10 % | -2.63 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 151 | 146 | 27 | 1 | 124 | -2.45 % | -2.28 % | +0.15 % | +0.39 % | -6.31 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Øvrige børser (vs SPY) | 4 | 4 | 3 | 1 | 4 | -3.50 % | -1.88 % | -1.48 % | +1.24 % | -5.96 % | FLAG (n_events < 30 (4); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

### Horisont 20d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Samlet | 285 | 268 | 34 | 1 | 176 | -2.11 % | -2.50 % | +0.94 % | +1.28 % | -7.42 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 130 | 118 | 33 | 1 | 78 | +0.00 % | -0.06 % | +1.64 % | +1.70 % | -4.44 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 151 | 146 | 27 | 1 | 95 | -3.61 % | -3.76 % | +0.51 % | +0.00 % | -9.95 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Øvrige børser (vs SPY) | 4 | 4 | 3 | 1 | 3 | -9.55 % | -8.93 % | -3.75 % | -2.32 % | -10.95 % | FLAG (n_events < 30 (4); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Bøtter – Oslo vs USA (og samlet)

### Bøttefordeling (5d)

| Utsnitt | Klassifisert | rett opp | fall-og-henting | fallende kniv | øvrig | Status |
|---|---:|---:|---:|---:|---:|---|
| Samlet | 257 | 51 (19.8 %) | 11 (4.3 %) | 79 (30.7 %) | 116 (45.1 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 116 | 30 (25.9 %) | 6 (5.2 %) | 32 (27.6 %) | 48 (41.4 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 137 | 20 (14.6 %) | 5 (3.6 %) | 47 (34.3 %) | 65 (47.4 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Øvrige børser (vs SPY) | 4 | 1 (25.0 %) | 0 (0.0 %) | 0 (0.0 %) | 3 (75.0 %) | FLAG (n_events < 30 (4); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

### Bøttefordeling (20d)

| Utsnitt | Klassifisert | rett opp | fall-og-henting | fallende kniv | øvrig | Status |
|---|---:|---:|---:|---:|---:|---|
| Samlet | 176 | 28 (15.9 %) | 23 (13.1 %) | 66 (37.5 %) | 59 (33.5 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 78 | 20 (25.6 %) | 6 (7.7 %) | 25 (32.1 %) | 27 (34.6 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 95 | 8 (8.4 %) | 16 (16.8 %) | 39 (41.1 %) | 32 (33.7 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Øvrige børser (vs SPY) | 3 | 0 (0.0 %) | 1 (33.3 %) | 2 (66.7 %) | 0 (0.0 %) | FLAG (n_events < 30 (4); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Topp 5 og bunn 5 (20d)

### Topp 5

| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |
|---|---|---|---:|---:|---:|---|---|---|
| 2026-11-16 | IDEX.OL | oslo | +43.42 % | +44.80 % | +0.00 % | rett opp | ja | ose_contracts |
| 2026-11-02 | DVD.OL | oslo | +39.91 % | +39.74 % | -3.76 % | rett opp | ja | ose_insider_notices, price_move |
| 2026-11-04 | OKTA | usa | +33.45 % | +34.12 % | -1.44 % | rett opp | ja | congress_buys, unusual_volume |
| 2026-11-16 | DFENS.OL | oslo | +32.28 % | +33.67 % | -7.09 % | fall-og-henting | ja | ose_contracts |
| 2026-11-18 | REACH.OL | oslo | +19.64 % | +19.28 % | -5.19 % | fall-og-henting | ja | ose_contracts, price_move |

### Bunn 5

| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |
|---|---|---|---:|---:|---:|---|---|---|
| 2026-10-25 | CYVIZ.OL | oslo | -38.55 % | -34.92 % | -38.55 % | fallende kniv | ja | ose_contracts |
| 2026-10-26 | RHM.DE | other | -28.36 % | -21.74 % | -32.36 % | fallende kniv | nei | theme_attention |
| 2026-11-18 | CAVEN.OL | oslo | -26.60 % | -26.96 % | -26.60 % | fallende kniv | ja | ose_contracts |
| 2026-10-29 | NVDA | usa | -25.45 % | -22.44 % | -38.66 % | fallende kniv | nei | congress_buys, theme_attention |
| 2026-11-18 | OCEAN.OL | oslo | -25.33 % | -25.70 % | -38.33 % | fallende kniv | ja | ose_contracts |

## Topp 5 og bunn 5 (5d)

### Topp 5

| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |
|---|---|---|---:|---:|---:|---|---|---|
| 2026-10-25 | TECH.OL | oslo | +35.62 % | +36.04 % | +0.00 % | rett opp | ja | ose_insider_notices |
| 2026-11-16 | IDEX.OL | oslo | +18.86 % | +22.00 % | +0.00 % | rett opp | ja | ose_contracts |
| 2026-10-27 | COCO | usa | +16.14 % | +16.86 % | -0.18 % | rett opp | nei | congress_buys, unusual_volume |
| 2026-10-26 | KOG.OL | oslo | +15.77 % | +16.87 % | +0.00 % | rett opp | ja | theme_attention |
| 2026-11-24 | TGS.OL | oslo | +15.29 % | +10.09 % | +0.00 % | rett opp | nei | ose_contracts |

### Bunn 5

| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |
|---|---|---|---:|---:|---:|---|---|---|
| 2026-11-28 | 2020.OL | oslo | -47.69 % | -50.47 % | -47.69 % | fallende kniv | ja | price_move |
| 2026-11-27 | HUDL.OL | oslo | -21.67 % | -24.45 % | -21.67 % | fallende kniv | ja | ose_contracts |
| 2026-10-29 | VRT | usa | -21.35 % | -18.65 % | -23.99 % | fallende kniv | ja | pead |
| 2026-11-24 | ELABS.OL | oslo | -21.13 % | -26.33 % | -21.13 % | fallende kniv | ja | ose_contracts, price_move |
| 2026-11-18 | ENVIP.OL | oslo | -20.89 % | -20.44 % | -20.89 % | fallende kniv | ja | ose_contracts, ose_insider_notices |

## Per signaltype (20d, snitt + median)

| Signaltype | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| congress_buys | 90 | 88 | 24 | 1 | 45 | -2.24 % | -2.43 % | +1.54 % | +1.36 % | -11.22 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| federal_award | 2 | 2 | 2 | 0 | 0 | – | – | – | – | – | FLAG (n_events < 30 (2); færre enn 3 ikke-overlappende 20-dagersvinduer (0)) |
| ose_contracts | 65 | 59 | 23 | 1 | 39 | +1.29 % | +3.64 % | +2.46 % | +2.40 % | -5.19 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| ose_insider_notices | 52 | 51 | 24 | 1 | 31 | -0.35 % | -0.34 % | +1.19 % | +1.60 % | -3.76 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| pead | 28 | 28 | 12 | 1 | 24 | -3.35 % | -3.65 % | +0.17 % | -0.66 % | -10.01 % | FLAG (n_events < 30 (28); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| price_move | 120 | 119 | 30 | 1 | 65 | -0.59 % | -1.17 % | +1.79 % | +1.36 % | -7.98 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| theme_attention | 63 | 58 | 18 | 1 | 50 | -6.58 % | -5.61 % | -2.13 % | -1.82 % | -7.69 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| unusual_volume | 71 | 71 | 22 | 1 | 49 | -1.99 % | -2.25 % | +1.60 % | +1.36 % | -9.98 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Spesialsplitt: innsidevarsler og theme_attention (20d)

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ose_insider_notices (< 2026-11-28) | 43 | 43 | 17 | 1 | 31 | -0.35 % | -0.34 % | +1.19 % | +1.60 % | -3.76 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| ose_insider_notices (>= 2026-11-28) | 9 | 9 | 7 | 0 | 0 | – | – | – | – | – | FLAG (n_events < 30 (9); færre enn 3 ikke-overlappende 20-dagersvinduer (0)) |
| theme_attention med bekreftelse | 38 | 37 | 16 | 1 | 26 | -5.65 % | -6.70 % | -2.16 % | -4.04 % | -7.57 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| theme_attention uten bekreftelse | 25 | 25 | 4 | 1 | 24 | -7.58 % | -5.33 % | -2.10 % | +0.29 % | -8.01 % | FLAG (n_events < 30 (25); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Avkastning etter utgang (`list_exits.csv` + `learn_exits.csv`)

### Etter utgang – 5d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 445 | 242 | 42 | 1 | 362 | -0.29 % | -0.05 % | +0.03 % | +0.00 % | -2.26 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 223 | 115 | 41 | 1 | 188 | +0.61 % | +0.85 % | +0.26 % | +0.54 % | -1.32 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 215 | 124 | 37 | 1 | 167 | -1.26 % | -1.72 % | -0.25 % | -0.28 % | -3.17 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: list_exits.csv | 299 | 202 | 26 | 1 | 226 | -0.47 % | -0.20 % | -0.03 % | +0.02 % | -2.26 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 358 | 205 | 39 | 1 | 309 | -0.27 % | +0.00 % | +0.13 % | +0.01 % | -2.51 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

### Etter utgang – 10d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 445 | 242 | 42 | 1 | 310 | -0.57 % | -0.97 % | +0.66 % | +0.28 % | -4.48 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 223 | 115 | 41 | 1 | 164 | +0.32 % | +0.38 % | +0.44 % | +0.47 % | -2.74 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 215 | 124 | 37 | 1 | 139 | -1.60 % | -2.28 % | +0.90 % | +0.12 % | -6.17 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: list_exits.csv | 299 | 202 | 26 | 1 | 177 | +0.71 % | +0.44 % | +1.14 % | +0.58 % | -4.34 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 358 | 205 | 39 | 1 | 267 | -0.82 % | -1.14 % | +0.79 % | +0.57 % | -4.83 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

### Etter utgang – 20d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 445 | 242 | 42 | 1 | 166 | -0.17 % | +0.00 % | +1.41 % | +1.07 % | -7.14 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Oslo (.OL vs OSEBX.OL) | 223 | 115 | 41 | 1 | 82 | +3.03 % | +3.08 % | +1.65 % | +2.24 % | -4.22 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| USA (vs SPY) | 215 | 124 | 37 | 1 | 82 | -3.56 % | -4.04 % | +0.86 % | +0.45 % | -9.81 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: list_exits.csv | 299 | 202 | 26 | 1 | 49 | +1.22 % | +0.68 % | +3.69 % | +1.13 % | -8.74 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 358 | 205 | 39 | 1 | 156 | -0.29 % | -0.15 % | +1.16 % | +1.02 % | -7.14 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Manglende kurser (`missing_price_count`)

- Totalt: **19** (inntak: 6, utganger: 13)
- Inntak-tickere med manglende kurs: ACGHO.OL, ALPE.OL, CADLR.OL, CMMB.OL, COLOC.OL, NPRO.OL
- Utgang-tickere med manglende kurs: ACGHO.OL, ALPE.OL, BRUT.OL, CADLR.OL, CMMB.OL, COLOC.OL, NPRO.OL
