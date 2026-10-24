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
