#!/usr/bin/env bash
# One SGV city: public CHP crash records -> page figures -> map data file. No login, no Mac needed. Run in Git Bash.
#   bash scripts/sgv_city_data.sh "El Monte" [out-folder, default outputs/maps (gitignored)]
# Raw records stay in ../safer-sgv-wt (outside this repo): never commit them. Rerun = uses the cached download.
set -euo pipefail
cd "$(dirname "$0")/.."
CITY="$1"; OUT="${2:-outputs/maps}"; SLUG=$(echo "$CITY" | tr 'A-Z ' 'a-z-'); WT=../safer-sgv-wt
PY=${PY:-$(git rev-parse --path-format=absolute --git-common-dir)/../.venv/Scripts/python.exe}
export PYTHONUTF8=1
mkdir -p "$OUT"
if [ ! -d "$WT/src" ]; then
  mkdir -p "$WT"; git archive origin/safer-sgv | tar -x -C "$WT"
  sed -i 's|safer-sgv-pipeline/1.0 (research; python-requests)|python-requests|' "$WT/src/sources/ccrs_fetch.py"  # generic name in requests
fi
if ! grep -q learn_out_of_city "$WT/src/sources/ccrs.py"; then   # streets that cross twice: don't guess which crossing
  sed -i 's/\r$//' "$WT/src/sources/ccrs.py"
  patch -d "$WT" -p1 < scripts/patches/ccrs-two-crossings.patch || { echo "ccrs patch didn't apply"; exit 1; }
fi
( cd "$WT"  # two downloads at a time: polite to data.ca.gov, light on RAM. Stops here if any batch failed
  printf '%s\n' 2016-2017 2018-2019 2020-2021 2022-2023 2024-2026 | xargs -P 2 -I{} "$PY" src/sources/ccrs_fetch.py --city "$CITY" --years {}
  for s in intersections sources/ccrs load_data validate match city_stats; do echo "== $s"; "$PY" src/$s.py --city "$CITY" > "$SLUG.log" 2>&1 || { tail -20 "$SLUG.log"; exit 1; }; done )
"$PY" src/risk_report.py --city "$SLUG" > /dev/null
"$PY" src/city_map_data.py --city "$SLUG" --out "$OUT/$SLUG.js" --report "outputs/reports/$SLUG/index.html"
"$PY" scripts/sgv_corner_points.py "$OUT/$SLUG.js"
