# Bangkok Urban Intelligence

A small, reproducible data-engineering pipeline that ingests bounded OpenStreetMap (OSM) transit and
point-of-interest data, normalizes it with Python, upserts it into PostGIS, and builds an 800-metre
transit-proximity mart with dbt.

The output is an **OSM mapping-density/proximity indicator**, not an objective livability score. It
does not include rent, traffic, safety, accessibility barriers, service frequency, or route-network
travel time.

## Independent QA

The v0.2.0 local MVP passed independent QA: 22 Python/PostGIS tests, eight complete dbt builds
(29 data tests and two models per build), a fresh real-data download and rebuild, exact-distance
boundary verification, snapshot replay, and failed-publication/lineage checks. The tested code
snapshot is commit `c0044dbb5699d99ff4119a42ce3144699ce1b06c`. The result covers a bounded central
Bangkok OSM sample, not the entire city or multiple independent data providers.

## Architecture

```text
Overpass API or offline JSON fixture
              |
              v
Python validation + classification ----> quarantine JSONL
              |
              v
staged JSONL + quarantine + SHA-256 manifest
              |
        verify manifest and both artifacts
        transactional snapshot upsert
              v
PostGIS raw.osm_features (Point, EPSG:4326)
         + raw.ingestion_batches
              |
       dbt staging + tests
              v
analytics_marts.fct_transit_accessibility
```

`raw.osm_features` has one current row per OSM element (`feature_key = osm:<type>:<id>`). The mart
has one row per mapped transit feature and counts distinct mapped POIs within 800 metres. The
loader requires the normalized file, quarantine file and manifest, verifies both artifact SHA-256s,
row counts, bounds and deterministic batch ID, and only then starts the database transaction.

The raw table is a **single complete bounded snapshot**, not additive incremental ingestion. Loading
snapshot B removes keys absent from B, updates shared keys and adds new keys; both raw rows and
batch metadata commit together. Repeating B leaves rows, timestamps and lineage unchanged. A new
batch changes the lineage of every retained row, even if feature content did not change. Prior batch
manifests remain in `raw.ingestion_batches` for audit, but old feature rows are not retained. Real and
fixture snapshots never mix. Never supply a partial export. An empty or invalid normalized batch is
refused; an Overpass response containing an error `remark` is rejected before normalization.
Run dbt after loading a snapshot; do not serve a stale mart between steps.

File publication stages all three artifacts and any prior-file backups before replacing destinations,
with the manifest published last. A normal staging/publication error restores the old files. A process
kill or disk/power failure can interrupt multi-file replacement, so the files are not a filesystem-wide
atomic transaction. The manifest is the commit record: the loader rejects missing/mixed/corrupt
artifacts, including a valid JSONL paired with the wrong manifest. Retry ingestion to restore a coherent
batch. Run serially (no concurrent writers); SHA-256 proves integrity against the manifest, not source
authenticity or protection against someone rewriting all artifacts and recalculating hashes.

## Quick start: offline fixture

