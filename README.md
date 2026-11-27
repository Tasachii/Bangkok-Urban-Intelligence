# Bangkok Urban Intelligence

An interactive map of Bangkok’s 50 districts that shows where public transport and everyday places are concentrated. Compare districts by the number of mapped transit points, healthcare and education facilities, shops and other places, then explore how close those places are to transit. The dashboard runs in the browser using saved OpenStreetMap data, without an account, API key or live database.

**Try it now:** [Bangkok district atlas](https://tasachii.github.io/bangkok-urban-intelligence/) · [Original central Bangkok sample](https://tasachii.github.io/bangkok-urban-intelligence/sample.html)

![Bangkok district map, selected district details and ranked comparison](docs/citywide/images/desktop.png)

[Mobile preview](docs/citywide/images/mobile.png) · [Original sample desktop preview](docs/images/dashboard-desktop.png) · [Original sample mobile preview](docs/images/dashboard-mobile.png)

## Contents

- [Why this exists](#why-this-exists)
- [What the atlas shows](#what-the-atlas-shows)
- [How it works](#how-it-works)
- [Run locally](#run-locally)
- [Rebuild the data](#rebuild-the-data)
- [Tests](#tests)
- [Data sources and limitations](#data-sources-and-limitations)

## Why this exists

I was curious about how Bangkok’s transit connects to the places people visit every day. I started with a small area in central Bangkok and wanted to see how the pattern changes across all 50 districts. The goal is to explore those differences, not to decide which neighborhood is best.

## What the atlas shows

Both maps put the interactive explorer before the summary cards, with the metric and search controls directly above the map. This makes it easy to start exploring on a phone; select a district or transit point to see its details, then scroll down for the totals and data notes.

- Choose a map metric, select a district and compare its values with the median across all 50 districts.
- Search by Thai or English district name; filter by count, density or proximity.
- Compare six categories of everyday places: healthcare, education, food, shopping, public services and recreation.
- Explore places within or beyond 800 metres of mapped transit. The map counts a place as nearby when it falls within an 800-metre radius of a mapped transit point. Walking distance can be longer.

### Bangkok district atlas (current)

The map uses a Thailand OpenStreetMap extract from Geofabrik, dated **26 November 2026, 21:21:01 UTC**. It includes all 50 OSM district polygons, checked against the official district list.

| Measure | Result |
| --- | ---: |
| Districts | 50 |
| Mapped transit features | 5,624 |
| Mapped places (points of interest, or POIs) | 25,434 |
| POIs within 800 m of at least one transit point | 23,476 (92.3%) |
| POIs beyond that radius | 1,958 (7.7%) |
| Transit–POI pairs within 800 m | 767,993 |

For example, 248 of 555 mapped POIs in Bang Khun Thian are beyond the radius, compared with 121 of 130 in Nong Chok (93.08%). The number and proportion answer different questions; neither proves inadequate transport service.

The 50 district polygons cover 1,567.39 km². Bangkok’s broader OSM city boundary covers 1,643.53 km², leaving 76.14 km² outside the district polygons. The analysis covers the districts as mapped, without filling in missing geometry. Of 36,805 point candidates, 31,058 were assigned to districts, 5,747 fell outside the city boundary and none fell inside the city but outside the districts.

### Original central Bangkok sample

The earlier transit-point dashboard uses a separate Overpass API snapshot from **27 November 2026, 09:53:59 UTC**. It covers a small rectangle in central Bangkok (`13.73–13.76°N, 100.50–100.53°E`). Select a transit point to see nearby place counts by category and the distance to its nearest mapped POI.

| Measure | Original sample |
| --- | ---: |
| Source elements | 2,773 |
| Accepted mapped features | 2,760 |
| Excluded representative points | 13 |
| Transit features | 311 |
| POIs | 2,449 |
| Transit–POI pairs within 800 m | 123,556 |
| POIs per transit feature (min–max) | 21–755 |

These are sample-area results, not figures for all of Bangkok. A POI can form a pair with more than one transit point in either dashboard.

## How it works

**Stack** — Python · PostgreSQL/PostGIS · dbt · Docker Compose · HTML/CSS/JavaScript · GitHub Pages

| Stage | District atlas | Original central sample |
| --- | --- | --- |
| Source | Geofabrik Thailand OSM PBF file | Bounded Overpass JSON response |
| Python | Extract district boundaries and relevant features from the downloaded file | Normalize features and record excluded rows |
| PostGIS | Assign points to district polygons | Load the current sample snapshot |
| dbt | Measure proximity and build one summary per district | Build one summary per transit feature |
| Public export | [District aggregates and simplified geometry](docs/citywide/data/districts.json) | [Transit-point aggregates](docs/data/transit.json) |
| Dashboard | [District map](docs/citywide/index.html) | [Central sample map](docs/sample.html) |

The two pipelines use separate database schemas. PostGIS uses full district polygons to assign points, including points on a district boundary; ties go to the lowest OSM district relation ID. Spatial indexes narrow down the distance calculations, and pairs at exactly 800 metres are included. Only the display geometry is simplified, at 15 metres.

Each loader verifies the batch manifest and artifact hashes before replacing its current snapshot in a transaction. Repeating an identical load does not create duplicate rows, and the same verified data produces identical export bytes. The dashboard reads the saved aggregate JSON rather than querying PostGIS directly. Neither export publishes individual POI records; the district atlas also omits individual transit records.

## Run locally

To view the saved dashboards, only Python and a browser are needed. From the project directory:

```bash
python3 -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Open [localhost:8080](http://127.0.0.1:8080/) for the district atlas or [localhost:8080/sample.html](http://127.0.0.1:8080/sample.html) for the original sample. No source download or database setup is required to view them. Use a different free port if necessary.

## Rebuild the data

Requirements: Python 3.11 or 3.12, Docker Engine with Compose, and internet access to install dependencies or download new OSM data. The following setup uses Python 3.11 on macOS/Linux:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
make db-up
```

The Compose database uses local port `55432`. If occupied, choose an unused mapping. `make db-down` stops the project without deleting its data volume.

### District atlas: Geofabrik PBF

Follow the [dated download and checksum instructions](CITYWIDE.md#reproduce-the-boundary-check) for the approximately 316 MB Thailand extract. Keep the PBF and its checksum file locally. They are not committed to Git, and a newer extract may produce different results.

```bash
python -m pip install -r scripts/citywide/requirements.txt
make -f citywide/Makefile boundaries PYTHON=python
make -f citywide/Makefile extract PYTHON=python
make -f citywide/Makefile load PYTHON=python
make -f citywide/Makefile build
make -f citywide/Makefile export PYTHON=python
python scripts/citywide/export.py --check
```

The full extraction runs offline after the download. [Citywide documentation](CITYWIDE.md) describes the source checksums, spatial rules, schema, repeat-load results and export.

### Original sample: Overpass

To check the sample pipeline without fetching real data, use the small synthetic fixture:

```bash
make fixture PYTHON=python
make load-fixture
make dbt-build
make snapshot-stats
```

The fixture has seven input elements, three accepted features and four rejected elements. It produces one transit row with two nearby POIs. It is for testing only and cannot be exported as actual Bangkok data.

To fetch a new real snapshot and rebuild the original sample dashboard:

```bash
make real PYTHON=python
make load-real
make dbt-build
python scripts/export_dashboard.py
python scripts/export_dashboard.py --check
```

Use `make cached-real PYTHON=python` instead of `make real` if a saved response and its matching source receipt or original manifest are available. The default Overpass endpoint is `https://overpass-api.de/api/interpreter`; `OVERPASS_ENDPOINT=https://overpass.private.coffee/api/interpreter` explicitly selects the alternate. There is no automatic switching. Transient server errors and timeouts have bounded retries; if all attempts fail, the command reports an error and leaves the previous snapshot intact. Fresh responses may change the counts.

## Tests

Run these commands from the activated Python environment. The browser checks require Node 22+ and Chrome/Chromium; set `CHROME_BIN` if the browser is installed at a different path.

| Check | Command |
| --- | --- |
| Python tests and lint | `make test PYTHON=python` · `make lint PYTHON=python` |
| Citywide public data and sample export contracts | `python -m unittest discover -s scripts -p 'test_*.py'` |
| Original sample PostGIS integration | `make integration-test PYTHON=python` |
| Original sample dbt models and data tests | `make dbt-build` |
| District atlas dbt models and data tests | `make -f citywide/Makefile build` |
| District atlas browser interactions | `node scripts/citywide/check_dashboard.mjs` |
| Original sample browser interactions | `node scripts/check_dashboard.mjs` |

The opt-in PostGIS integration test replaces the original sample data with test snapshots; reload the intended sample and rebuild dbt afterward. The citywide dbt build passed five models and 28 data tests twice against the actual Thailand PBF, with identical raw and mart fingerprints.

[GitHub Actions](https://github.com/tasachii/bangkok-urban-intelligence/actions) runs offline tests, lint, the sample fixture through PostGIS and dbt, and checks both public data contracts without downloading the large PBF. An optional manual CI run can fetch a fresh bounded Overpass response and check a temporary sample export; it does not publish new data. See [the workflow](.github/workflows/ci.yml) and [recorded test results](data/evidence/README.md) for details.

## Data sources and limitations

Both dashboards use [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright). The 50-district atlas uses the [Geofabrik Thailand extract](https://download.geofabrik.de/asia/thailand.html); the original central sample uses the [Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API). The [BMA district dataset](https://data.go.th/th/dataset/50) and [public district list](https://policy.bangkok.go.th/genseal/site/index2569) were used to check the number and names of districts, not to supply geometry. The BMA dataset does not specify a license, so the published boundaries come from OSM.

- Counts reflect what is mapped and tagged in OSM, not necessarily the number of distinct facilities. Ways and relations use representative centre points, not entrances or entire facility shapes.
- Radius measurements use geographic distance, not the road network, actual walking time or transport schedules.
- The district atlas includes pairs across district borders, but both points must be inside the district polygons. The central sample has a much smaller boundary, so places outside its rectangle can be missed near the edge.
- Neither dashboard measures population coverage, safety, rent, service quality or current transit conditions. These are fixed snapshots, not real-time data or objective livability rankings.

The published OSM-derived data is available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). See the [district data license](docs/citywide/data/LICENSE.txt) and [sample data license](docs/data/LICENSE.txt).
