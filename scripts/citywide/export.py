#!/usr/bin/env python3
"""Publish only district aggregates and simplified ODbL display geometry."""

import argparse
import json
import os
from pathlib import Path

import psycopg
from load import DEFAULT_URL, ROOT
from shapely.geometry import shape

OUTPUT = ROOT / "docs/citywide/data/districts.json"
CATEGORIES = ("healthcare", "education", "food", "shopping", "public_service", "recreation")
QUERY = """
WITH district_rows AS (
  SELECT s.district_id,s.name_th,s.name_en,s.batch_id,
         round(s.area_km2::numeric,4) as area_km2,
         s.transit_count,s.poi_count,s.healthcare_count,s.education_count,s.food_count,
         s.shopping_count,s.public_service_count,s.recreation_count,s.transit_poi_pairs,
         s.transit_with_poi_count,s.poi_near_transit_count,
         round(s.transit_density_km2::numeric,2) as transit_density_km2,
         round(s.poi_density_km2::numeric,2) as poi_density_km2,
         round(s.poi_near_transit_pct::numeric,2) as poi_near_transit_pct,
         round(s.mean_pois_per_transit::numeric,2) as mean_pois_per_transit,
         round(s.mean_nearest_poi_m::numeric,2) as mean_nearest_poi_m,
         ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(ST_Transform(d.geom,32647),15),4326),6)::jsonb as geometry
  FROM citywide_analytics.fct_district_summary s JOIN citywide_raw.districts d ON s.district_id=d.relation_id AND s.batch_id=d.batch_id
), stats AS (
  SELECT count(*) as total_candidates,count(*) FILTER(WHERE status='assigned') as assigned,
         count(*) FILTER(WHERE status='unmatched_inside_city') as unmatched_inside_city,
         count(*) FILTER(WHERE status='outside_city') as outside_city,
         count(*) FILTER(WHERE cover_count>1 AND status='assigned') as border_ties,
         count(*) FILTER(WHERE status='assigned' AND feature_type='transit') as transit_count,
         count(*) FILTER(WHERE status='assigned' AND feature_type='poi') as poi_count,
         count(*) FILTER(WHERE status='unmatched_inside_city' AND feature_type='transit') as unmatched_transit,
         count(*) FILTER(WHERE status='unmatched_inside_city' AND feature_type='poi') as unmatched_poi,
         count(*) FILTER(WHERE status='outside_city' AND feature_type='transit') as outside_transit,
         count(*) FILTER(WHERE status='outside_city' AND feature_type='poi') as outside_poi,
         count(distinct batch_id) as batches,min(batch_id) as batch_id
  FROM citywide_analytics.stg_feature_assignment
), areas AS (
  SELECT ST_Transform(ST_Union(geom),32647) AS district_union FROM citywide_raw.districts
)
SELECT jsonb_build_object(
  'metadata', jsonb_build_object('batch_id', b.batch_id, 'source', b.manifest->'source',
     'district_count',50,'scope','OSM district union','radius_m',800,'display_simplification_m',15,
     'candidate_counts',to_jsonb(stats)-'batches'-'batch_id',
     'unlocated_countrywide',b.manifest->'unlocated_countrywide',
     'city_area_km2',round((ST_Area(ST_Transform(c.geom,32647))/1e6)::numeric,6),
     'district_union_area_km2',round((ST_Area(a.district_union)/1e6)::numeric,6),
     'unassigned_city_area_km2',round((ST_Area(ST_Difference(ST_Transform(c.geom,32647),a.district_union))/1e6)::numeric,6),
     'transit_poi_pairs',(SELECT sum(transit_poi_pairs) FROM district_rows),
     'poi_near_transit_count',(SELECT sum(poi_near_transit_count) FROM district_rows),
     'transit_with_poi_count',(SELECT sum(transit_with_poi_count) FROM district_rows)
  ),
  'city_geometry',ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(ST_Transform(c.geom,32647),15),4326),6)::jsonb,
  'districts',(SELECT jsonb_agg(to_jsonb(r)-'batch_id' ORDER BY district_id) FROM district_rows r),
  'consistent', stats.batches=1 AND stats.batch_id=b.batch_id AND stats.total_candidates=(b.manifest->>'feature_count')::bigint
     AND (SELECT count(*) FROM district_rows)=50 AND (SELECT count(*) FROM citywide_analytics.fct_district_summary)=50
     AND NOT EXISTS(SELECT 1 FROM citywide_raw.features WHERE batch_id<>b.batch_id)
     AND (SELECT count(*) FROM citywide_raw.features)=stats.total_candidates
)
FROM citywide_raw.city_boundary c JOIN citywide_raw.batches b USING(batch_id) CROSS JOIN stats CROSS JOIN areas a;
"""


def validate(payload):
    if not payload or payload.get("consistent") is not True:
        raise ValueError("Citywide mart is stale or incomplete")
    meta, districts = payload["metadata"], payload["districts"]
    if meta["source"]["license"] != "ODbL-1.0" or not meta["source"]["upstream_timestamp_utc"]:
        raise ValueError("Source license or timestamp missing")
    if (
        len(districts) != 50
        or len({d["district_id"] for d in districts}) != 50
        or len({d["name_th"] for d in districts}) != 50
    ):
        raise ValueError("Expected exactly 50 named districts")
    counts = meta["candidate_counts"]
    if (
        counts["total_candidates"]
        != counts["assigned"] + counts["unmatched_inside_city"] + counts["outside_city"]
    ):
        raise ValueError("Assignment counts do not reconcile")
    for key in ("transit_count", "poi_count"):
        if sum(d[key] for d in districts) != counts[key]:
            raise ValueError(f"District {key} mismatch")
    if not shape(payload["city_geometry"]).is_valid:
        raise ValueError("Invalid simplified city geometry")
    for district in districts:
        geom = shape(district["geometry"])
        if geom.is_empty or not geom.is_valid or district["area_km2"] <= 0:
            raise ValueError(f"Invalid display geometry/area: {district['district_id']}")
        if district["poi_count"] != sum(district[key + "_count"] for key in CATEGORIES):
            raise ValueError("District category totals mismatch")
        if not 0 <= district["poi_near_transit_count"] <= district["poi_count"]:
            raise ValueError("Invalid proximity count")
        if (
            district["poi_near_transit_pct"] is not None
            and not 0 <= district["poi_near_transit_pct"] <= 100
        ):
            raise ValueError("Invalid proximity percentage")
    return {"metadata": meta, "city_geometry": payload["city_geometry"], "districts": districts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("CITYWIDE_DATABASE_URL", DEFAULT_URL)
    )
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with psycopg.connect(args.database_url) as connection, connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute(QUERY)
        payload = validate(cursor.fetchone()[0])
    encoded = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    if args.check:
        if args.output.read_bytes() != encoded:
            raise SystemExit("Citywide export differs from the current mart")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temp = args.output.with_suffix(".tmp")
        temp.write_bytes(encoded)
        temp.replace(args.output)
    print(
        f"{'Verified' if args.check else 'Exported'} 50 district aggregates; {len(encoded):,} bytes."
    )


if __name__ == "__main__":
    main()
