# Citywide Bangkok district analysis

The citywide path uses the same OpenStreetMap data as the central Bangkok sample, but works offline from a dated Thailand PBF. The original verified Overpass sample is kept separately.

## Boundary feasibility

The [Geofabrik Thailand download page](https://download.geofabrik.de/asia/thailand.html) lists ODbL 1.0 OSM extracts. I downloaded the dated file `thailand-261126.osm.pbf` once, verified its published MD5 and recorded SHA-256 and the PBF replication timestamp. The [BMA dataset for 50 districts](https://data.go.th/th/dataset/50) lists no license, so I used it only to confirm the expected district count. District names were checked against the [BMA district list](https://monitor.bangkok.go.th/monitor/pub-district/index). All geometry and relation IDs come from Geofabrik/OSM, not the government shapefile.

| Measure | Observed |
| --- | ---: |
| PBF size | 330,964,194 bytes |
| OSM base time | 2026-11-26 21:21:01 UTC |
| City relation | 92277 (TH-10) |
| Distinct valid district relations | 50 |
| District names matching official list | 50 |
| Districts explicitly in city relation | 50 |
| City polygon area | 1,643.53 km² |
| District-union area | 1,567.39 km² |
| City area outside the district union | 76.14 km² |
| District overlap / outside city area | 0.00 km² (within measurement precision) |

Areas use a local metre-based projection, EPSG:32647 (UTM zone 47N). The city relation contains an additional admin-level-8 Huai Khwang subdistrict member; it is not counted as a district. There are two uncovered components, 76.140647 km² in the far south and 0.002259 km² in the north. I do not infer water or land from those gaps or create substitute boundaries. Analysis covers the 50 OSM district polygons, not every square metre of the broader city relation. Features inside the city boundary but outside all districts are counted separately.

The relation-only scan and reference-complete subset avoid assembling Thailand's entire geometry. The boundary subset was 177,809 bytes; the initial extraction took 11.41 seconds with peak resident memory about 1.23 GiB. See [measured source hashes, names, IDs and topology](data/evidence/citywide-feasibility.json).

### Reproduce the boundary check

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pip install -r scripts/citywide/requirements.txt
mkdir -p data/citywide
curl -fL https://download.geofabrik.de/asia/thailand/thailand-261126.osm.pbf -o data/citywide/thailand-261126.osm.pbf
curl -fL https://download.geofabrik.de/asia/thailand/thailand-261126.osm.pbf.md5 -o data/citywide/thailand-261126.osm.pbf.md5
.venv/bin/python scripts/citywide/feasibility.py data/citywide/thailand-261126.osm.pbf \
  --source-url https://download.geofabrik.de/asia/thailand/thailand-261126.osm.pbf \
  --md5 data/citywide/thailand-261126.osm.pbf.md5 \
  --output-dir data/citywide --report data/evidence/citywide-feasibility.json
```

Large raw and intermediate files stay local and are excluded from Git. Keep the downloaded dated file for repeatability; newer extracts can change relation geometry or counts.

## Actual point extraction and analytics

The extractor selects mapped transit (`public_transport`, bus stops and selected railway features) and the six POI categories used by the earlier sample: healthcare, education, food, shopping, public services and recreation. For nodes it uses the mapped coordinate; for ways and relations it uses the bounding-box centre of their referenced members. These are representative points, not entrances or complete facility/route geometry. The OSM feature ID is the grain; duplicate representations of one real-world place remain possible.

To keep memory bounded, the extractor selects relevant tags first and writes only a reference-complete candidate subset. Nodes are initially restricted to the city's bounding rectangle; classified ways and relations are selected from the PBF before their coordinates can be checked. Four selected relations lacked resolvable member geometry across Thailand, so they are excluded from spatial results and reported separately rather than labelled as missing Bangkok features. No public Overpass requests are made.

```bash
make -f citywide/Makefile extract PYTHON=.venv/bin/python
make db-up
make -f citywide/Makefile load PYTHON=.venv/bin/python
make -f citywide/Makefile build
make -f citywide/Makefile export PYTHON=.venv/bin/python
.venv/bin/python scripts/citywide/export.py --check
.venv/bin/python -m unittest discover -s scripts/citywide -p 'test_*.py'
```

The loader verifies artifact hashes, the dataset identity, ODbL license and 50 distinct district relations, then transactionally replaces only the `citywide_raw` snapshot. The independent dbt project writes `citywide_analytics`; it never modifies the earlier `raw` or `analytics_marts` tables. The model uses unmodified full polygons. `ST_Covers` includes boundary points; if several districts cover a point, the lowest OSM district relation ID is selected deterministically. Points within the city but outside the district union are quarantined separately from bounding-rectangle points outside the city.

| Layer | Grain |
| --- | --- |
| `citywide_raw.batches` | One verified PBF extraction manifest per batch |
| `citywide_raw.city_boundary` | One full OSM city multipolygon |
| `citywide_raw.districts` | 50 full OSM district multipolygons |
| `citywide_raw.features` | One unique geolocated OSM feature in the city bounding rectangle |
| `citywide_analytics.stg_feature_assignment` | One raw feature + district ID, cover count and assignment status |
| `citywide_analytics.quarantined_features` | Nonassigned feature with explicit status |
| `citywide_analytics.fct_transit_proximity` | One assigned transit feature with nearby POI count and nearest POI distance |
| `citywide_analytics.fct_poi_coverage` | One assigned POI with boolean `within_800m_of_transit` |
| `citywide_analytics.fct_district_summary` | One district with area, category counts, densities and proximity metrics |

The proximity metrics use spheroidal geography, with an indexed 800.01 m candidate filter and the exact inclusive `ST_Distance <= 800` cutoff. Pairs may cross district boundaries, but both features must be in the district union. `poi_near_transit_pct` divides POIs within 800 m of at least one transit feature by all mapped POIs in that district. Mean nearest distance excludes transit features with no POI inside the radius; mean POIs per transit includes zeros. Densities divide feature counts by full district geometry area in EPSG:32647. These are **mapped point proximity/counts**, not population coverage, road or walking access, safety, rent, service frequency or objective neighborhood quality.

## Measured results

| Measure | Actual saved PBF |
| --- | ---: |
| Geolocated bbox candidates | 36,805 |
| District-assigned transit features | 5,624 |
| District-assigned POI features | 25,434 |
| Within city but no district | 0 |
| Outside city polygon | 5,747 |
| Multi-district boundary ties | 4 |
| Transit–POI pairs within 800 m | 767,993 |
| POIs within 800 m of at least one transit feature | 23,476 |
| Transit features within 800 m of at least one POI | 5,575 |

POI categories reconcile to 25,434: healthcare 687, education 966, food 7,090, shopping 9,726, public services 183 and recreation 6,782. The two PBF extraction passes produced identical boundary, district and feature artifact hashes. Subsequent load/build reruns produced identical raw and mart fingerprints. The measured candidate subset was 5,637,790 bytes; feature extraction took 63.29 s initially and 46.29 s on repeat (peak resident memory approximately 1.49 GiB initially). These are local observations, not performance promises.

The two standalone dbt builds each passed 5 models and 28 tests. Tests independently compare all point assignments and per-district category counts, reconcile all indexed 800 m pairs using a separate 801 m candidate filter, and check a deterministic 30-transit all-pairs sample without a spatial candidate filter. The actual query plan shows a geography GiST index scan. See [manifest](data/evidence/citywide-manifest.json), [first stats](data/evidence/citywide-stats-1.txt), [repeat stats](data/evidence/citywide-stats-2.txt) and [query plan](data/evidence/citywide-spatial-explain.txt).

The static export contains only 50 district aggregates and ODbL display geometry simplified at 15 metres in the same projected CRS, plus simplified city outline and source metadata. Full polygons remain in PostGIS for analysis. Published geometry is valid but display simplification may shift shared borders slightly. There are no individual transit or POI records in the citywide export.

## Dashboard and local checks

The district atlas is available at `docs/citywide/index.html` and is the default destination from `docs/index.html`. The original sample remains at `docs/sample.html`. The atlas uses the committed district JSON without a backend. To preview it:

```bash
python -m http.server 8080 --bind 127.0.0.1 --directory docs
# Open http://127.0.0.1:8080/
node scripts/citywide/check_dashboard.mjs --screenshots
```

The browser test serves the site under its intended repository subpath, opens a temporary Chrome profile and checks the root redirect, 50 polygons, actual values, pointer and keyboard selection, search, category/threshold filters, ranking, derived proximity counts and category density, district median, comparison shortcuts, zoom, wider city outline, reset, and responsive widths of 1440, 768, 390 and 320 pixels. It asserts no console errors or failed resources and removes only its own temporary profile. Use `CHROME_BIN` if Chrome is installed in a different location. The citywide JSON contract test also runs in normal CI without a PBF or database. The full PBF/DB integration is local, not a scheduled or hosted database service.

The browser derives the outside-radius count as `poi_count - poi_near_transit_count`, and its share as that count divided by `poi_count`. Category densities divide the category count by the exported rounded area in km². The selected metric is compared with the unweighted median across the full district set, independent of filters; the citywide proximity percentage uses pooled POI counts. The derived values do not require a new export or modify the mart.

[Desktop preview](docs/citywide/images/desktop.png) · [Mobile preview](docs/citywide/images/mobile.png) · [Aggregate data](docs/citywide/data/districts.json) · [ODbL notice](docs/citywide/data/LICENSE.txt)
