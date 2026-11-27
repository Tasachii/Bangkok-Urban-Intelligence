# Dev2 handoff — Bangkok Urban Intelligence, QA remediation (0.2.0)

**Date:** 2026-11-27 (Bangkok time)  
**Scope:** Bangkok Urban Intelligence project only; existing Compose project `bangkok-urban-intelligence`, host binding `127.0.0.1:55432`.  
**Status:** developer verification complete; ready for a **fresh independent test2**, not a claim of QA acceptance. No sibling project/home repository edits, no cloud/account/billing changes. Lead's independent Git repository was left uncommitted for lead integration.

## QA D1–D4 disposition

| Finding | Resolution and evidence |
|---|---|
| D1 exact 800 m boundary | Reproduced original dbt failure (25 PASS, 1 ERROR). Model now uses indexed `ST_DWithin(...,800.01)` candidate filter plus unrounded `ST_Distance(...) <= 800.0` exact inclusive predicate. The 1 cm candidate cushion is not part of membership. Exact QA fixture copied into `tests/fixtures/radius_boundary.json`; `make boundary`, `make load-boundary`, `make dbt-build`, `sql/assert_boundary.sql` pass. QA's independent full metric comparison reports zero mismatches. |
| D2 failed-stage artifact mixing | Stage all outputs and backups before publishing, validate distinct regular-file destinations, publish manifest last, restore previous contents on ordinary staging/publish exceptions. Regression reproduces directory-as-manifest failure; another injects failure on the final rename after two replacements and verifies old bytes and no stray temp files. Loader requires matching normalized file, manifest and quarantine, checks canonical batch ID, fixed bounds, SHA-256s and counts before connecting to DB. Mixed A-manifest/B-artifact and either tampered artifact fail without modifying DB. |
| D3 accepted snapshot choice | Deliberately retain complete bounded snapshot semantics. Test A contains keys 101, 102, way 103; B retains 101 (changed name) and 102, adds 199 and omits 103. A→B leaves exactly 101/102/199 with B's lineage, no obsolete key, and identical repeat-B rows/timestamps. Both original manifests remain audit metadata; no additive or feature-history ingestion. |
| D4 lineage / schema | Version 0.2.0 manifests include endpoint, license URL/ID, generator, OSM base timestamp, retrieval time when known, source attribution, three artifact SHA-256s, version and exact normalizer code SHA-256; deterministic `batch_id` covers canonical source/transform/artifact identity. `raw.ingestion_batches` retains one full first-verified manifest per batch. Raw and mart rows carry batch ID; FK, dbt tests and literal lineage query verify traceability. README includes grain, types, nullability, extra-field policy and sample lineage join. `make db-up` migrates existing project volume in place; first verified load makes batch FK non-null. |

Historical 0.1.0 evidence in baseline logs is not current acceptance evidence. Original defect reproduction is in `data/evidence/boundary-red.log` and `d1-d4-red.log` (two new Python regressions failed for D2/D4 before fixes). Current passing results are in numbered fixture/real logs, `boundary-green.log`, `postgis-regression.log` and `*.txt` evidence.

## Environment and reproducible commands

Host Python 3.11, containers Python 3.12; PostgreSQL 16.4 with PostGIS 3.4.3; dbt Core 1.12.7 / postgres adapter 1.9.0. Project-local venv uses pytest 8.4.2, Ruff 0.17.6, psycopg 3.3.9 and certifi 2026.11.20. Same Docker project/volume reused. No unrelated containers accessed or modified. No volume deletion or fresh-volume rebuild during this remediation (previous QA independently validated 0.1.0 clean-volume behavior).

```bash
cd /Users/tasachi/Projects/de-portfolio/bangkok-urban-intelligence
# On fresh checkout:
python3.11 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
make test PYTHON=.venv/bin/python
make lint PYTHON=.venv/bin/python
docker compose config --quiet
make db-up
# Opt-in tests write synthetic snapshots to this disposable project DB.
make integration-test PYTHON=.venv/bin/python
URBAN_TEST_DATABASE_URL=postgresql://urban:urban_local_only@127.0.0.1:55432/urban PYTHONPATH=src .venv/bin/python -m pytest -q
# D1 boundary (synthetic)
make boundary PYTHON=.venv/bin/python
make load-boundary
make dbt-build
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_boundary.sql
make snapshot-stats
# Standard synthetic fixture
make fixture PYTHON=.venv/bin/python
make load-fixture
make dbt-build
make snapshot-stats > data/evidence/fixture-stats-1.txt
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/assert_fixture.sql
make load-fixture
make dbt-build
make snapshot-stats > data/evidence/fixture-stats-2.txt
diff -u data/evidence/fixture-stats-1.txt data/evidence/fixture-stats-2.txt
# Existing downloaded source; if starting without raw bytes, run `make real` instead.
make cached-real PYTHON=.venv/bin/python
make load-real
make dbt-build
make snapshot-stats > data/evidence/real-stats-1.txt
make load-real
make dbt-build
make snapshot-stats > data/evidence/real-stats-2.txt
diff -u data/evidence/real-stats-1.txt data/evidence/real-stats-2.txt
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < sql/example_query.sql
shasum -a 256 -c data/evidence/artifact-sha256.txt
```