Requirements: Python 3.11 or 3.12. The unit test and fixture paths do not need Docker or network.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
make test
make lint
make fixture
wc -l data/processed/fixture_features.jsonl
cat data/evidence/fixture_manifest.json
```

The fixture is synthetic and contains deliberately malformed, duplicate, and out-of-bounds records.
It exists for deterministic offline tests; it is not evidence about Bangkok.

## Run a bounded real OSM ingestion

The checked bounding box is `(south=13.73, west=100.50, north=13.76, east=100.53)`, a small central
Bangkok area. The query requests transit features and selected amenity/shop/leisure POIs.

```bash
make real
cat data/evidence/actual_manifest.json
```

To replay a previously fetched response without touching the network, run `make cached-real`.
The API response and normalized JSONL are intentionally gitignored. The manifest stores source URL, ODbL reference, upstream OSM base timestamp, source generator,
input and both output SHA-256s, bounds, counts, pipeline version and normalizer-code SHA-256.
`generated_at_utc` is normalization time; `retrieved_at_utc` is recorded on direct fetch and null
for cached replay when the original retrieval time is unavailable. Fixture source/license/OSM
timestamps are null rather than falsely attributed to OSM. The stable `batch_id` hashes the
canonical identity fields (not volatile paths or timestamps); a different upstream input hash
produces a different batch, even if its normalized features are identical. Overpass may rate-limit or
time out; retry later rather than enlarging the bounding box.

## PostGIS and dbt

Requirements: Docker Engine with Compose v2. The credentials in Compose are local development values
only and must not be reused in a shared or production environment. PostGIS binds to
`127.0.0.1:55432` to avoid common local PostgreSQL ports. Compose resources have the unique
project name `bangkok-urban-intelligence`. If that host port is already occupied by another project,
stop and choose an unused port in Compose and the opt-in integration test target; do not stop other
containers.

```bash
make db-up
make fixture
make load-fixture
make dbt-build
make snapshot-stats
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_fixture.sql
docker compose exec -T postgis psql -U urban -d urban -f /dev/stdin < sql/example_query.sql
# Optional: opt-in test replaces this project DB with synthetic snapshots.
make integration-test
make load-fixture
make dbt-build
make db-down
```

For real data, run `make real` (fresh fetch) or `make cached-real` (saved response), followed by
`make load-real`, `make dbt-build` and `make snapshot-stats`. Repeat the load/build/stats sequence
and compare the raw and mart digests to verify idempotency. A raw digest includes the loaded timestamp
and will differ across independent installations; compare consecutive reruns of the same batch on
the same database. Both fingerprints include `batch_id`, so a fresh upstream response with different
source bytes can yield identical metrics but different fingerprints. `make db-up` also applies the
idempotent lineage schema migration to an existing project database; reload a verified snapshot
before dbt if upgrading from 0.1. `dbt build` runs the
models plus source, generic, and singular data tests. The raw table has GiST indexes on `geom` and
the exact `geom::geography` expression used by spatial joins.

## Schema and lineage dictionary

Grain: normalized JSONL and `raw.osm_features` each have one record per OSM element in the
current bounded snapshot. `raw.ingestion_batches` retains one row per verified batch (metadata only).
`analytics_staging.stg_osm_features` is a view at the raw feature grain; the mart is one row per
transit feature. Unless marked nullable, fields are required/non-null by contract; dbt views/tables
use tests and model expressions rather than SQL NOT NULL constraints. Raw keys and batch FK are
also constrained in PostgreSQL.

| Table / column | Type | Meaning / policy |
|---|---|---|
| raw / `feature_key` | text PK | `osm:<type>:<id>`, stable identity |
| raw / `osm_type`, `osm_id` | text, bigint | node/way/relation and positive OSM ID; unique pair |
| raw / `feature_type`, `category` | text, text | transit/public_transport or POI with one of six categories below |
| raw / `name` | text, nullable | name, English name, Thai name fallback; null if absent |
| raw / `latitude`, `longitude` | double precision | WGS84 degrees, fixed bounds |
| raw / `tags` | jsonb | OSM string-valued tag object; retained verbatim |
| raw / `geom` | geometry(Point,4326) | longitude-first point, valid and nonempty |
| raw / `loaded_at` | timestamptz | current row version load time; unchanged on identical batch replay |
| raw / `batch_id` | text FK | SHA-256 identity of the verified ingestion manifest |
| batches / `batch_id` | text PK | same identity as raw and mart |
| batches / `manifest` | jsonb | full first-verified manifest, including source URL/license, upstream time, hashes, generator, pipeline version, bounds and counts |
| batches / `first_loaded_at` | timestamptz | first successful insertion for this batch |
| staging / all raw fields | same types | preserves all columns, adds geography below |
| staging / `geography` | geography(Point,4326) | `geom::geography` for metre distances |
| mart / `transit_feature_key` | text | unique transit FK by contract |
| mart / `transit_name` | text, nullable | transit name from raw |
| mart / `latitude`, `longitude` | double precision | transit location, WGS84 degrees |
| mart / `batch_id` | text | same batch as transit raw row; link to manifest |
| mart / `radius_m` | integer | 800 m, inclusive |
| mart / `poi_count` | integer | number of unique POI keys within radius, >=0 |
| mart / `healthcare_count`, `education_count`, `food_count`, `shopping_count`, `public_service_count`, `recreation_count` | integer each | per-category unique POIs, >=0; sum equals poi_count |
| mart / `nearest_poi_distance_m` | numeric, nullable | closest joined POI in metres rounded to 1 decimal; null iff poi_count=0 |

The ingest JSONL has the first nine raw business fields (through `tags`); PostGIS constructs geometry,
load time and batch ID. Quarantine rows are `osm_type` (nullable), `osm_id` (nullable), `reason` (text);
invalid identities retain their source values for diagnosis. Unrecognized extra source/normalized
fields do not extend the schema; arbitrary OSM tags are retained in `tags`, while unmapped feature
categories are quarantined. Missing required normalized fields cause the entire load to fail.

Inspect lineage for the current mart:

```sql
SELECT DISTINCT m.batch_id, b.manifest, b.first_loaded_at
FROM analytics_marts.fct_transit_accessibility m
JOIN raw.ingestion_batches b USING (batch_id);
```

## Spatial correctness

- Coordinates enter as WGS84 longitude/latitude and are stored as `geometry(Point, 4326)`.
- `ST_IsValid` and SRID checks are enforced in PostGIS and tested in dbt.
- Distances and radius joins cast to PostGIS `geography` and use metres on the WGS84 spheroid.
  Membership is **inclusive: unrounded `ST_Distance(a,b) <= 800.0` metres**, not the displayed
  rounded distance. `ST_DWithin(a,b,800.01)` is only an indexed candidate filter (1 cm numerical
  cushion); the exact `ST_Distance <= 800` predicate rejects candidates outside the true radius.
  This resolves PostGIS floating-point disagreement at exactly 800 m without widening membership.
  Raw degree distances are never treated as metres.
- Ways and relations use the Overpass `center`, which is a representative point rather than the full
  polygon or route geometry.
- An 800 m straight-line geodesic radius is not an 800 m walking route. Rivers, road crossings,
  entrances, elevation, and network connectivity are not modeled.

## Tests and failure handling

```bash
make test
make lint
docker compose config --quiet
```

Python tests cover malformed/missing records, duplicate handling, category mapping, out-of-bounds
quarantine, deterministic reruns, load-time validation, and verified HTTPS. dbt tests cover identity,
accepted values, raw feature/category contract, non-empty transit and POI groups, geometry/SRID and
coordinate consistency, requested bounds, one row per transit, category totals and valid distance
semantics. An independent all-pairs spheroidal distance calculation checks the exact joined counts
and nearest distance; it is appropriate for the bounded MVP only, not a city-wide scalability
benchmark. The opt-in PostGIS test checks snapshot switching, no-op reruns and invalid-input
rejection, overlapping snapshot A→B (remove obsolete, update shared, add new), and mixed manifest
rejection. dbt also checks that all raw rows share a verified batch, counts reconcile with its
manifest and mart rows link to the correct batch. `make test` skips the database test by default.

For the deterministic radius boundary discovered by QA (synthetic, not real Bangkok evidence):

```bash
make boundary
make load-boundary
make dbt-build
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_boundary.sql
# Restore desired snapshot and build afterwards.
make load-fixture
make dbt-build
```

The literal test asserts 799.9 m and exactly 800.0 m included, 800.1 m excluded, and an isolated
transit row with zero POIs and null nearest distance. Custom ingestion must always pass the
matching manifest and quarantine to the CLI, e.g. `python -m bangkok_urban.load out.jsonl
--manifest manifest.json --quarantine q.jsonl --database-url <local-project-url>`.

## Source, license, and limitations

- Data: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), queried through the
  [Overpass API](https://overpass-api.de/). OSM data is licensed under ODbL 1.0; attribution and
  share-alike requirements apply to derived databases.
- No BMA, rent, population, or service-frequency source is silently mixed in. A second source was
  excluded from this MVP because no equally reproducible, correctly licensed, point-level dataset was
  validated during implementation.
- OSM completeness varies by place and feature type. A missing POI can mean “not mapped,” not absent.
- Counts can double-represent a real-world facility if OSM contains multiple distinct elements for it.
- The bounding box is hard-coded for load validation and dbt tests. Boundary transit features can
  have POIs outside the sample; this edge effect undercounts nearby POIs.
- The raw table has no feature version history; batch manifest metadata is retained. Concurrent
  ingestion/build is unsupported; run serially.
- The live sample is time-varying. Exact counts in the evidence manifest are observations from that
  fetch, not permanent Bangkok facts or performance claims.

## Measured results (local development)

The saved real Overpass response (OSM base timestamp `2026-11-27T09:53:59Z`) had 2,773
input records, 2,760 accepted and 13 quarantined (representative points outside the bounds).
The raw database held 311 transit features and 2,449 POIs; dbt built 311 mart rows and 123,556
transit–POI pairs within the 800 m radius. The synthetic fixture yielded three raw rows, one mart
row, two nearby POIs and a nearest distance of 131.9 m. These are observations, not performance
claims or full-city statistics. See [DEV_HANDOFF.md](DEV_HANDOFF.md) and [evidence](data/evidence/README.md)
for exact commands, test outcomes and rerun fingerprints.
