# Progress

## Safer SGV (branch `safer-sgv`), chunk 3: Nov 30 - Dec 2 2026, merge + readiness + 19 cities

### Done
- [x] Merged `safer-sgv-prep` into `safer-sgv` (e3f9717): no conflicts (prep only added files). Kept both
      sides: Covina's OSM relation id (112060) moved from fetch_layers.py into `src/cities.py`.
- [x] Temple City TIMS outputs re-verified byte-identical after the merge: 24/24 files in data/processed +
      outputs, sha256 before vs after a full rerun (PYTHONHASHSEED=0).
- [x] Security: `OVERPASS_URL` must be https, no user:pass@, no port, no query, host on an allowlist
      (overpass-api.de, maps.mail.ru, overpass.kumi.systems, overpass.private.coffee), else exit with a message.
      fetch_layers.py uses the same check. Normalized URL keeps the old osmnx cache key.
- [x] OSM layers + denominators for all 20 SGV cities (`data/reference/sgv_cities.csv`, layers gitignored).
- [x] `src/reference/readiness.py` committed (static checks + synthetic `make city`); 7 cities passed e2e.
- [x] CCRS runs for 18 SGV cities + Temple City baseline (19 in the comparison). `compare_cities.py` reads
      place codes from sgv_cities.csv, defaults to every built city, adds a small-numbers caveat.
- [x] `docs/sgv_readiness.md` (city | layers | denominators | CCRS ok | headline | issues) and the 19-city
      rates table + caveats + hooks 8-10 appended to `docs/safer-sgv-ccrs.md`.

### Next
- [x] Dec 2: Glendora + Irwindale run (mail.ru Overpass, first try), compare_cities re-run: 21 cities.
      Glendora 1,266 crashes / 8 killed / 124 KSI / 2.71 per 10k; Irwindale 613 / 13 / 69 (pop 1,377, not ranked per resident).
      Earlier cities' numbers unchanged. Reels 22-24 in content-engine use these outputs.
- [ ] Dante: pick 1-2 hooks from `docs/safer-sgv-ccrs.md`, spot-check the corner on a map (South El Monte's
      Garvey & Rosemead first), re-pull CCRS before posting.
- [ ] Low-year cities (Alhambra, Azusa, La Puente, San Gabriel, San Marino, Sierra Madre): check against TIMS before quoting rates.
- [ ] Optional: typo aliases for cities with 10%+ unlocated crashes (Sierra Madre, Baldwin Park, West Covina, Monterey Park).

### Blockers
- All 20 SGV cities have CCRS data (Dec 2).
- Public servers are flaky: Overpass (all 4 hosts) and data.ca.gov's SQL endpoint timed out for hours on
  Nov 29-30, then recovered. Use `OVERPASS_URL=https://maps.mail.ru/osm/tools/overpass/api` (the cache is keyed to it).
- Nothing on the site: no deploy, no SGV page.

## Safer SGV (branch `safer-sgv`), chunk 2 of 3: Nov 29 2026, unblocked with public CCRS data

### Done
- [x] Found a no-login source: CHP's **CCRS** on data.ca.gov (2016 to now, every agency, has City Name,
      agency NCIC code, officer lat/long). `src/sources/ccrs_fetch.py` pulls one city via the portal's SQL API.
- [x] `src/sources/ccrs.py` converts CCRS to TIMS columns (injury crashes only, severity from the people
      table, PCF category from the vehicle code, street-name geocode like TIMS, freeway + private-property
      crashes dropped). `make city-ccrs CITY="El Monte"` runs fetch -> OSM -> convert -> pipeline.
- [x] Validated on Temple City (`src/sources/ccrs_check.py`, slug `temple-city-ccrs`): 959 of 961 TIMS
      crashes 2016 - Jun 2026 match one to one, 959/959 same severity, KSI 74 vs 77, killed 11 vs 12,
      same top-10 intersections (top 3 exact). CCRS has +21 crashes (+2%).
- [x] Ran El Monte, Arcadia, Rosemead, San Gabriel. Per-city typo aliases in `src/cities.py`.
- [x] `src/compare_cities.py`: rates per 1k residents (ACS 2020-24 B01003) and per road-mile, 2017-2025,
      auto caveats. Summary + caveats + draft hooks: `docs/safer-sgv-ccrs.md`.
- [x] Temple City TIMS outputs re-verified byte-identical (24/24 processed + output files).
- [x] Small fixes: match.py skips crashes with no point; Rosemead boundary by OSM relation id (its OSM
      tag is broken); `OVERPASS_URL` env for a mirror when overpass-api.de is down.

### Next (chunk 3)
- [ ] Dante: read `docs/safer-sgv-ccrs.md`, pick 1-2 hooks, spot-check those corners on a map.
- [ ] San Gabriel 2022-23 look under-reported; if a hook uses San Gabriel rates, check against a TIMS pull.
- [ ] Arcadia: 18% of crashes have no location; add aliases / better geocode before trusting its ranking.
- [ ] Next cities: add each city's Census place code to `PLACE_FIPS` in compare_cities.py, then `make city-ccrs`.
- [ ] Site: still Temple City only. Any SGV page is a separate decision (not started).

### Blockers
- None for data. overpass-api.de was refusing requests on Nov 29; new cities may need
  `OVERPASS_URL=https://maps.mail.ru/osm/tools/overpass/api` (osmnx caches by URL, so keep using the same one).

## Safer SGV chunk 1 of 3: Nov 28 2026

### Done
- [x] Checked what raw data is on this Mac: **Temple City only**. `data/raw/` (and the copy in
      `~/Downloads/`) is 1,057 crashes, every row CITY = TEMPLE CITY, LA County, Jan 3 2015 to Jun 27 2026.
      No El Monte or other SGV city export exists anywhere on the Mac.
- [x] Pipeline takes a city: `src/cities.py` + `--city "El Monte"` on load_data, validate,
      intersections, match. Other cities read/write `data/cities/<slug>/` (gitignored).
- [x] `src/city_stats.py` → `key_stats.md` / `.json`: counts, KSI, worst day/hour, busiest weekday
      3-hour window, top intersections, top factors.
- [x] `make city CITY="El Monte"` runs the whole thing for one city.
- [x] Temple City proof: ran main's pipeline and this branch's side by side (same hash seed).
      All 12 processed files + 3 reports are byte-identical. key_stats reproduces 1,057 / 14 killed /
      77 seriously injured / 201 weekday 3–6 PM (19%) / top 3 = 39, 37, 33.
- [x] Ran Temple City's data through the *new-city* code path (no aliases, no TIMS check, OSM bbox):
      0 of 1,057 crashes land on a different intersection. A new city should work without hand tuning.
- [x] TIMS download steps for other cities written in `data/README.md`.

### Next (chunk 2)
- [ ] Dante: pull El Monte from TIMS (steps in `data/README.md`), drop files in
      `data/cities/el-monte/raw/`, run `make city CITY="El Monte"`, read `key_stats.md` + `match_report.md`.
- [ ] Then the rest of the SGV list in `src/cities.py`, one export each (subagents can run + check each city).
- [ ] Per city: skim the "names not in OSM" line in match_report.md and add obvious typo aliases
      to that city's entry in `src/cities.py`.

### Blockers
- No crash data for any city but Temple City. TIMS needs Dante's login, so the exports are on him.
- Not on the site: no website changes, no deploy. The map/site/audience/checks scripts are still Temple City only.
