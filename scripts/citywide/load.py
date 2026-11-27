#!/usr/bin/env python3
"""Transactionally load a verified offline citywide batch into its own PostGIS schema."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg
from extract import sha_file

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URL = "postgresql://urban:urban_local_only@127.0.0.1:55432/urban"
FIELDS = (
    "feature_key",
    "osm_type",
    "osm_id",
    "feature_type",
    "category",
    "name",
    "latitude",
    "longitude",
    "point_method",
)


def load(work, database_url):
    manifest = json.loads((work / "manifest.json").read_text())
    identity = {key: value for key, value in manifest.items() if key != "batch_id"}
    expected_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if manifest["batch_id"] != expected_id or manifest["source"]["license"] != "ODbL-1.0":
        raise ValueError("Invalid batch identity or data license")
    if not manifest["source"]["upstream_timestamp_utc"] or manifest["district_count"] != 50:
        raise ValueError("Missing verified source timestamp or district count")
    for name in ("city_boundary.geojson", "districts.geojson", "features.jsonl"):
        if sha_file(work / name) != manifest["artifact_sha256"][name]:
            raise ValueError(f"Artifact checksum mismatch: {name}")
    city = json.loads((work / "city_boundary.geojson").read_text())
    districts = json.loads((work / "districts.geojson").read_text())["features"]
    if len(districts) != 50 or len({d["properties"]["osm_relation_id"] for d in districts}) != 50:
        raise ValueError("District coverage mismatch")
    batch_id = manifest["batch_id"]
    with psycopg.connect(database_url) as connection, connection.cursor() as cursor:
        cursor.execute((ROOT / "citywide/sql/init.sql").read_text())
        cursor.execute(
            "LOCK TABLE citywide_raw.city_boundary, citywide_raw.districts, citywide_raw.features IN SHARE ROW EXCLUSIVE MODE"
        )
        cursor.execute(
            "INSERT INTO citywide_raw.batches (batch_id, manifest) VALUES (%s, %s::jsonb) ON CONFLICT DO NOTHING",
            (batch_id, json.dumps(manifest)),
        )
        cursor.execute("DELETE FROM citywide_raw.features")
        cursor.execute("DELETE FROM citywide_raw.districts")
        cursor.execute("DELETE FROM citywide_raw.city_boundary")
        cursor.execute(
            "INSERT INTO citywide_raw.city_boundary VALUES (%s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)), %s)",
            (
                city["properties"]["osm_relation_id"],
                city["properties"]["name_th"],
                json.dumps(city["geometry"]),
                batch_id,
            ),
        )
        cursor.executemany(
            "INSERT INTO citywide_raw.districts VALUES (%s, %s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)), %s)",
            [
                (
                    d["properties"]["osm_relation_id"],
                    d["properties"]["name_th"],
                    d["properties"]["name_en"],
                    json.dumps(d["geometry"]),
                    batch_id,
                )
                for d in districts
            ],
        )
        count = 0
        with (
            cursor.copy(
                "COPY citywide_raw.features (feature_key,osm_type,osm_id,feature_type,category,name,latitude,longitude,point_method,geom,batch_id) FROM STDIN"
            ) as copy,
            (work / "features.jsonl").open(encoding="utf-8") as stream,
        ):
            for line in stream:
                row = json.loads(line)
                values = [row[field] for field in FIELDS]
                geom = f"SRID=4326;POINT({row['longitude']} {row['latitude']})"
                copy.write_row([*values, geom, batch_id])
                count += 1
        if count != manifest["feature_count"]:
            raise ValueError("Feature count mismatch")
        cursor.execute("ANALYZE citywide_raw.features")
        cursor.execute("ANALYZE citywide_raw.districts")
    print(f"Loaded {count:,} point candidates and 50 districts; batch {batch_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument(
        "--database-url", default=os.environ.get("CITYWIDE_DATABASE_URL", DEFAULT_URL)
    )
    args = parser.parse_args()
    load(args.work_dir, args.database_url)


if __name__ == "__main__":
    main()
