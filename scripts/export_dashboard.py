#!/usr/bin/env python3
"""Export the current verified OSM transit mart for the static dashboard."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/data/transit.json"
CATEGORIES = ("healthcare", "education", "food", "shopping", "public_service", "recreation")

# Explicit allowlist: one row per transit, no POI coordinates, tags or raw records.
QUERY = """
WITH rows AS (
    SELECT transit_feature_key AS id, transit_name AS name, latitude AS lat, longitude AS lon,
           radius_m AS radius, poi_count AS total, healthcare_count AS healthcare,
           education_count AS education, food_count AS food, shopping_count AS shopping,
           public_service_count AS public_service, recreation_count AS recreation,
           nearest_poi_distance_m AS nearest_m, batch_id
    FROM analytics_marts.fct_transit_accessibility
), current_raw AS (
    SELECT count(*) AS features, count(*) FILTER (WHERE feature_type='transit') AS transit,
           count(*) FILTER (WHERE feature_type='poi') AS pois,
           count(DISTINCT batch_id) AS batches, min(batch_id) AS batch_id
    FROM raw.osm_features
), mart_info AS (
    SELECT count(*) AS n, count(DISTINCT id) AS unique_ids,
           count(DISTINCT batch_id) AS batches, min(batch_id) AS batch_id,
           count(*) FILTER (WHERE NOT EXISTS (
               SELECT 1 FROM raw.osm_features f
               WHERE f.feature_key=rows.id AND f.feature_type='transit'
                 AND f.batch_id=rows.batch_id AND f.latitude=rows.lat AND f.longitude=rows.lon
           )) AS mismatched
    FROM rows
)
SELECT json_build_object(
    'metadata', json_build_object(
        'batch_id', b.batch_id, 'source_kind', b.manifest->>'source_kind',
        'source_url', b.manifest->>'source_url', 'license', b.manifest->>'license',
        'license_url', b.manifest->>'license_url',
        'upstream_timestamp_utc', b.manifest->>'upstream_timestamp_utc',
        'bounds', b.manifest->'bbox', 'radius_m', 800,
        'input_count', (b.manifest->>'input_count')::integer,
        'accepted_count', (b.manifest->>'accepted_count')::integer,
        'rejected_count', (b.manifest->>'rejected_count')::integer,
        'transit_count', r.transit, 'poi_count', r.pois,
        'pipeline_version', b.manifest->>'pipeline_version'
    ),
    'transit', (SELECT json_agg(to_jsonb(rows) - 'batch_id' ORDER BY id) FROM rows),
    'consistent', r.batches=1 AND m.batches=1 AND r.batch_id=m.batch_id
        AND r.features=(b.manifest->>'accepted_count')::integer
        AND m.n=r.transit AND m.unique_ids=m.n AND m.mismatched=0
)
FROM current_raw r CROSS JOIN mart_info m
JOIN raw.ingestion_batches b ON b.batch_id=r.batch_id;
"""


def validate(payload):
    if not isinstance(payload, dict) or payload.get("consistent") is not True:
        raise ValueError("The current mart does not match the current raw snapshot; run dbt build.")
    meta = payload["metadata"]
    rows = payload["transit"]
    if meta["source_kind"] != "actual_osm_overpass" or not meta["upstream_timestamp_utc"]:
        raise ValueError(
            "Only an actual OSM snapshot may be published; load real data and rebuild dbt."
        )
    if meta["license"] != "ODbL-1.0" or not meta["source_url"] or not meta["license_url"]:
        raise ValueError("Source or license metadata is missing.")
    if len(rows) != meta["transit_count"] or not rows:
        raise ValueError("Transit count mismatch.")
    bounds = meta["bounds"]
    seen = set()
    required = {"id", "name", "lat", "lon", "radius", "total", "nearest_m", *CATEGORIES}
    for row in rows:
        if set(row) != required or row["id"] in seen or row["radius"] != meta["radius_m"]:
            raise ValueError("Unexpected or duplicate transit row.")
        seen.add(row["id"])
        if (
            not bounds["south"] <= row["lat"] <= bounds["north"]
            or not bounds["west"] <= row["lon"] <= bounds["east"]
        ):
            raise ValueError("Transit location outside published bounds.")
        if any(type(row[key]) is not int or row[key] < 0 for key in ("total", *CATEGORIES)):
            raise ValueError("Invalid count.")
        if row["total"] != sum(row[key] for key in CATEGORIES):
            raise ValueError("Category counts do not reconcile.")
        if (row["nearest_m"] is None) != (row["total"] == 0):
            raise ValueError("Nearest-distance nullability mismatch.")
        if row["nearest_m"] is not None and not 0 <= row["nearest_m"] <= row["radius"]:
            raise ValueError("Nearest-distance value outside radius.")
    return {"metadata": meta, "transit": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="Compare with existing export without writing"
    )
    args = parser.parse_args()
    result = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "postgis",
            "psql",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "urban",
            "-d",
            "urban",
        ],
        cwd=ROOT,
        input=QUERY,
        text=True,
        capture_output=True,
        check=True,
    )
    data = validate(json.loads(result.stdout))
    output = (
        json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    if args.check:
        if args.output.read_bytes() != output:
            raise SystemExit("Dashboard export differs from the current mart.")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(".tmp")
        temporary.write_bytes(output)
        temporary.replace(args.output)
    print(
        f"{'Verified' if args.check else 'Exported'} {len(data['transit'])} transit rows, "
        f"{sum(row['total'] for row in data['transit'])} transit–POI pairs; {len(output)} bytes."
    )


if __name__ == "__main__":
    main()
