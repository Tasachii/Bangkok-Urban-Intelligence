PYTHON ?= python3.11
PBF ?= data/citywide/thailand-261126.osm.pbf
PBF_URL ?= https://download.geofabrik.de/asia/thailand/thailand-261126.osm.pbf
WORK := data/citywide
REPORT := data/evidence/citywide-feasibility.json

.PHONY: boundaries extract load build export
boundaries:
	$(PYTHON) scripts/citywide/feasibility.py $(PBF) --source-url $(PBF_URL) --md5 $(PBF).md5 --output-dir $(WORK) --report $(REPORT)
extract:
	$(PYTHON) scripts/citywide/extract.py $(PBF) --work-dir $(WORK) --boundary-report $(REPORT)
load:
	$(PYTHON) scripts/citywide/load.py --work-dir $(WORK)
build:
	docker compose --profile tools run --rm --build -v "$(CURDIR)/citywide/dbt:/usr/citywide" -w /usr/citywide dbt build --profiles-dir .
export:
	$(PYTHON) scripts/citywide/export.py
