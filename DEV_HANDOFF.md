# Pipeline verification and reproducibility

This document describes the verified local pipeline, data contract and recorded measurements. The pipeline is version 0.2.0. The tested pipeline source was commit `c0044dbb5699d99ff4119a42ce3144699ce1b06c`; independent verification passed 22 Python/PostGIS tests and eight dbt builds (two models and 29 data tests per build), including a fresh real-data download and clean-volume rebuild.

## Reproduce the pipeline

Run these commands from the repository root. Requirements: Python 3.11 or 3.12 and Docker with Compose. The measured environment used PostgreSQL 16.4, PostGIS 3.4.3, dbt Core 1.12.7, postgres adapter 1.9.0 and Python 3.12 tool images.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
make test
make lint
docker compose config --quiet
make db-up
make integration-test              # changes the local project database
make boundary
make load-boundary
make dbt-build
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_boundary.sql
make fixture
make load-fixture
make dbt-build
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_fixture.sql
make snapshot-stats
make real                         # or make cached-real if raw JSON already exists
make load-real
make dbt-build
make snapshot-stats > /tmp/bangkok-stats-1.txt
make load-real
make dbt-build
make snapshot-stats > /tmp/bangkok-stats-2.txt
diff -u /tmp/bangkok-stats-1.txt /tmp/bangkok-stats-2.txt
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/example_query.sql
```

The two fixture datasets are synthetic. The fixture and boundary commands deliberately replace current data; restore the desired real snapshot before exporting the dashboard. For custom inputs, the loader requires the matching manifest and quarantine, not just JSONL:

```bash
python -m bangkok_urban.load data/processed/boundary_features.jsonl \
  --manifest data/evidence/boundary_manifest.json \
  --quarantine data/processed/boundary_quarantine.jsonl \
  --database-url postgresql://urban:urban_local_only@127.0.0.1:55432/urban
