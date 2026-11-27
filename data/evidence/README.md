# Evidence policy

`actual_manifest.json` is generated from a bounded live Overpass response and records its SHA-256,
bounding box, timestamp and row counts. Raw and normalized API payloads are gitignored because they
are reproducible and change as OpenStreetMap changes. `fixture_manifest.json` is generated from the
small synthetic test fixture and is explicitly labeled `offline_fixture`.

The live source fetch and the database integration are separate evidence layers: a successful source
manifest does not imply that Docker/PostGIS/dbt ran. Record database and dbt output only after those
commands have actually succeeded.

## Integration evidence

The real input was fetched by the earlier worker; Dev2 replayed the same bytes, verified the
source SHA-256, and tested PostgreSQL/PostGIS and dbt locally. See `artifact-sha256.txt`,
`fixture-stats-*`, `real-stats-*`, `fixture-mart.txt` and `dbt-*.log` for measured results.
The `.log` files include the tool output as observed; build/install traces are local-only.
`actual_manifest.json` has the normalization timestamp from the cached replay, not the original
fetch timestamp. The upstream response has `osm3s.timestamp_osm_base = 2026-11-27T09:53:59Z`.
See [DEV_HANDOFF.md](../../DEV_HANDOFF.md) for the scope and limitations.

## QA remediation (0.2.0)

`boundary-red.log` records the original QA radius failure; `boundary-green.log`,
`boundary-assertions.txt` and `boundary-metric-check.txt` contain the corrected exact-boundary
verification on the same copied synthetic QA fixture. `d1-d4-red.log` records the initial failing
publication and metadata regressions. Final numbered fixture/real logs and stats supersede the
0.1.0 results. The manifests now contain batch identity, lineage and both artifact checksums.
The current real input remains the earlier saved bounded response, not a new network fetch.
