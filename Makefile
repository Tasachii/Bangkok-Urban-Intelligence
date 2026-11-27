PYTHON ?= python3.11
BBOX := 13.73 100.50 13.76 100.53
export OVERPASS_ENDPOINT ?= https://overpass-api.de/api/interpreter

.PHONY: install test lint fixture real db-up db-down load-fixture load-real dbt-build integration-test cached-real snapshot-stats

install:
	$(PYTHON) -m pip install -e '.[dev]'

test:
	PYTHONPATH=src $(PYTHON) -m pytest -q

lint:
	PYTHONPATH=src $(PYTHON) -m ruff check src tests

fixture:
	PYTHONPATH=src $(PYTHON) -m bangkok_urban.ingest \
		--source tests/fixtures/osm_fixture.json \
		--output data/processed/fixture_features.jsonl \
		--quarantine data/processed/fixture_quarantine.jsonl \
		--manifest data/evidence/fixture_manifest.json \
		--bbox $(BBOX)

real:
	PYTHONPATH=src $(PYTHON) -m bangkok_urban.ingest \
		--fetch-to data/raw/osm_overpass.json \
		--endpoint "$$OVERPASS_ENDPOINT" \
		--output data/processed/osm_features.jsonl \
		--quarantine data/processed/quarantine.jsonl \
		--manifest data/evidence/actual_manifest.json \
		--bbox $(BBOX)

db-up:
	docker compose up -d --wait postgis
	docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/init.sql

db-down:
	docker compose down

load-fixture:
	docker compose --profile tools run --rm --build pipeline data/processed/fixture_features.jsonl --manifest data/evidence/fixture_manifest.json --quarantine data/processed/fixture_quarantine.jsonl

load-real:
	docker compose --profile tools run --rm --build pipeline data/processed/osm_features.jsonl --manifest data/evidence/actual_manifest.json --quarantine data/processed/quarantine.jsonl

dbt-build:
	docker compose --profile tools run --rm --build dbt build --profiles-dir .

# Opt-in: replaces data in this project's disposable database with test snapshots.
integration-test:
	URBAN_TEST_DATABASE_URL=postgresql://urban:urban_local_only@127.0.0.1:55432/urban \
		PYTHONPATH=src $(PYTHON) -m pytest -q tests/test_postgis.py

cached-real:
	PYTHONPATH=src $(PYTHON) -m bangkok_urban.ingest \
		--source data/raw/osm_overpass.json \
		--output data/processed/osm_features.jsonl \
		--quarantine data/processed/quarantine.jsonl \
		--manifest data/evidence/actual_manifest.json \
		--bbox $(BBOX)

snapshot-stats:
	docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/snapshot_stats.sql

.PHONY: boundary load-boundary
boundary:
	PYTHONPATH=src $(PYTHON) -m bangkok_urban.ingest \
		--source tests/fixtures/radius_boundary.json \
		--output data/processed/boundary_features.jsonl \
		--quarantine data/processed/boundary_quarantine.jsonl \
		--manifest data/evidence/boundary_manifest.json \
		--bbox $(BBOX)

load-boundary:
	docker compose --profile tools run --rm --build pipeline data/processed/boundary_features.jsonl --manifest data/evidence/boundary_manifest.json --quarantine data/processed/boundary_quarantine.jsonl
