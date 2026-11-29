# Data

Not committed. The crash files are row-level police records (case IDs, victim ages, exact times), so the
repo ships the code to rebuild them, not the records.

## Get the raw files

1. Make a free account at UC Berkeley SafeTREC's TIMS: https://tims.berkeley.edu
2. SWITRS Query & Map → County: Los Angeles, City: Temple City, dates Jan 1 2015 to the latest available.
3. Download the Crashes, Parties and Victims tables (plus the pedestrian-only crash table) and save them as:

```
data/raw/temple_city_crashes_all.csv
data/raw/temple_city_crashes_pedestrian.csv
data/raw/temple_city_parties.csv
data/raw/temple_city_victims.csv
```

Then run `make all`. Everything else (OpenStreetMap streets, schools, bus stops, census) is fetched from
keyless public endpoints and cached in `cache/`.

## Other San Gabriel Valley cities (Safer SGV)

The export on disk is Temple City only (every row has CITY = TEMPLE CITY). Each other city needs its own
TIMS export. Same query, one city at a time:

1. TIMS → SWITRS Query & Map.
2. Location: County = **Los Angeles**, City = the city (for example **El Monte**). One city per query, so
   the files line up with one city boundary.
3. Dates: **Jan 1 2015** to the same end date as Temple City's file (**Jun 30 2026**), so cities compare
   like for like. Leave the other filters (severity, party type, etc.) at their defaults: TIMS's
   SWITRS data is injury and fatal crashes only, which is what Temple City used.
4. Download the **Crashes**, **Parties** and **Victims** tables. The pedestrian-only crashes table is
   optional for a new city (without it the pipeline uses the PEDESTRIAN_ACCIDENT = Y rows).
5. Save them under the city's folder, named with the city's slug (lowercase, `_` for spaces):

```
data/cities/el-monte/raw/el_monte_crashes_all.csv
data/cities/el-monte/raw/el_monte_parties.csv
data/cities/el-monte/raw/el_monte_victims.csv
data/cities/el-monte/raw/el_monte_crashes_pedestrian.csv   (optional)
```

6. `make city CITY="El Monte"`. Reports land in `data/cities/el-monte/outputs/` (`key_stats.md` is the
   headline sheet). `data/cities/` is gitignored like `data/raw/`.

Cities already set up in `src/cities.py`: Alhambra, Arcadia, Azusa, Baldwin Park, Covina, Duarte,
El Monte, Glendora, Irwindale, La Puente, Monrovia, Monterey Park, Pasadena, Rosemead, San Gabriel,
San Marino, Sierra Madre, South El Monte, South Pasadena, West Covina.

Things to know:

- TIMS's City filter is the crash's reported city, not a map shape. Crashes on a street that forms the
  city line can be filed under the neighbour, and county islands (unincorporated pockets like East San
  Gabriel or South San Gabriel) belong to no city. Temple City's file has 44 crashes just outside the
  OSM city polygon, 10 of them more than 300 ft out.
- `load_data.py` stops if an export has rows from a different city (wrong dropdown or wrong file).
- The newest year in SWITRS is provisional and gets revised; re-download before quoting it.

## No TIMS login? Use CCRS (public, data.ca.gov)

The California Highway Patrol publishes the California Crash Reporting System (CCRS) on the state open
data portal: https://data.ca.gov/dataset/ccrs. One Crashes / Parties / InjuredWitnessPassengers table per
year, **2016 to now**, every agency (CHP, city police, LA County Sheriff), all severities. It has
`City Name`, `County Code`, the reporting agency's `NCIC Code`, officer lat/long, road names and distance.

```
make city-ccrs CITY="El Monte"
```

1. `src/sources/ccrs_fetch.py` pulls only that city's rows through the portal's SQL API
   (`data/cities/<slug>/raw/ccrs/`, a few MB per city).
2. `src/intersections.py` builds the OSM layer (needed for geocoding).
3. `src/sources/ccrs.py` converts to TIMS column names: injury crashes only, freeway and private-property
   crashes dropped, street-name geocode for POINT_X/Y. Writes `<stem>_crashes_all.csv` etc. + `source.json`.
4. The normal `make city` steps.

Tested on Temple City (`src/sources/ccrs_check.py`, city slug `temple-city-ccrs`): 959 of 961 TIMS injury
crashes 2016 to Jun 2026 have a CCRS crash with the same date and minute, all 959 with the same severity,
and the top-10 intersections are the same 10. CCRS has 21 extra crashes (+2%). CCRS has no 2015.
`src/compare_cities.py` puts the built cities side by side as rates (per 1,000 residents, per road-mile).
