# TIMS export checklist (Safer SGV)

One row per city, in priority order. Same query every time, only the City changes, so after the first one
each export is about 3 minutes. Everything else (boundary, streets, intersections, schools, parks,
population, road-miles) is already cached; see `docs/sgv_readiness.md`.

## The query (identical for every city)

| Step | Setting |
|---|---|
| Sign in | https://tims.berkeley.edu (free account, approved instantly) |
| Tool | Analysis & Visualizations → **SWITRS Query & Map** (https://tims.berkeley.edu/tools/query/index.php?clear=true) |
| Step 1: dates | Start **01/01/2015**, end **06/30/2026** (same window as Temple City's file, so cities compare like for like) |
| Step 1: county | **Los Angeles** |
| Step 1: geography | **City** mode (not State Highway) → pick **one** city from the list below. One city per query: `load_data.py` stops if a file mixes cities. Don't pick "Unincorporated". |
| Step 2: filters | **Leave every filter at its default** → Continue. (TIMS is fatal + injury crashes only, which is what Temple City used.) |
| Step 3: downloads | On the results page download **Crashes**, **Parties** and **Victims** (three CSVs). |
| Optional | Pedestrian-only crash table: not needed for a new city; without it the pipeline uses the `PEDESTRIAN_ACCIDENT = Y` rows. |
| File them | `.venv/bin/python src/reference/drop_export.py ~/Downloads/<the three csvs>` (reads the city out of the files, renames and copies them into the right folder, refuses to mix cities or overwrite) |
| Run | the `make city` line in the table |

Tip: TIMS names its downloads generically, so do **one city at a time**: download its three files, run
`drop_export.py`, then start the next query. If you'd rather rename by hand, the target names are in the table.

## Cities

| # | done | city | TIMS City value | target folder | target files | then run |
|---|---|---|---|---|---|---|
| 1 | [ ] | **El Monte** | `El Monte` | `data/cities/el-monte/raw/` | `el_monte_crashes_all.csv`, `el_monte_parties.csv`, `el_monte_victims.csv` | `make city CITY="El Monte"` |
| 2 | [ ] | **Arcadia** | `Arcadia` | `data/cities/arcadia/raw/` | `arcadia_crashes_all.csv`, `arcadia_parties.csv`, `arcadia_victims.csv` | `make city CITY="Arcadia"` |
| 3 | [ ] | **Rosemead** | `Rosemead` | `data/cities/rosemead/raw/` | `rosemead_crashes_all.csv`, `rosemead_parties.csv`, `rosemead_victims.csv` | `make city CITY="Rosemead"` |
| 4 | [ ] | **San Gabriel** | `San Gabriel` | `data/cities/san-gabriel/raw/` | `san_gabriel_crashes_all.csv`, `san_gabriel_parties.csv`, `san_gabriel_victims.csv` | `make city CITY="San Gabriel"` |
| 5 | [ ] | **Alhambra** | `Alhambra` | `data/cities/alhambra/raw/` | `alhambra_crashes_all.csv`, `alhambra_parties.csv`, `alhambra_victims.csv` | `make city CITY="Alhambra"` |
| 6 | [ ] | **Monterey Park** | `Monterey Park` | `data/cities/monterey-park/raw/` | `monterey_park_crashes_all.csv`, `monterey_park_parties.csv`, `monterey_park_victims.csv` | `make city CITY="Monterey Park"` |
| 7 | [ ] | **Pasadena** | `Pasadena` | `data/cities/pasadena/raw/` | `pasadena_crashes_all.csv`, `pasadena_parties.csv`, `pasadena_victims.csv` | `make city CITY="Pasadena"` |
| 8 | [ ] | **Azusa** | `Azusa` | `data/cities/azusa/raw/` | `azusa_crashes_all.csv`, `azusa_parties.csv`, `azusa_victims.csv` | `make city CITY="Azusa"` |
| 9 | [ ] | **Baldwin Park** | `Baldwin Park` | `data/cities/baldwin-park/raw/` | `baldwin_park_crashes_all.csv`, `baldwin_park_parties.csv`, `baldwin_park_victims.csv` | `make city CITY="Baldwin Park"` |
| 10 | [ ] | **Covina** | `Covina` | `data/cities/covina/raw/` | `covina_crashes_all.csv`, `covina_parties.csv`, `covina_victims.csv` | `make city CITY="Covina"` |
| 11 | [ ] | **Duarte** | `Duarte` | `data/cities/duarte/raw/` | `duarte_crashes_all.csv`, `duarte_parties.csv`, `duarte_victims.csv` | `make city CITY="Duarte"` |
| 12 | [ ] | **Glendora** | `Glendora` | `data/cities/glendora/raw/` | `glendora_crashes_all.csv`, `glendora_parties.csv`, `glendora_victims.csv` | `make city CITY="Glendora"` |
| 13 | [ ] | **Irwindale** | `Irwindale` | `data/cities/irwindale/raw/` | `irwindale_crashes_all.csv`, `irwindale_parties.csv`, `irwindale_victims.csv` | `make city CITY="Irwindale"` |
| 14 | [ ] | **La Puente** | `La Puente` | `data/cities/la-puente/raw/` | `la_puente_crashes_all.csv`, `la_puente_parties.csv`, `la_puente_victims.csv` | `make city CITY="La Puente"` |
| 15 | [ ] | **Monrovia** | `Monrovia` | `data/cities/monrovia/raw/` | `monrovia_crashes_all.csv`, `monrovia_parties.csv`, `monrovia_victims.csv` | `make city CITY="Monrovia"` |
| 16 | [ ] | **San Marino** | `San Marino` | `data/cities/san-marino/raw/` | `san_marino_crashes_all.csv`, `san_marino_parties.csv`, `san_marino_victims.csv` | `make city CITY="San Marino"` |
| 17 | [ ] | **Sierra Madre** | `Sierra Madre` | `data/cities/sierra-madre/raw/` | `sierra_madre_crashes_all.csv`, `sierra_madre_parties.csv`, `sierra_madre_victims.csv` | `make city CITY="Sierra Madre"` |
| 18 | [ ] | **South El Monte** | `South El Monte` | `data/cities/south-el-monte/raw/` | `south_el_monte_crashes_all.csv`, `south_el_monte_parties.csv`, `south_el_monte_victims.csv` | `make city CITY="South El Monte"` |
| 19 | [ ] | **South Pasadena** | `South Pasadena` | `data/cities/south-pasadena/raw/` | `south_pasadena_crashes_all.csv`, `south_pasadena_parties.csv`, `south_pasadena_victims.csv` | `make city CITY="South Pasadena"` |
| 20 | [ ] | **West Covina** | `West Covina` | `data/cities/west-covina/raw/` | `west_covina_crashes_all.csv`, `west_covina_parties.csv`, `west_covina_victims.csv` | `make city CITY="West Covina"` |

## After each city (2 minutes)

1. Open `data/cities/<slug>/outputs/match_report.md` → "names not in OSM". Obvious typos go in that city's
   `road_aliases` in `src/cities.py` (same as El Monte's), then rerun `make city`.
2. Skim `outputs/key_stats.md` (the headline sheet) and `outputs/validation_report.md`.
3. Write the `CNTY_CITY_LOC` value from the crash file into `TIMS_CODES` in
   `src/reference/build_city_reference.py` (TIMS doesn't publish the code list; Temple City's is 1971),
   then rerun `.venv/bin/python src/reference/build_city_reference.py`.

## Gotchas

- **Covina** and **Rosemead**: OSM's name search gets these wrong (West Covina / no polygon). The cached
  boundary is right, but `src/intersections.py` re-geocodes on every `make city`, so `src/cities.py` must
  look them up by OSM relation id (`_OSM_RELATION` on safer-sgv: Rosemead 10435737, Covina 112060) before
  you run them. `src/reference/readiness.py` flags it.
- TIMS's City is the reported city, not a map shape: crashes on a street that is the city line can be filed
  under the neighbour, and county islands belong to no city.
- The newest year in SWITRS is provisional; re-download before quoting it.
- No login / TIMS down? safer-sgv also has a CCRS route (`make city-ccrs`, public CHP data, no login); see
  `data/README.md` on that branch.
