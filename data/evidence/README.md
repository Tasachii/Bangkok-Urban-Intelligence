# Recorded pipeline evidence

This directory records actual local pipeline runs. The main source was a bounded real Overpass response with OSM base time `2026-11-27T09:53:59Z`. The standard and radius-boundary fixtures are synthetic test data, not observations about Bangkok. Raw and normalized working files are not tracked by Git; see the manifests for source checksums and counts.

| Evidence | What it records |
| --- | --- |
| [Actual manifest](actual_manifest.json), [fixture manifest](fixture_manifest.json), [boundary manifest](boundary_manifest.json) | Source kind, upstream time, bounds, artifact hashes, counts, version and batch identity |
| [Artifact checksums](artifact-sha256.txt) | Saved source and normalized/quarantine hashes |
| [Unit tests](unit-tests.log), [database tests](postgis-regression.log), [lint](lint.log) | Python verification output |
| [Fixture assertions](fixture-assertions.txt), [boundary assertions](boundary-assertions.txt) | Exact expected counts and inclusive radius checks |
| [Fixture metrics](fixture-metric-check.txt), [boundary metrics](boundary-metric-check.txt), [actual metrics](real-metric-check.txt) | Independent distance and metric comparisons |
| [Fixture build 1](dbt-fixture-1.log), [build 2](dbt-fixture-2.log), [actual build 1](dbt-real-1.log), [build 2](dbt-real-2.log) | Successful numbered dbt builds |
| [Fixture stats 1](fixture-stats-1.txt), [stats 2](fixture-stats-2.txt), [actual stats 1](real-stats-1.txt), [stats 2](real-stats-2.txt) | Counts and fingerprints across repeated loads |
| [Rerun comparison](rerun-comparison.txt), [lineage](real-lineage.txt), [query plan](spatial-explain.txt) | Identical repeated results, source-to-mart linkage and actual index usage |
| [Dashboard checks](dashboard-checks.txt), [final polish checks](publication-polish-checks.txt) | Actual mart export comparison, browser checks, unit tests, lint and JSON checksum |
| [CI local checks](ci-local-checks.txt), [browser cleanup retest](browser-cleanup-retest.txt) | Workflow validation, local checks and repeated browser cleanup results |
| [Overpass retry checks](overpass-retry-checks.txt), [endpoint checks](overpass-endpoint-checks.txt) | Hosted manual fetch failures, bounded retry and endpoint provenance tests |

Older baseline and failing regression logs are retained to show what the tests caught before corrections. The final numbered fixture and actual logs and passing radius-boundary log supersede those results. The current static dashboard uses the same saved actual batch; its public data is exported separately from the verified mart.

See [pipeline verification and reproducibility](../../DEV_HANDOFF.md) for exact commands, schema, measurements and limitations, and [publication notes](../../PUBLICATION_HANDOFF.md) for the static dashboard checks.

## Citywide district evidence

- [Boundary feasibility](citywide-feasibility.json): actual PBF hashes, 50 district relation IDs/names, city/district geometry coverage and gap measurements.
- [Batch manifest](citywide-manifest.json): verified source identity, geolocated feature count, artifact hashes and extraction scope.
- [First stats](citywide-stats-1.txt), [repeat stats](citywide-stats-2.txt) and [spatial query plan](citywide-spatial-explain.txt): exact district, assignment and proximity results and repeat fingerprints.
- [Citywide validation](citywide-validation.txt) and [browser/local checks](citywide-dashboard-checks.txt), and [default atlas and comparisons](citywide-default-checks.txt): actual commands and results.

See [citywide analysis](../../CITYWIDE.md) and [verification review](../../CITYWIDE_REVIEW.md).