Explicit CLI for custom snapshots now requires both verification inputs (previous unverified CLI intentionally rejected):

```bash
.venv/bin/python -m bangkok_urban.load data/processed/boundary_features.jsonl \
  --manifest data/evidence/boundary_manifest.json \
  --quarantine data/processed/boundary_quarantine.jsonl \
  --database-url postgresql://urban:urban_local_only@127.0.0.1:55432/urban
```

After each boundary, fixture and actual build, executed QA's independent comparison **read-only**:

```bash
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -f /dev/stdin < ../qa/test2-evidence/metric-check.sql
```

Both the external QA SQL and the independent dbt all-pairs distance test use inclusive `ST_Distance <= 800`, not the model's indexed candidate filter. QA script only read here, not modified.

## Measurements and provenance

Source: [OpenStreetMap contributors, ODbL 1.0](https://www.openstreetmap.org/copyright), [Overpass interpreter](https://overpass-api.de/api/interpreter). Real data replayed from the preceding worker's saved response, hash `49b5ecbad2c9ed18b49400ce5d9b4cbcb45fa39bc8e0dc5f183b4ce1f41e5a6f` (verified), generator `Overpass API 0.7.62.11 87bfad18`, upstream OSM base timestamp `2026-11-27T09:53:59Z`. Original manifest generation 09:57:19.723514 UTC; original fetch clock time not recorded, therefore `retrieved_at_utc` null for cached replay. QA independently fetched real data in its prior round; Dev2 did not fetch again. Bounds south 13.73, west 100.50, north 13.76, east 100.53. All 13 real rejections are out-of-bounds representative centers. Normalized and quarantine artifact checksums remain identical to 0.1.0. The exact source/normalizer version determines batch ID even if two fresh upstream snapshots have the same normalized features.

| Metric | Synthetic standard fixture | Synthetic boundary fixture | Saved actual OSM |
|---|---:|---:|---:|
| Input elements | 7 | 7 | 2,773 |
| Accepted / unique raw | 3 | 5 | 2,760 |
| Quarantined | 4 | 2 | 13 |
| Transit | 1 | 2 | 311 |
| POI | 2 | 3 | 2,449 |
| Unique mart rows | 1 | 2 | 311 |
| Radius matches | 2 | 2 | 123,556 |
| Min–max POI count / transit | 2–2 | 0–2 | 21–755 |
| Zero-POI transit | 0 | 1 | 0 |
| Independent comparison mismatch rows | 0 | 0 | 0 |

Real category counts: education 49, food 842, healthcare 62, public service 21, recreation 269, shopping 1,206. Fixture nearest distance 131.9 m; real closest-distance range 1.6–208.3 m. Exact boundary SQL result: 799.9 included, 800.0 included, 800.1 excluded. Isolated transit nearest distance NULL. No unsupported city-wide or objective livability claim.

## Current verification and reruns

| Check | Observed result |
|---|---|
| `make test PYTHON=.venv/bin/python` | 21 passed, 1 opt-in skip, 0.08 s, exit 0 |
| `make integration-test PYTHON=.venv/bin/python` | 1 passed, 1.01 s, exit 0 |
| Full suite with DB enabled | **22 passed**, 0.97 s, exit 0 |
| Ruff / Compose config | both exit 0 |
| Boundary dbt / literal SQL | PASS=31, WARN=0, ERROR=0, SKIP=0 (2 models + 29 data tests, 1.61 s); `DO` exit 0 |
| Fixture dbt passes 1 / 2 | both PASS=31, WARN=0, ERROR=0, SKIP=0; 1.77 s / 1.98 s |
| Actual dbt passes 1 / 2 (final reruns after full integration suite) | both PASS=31, WARN=0, ERROR=0, SKIP=0; 5.29 s / 5.21 s |
| Both digest/stat diffs | exit 0, byte-identical results including lineage |
| Standard fixture literal SQL | `DO`, exit 0 |
| Independent QA metric comparison on each of 3 snapshots | 0 mismatches for each (2 / 1 / 311 expected and actual rows) |
| Example real mart query | exit 0, 20 rows |
| Saved source and four normalized/quarantine artifacts | all five SHA-256 checks OK |

| Snapshot | Identical raw fingerprint across reruns | Identical mart fingerprint across reruns |
|---|---|---|
| Standard fixture | `84ffdd06d4693b721eedd1ad89784b05` | `f25cf44ffa1454577fc66f1716e9558a` |
| Actual OSM (final runs) | `1572430c98c72196d8b8c6d9e36b256e` | `968e24a23a21a0eaa6e6ebaad6bd468e` |

The upstream input bytes, normalized/quarantine hashes and batch ID are stable for these replays. Raw fingerprints contain load timestamps, so fresh volumes or switching back from another batch will legitimately change the raw fingerprint. The mart fingerprint now includes batch lineage, so changing source bytes can change the fingerprint even with identical numeric metrics.

Batch IDs measured in DB:

- Standard fixture: `f568e920474ddfbe9ec119599f7c4e6fe834abb4afc71c4aac1ab5c58aeb8c83`
- Exact-radius synthetic fixture: `99ea04f03ecf14a1332e036ac2f29fdc050833ba97e0be43328284bf58e0161a`
- Saved actual OSM: `b033729315a52b185649af6ea4c7a02a60de10da0d68671f01e5341dd9b21025`
- Code SHA-256 (normalizer): `2f36784b72d60cf512d07d16b8b02498918959afe35fc7db65812ec6ba0dd042`.

Query plan verification of the corrected indexed candidate + exact distance predicate (actual data):

```bash
docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -U urban -d urban -c "EXPLAIN (ANALYZE, BUFFERS) SELECT count(*) FROM raw.osm_features t JOIN raw.osm_features p ON ST_DWithin(t.geom::geography,p.geom::geography,800.01) AND ST_Distance(t.geom::geography,p.geom::geography)<=800 WHERE t.feature_type='transit' AND p.feature_type='poi';"
```

Observed `Index Scan using osm_features_geography_gix` on the candidate geography predicate, 123,556 joined rows and 489.910 ms execution (single local observation, not a performance comparison). Exact SQL and full output in `data/evidence/spatial-explain.txt`. `data/evidence/real-lineage.txt` shows the current mart-to-manifest join with actual OSM endpoint, ODbL, upstream time, version and code hash.

## Limitations and remaining independent verification

- D2 repairs normal stage or publication exceptions; no filesystem-wide atomic transaction across separate file paths or guarantee against power loss or abrupt process termination. Manifest is the final commit record, and loader fails closed on mismatched/missing files. Crash recovery and concurrent writers are not tested/supported. Retry complete ingestion on failure. Raw source fetch is separately published; loading requires the corresponding verified normalized/quarantine/manifest triplet. Hash validation is integrity checking, not authentication. The raw source hash is calculated at ingestion; loader verifies produced artifacts, not a second copy of the raw file.
- D3 is intentional bounded snapshot replacement. Prior manifest metadata is preserved, not historical feature rows. Load and dbt build are separate transactions; do not serve the previous mart after loading a new snapshot until dbt succeeds. No full historical backfill or additive batches.
- Bucketing uses a fixed central Bangkok rectangle and representative centers. Radius is straight-line geodesic, not street walking distance; outside-bounds POIs unavailable and counts may double-represent facilities mapped by multiple OSM IDs. Source completeness and tagging vary. No rent, second source, route schedules, city-wide claims or cloud deployment.
- Dev2 reused previously fetched bytes; new network acquisition after code change is unverified. Previous test2 independently fetched actual OSM successfully after retry. Fresh-volume 0.2.0 verification and fresh independent test2 remain outstanding; this pass used explicitly authorized existing Compose resources. The source requires a new fetch on a checkout without ignored raw data. No committed project SHA yet (lead owns Git integration).

**Lead:** D1, D2, D4 developer fixes verified and D3 accepted snapshot semantics verified. Ready for a fresh QA test2. Existing scoped database remains healthy with actual snapshot (2,760 raw, 311 mart) loaded. QA should use the updated manifest-required commands and expect fingerprints to include `batch_id`. The release decision remains with lead/independent QA.