```

The credentials above are local development defaults, not an external account. The Compose service binds only to loopback. `make db-up` initializes or migrates this database without removing its volume. To check the saved artifact hashes when the original raw and processed files exist locally, run `shasum -a 256 -c data/evidence/artifact-sha256.txt`.

## Source and batch identity

The actual response came from the [Overpass interpreter](https://overpass-api.de/api/interpreter), which returns [OpenStreetMap data under ODbL 1.0](https://www.openstreetmap.org/copyright). The saved response reports `Overpass API 0.7.62.11 87bfad18` and OSM base time `2026-11-27T09:53:59Z`. Bounds: south 13.73, west 100.50, north 13.76, east 100.53. The retrieval clock time for the saved source is unknown; the cached manifest leaves it null rather than using the later normalization time. A fresh fetch can change the source identity even if normalized metrics happen to match.

| Artifact | SHA-256 |
| --- | --- |
| Saved actual response | `49b5ecbad2c9ed18b49400ce5d9b4cbcb45fa39bc8e0dc5f183b4ce1f41e5a6f` |
| Actual normalized JSONL | `9944efd4a2bcdd24a2363620fa7c8f21e018f2b0f88bf1ecdf0b36180fde4385` |
| Actual quarantine JSONL | `62f90921d9fab32169106af60432c2b99cee954dc10fb05399be03b2538cc6fd` |
| Standard fixture source | `2b9d5782705e063295332ce367fd2b299d95dccdb61b3a942da0efcb03fb7ca2` |
| Normalizer source code for the saved batch | `2f36784b72d60cf512d07d16b8b02498918959afe35fc7db65812ec6ba0dd042` |

The saved dashboard remains tied to the normalizer fingerprint above. The later retry and endpoint-selection updates change the code fingerprint, so a new normalization of identical raw bytes will have a new batch ID. It does not change the saved export or the classification and spatial logic.

A new real download publishes its raw JSON and checksum-bound source receipt together. Cached normalization reads the receipt to recover the selected endpoint and original retrieval time, or uses the original matching manifest for legacy caches. It refuses missing, mismatched or unlisted provenance. The older saved real sample has no receipt and retains its known default endpoint and null retrieval time.

Each manifest records the source kind, filename, URL, source generator, license ID/reference, attribution, upstream and retrieval times, normalization time, bounds, source and output hashes, counts, pipeline version, normalizer hash and batch ID. Fixture OSM metadata is null. The batch identity hashes canonical content fields rather than volatile timestamps or paths. The database retains the first verified manifest per batch; all current raw and mart rows refer to it.

Inspect the current mart's lineage:

```sql
SELECT DISTINCT m.batch_id, b.manifest, b.first_loaded_at
FROM analytics_marts.fct_transit_accessibility m
JOIN raw.ingestion_batches b USING (batch_id);
```

## Schema and how data is validated

Normalized JSONL and raw data contain one row per mapped OSM element in the current snapshot. All fields below are required/non-null unless marked nullable. dbt views and tables use data tests and model expressions rather than SQL NOT NULL constraints; raw keys and batch references are also database constraints.

| Table / column | Data type | Meaning |
| --- | --- | --- |
| raw `feature_key` | text PK | `osm:<type>:<id>` |
| raw `osm_type`, `osm_id` | text, bigint | node/way/relation and positive unique OSM identity pair |
| raw `feature_type`, `category` | text | transit/public_transport or one of six POI categories |
| raw `name` | nullable text | OSM name, English name or Thai name; null if missing |
| raw `latitude`, `longitude` | double precision | WGS84 degrees; validated against bounds |
| raw `tags` | jsonb | String-valued OSM tags |
| raw `geom` | geometry(Point,4326) | Valid nonempty longitude-first point |
| raw `loaded_at` | timestamptz | Load time for current row version, unchanged on identical replay |
| raw `batch_id` | text FK | Verified manifest identity |
| batches `batch_id` | text PK | SHA-256 batch identity |
| batches `manifest` | jsonb | Full first-verified manifest |
| batches `first_loaded_at` | timestamptz | First successful load of the batch |
| staging | raw columns + geography | geography(Point,4326) cast for metre distances |
| mart `transit_feature_key` | text | Unique transit identity |
| mart `transit_name` | nullable text | Transit display name |
| mart `latitude`, `longitude` | double precision | Transit coordinates |
| mart `batch_id` | text | Batch reference |
| mart `radius_m` | integer | Inclusive radius, 800 m |
| mart `poi_count` | integer | Count of distinct nearby POI keys |
| mart `healthcare_count`, `education_count`, `food_count`, `shopping_count`, `public_service_count`, `recreation_count` | integer each | Non-negative category counts summing to poi_count |
| mart `nearest_poi_distance_m` | nullable numeric | Nearest joined POI in metres, rounded to one decimal; null exactly when count is zero |

JSONL has the nine business fields through `tags`; the database constructs geometry, load time and batch ID. Quarantine contains nullable `osm_type` and `osm_id` plus a reason. Missing required fields or invalid normalized values cause the whole load to fail; extra fields do not extend the schema. Unknown OSM tags may be kept in the tags object; unsupported feature types are quarantined.

A new verified snapshot transaction removes absent keys, updates retained keys and adds new ones. Prior batch manifests remain, but historical feature rows do not. File generation stages the normalized, quarantine and manifest artifacts and prior-file backups before publication. The manifest is published last; ordinary failures restore prior files. This is not a filesystem-wide atomic transaction during crashes, so the loader checks artifact hashes and counts before writing. Retry the whole generation after interruption, and do not run concurrent writers.

## Spatial calculation

The model casts WGS84 geometry to geography. `ST_DWithin(..., 800.01)` uses the geography GiST index as a candidate filter; the final `ST_Distance(...) <= 800.0` comparison uses the unrounded spheroidal distance and includes the boundary. The 1 cm candidate cushion does not increase the final radius. The independent dbt check calculates all-pairs distances without the candidate filter. It is reasonable for this bounded dataset, not a city-wide scaling strategy.

The boundary fixture has POIs at 799.9, 800.0 and 800.1 metres. The first two are included, the third is excluded, and a second isolated transit feature has zero POIs and null nearest distance. See [boundary SQL output](data/evidence/boundary-assertions.txt). The query plan for the saved real data shows `Index Scan using osm_features_geography_gix` and 123,556 joined rows, with a single observed execution time of 489.910 ms. This is not a before/after performance benchmark. See [query plan](data/evidence/spatial-explain.txt).

## Measured results

| Measure | Standard synthetic fixture | Synthetic boundary fixture | Saved actual OSM |
| --- | ---: | ---: | ---: |
| Input | 7 | 7 | 2,773 |
| Accepted, unique raw | 3 | 5 | 2,760 |
| Rejected | 4 | 2 | 13 |
| Transit | 1 | 2 | 311 |
| POIs | 2 | 3 | 2,449 |
| Mart rows | 1 | 2 | 311 |
| Transit–POI pairs | 2 | 2 | 123,556 |
| POIs per transit, min–max | 2–2 | 0–2 | 21–755 |
| Zero-POI transit | 0 | 1 | 0 |
| Metric comparison mismatches | 0 | 0 | 0 |

Real POI counts by category: education 49, food 842, healthcare 62, public services 21, recreation 269, shopping 1,206. All 13 real rejections are representative points outside the bounds. The standard fixture's nearest distance is 131.9 m; real distance range is 1.6–208.3 m.

| Verification | Recorded outcome |
| --- | --- |
| Python tests, database enabled | 22 passed |
| Python tests, offline | 21 passed, 1 database test skipped |
| Ruff and Compose config | Passed |
| Boundary dbt | 2 models + 29 data tests passed, 1.61 s |
| Fixture dbt reruns | Both passed, 1.77 s and 1.98 s |
| Actual dbt reruns | Both passed, 5.29 s and 5.21 s |
| Fixture and radius SQL assertions | Passed |
| Independent spatial reconciliation | Zero differences for all three snapshots |
| Repeated fixture/actual stats | Identical fingerprints within each pair |

| Snapshot | Batch ID | Raw MD5 | Mart MD5 |
| --- | --- | --- | --- |
| Standard fixture | `f568e920474ddfbe9ec119599f7c4e6fe834abb4afc71c4aac1ab5c58aeb8c83` | `84ffdd06d4693b721eedd1ad89784b05` | `f25cf44ffa1454577fc66f1716e9558a` |
| Saved actual OSM | `b033729315a52b185649af6ea4c7a02a60de10da0d68671f01e5341dd9b21025` | `1572430c98c72196d8b8c6d9e36b256e` | `968e24a23a21a0eaa6e6ebaad6bd468e` |

Raw fingerprints include load timestamps; both fingerprints include batch identity. Independent installs or a different source hash can legitimately change fingerprints. Compare consecutive replays of the same batch, not separate fetches. Detailed command output is in [the evidence directory](data/evidence/README.md).

## Scope and limitations

This is a complete bounded snapshot, not an additive incremental history or city-wide data service. The source covers OSM only, with possible mapping gaps and duplicated real-world facilities. It contains no walking routes, service schedule, rent, safety or livability measures. Crash recovery across files and concurrent writers are not tested, and file hashing is integrity validation rather than source authentication. The raw load and dbt build are separate transactions; rebuild before serving the mart. The dashboard reads a fixed exported snapshot and has no live database connection. No cloud database or billing service is required.
