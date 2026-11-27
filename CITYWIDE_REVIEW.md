# Citywide verification review

This is a developer review of the local implementation, not independent acceptance. The citywide page and export were tested with the saved dated PBF, the existing project-scoped PostgreSQL/PostGIS service and real Chrome. No hosted rollout was performed.

## Review by area

| Perspective | Score | Verified checks |
| --- | ---: | --- |
| Product and operations | 9/10 | Clear 50-district scope; no backend or secret in the site; offline documented source; affordable bounded local extraction; ODbL attribution and no unclear-license government geometry |
| Engineering | 9/10 | Independent schema/project; source and artifact hashes; exact repeat fingerprints; indexed spatial joins; 28 dbt tests plus extraction/export contract checks |
| Design and usability | 8.5/10 | Actual polygon map; Thai and English names; selection/filter/ranking/zoom; visible credit and scope; tested desktop, tablet and mobile layouts |
| Testing | 8.5/10 | Actual PBF extraction twice; actual PostGIS load and dbt build twice; independent SQL reconciliation; real browser actions and clean profile; public-data contract and legacy regression checks |

Overall developer assessment: **8.5/10**, pending independent verification. Scores are qualitative, not a performance benchmark.

## Findings and limitations

| Severity | Finding |
| --- | --- |
| Medium — data scope | The broader city relation extends 76.14 km² beyond its district polygons. All 50 districts are verified, but the analysis cannot describe the uncovered area. The atlas shows the broader outline on request and reports city-unassigned feature counts without assigning guessed polygons. |
| Medium — interpretation | OSM mapping completeness and representative points limit accuracy. A mapped feature can duplicate a facility, and 800 m geodesic proximity is not pedestrian access or population coverage. The atlas labels these limits rather than ranking neighborhood quality. |
| Low — reproducibility | The dated PBF is excluded from Git and may eventually move out of the public archive. Keep a local copy of the exact verified bytes; a newer source is a new batch. |
| Low — display | The map uses simplified polygons rather than a street basemap. Small central districts may need zoom or list selection on mobile. Full geometries remain in the database. |
| Low — automation | Regular CI verifies the committed citywide public data and JS syntax; it does not download the 316 MB source or rebuild the full citywide schema on every push. Local commands and measured evidence are provided for a real full rerun. |

## Evidence

- [Boundary feasibility and source identity](data/evidence/citywide-feasibility.json)
- [Measured extraction, dbt and reruns](data/evidence/citywide-validation.txt)
- [Browser and local checks](data/evidence/citywide-dashboard-checks.txt)
- [Desktop](docs/citywide/images/desktop.png) and [mobile](docs/citywide/images/mobile.png) screenshots
- [Citywide source data](docs/citywide/data/districts.json) and [ODbL notice](docs/citywide/data/LICENSE.txt)
