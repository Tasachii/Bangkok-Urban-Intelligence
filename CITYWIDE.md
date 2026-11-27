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
