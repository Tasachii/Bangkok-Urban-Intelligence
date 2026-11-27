"""Opt-in integration tests for the disposable, project-scoped Compose database."""

import json
import os
from pathlib import Path

import pytest

from bangkok_urban.ingest import BBox, run_ingestion
from bangkok_urban.load import load_records


@pytest.mark.skipif(not os.getenv("URBAN_TEST_DATABASE_URL"), reason="opt-in PostGIS integration")
def test_overlap_replaces_snapshot_and_rejects_mixed_batch(tmp_path):
    import psycopg

    url = os.environ["URBAN_TEST_DATABASE_URL"]
    source = Path(__file__).parent / "fixtures" / "osm_fixture.json"
    bbox = BBox(13.73, 100.50, 13.76, 100.53)

    def publish(source_path, label):
        output, quarantine, manifest = [tmp_path / f"{label}-{name}" for name in ("out", "q", "m")]
        metadata = run_ingestion(source_path, output, quarantine, manifest, bbox)
        return output, quarantine, manifest, metadata

    def load(batch):
        output, quarantine, manifest, _ = batch
        return load_records(output, url, manifest_path=manifest, quarantine_path=quarantine)

    def snapshot():
        with psycopg.connect(url) as connection:
            return connection.execute(
                "SELECT feature_key, name, batch_id, loaded_at FROM raw.osm_features ORDER BY feature_key"
            ).fetchall()

    a = publish(source, "a")
    assert load(a) == 3
    original = snapshot()
    assert len(original) == 3
    assert load(a) == 3
    assert snapshot() == original

    # B shares two keys (one changed), introduces a new key, removes A's school.
    payload = json.loads(source.read_text())
    transit, hospital = payload["elements"][:2]
    transit["tags"]["name"] = "Updated fixture stop"
    new_poi = {**hospital, "id": 199, "tags": {"amenity": "cafe"}}
    payload["elements"] = [transit, hospital, new_poi]
    source_b = tmp_path / "source-b.json"
    source_b.write_text(json.dumps(payload))
    b = publish(source_b, "b")
    assert b[3]["batch_id"] != a[3]["batch_id"]
    assert load(b) == 3
    current = snapshot()
    assert [row[0] for row in current] == ["osm:node:101", "osm:node:102", "osm:node:199"]
    assert current[0][1] == "Updated fixture stop"
    assert {row[2] for row in current} == {b[3]["batch_id"]}
    assert load(b) == 3
    assert snapshot() == current
    with psycopg.connect(url) as connection:
        rows = connection.execute(
            "SELECT manifest->>'batch_id', manifest->>'source_kind' FROM raw.ingestion_batches "
            "WHERE batch_id = ANY(%s) ORDER BY batch_id",
            ([a[3]["batch_id"], b[3]["batch_id"]],),
        ).fetchall()
    assert set(rows) == {
        (a[3]["batch_id"], "offline_fixture"),
        (b[3]["batch_id"], "offline_fixture"),
    }

    # A's manifest cannot authorize B; checksum rejection precedes DB writes.
    with pytest.raises(ValueError, match="checksum"):
        load_records(b[0], url, manifest_path=a[2], quarantine_path=b[1])
    assert snapshot() == current
    # Tamper with B's normalized data and then its quarantine: both fail closed.
    for artifact in (b[0], b[1]):
        original_bytes = artifact.read_bytes()
        artifact.write_bytes(original_bytes + b"\n")
        with pytest.raises(ValueError, match="checksum"):
            load(b)
        assert snapshot() == current
        artifact.write_bytes(original_bytes)
