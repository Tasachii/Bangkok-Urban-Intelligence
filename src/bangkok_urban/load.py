"""Load normalized OSM records into PostGIS."""

import argparse
import json
import os
from pathlib import Path
from typing import Any

from bangkok_urban.batch import batch_identity, sha256
from bangkok_urban.ingest import OVERPASS_ENDPOINTS, BBox

SAMPLE_BBOX = BBox(13.73, 100.50, 13.76, 100.53)
POI_CATEGORIES = ("healthcare", "education", "food", "shopping", "public_service", "recreation")

REQUIRED_FIELDS = {
    "feature_key",
    "osm_type",
    "osm_id",
    "feature_type",
    "category",
    "name",
    "latitude",
    "longitude",
    "tags",
}

UPSERT_SQL = """
INSERT INTO raw.osm_features AS existing (
    feature_key, osm_type, osm_id, feature_type, category, name,
    latitude, longitude, tags, geom, batch_id
)
VALUES (
    %(feature_key)s, %(osm_type)s, %(osm_id)s, %(feature_type)s, %(category)s, %(name)s,
    %(latitude)s, %(longitude)s, %(tags)s::jsonb,
    ST_SetSRID(ST_MakePoint(%(longitude)s, %(latitude)s), 4326), %(batch_id)s
)
ON CONFLICT (feature_key) DO UPDATE SET
    feature_type = EXCLUDED.feature_type,
    category = EXCLUDED.category,
    name = EXCLUDED.name,
    latitude = EXCLUDED.latitude,
    longitude = EXCLUDED.longitude,
    tags = EXCLUDED.tags,
    geom = EXCLUDED.geom,
    batch_id = EXCLUDED.batch_id,
    loaded_at = now()
WHERE (existing.feature_type, existing.category, existing.name, existing.latitude,
       existing.longitude, existing.tags, existing.batch_id) IS DISTINCT FROM
      (EXCLUDED.feature_type, EXCLUDED.category, EXCLUDED.name, EXCLUDED.latitude,
       EXCLUDED.longitude, EXCLUDED.tags, EXCLUDED.batch_id)
"""


def read_records(path: Path) -> list[dict[str, Any]]:
    return _parse_records(path.read_bytes())


def _parse_records(data: bytes) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(data.decode("utf-8").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"line {line_number}: invalid JSON: {error.msg}") from error
        if not isinstance(record, dict):
            raise TypeError(f"line {line_number}: expected JSON object")
        missing = REQUIRED_FIELDS - record.keys()
        if missing:
            raise ValueError(f"line {line_number}: missing fields: {sorted(missing)}")
        feature_key = record["feature_key"]
        osm_type, osm_id = record["osm_type"], record["osm_id"]
        if (
            osm_type not in ("node", "way", "relation")
            or type(osm_id) is not int
            or not 0 < osm_id < 2**63
            or feature_key != f"osm:{osm_type}:{osm_id}"
        ):
            raise ValueError(f"line {line_number}: invalid OSM identity")
        kind, category = record["feature_type"], record["category"]
        if not (
            (kind == "transit" and category == "public_transport")
            or (kind == "poi" and category in POI_CATEGORIES)
        ):
            raise ValueError(f"line {line_number}: invalid feature type/category")
        if not isinstance(record["tags"], dict) or any(
            not isinstance(value, str) for value in record["tags"].values()
        ):
            raise ValueError(f"line {line_number}: invalid tags")
        if record["name"] is not None and not isinstance(record["name"], str):
            raise ValueError(f"line {line_number}: invalid name")
        if feature_key in seen:
            raise ValueError(f"line {line_number}: duplicate feature_key {feature_key}")
        seen.add(feature_key)
        latitude, longitude = record["latitude"], record["longitude"]
        if (
            type(latitude) not in (int, float)
            or type(longitude) not in (int, float)
            or not SAMPLE_BBOX.contains(latitude, longitude)
        ):
            raise ValueError(f"line {line_number}: coordinates outside sample bounds or invalid")
        records.append(record)
    if not records:
        raise ValueError("refusing to load empty snapshot")
    return records


