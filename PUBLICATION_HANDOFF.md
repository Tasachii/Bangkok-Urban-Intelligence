# Static dashboard publication

The dashboard is ready for GitHub Pages from `main:/docs`. It is a self-contained HTML, CSS and JavaScript site with a local JSON dataset. No package install, build step, backend, external map tiles, account or API key is needed for the published page. The intended URL is [https://tasachii.github.io/Bangkok-Urban-Intelligence/](https://tasachii.github.io/Bangkok-Urban-Intelligence/). The site has been tested locally; this update does not verify or change public hosting.

## Citywide district atlas

The root page now opens the complete 50-district atlas at `docs/citywide/`. The original central sample is at `docs/sample.html` and links back to the atlas. Both the root URL and direct `/citywide/` route are intended for Pages; this update does not publish or verify the public routes.

The dated Geofabrik PBF contains all 50 valid OSM district polygons. The full district union is 1,567.39 km²; the broader city relation is 1,643.53 km², leaving 76.14 km² outside the district union. The atlas explicitly describes the district-union scope. It uses 5,624 assigned transit features, 25,434 assigned POIs and 767,993 transit–POI pairs; zero geolocated candidates were inside the city but outside districts. Four boundary ties use the lowest district relation ID. No government geometry, raw PBF or individual point records are published.

See [citywide reproduction and schema](CITYWIDE.md), [verification review](CITYWIDE_REVIEW.md) and [citywide validation](data/evidence/citywide-validation.txt). Both citywide dbt builds passed 5 models and 28 tests, with identical fingerprints. The separate district export and browser checks passed, and the legacy sample still matches its saved mart. Routine CI adds citywide public-data and JavaScript syntax tests but does not download a PBF.

## District atlas as the default

The atlas derives count and percentage of POIs beyond 800 m, six category densities and an unweighted median across all 50 districts for the selected map metric. The detail panel compares local proximity with the pooled district-union result. Four question shortcuts select the corresponding comparison. The category densities use the exported rounded full-geometry area; none of these views measures population, service adequacy, walking access or neighborhood quality. The actual published JSON files and accepted pipeline are unchanged. Both browser smoke tests passed (including entry from the repository root and all four comparison shortcuts), 11 export/data contract tests passed, and both read-only exports matched the live local PostGIS marts. JavaScript syntax, `actionlint` and whitespace checks passed. See [commands and results](data/evidence/citywide-default-checks.txt). No new source fetch, pipeline rebuild or hosted deployment was attempted.

## What is included

| File | Purpose |
| --- | --- |
| `docs/index.html` | Root entry to the 50-district atlas |
| `docs/citywide/` | District map, aggregate comparison, category density, proximity metrics and source |
| `docs/sample.html`, `docs/styles.css`, `docs/app.js` | Original responsive central sample map, detail, filters and zoom |
| `docs/data/transit.json` | Current aggregate transit mart, including source time and sample bounds |
| `docs/data/LICENSE.txt` | OSM attribution and ODbL 1.0 notice |
| `docs/favicon.ico` | Browser tab icon, linked relative to the site path |
| `docs/.nojekyll` | Serve static files directly from GitHub Pages |
| `docs/images/` | Screenshots captured from the tested desktop and mobile pages |
| `scripts/export_dashboard.py` | Deterministic, read-only export and comparison with the current mart |
| `scripts/test_export_dashboard.py` | Standalone export contract tests |
| `scripts/check_dashboard.mjs` | Browser smoke test using an isolated local server and temporary Chrome profile |

The Python ingestion, PostGIS schema, dbt logic, Makefile and Docker configuration are unchanged. A few SQL comments were simplified for readability. The site reads the saved actual OSM mart, not synthetic fixtures. It displays only transit IDs, names, coordinates, the radius, category counts, total POI count and nearest mapped POI distance. The JSON metadata also records the source, bounds, aggregate source counts, pipeline version and batch ID. There are no raw POI rows, OSM tags, database access details or secrets in the site dataset.

## Export and local preview

From the repository root, after the actual snapshot is loaded and dbt has passed:

```bash
python3.11 scripts/export_dashboard.py
python3.11 scripts/export_dashboard.py --check
python3.11 -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Use any free local port in place of 8080. Open `http://127.0.0.1:8080/sample.html` for the central sample, or the root URL for the 50-district atlas. The page needs HTTP to fetch its relative JSON asset. The export runs a SELECT query against the existing project-scoped Compose PostGIS service. It rejects a synthetic source, a stale/inconsistent mart, duplicate rows, missing provenance and invalid counts, coordinates or distances. Repeating the export from the same batch produces the same bytes.

To refresh data from a new real response, run `make db-up`, `make real`, `make load-real`, `make dbt-build`, then the two export commands. Use `make cached-real` in place of `make real` when the raw response and its matching source receipt or original manifest are available. Never export after a fixture load or before rebuilding the corresponding mart. Counts may change with a fresh source response, so refresh screenshots and measured documentation if publishing a different batch.

## Local verification

```bash
python3.11 -m unittest discover -s scripts -p 'test_*.py'
node scripts/check_dashboard.mjs --screenshots
node --check docs/app.js
make test PYTHON=.venv/bin/python
make lint PYTHON=.venv/bin/python
.venv/bin/python -m ruff check scripts
docker compose config --quiet
shasum -a 256 docs/data/transit.json
```

The browser check requires Node 22+ and Chrome/Chromium. Set `CHROME_BIN` to the browser executable if its default path is unavailable. It automatically starts a loopback server on a free port, serves only static site files under `/Bangkok-Urban-Intelligence/`, uses an isolated temporary browser profile, then shuts both down. Passing `--screenshots` updates the desktop and mobile images. No other browser or service is stopped.

| Check | Result |
| --- | --- |
| Export compared with live local mart | 311 transit rows; 123,556 transit–POI pairs; 74,359 bytes, exact match |
| Export contract unit tests | 8 passed |
| Browser smoke test | Passed: map pointer and keyboard selection, category and threshold filters, ID search, empty state, reset, zoom, source time and totals |
| Responsive viewport checks | Passed at 1440, 390 and 320 px; no horizontal overflow or console errors |
| Favicon | Browser requested the relative icon under the repository path and received HTTP 200; no failed resource requests |
| JavaScript syntax | Passed |
| Existing Python unit tests | 21 passed, 1 skipped (opt-in DB test not rerun in this read-only release) |
| Existing lint, export lint, Compose config | Passed |
| Export SHA-256 | `8dfbbea7f3db8bb2343e11b7fd8cefe5d1c1b84eaa5cbaad46c8cf08d3c030d4` |

See [captured command output](data/evidence/dashboard-checks.txt), [desktop screenshot](docs/images/dashboard-desktop.png) and [mobile screenshot](docs/images/dashboard-mobile.png). The pipeline's earlier independent verification and schema details remain in [pipeline verification](DEV_HANDOFF.md). The data-changing integration tests were not repeated for this wording and favicon update. Pipeline logic and the existing export are unchanged. The current snapshot was checked read-only.

## Continuous integration

The [CI workflow](.github/workflows/ci.yml) is configured for pushes, pull requests and manual runs on a standard Ubuntu runner. It installs Python 3.11 and Node 22, runs the Python tests, lint, export contract tests and JavaScript syntax checks, then builds the fixture through PostGIS and dbt. It checks identical snapshot reruns and rejection of synthetic exports. A final step removes only that run's Compose containers and volume, even after a failed test.

The optional manual input `refresh_real_osm` fetches a fresh bounded response from the explicitly selected `overpass_endpoint`, builds dbt and verifies a temporary real-data export and its source URL without replacing the published JSON. The default endpoint remains overpass-api.de; the only alternate is `https://overpass.private.coffee/api/interpreter`. There is no automatic switching. The workflow has read-only repository permissions and no scheduled fetch or stored credentials.

The workflow passed local `actionlint` validation, and the unchanged local mart still matches the checked-in JSON. In hosted [manual run 46020702287](https://github.com/Tasachii/Bangkok-Urban-Intelligence/actions/runs/46020702287), the offline fixture, repeated snapshot checks and synthetic-export rejection succeeded, but the new real-data fetch received HTTP 502. Compose cleanup succeeded. The fetch now retries only HTTP 429/502/503/504 or network timeouts (at most three attempts, 10/20-second backoff, up to 60 seconds per wait when `Retry-After` requests it). A longer server-requested wait or exhausted retries stop the fetch without replacing existing files. Other HTTP errors and invalid response data are not retried. All 26 mocked retry tests passed, and the full offline Python suite passed 47 tests with one database test skipped; a subsequent hosted manual run [46023072324](https://github.com/Tasachii/Bangkok-Urban-Intelligence/actions/runs/46023072324) failed before a response with `URLError: [Errno 101] Network is unreachable`. The fixture and cleanup still passed. This error is not retryable under the timeout-only network policy. The alternate endpoint choice and cached provenance have been tested with mocks; a hosted run against the selected alternate is pending. See [endpoint checks](data/evidence/overpass-endpoint-checks.txt), [retry checks](data/evidence/overpass-retry-checks.txt) and [CI local checks](data/evidence/ci-local-checks.txt). The full browser test is a separate local check. The initial local browser run passed all interactions but exited 1 during temporary-profile removal (`ENOTEMPTY`). Subsequent retesting produced 62 clean exits, including 42 runs in a dedicated temporary directory with no leftover profiles. The original error did not recur; the harness remains unchanged pending a decision on a bounded cleanup retry. See [cleanup retest](data/evidence/browser-cleanup-retest.txt).

## Final polish

The browser tab now has a favicon. The smoke test verifies the browser requests the real file under the repository path instead of ignoring a missing favicon. The evidence index has one continuous Markdown table, and the tracked documentation and code comments were checked for clear English. See [polish checks](data/evidence/publication-polish-checks.txt) for the test output and unchanged data fingerprint.

## Data and interpretation

The export comes from batch `b033729315a52b185649af6ea4c7a02a60de10da0d68671f01e5341dd9b21025` with OSM base timestamp **2026-11-27 09:53:59 UTC**. Bounds are `13.73–13.76°N, 100.50–100.53°E`. The source contains 2,773 elements, with 2,760 accepted and 13 quarantined. The mart contains 311 transit features and counts 123,556 transit–POI pairs from 2,449 mapped POIs. Counts are not unique real-world facilities or city-wide estimates.

The selected radius is an illustration of inclusive 800-metre spheroidal distance, not a walking region. The coordinate map has no street basemap; the sample edge clips the illustrated radius and POIs outside the bounds are not counted. There are no claims about objective livability, routes, rent or actual service access. OSM contributors are credited directly alongside the map and in the footer, with ODbL and source links. The downloadable aggregate data also includes an ODbL notice.

## Deployment

Once this branch is published to the intended GitHub repository, enable Pages using **Deploy from a branch**, choose `main` and `/docs`, and save. No build configuration is required. After Pages finishes, open the intended live URL and verify that the map loads, source metadata appears, a district selection and the sample link work and the JSON download resolves under the repository path. The local browser check already verifies that subpath layout; a public URL check can only happen after deployment.

The local changes are ready to publish. No remote repository was created, no commit was pushed, and no Pages, account or billing settings were changed in this update. The project database remains loaded with the saved actual dataset.
