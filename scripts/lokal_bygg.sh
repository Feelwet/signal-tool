#!/usr/bin/env bash
# Lokal bygging for måling (ingen hemmeligheter, ingen nettverkstilgang utover vanlig bygg). Bygger site/ fra data/snapshots/latest.json «per snapshotdato»
# (kalenderfilteret bruker snapshotets dato i stedet for dagens dato, ellers er kalenderen tom for et gammelt snapshot),
# kopierer til $1 og ruller tilbake site/ og logs/.
# ADVARSEL: `git checkout -- site logs` forkaster ukommiterte endringer i site/ og logs/ (unntatt logs/portfolio_*.csv og logs/archive/, som tas vare på).
# Bruk: bash scripts/lokal_bygg.sh [utmappe]  (standard: lokal-side i repo-roten)
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="${1:-lokal-side}"
# Porteføljelogger (logs/portfolio_*.csv og logs/archive/) kopieres før bygget og legges tilbake etter `git checkout -- logs`:
# «git checkout -- logs» rullet tidligere tilbake ukommiterte NAV-/closes-endringer (nav-filene ble stille satt tilbake til commit).
keep="$(mktemp -d)"; mkdir -p "$keep/logs"
cp -a logs/portfolio_*.csv "$keep/logs/"; [ -d logs/archive ] && cp -a logs/archive "$keep/logs/archive" || true
python3 - > /tmp/nav0612_build.log 2>&1 <<'PY' || { tail -30 /tmp/nav0612_build.log; exit 1; }
import json
from signaltool import calendar_view as CV, site
from signaltool.config import DATA
snap = json.loads((DATA / "snapshots" / "latest.json").read_text())
_up = CV.upcoming
CV.upcoming = lambda cal, today=None: _up(cal, today or str(snap["date"]))
print(site.build(snap))
PY
rm -rf "$out"; mkdir -p "$out"; cp -r site/. "$out"/
# bygget skal ikke røre porteføljeloggene: varsle hvis det skjedde (de legges uansett tilbake som før bygget)
for f in "$keep"/logs/portfolio_*.csv; do cmp -s "$f" "logs/$(basename "$f")" || echo "ADVARSEL: bygget endret $(basename "$f") (satt tilbake til før bygget)" >&2; done
git checkout -- site logs && git clean -fdq site
cp -a "$keep"/logs/portfolio_*.csv logs/
[ -d "$keep/logs/archive" ] && cp -a "$keep/logs/archive/." logs/archive/ || true
rm -rf "$keep"
echo "bygget -> $out"
