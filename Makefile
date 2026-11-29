PY := .venv/bin/python

.PHONY: setup data analysis map site serve api all check clean city city-ccrs

setup:            ## create the virtualenv and install pinned dependencies
	python3.11 -m venv .venv && $(PY) -m pip install -r requirements.txt

data:             ## clean the raw TIMS export, then intersections + crash matching
	$(PY) src/load_data.py
	$(PY) src/validate.py
	$(PY) src/intersections.py
	$(PY) src/match.py
	$(PY) src/features.py

analysis:         ## school/pedestrian rankings, sidewalks, traffic volumes
	$(PY) src/analysis_ped_schools.py
	$(PY) src/sidewalks.py
	$(PY) src/volumes.py

map:              ## outputs/temple_city_crash_map.html + Las Tunas fact sheet
	$(PY) src/build_map.py

site: map         ## public website -> site/ (deploy this folder)
	$(PY) src/build_site.py

check:            ## 41 pipeline checks -> outputs/pipeline_checks.md
	$(PY) src/checks.py

serve:            ## preview site/ locally with production headers (run `make api` too for reviews)
	$(PY) scripts/serve.py 8000

api:              ## local reviews API -> cache/reviews_dev.json (approve by setting "approved": true)
	node scripts/api_dev.js 8766

all: data analysis site check

# Safer SGV: crash pipeline + headline stats for one other city (Temple City's targets above are unchanged).
#   make city CITY="El Monte"   reads data/cities/el-monte/raw/, writes data/cities/el-monte/{processed,outputs}/
city:             ## one city's pipeline: clean -> validate -> intersections -> match -> key_stats.md
	@test -n "$(CITY)" || (echo 'usage: make city CITY="El Monte"' && exit 1)
	$(PY) src/load_data.py --city "$(CITY)"
	$(PY) src/validate.py --city "$(CITY)"
	$(PY) src/intersections.py --city "$(CITY)"
	$(PY) src/match.py --city "$(CITY)"
	$(PY) src/city_stats.py --city "$(CITY)"

# Same, but from public CHP CCRS data (data.ca.gov, no TIMS login). See src/sources/ccrs.py.
#   make city-ccrs CITY="El Monte"   downloads to data/cities/el-monte/raw/ccrs/, converts, runs the pipeline
city-ccrs:        ## one city from CCRS: fetch -> OSM intersections -> convert -> make city
	@test -n "$(CITY)" || (echo 'usage: make city-ccrs CITY="El Monte"' && exit 1)
	$(PY) src/sources/ccrs_fetch.py --city "$(CITY)"
	$(PY) src/intersections.py --city "$(CITY)"
	$(PY) src/sources/ccrs.py --city "$(CITY)"
	$(MAKE) city CITY="$(CITY)"

clean:
	rm -rf site