def verified_batch(path: Path, manifest_path: Path, quarantine_path: Path):
    """Read each artifact once; reject missing, mixed or altered batches before DB access."""
    manifest = json.loads(manifest_path.read_bytes())
    if not isinstance(manifest, dict):
        raise TypeError("manifest must be a JSON object")
    try:
        expected_id = batch_identity(manifest)
    except KeyError as error:
        raise ValueError(f"manifest missing field: {error.args[0]}") from error
    if manifest.get("batch_id") != expected_id:
        raise ValueError("manifest batch identity mismatch")
    if manifest.get("bbox") != SAMPLE_BBOX.__dict__:
        raise ValueError("manifest bounds do not match the configured sample")
    for field in ("source_sha256", "normalizer_sha256", "normalized_sha256", "quarantine_sha256"):
        digest = manifest[field]
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ValueError(f"manifest invalid {field}")
    if not isinstance(manifest["pipeline_version"], str) or not manifest["pipeline_version"]:
        raise ValueError("manifest missing pipeline version")
    if manifest["source_kind"] == "actual_osm_overpass":
        if (
            manifest["source_url"] not in OVERPASS_ENDPOINTS
            or manifest["license"] != "ODbL-1.0"
            or not manifest["upstream_timestamp_utc"]
        ):
            raise ValueError("manifest incomplete OSM provenance")
    elif manifest["source_kind"] not in ("offline_fixture", "unknown_json"):
        raise ValueError("manifest invalid source kind")
    for field in ("input_count", "accepted_count", "rejected_count"):
        if type(manifest[field]) is not int or manifest[field] < 0:
            raise ValueError(f"manifest invalid {field}")
    normalized = path.read_bytes()
    quarantine = quarantine_path.read_bytes()
    if (
        sha256(normalized) != manifest["normalized_sha256"]
        or sha256(quarantine) != manifest["quarantine_sha256"]
    ):
        raise ValueError("manifest artifact checksum mismatch")
    records = _parse_records(normalized)
    rejected = [json.loads(line) for line in quarantine.decode("utf-8").split("\n") if line.strip()]
    if (
        len(records) != manifest["accepted_count"]
        or len(rejected) != manifest["rejected_count"]
        or len(records) + len(rejected) != manifest["input_count"]
    ):
        raise ValueError("manifest counts do not reconcile")
    return records, manifest


def load_records(
    path: Path, database_url: str, *, manifest_path: Path, quarantine_path: Path
) -> int:
    records, manifest = verified_batch(path, manifest_path, quarantine_path)
    try:
        import psycopg
    except ImportError as error:
        raise RuntimeError("install the project dependencies before loading PostGIS") from error

    batch_id = manifest["batch_id"]
    parameters = [
        {**record, "tags": json.dumps(record["tags"]), "batch_id": batch_id} for record in records
    ]
    with psycopg.connect(database_url) as connection, connection.cursor() as cursor:
        # One transaction publishes the verified batch and replaces the current snapshot.
        cursor.execute("LOCK TABLE raw.osm_features IN SHARE ROW EXCLUSIVE MODE")
        cursor.execute(
            "INSERT INTO raw.ingestion_batches (batch_id, manifest) VALUES (%s, %s::jsonb) "
            "ON CONFLICT (batch_id) DO NOTHING",
            (batch_id, json.dumps(manifest)),
        )
        cursor.executemany(UPSERT_SQL, parameters)
        cursor.execute(
            "DELETE FROM raw.osm_features WHERE NOT (feature_key = ANY(%s))",
            ([record["feature_key"] for record in records],),
        )
        cursor.execute(
            "SELECT attnotnull FROM pg_attribute WHERE attrelid = 'raw.osm_features'::regclass AND attname = 'batch_id'"
        )
        if not cursor.fetchone()[0]:
            cursor.execute("ALTER TABLE raw.osm_features ALTER COLUMN batch_id SET NOT NULL")
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--quarantine", required=True, type=Path)
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("provide --database-url or DATABASE_URL")
    print(
        json.dumps(
            {
                "loaded_count": load_records(
                    args.path,
                    args.database_url,
                    manifest_path=args.manifest,
                    quarantine_path=args.quarantine,
                )
            }
        )
    )


if __name__ == "__main__":
    main()
