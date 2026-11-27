import json
from pathlib import Path

import pytest

from bangkok_urban.load import read_records


def test_read_records_rejects_missing_required_fields(tmp_path: Path) -> None:
    source = tmp_path / "features.jsonl"
    source.write_text(json.dumps({"feature_key": "osm:node:1"}) + "\n")

    with pytest.raises(ValueError, match="line 1.*missing"):
        read_records(source)


def test_read_records_rejects_duplicate_feature_keys(tmp_path: Path) -> None:
    record = {
        "feature_key": "osm:node:1",
        "osm_type": "node",
        "osm_id": 1,
        "feature_type": "transit",
        "category": "public_transport",
        "name": None,
        "latitude": 13.74,
        "longitude": 100.51,
        "tags": {"highway": "bus_stop"},
    }
    source = tmp_path / "features.jsonl"
    source.write_text("\n".join([json.dumps(record), json.dumps(record)]) + "\n")

    with pytest.raises(ValueError, match="duplicate feature_key"):
        read_records(source)


def test_read_records_returns_valid_records(tmp_path: Path) -> None:
    record = {
        "feature_key": "osm:node:1",
        "osm_type": "node",
        "osm_id": 1,
        "feature_type": "transit",
        "category": "public_transport",
        "name": "Stop",
        "latitude": 13.74,
        "longitude": 100.51,
        "tags": {"highway": "bus_stop"},
    }
    source = tmp_path / "features.jsonl"
    source.write_text(json.dumps(record) + "\n")

    assert read_records(source) == [record]


def test_read_records_rejects_empty_snapshot(tmp_path):
    source = tmp_path / "features.jsonl"
    source.write_text("")
    with pytest.raises(ValueError, match="empty snapshot"):
        read_records(source)


@pytest.mark.parametrize(
    "change",
    [
        {"feature_key": "osm:node:99"},
        {"osm_id": True},
        {"latitude": "13.74"},
        {"latitude": 0},
        {"category": "healthcare"},
        {"tags": []},
    ],
)
def test_read_records_rejects_invalid_snapshot_records(tmp_path, change):
    record = {
        "feature_key": "osm:node:1",
        "osm_type": "node",
        "osm_id": 1,
        "feature_type": "transit",
        "category": "public_transport",
        "name": None,
        "latitude": 13.74,
        "longitude": 100.51,
        "tags": {"highway": "bus_stop"},
    }
    path = tmp_path / "records.jsonl"
    path.write_text(json.dumps({**record, **change}) + "\n")
    with pytest.raises(ValueError, match="line 1"):
        read_records(path)


def test_verified_batch_rejects_tampered_manifest_and_artifacts(tmp_path):
    from bangkok_urban.ingest import BBox, run_ingestion
    from bangkok_urban.load import verified_batch

    source = Path(__file__).parent / "fixtures" / "osm_fixture.json"
    out, q, manifest = [tmp_path / name for name in ("out", "q", "manifest")]
    metadata = run_ingestion(source, out, q, manifest, BBox(13.73, 100.50, 13.76, 100.53))
    records, loaded = verified_batch(out, manifest, q)
    assert len(records) == 3 and loaded["batch_id"] == metadata["batch_id"]
    manifest.write_text(json.dumps({**metadata, "accepted_count": 999}))
    with pytest.raises(ValueError, match="identity mismatch"):
        verified_batch(out, manifest, q)
    manifest.write_text(json.dumps(metadata))
    for artifact in (out, q):
        old = artifact.read_bytes()
        artifact.write_bytes(old + b"\n")
        with pytest.raises(ValueError, match="checksum"):
            verified_batch(out, manifest, q)
        artifact.write_bytes(old)
