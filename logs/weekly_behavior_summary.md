# Ukentlig atferdsoppsummering (intern logg)

- **Per dato (`as_of`):** 2026-12-28
- **Generert (UTC):** 2026-12-28T00:28:50Z
- **Samlet inntaksstatus:** FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2))
- **Samlet utgangsstatus:** FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2))

## Nøkkeltall

- **Unike inntakshendelser:** `n_events=319`, `n_tickers=292`, `n_dates=37`, ikke-overlappende 20d-vinduer=2
- **Rød-flagg-andel (inntak, logget separat):** 115 av 319 hendelser (36.1 %); 115 av 283 sjekket i `categories.csv` (40.6 %)
- **Utganger (`list_exits.csv` + kanonisk `learn_exits.csv`):** `n_events=493`, `n_tickers=258`, `n_dates=45`, ikke-overlappende 20d-vinduer=2
- **Manglende kurser (`missing_price_count`):** totalt **106** (inntak: 32, utganger: 74)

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
| Samlet | 319 | 292 | 37 | 2 | 262 | -0.58 % | -0.46 % | -0.26 % | -0.12 % | -2.49 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 138 | 122 | 35 | 2 | 118 | -0.07 % | +0.60 % | -0.09 % | +0.31 % | -1.90 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 176 | 166 | 30 | 2 | 140 | -1.11 % | -1.03 % | -0.51 % | -0.64 % | -3.06 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Øvrige børser (vs SPY) | 5 | 4 | 4 | 2 | 4 | +3.06 % | +1.90 % | +3.70 % | +3.74 % | -1.52 % | FLAG (n_events < 30 (5); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

### Horisont 10d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Samlet | 319 | 292 | 37 | 2 | 242 | -1.21 % | -0.76 % | +0.33 % | +0.67 % | -4.21 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 138 | 122 | 35 | 2 | 109 | +0.06 % | +0.56 % | +0.65 % | +1.15 % | -2.63 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 176 | 166 | 30 | 2 | 129 | -2.21 % | -1.61 % | +0.12 % | +0.37 % | -5.86 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Øvrige børser (vs SPY) | 5 | 4 | 4 | 2 | 4 | -3.50 % | -1.88 % | -1.48 % | +1.24 % | -5.96 % | FLAG (n_events < 30 (5); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

### Horisont 20d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Samlet | 319 | 292 | 37 | 2 | 191 | -1.67 % | -2.43 % | +0.78 % | +0.57 % | -7.34 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 138 | 122 | 35 | 2 | 85 | +0.73 % | -0.11 % | +1.72 % | +1.66 % | -4.22 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 176 | 166 | 30 | 2 | 102 | -3.55 % | -3.65 % | +0.07 % | -0.66 % | -9.84 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Øvrige børser (vs SPY) | 5 | 4 | 4 | 2 | 4 | -4.61 % | -0.15 % | -0.88 % | +2.70 % | -8.02 % | FLAG (n_events < 30 (5); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

## Bøtter – Oslo vs USA (og samlet)

### Bøttefordeling (5d)

| Utsnitt | Klassifisert | rett opp | fall-og-henting | fallende kniv | øvrig | Status |
|---|---:|---:|---:|---:|---:|---|
| Samlet | 262 | 54 (20.6 %) | 11 (4.2 %) | 80 (30.5 %) | 117 (44.7 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 118 | 30 (25.4 %) | 6 (5.1 %) | 33 (28.0 %) | 49 (41.5 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 140 | 23 (16.4 %) | 5 (3.6 %) | 47 (33.6 %) | 65 (46.4 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Øvrige børser (vs SPY) | 4 | 1 (25.0 %) | 0 (0.0 %) | 0 (0.0 %) | 3 (75.0 %) | FLAG (n_events < 30 (5); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

### Bøttefordeling (20d)

| Utsnitt | Klassifisert | rett opp | fall-og-henting | fallende kniv | øvrig | Status |
|---|---:|---:|---:|---:|---:|---|
| Samlet | 191 | 34 (17.8 %) | 24 (12.6 %) | 70 (36.6 %) | 63 (33.0 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 85 | 23 (27.1 %) | 6 (7.1 %) | 27 (31.8 %) | 29 (34.1 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 102 | 10 (9.8 %) | 17 (16.7 %) | 41 (40.2 %) | 34 (33.3 %) | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Øvrige børser (vs SPY) | 4 | 1 (25.0 %) | 1 (25.0 %) | 2 (50.0 %) | 0 (0.0 %) | FLAG (n_events < 30 (5); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

## Topp 5 og bunn 5 (20d)

### Topp 5

| Dato | Ticker | Marked | Avkastning | Meravkastning | Maks fall | Bøtte | Rødt flagg | Signaltyper |
|---|---|---|---:|---:|---:|---|---|---|
| 2026-11-24 | HUNT.OL | oslo | +47.49 % | +41.33 % | -2.63 % | rett opp | ja | ose_contracts, ose_insider_notices |
| 2026-11-16 | IDEX.OL | oslo | +43.42 % | +44.80 % | +0.00 % | rett opp | ja | ose_contracts |
| 2026-11-02 | DVD.OL | oslo | +39.91 % | +39.74 % | -3.76 % | rett opp | ja | ose_insider_notices, price_move |
| 2026-11-04 | OKTA | usa | +33.45 % | +34.12 % | -1.44 % | rett opp | ja | congress_buys, unusual_volume |
| 2026-11-16 | DFENS.OL | oslo | +32.28 % | +33.67 % | -7.09 % | fall-og-henting | ja | ose_contracts |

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
| 2026-11-28 | 2020.OL | oslo | -28.82 % | -30.40 % | -28.82 % | fallende kniv | ja | price_move |
| 2026-11-27 | HUDL.OL | oslo | -21.67 % | -24.45 % | -21.67 % | fallende kniv | ja | ose_contracts |
| 2026-10-29 | VRT | usa | -21.35 % | -18.65 % | -23.99 % | fallende kniv | ja | pead |
| 2026-11-24 | ELABS.OL | oslo | -21.13 % | -26.33 % | -21.13 % | fallende kniv | ja | ose_contracts, price_move |
| 2026-11-18 | ENVIP.OL | oslo | -20.89 % | -20.44 % | -20.89 % | fallende kniv | ja | ose_contracts, ose_insider_notices |

## Per signaltype (20d, snitt + median)

| Signaltype | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| congress_buys | 112 | 108 | 27 | 2 | 49 | -2.64 % | -3.15 % | +0.56 % | -1.22 % | -11.20 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| federal_award | 3 | 3 | 3 | 0 | 0 | – | – | – | – | – | FLAG (n_events < 30 (3); færre enn 3 ikke-overlappende 20-dagersvinduer (0)) |
| ose_contracts | 68 | 61 | 25 | 2 | 44 | +2.61 % | +3.78 % | +2.95 % | +2.38 % | -4.93 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| ose_insider_notices | 53 | 51 | 25 | 2 | 35 | +0.75 % | -0.34 % | +1.40 % | -1.12 % | -3.76 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| pead | 28 | 28 | 12 | 2 | 26 | -3.54 % | -3.65 % | -0.54 % | -0.83 % | -9.88 % | FLAG (n_events < 30 (28); færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| price_move | 140 | 136 | 33 | 2 | 71 | -0.96 % | -3.10 % | +0.87 % | -0.78 % | -7.98 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| theme_attention | 69 | 58 | 20 | 2 | 53 | -5.76 % | -5.56 % | -1.74 % | -0.93 % | -7.34 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| unusual_volume | 88 | 87 | 24 | 2 | 53 | -1.38 % | -1.37 % | +1.70 % | +1.60 % | -9.95 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

## Spesialsplitt: innsidevarsler og theme_attention (20d)

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ose_insider_notices (< 2026-11-28) | 43 | 43 | 17 | 2 | 35 | +0.75 % | -0.34 % | +1.40 % | -1.12 % | -3.76 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| ose_insider_notices (>= 2026-11-28) | 10 | 10 | 8 | 0 | 0 | – | – | – | – | – | FLAG (n_events < 30 (10); færre enn 3 ikke-overlappende 20-dagersvinduer (0)) |
| theme_attention med bekreftelse | 44 | 39 | 18 | 2 | 29 | -4.26 % | -5.56 % | -1.45 % | -2.21 % | -6.72 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| theme_attention uten bekreftelse | 25 | 25 | 4 | 1 | 24 | -7.58 % | -5.33 % | -2.10 % | +0.29 % | -8.01 % | FLAG (n_events < 30 (25); færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |

## Avkastning etter utgang (`list_exits.csv` + `learn_exits.csv`)

### Etter utgang – 5d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 493 | 258 | 45 | 2 | 403 | +0.18 % | +0.32 % | -0.08 % | -0.12 % | -1.83 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 243 | 118 | 44 | 2 | 200 | +0.85 % | +1.15 % | +0.23 % | +0.39 % | -1.21 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 242 | 136 | 40 | 2 | 196 | -0.44 % | -0.72 % | -0.43 % | -0.60 % | -2.57 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Kilde: list_exits.csv | 342 | 220 | 29 | 1 | 267 | +0.27 % | +0.64 % | -0.20 % | -0.15 % | -1.79 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 401 | 223 | 42 | 2 | 319 | -0.05 % | +0.12 % | +0.14 % | -0.04 % | -2.26 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

### Etter utgang – 10d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 493 | 258 | 45 | 2 | 334 | +0.01 % | -0.59 % | +1.01 % | +0.46 % | -4.48 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 243 | 118 | 44 | 2 | 176 | +1.02 % | +0.72 % | +1.10 % | +0.72 % | -2.64 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 242 | 136 | 40 | 2 | 151 | -1.13 % | -2.13 % | +0.91 % | +0.12 % | -6.49 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Kilde: list_exits.csv | 342 | 220 | 29 | 1 | 201 | +1.50 % | +1.00 % | +1.66 % | +0.87 % | -4.34 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 401 | 223 | 42 | 2 | 281 | -0.20 % | -0.58 % | +1.18 % | +0.67 % | -4.85 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

### Etter utgang – 20d

| Utsnitt | n_events | n_tickers | n_dates | 20d-vinduer | n målt | Snitt | Median | Meravk. snitt | Meravk. median | Maks fall median | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Alle utganger | 493 | 258 | 45 | 2 | 194 | +1.01 % | +0.87 % | +1.70 % | +1.07 % | -6.23 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Oslo (.OL vs OSEBX.OL) | 243 | 118 | 44 | 2 | 99 | +4.23 % | +4.45 % | +2.10 % | +2.37 % | -3.71 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| USA (vs SPY) | 242 | 136 | 40 | 2 | 92 | -2.68 % | -3.34 % | +0.92 % | +0.41 % | -9.21 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |
| Kilde: list_exits.csv | 342 | 220 | 29 | 1 | 75 | +3.46 % | +3.10 % | +3.47 % | +1.13 % | -5.12 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (1)) |
| Kilde: learn_exits.csv | 401 | 223 | 42 | 2 | 160 | +0.06 % | +0.00 % | +1.36 % | +1.02 % | -7.06 % | FLAG (færre enn 3 ikke-overlappende 20-dagersvinduer (2)) |

## Manglende kurser (`missing_price_count`)

- Totalt: **106** (inntak: 32, utganger: 74)
- Inntak-tickere med manglende kurs: 2020.OL, ACGHO.OL, AHTS.OL, ALPE.OL, APD, BBIO, C, CADLR.OL, CHGCF, CMMB.OL, COLOC.OL, EWBC, GM, HAUTO.OL, HLT, JACK.OL, KMB, KMI, KO, LEN, LYB, NPRO.OL, NSC, R, RBGLY, SHEL, SOMA.OL, SSNC, TEKNA.OL, TMUS, UPS, YAR.OL
- Utgang-tickere med manglende kurs: 2020.OL, ACGHO.OL, AKRBP.OL, AKSO.OL, ALPE.OL, AME, ASML, AVGO, BHE, BNS, BRUT.OL, CADLR.OL, CAPSL.OL, CMMB.OL, COLOC.OL, CSCO, DLTR, EIOF.OL, ENVIP.OL, EQNR.OL, EWW, FRO.OL, GEV, GIS, GOOG, GOOGL, GTES, HAFNI.OL, IDEX.OL, ITERA.OL, LYB, MU, NKT.CO, NOD.OL, NOFIN.OL, NOHAL.OL, NOW, NPRO.OL, PFE, PG, PLD, PLSV.OL, PLT.OL, REACH.OL, SCHW, SNTIA.OL, STNG, STRC, T, TECH.OL, TGS.OL, TLN, TXN, VAR.OL, WEC, WY
