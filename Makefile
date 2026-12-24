PY := .venv/bin/python

.PHONY: setup data analysis map site serve api all check clean flyer risk risk-all reports pitch schools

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

site: map flyer risk ## public website -> site/ (deploy this folder)
	$(PY) src/build_site.py

flyer:            ## print flyer, 5 languages, no QR -> flyer/*.pdf (US Letter + 1/8 in bleed)
	$(PY) flyer/build_flyer.py

risk:             ## validate the intersection risk model (train 2015-21, test 2022-26) -> docs/model_validation.md
	$(PY) src/risk_model.py validate --city temple-city
	$(PY) src/exposure_experiment.py
	mkdir -p docs && cat outputs/model_validation.md outputs/exposure_experiment.md > docs/model_validation.md

risk-all:         ## same validation for every city in config/cities (SGV cities need the safer-sgv data)
	$(PY) src/risk_model.py validate --all
	mkdir -p docs && cp outputs/model_validation_all_cities.md docs/model_validation_all_cities.md

reports:          ## risk reports for every configured city -> outputs/reports/<slug>/ (Temple City's also ship in site/risk)
	$(PY) src/risk_report.py --all

schools:          ## Safe Routes to School briefs for every school in every configured city -> outputs/safe_routes/ (site: make site)
	$(PY) src/safe_routes.py

pitch:            ## one-page pitch PDF -> outputs/pitch/ (needs: pip install reportlab==4.4.4)
	$(PY) src/risk_model.py score --city temple-city
	$(PY) src/pitch.py

check:            ## 41 pipeline checks -> outputs/pipeline_checks.md
	$(PY) src/checks.py

serve:            ## preview site/ locally with production headers (run `make api` too for reviews)
	$(PY) scripts/serve.py 8000

api:              ## local reviews API -> cache/reviews_dev.json (approve by setting "approved": true)
	node scripts/api_dev.js 8766

all: data analysis site check

clean:
	rm -rf site
