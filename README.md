# Bangkok Urban Intelligence

A data engineering project that turns OpenStreetMap data into an interactive atlas of Bangkok’s 50 district polygons. Python extracts the data offline from a dated Thailand PBF, PostGIS measures geographic distances and assigns points to districts, and dbt builds and tests district-level counts, densities and transit proximity metrics. The static dashboard reads only the exported district aggregates and simplified map geometry; it needs no database connection, account or API key. The original central Bangkok sample remains available separately.

I was curious about how Bangkok’s transit connects to everyday places around it. I started with a small central sample and wanted to see how the pattern changes from district to district. Geospatial data helps me explore that question, not decide which neighborhood is best.

**Citywide district atlas:** [Open the atlas](https://tasachii.github.io/bangkok-urban-intelligence/) (after deployment) · [HTML source](docs/citywide/index.html) · [District data](docs/citywide/data/districts.json)

![Citywide atlas showing the 50-district choropleth, selected district and ranking](docs/citywide/images/desktop.png)

[Citywide mobile preview](docs/citywide/images/mobile.png) · [Original central sample](https://tasachii.github.io/bangkok-urban-intelligence/sample.html) · [Sample screenshot](docs/images/dashboard-desktop.png)

## Contents

- [Citywide data and analysis](#citywide-data-and-analysis)
- [Citywide quick start](#citywide-quick-start)
- [Explore the original central sample](#explore-the-dashboard)
- [What the data shows](#what-the-data-shows)
- [Quick start](#quick-start)
- [Export and preview the dashboard](#export-and-preview-the-dashboard)
- [Pipeline](#pipeline)
- [Tests](#tests)
- [Continuous integration](#continuous-integration)
- [Data source and limits](#data-source-and-limits)

## Citywide data and analysis

The district atlas uses the dated [Geofabrik Thailand OSM PBF](https://download.geofabrik.de/asia/thailand/thailand-261126.osm.pbf), with upstream time **2026-11-26 21:21:01 UTC** and verified source checksums. The original full OSM district polygons match all 50 official Thai district names. The broader city relation covers 1,643.53 km², while the district union covers 1,567.39 km². The remaining 76.14 km² is not assigned to districts; no polygons are guessed. Citywide figures are for the district union.

| Measure | District-union result |
| --- | ---: |
| Verified districts | 50 |
| Mapped transit features | 5,624 |
| Mapped POI features | 25,434 |
| Transit–POI pairs within 800 m | 767,993 |
| POIs within 800 m of transit | 23,476 (92.3%) |
| POIs outside that proximity | 1,958 (7.7%) |
| City-boundary features without a district | 0 |
| Bbox candidates outside city | 5,747 |

Choose a map metric, search or filter districts, compare ranked values, click a polygon, zoom and inspect category mix, district area, counts and nearby-POI metrics. Show the wider city outline to see the administrative extent beyond the district union. Both Thai and English names come from the OSM relations.

The district view makes it possible to ask more useful questions than simply comparing overall totals. Four shortcuts focus on the count and proportion of mapped places beyond 800 m from transit, and on healthcare and education density. Every selected metric is compared with the median across all 50 districts; the proximity panel also shows the pooled citywide proportion. For example, Bang Khun Thian has 248 mapped POIs beyond the radius (of 555), while Nong Chok has 121 of 130 (93.08%). These counts and proportions answer different questions; neither proves unmet demand or inadequate transport. Category densities are approximate counts divided by exported district area. Analysis uses full geometry; only the display polygons are simplified at 15 m. Distance is geodesic within 800 m, not walking access or a population-based indicator.

## Citywide quick start

The independent pipeline uses the existing project-scoped PostGIS service, its own `citywide_raw` schema and `citywide_analytics` dbt models. Follow the dated download/checksum and boundary extraction commands in [CITYWIDE.md](CITYWIDE.md), then run:

```bash
.venv/bin/python -m pip install -r scripts/citywide/requirements.txt
make -f citywide/Makefile extract PYTHON=.venv/bin/python
make db-up
make -f citywide/Makefile load PYTHON=.venv/bin/python
make -f citywide/Makefile build
make -f citywide/Makefile export PYTHON=.venv/bin/python
python -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Open `http://127.0.0.1:8080/` to explore all 50 districts. The original sample is at `/sample.html`. The raw PBF is about 316 MB and stays outside Git; no repeated public Overpass requests are needed. The citywide build passed 5 models and 28 dbt tests twice; raw and mart fingerprints matched. The committed public data contains 50 district aggregates only, not individual nearby POI or transit records. See [citywide schema, verification and limitations](CITYWIDE.md) for exact results.

## Explore the dashboard

The following controls and results describe the original central Bangkok sample, which remains independently reproducible.

- Select a transit point on the map or in the location list to see its total and category counts, coordinates and nearest mapped POI.
- Change the map colour by healthcare, education, food, shopping, public services, recreation or all POIs.
- Filter by minimum count, search by name or OSM ID, sort locations and zoom around the selected point.
- Download the aggregate JSON. The map uses a coordinate grid rather than an external street basemap and works without a third-party tile service.

The radius is 800 metres measured along the WGS84 spheroid. The dashed ring is an illustration, not a walking or driving service area.

## What the data shows

The dashboard uses a saved actual Overpass response with OSM base time **2026-11-27 09:53:59 UTC**. The study area is `13.73–13.76°N, 100.50–100.53°E`, a small rectangle in central Bangkok.

| Measure | Saved sample |
| --- | ---: |
| Source elements | 2,773 |
| Accepted OSM features | 2,760 |
| Quarantined representative points | 13 |
| Mapped transit features | 311 |
| Mapped POIs | 2,449 |
| Transit–POI pairs within 800 m | 123,556 |
| POIs per transit feature, min–max | 21–755 |

The 123,556 pairs are not unique places: a POI can be near several transit features. These observations describe the saved sample, not the whole city.

## Quick start

Requirements: Python 3.11 or 3.12, Docker Engine with Compose and internet access for a new real-data fetch. The offline Python tests and fixture do not need Docker or network access.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
make test
make lint
make fixture
make db-up
make load-fixture
make dbt-build
make snapshot-stats
```

The offline fixture is synthetic, with seven input elements, three accepted features and four rejected elements. It produces one transit row with two nearby POIs. It is never used as real Bangkok evidence.

To load actual OSM data instead:

```bash
make real                 # fetch a bounded Overpass response
# Or: make cached-real    # replay data/raw/osm_overpass.json if already downloaded
make load-real
make dbt-build
make snapshot-stats
```

For a deliberate one-off fetch from the other allowlisted public Overpass instance, use:

```bash
make real OVERPASS_ENDPOINT=https://overpass.private.coffee/api/interpreter
```

The default remains `https://overpass-api.de/api/interpreter`. Both are listed in the [OpenStreetMap Overpass API instance list](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances) and serve OSM data. A run uses only the selected endpoint; it never switches servers automatically or uses another server to bypass a rate limit.

Each new download saves `osm_overpass.json.source.json` beside the raw response, with the exact selected endpoint, raw SHA-256 and retrieval time. Keep both files when copying a cache. `make cached-real` verifies that receipt against the raw bytes; older caches without a receipt can reuse their original matching manifest at `data/evidence/actual_manifest.json`. A missing or mismatched provenance record is rejected, rather than guessing the endpoint. Fixtures continue to have no OSM endpoint or retrieval time.

The saved raw response and normalized work files are excluded from Git. A fresh fetch may produce different counts or encounter an Overpass rate limit or gateway error. The fetch makes at most three attempts for HTTP 429, 502, 503 and 504 or network timeouts, waiting 10 then 20 seconds by default. A valid `Retry-After` can extend either wait to 60 seconds; if the server asks for longer, the fetch stops rather than retrying too early. Other HTTP or response-validation failures stop immediately. Exhausted retries fail the command without replacing the existing snapshot files.

The database uses the local Compose project `bangkok-urban-intelligence`, port `127.0.0.1:55432`; choose an unused mapping if that port is occupied. `make db-down` stops this project without removing its volume.

## Export and preview the dashboard

After loading the actual source and successfully building dbt:

```bash
python scripts/export_dashboard.py
python scripts/export_dashboard.py --check
python -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Open [http://127.0.0.1:8080/sample.html](http://127.0.0.1:8080/sample.html). Use a different free port if needed. The export reads the actual mart and its lineage without changing the database. It rejects a synthetic or stale snapshot and verifies counts, bounds and the fields allowed in the public data. The same verified batch produces identical export bytes. Re-normalizing with changed source code creates a new batch identity even when the feature counts match.

GitHub Pages serves `docs/` from the `main` branch. The page uses relative assets, so it also works at the repository subpath. The public JSON contains only transit identities, names, positions, counts by category, nearest POI distances and summary metadata. No individual POI rows or raw tags are exported.

## Pipeline

```text
Overpass JSON / synthetic fixture
        │
        ▼
Python normalization + quarantine + SHA-256 manifest
        │ verify artifacts and batch identity
        ▼
PostGIS raw snapshot + batch manifests
        │ indexed geography join, inclusive distance <= 800 m
        ▼
dbt staging view and transit-proximity table
        │ read-only allowlisted export
        ▼
Static HTML / CSS / JavaScript dashboard + aggregate JSON
```

| Layer | Grain |
| --- | --- |
| `raw.osm_features` | One current row per OSM element, with a WGS84 point and batch ID |
| `raw.ingestion_batches` | One verified manifest per batch |
| `analytics_staging.stg_osm_features` | One current feature with a geography representation |
| `analytics_marts.fct_transit_accessibility` | One transit feature and its nearby POI counts |
| `docs/data/transit.json` | One published aggregate row per transit feature, with snapshot metadata |

The loader treats every input as a complete bounded snapshot. A verified new snapshot replaces obsolete keys, updates shared keys and adds new ones in one transaction; an identical replay leaves rows and timestamps unchanged. It checks the manifest, normalized and quarantine hashes, counts and bounds before writing. Always run dbt after loading a different snapshot. See [pipeline verification and reproducibility](DEV_HANDOFF.md) for the column descriptions, batch lineage, commands and measured evidence.

## Tests

| Check | Command |
| --- | --- |
| Python unit tests and lint | `make test` · `make lint` |
| Project database snapshot and lineage test | `make integration-test` (writes synthetic fixtures) |
| Data quality and spatial checks | `make dbt-build` |
| Public export contract | `python -m unittest discover -s scripts -p 'test_*.py'` |
| Compare export with current actual mart | `python scripts/export_dashboard.py --check` |
| Browser interaction and responsive layout | `node scripts/check_dashboard.mjs` (Node 22+ and Chrome; set `CHROME_BIN` if needed) |

The pipeline at commit `c0044dbb5699d99ff4119a42ce3144699ce1b06c` passed independent verification: 22 Python/PostGIS tests and eight dbt builds, each with two models and 29 data tests. This included a fresh source fetch, a clean database rebuild, exact radius-boundary checks, snapshot overlap/replay, failed publication and lineage verification. The integration test changes the database; reload the intended snapshot and rebuild dbt afterward.

The original sample has eight export contract tests and an isolated Chrome browser smoke test. The citywide path adds seven optional local Python checks, three public-data checks and a separate browser smoke test: `node scripts/citywide/check_dashboard.mjs`. See [publication notes](PUBLICATION_HANDOFF.md) for the current dashboard checks, and [pipeline evidence](data/evidence/README.md) for recorded run outputs.

## Continuous integration

The [GitHub Actions workflow](.github/workflows/ci.yml) runs on pushes, pull requests and manual dispatches. It checks both static exports and JavaScript syntax without downloading a large PBF. The full citywide extraction and dbt verification run locally. It uses a standard Ubuntu runner with Python 3.11, Node 22 and a temporary Docker Compose database. It checks the Python tests and lint, export contract and JavaScript syntax, the PostGIS load test, the dbt fixture and repeated snapshot results. It also verifies that the dashboard export refuses synthetic data. The workflow removes its own database volume and containers at the end of each run.

For a fresh real-data check, open **Actions → CI → Run workflow**, select `refresh_real_osm`, and choose `overpass_endpoint` (the default or the listed alternate). This optional check fetches the bounded Overpass sample, loads it and verifies a temporary aggregate export and its recorded endpoint. It does not replace the published JSON or commit changes. Network access and Overpass availability can affect this manual check. If the bounded retries are exhausted, the run fails honestly; routine CI uses the offline fixture instead. Run the Chrome smoke test locally for the full browser interaction checks.

## Data source and limits

The saved public dashboard uses data from [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), queried through the [default Overpass API](https://overpass-api.de/api/interpreter). The derived aggregate data is available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/); see [data license](docs/data/LICENSE.txt).

- Counts depend on what is mapped and how it is tagged. Several OSM elements can describe one real-world facility.
- POIs outside the sample are not available, so counts near its boundary can be low. Ways and relations use representative centre points rather than complete geometries.
- Distance is inclusive `ST_Distance <= 800 m`, not a route or actual walking time. There is no road, safety, rent, traffic, population or service-frequency data.
- This is a static, bounded OSM proximity indicator, **not an objective livability ranking** or a current city-wide estimate.
