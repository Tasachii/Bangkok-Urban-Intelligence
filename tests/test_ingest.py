import io
import json
import ssl
from pathlib import Path

from bangkok_urban import ingest
from bangkok_urban.ingest import BBox, fetch_overpass, normalize_elements, run_ingestion

FIXTURE = Path(__file__).parent / "fixtures" / "osm_fixture.json"
BOUNDED_AREA = BBox(south=13.73, west=100.50, north=13.76, east=100.53)


def test_normalize_elements_deduplicates_and_quarantines_bad_records() -> None:
    elements = json.loads(FIXTURE.read_text())["elements"]

    accepted, rejected = normalize_elements(elements, BOUNDED_AREA)

    assert [row["feature_key"] for row in accepted] == [
        "osm:node:101",
        "osm:node:102",
        "osm:way:103",
    ]
    assert {row["reason"] for row in rejected} == {
        "duplicate_feature_key",
        "outside_requested_bbox",
        "missing_coordinates",
        "unsupported_feature",
    }


def test_normalize_elements_maps_transit_and_poi_categories() -> None:
    elements = json.loads(FIXTURE.read_text())["elements"][:3]

    accepted, _ = normalize_elements(elements, BOUNDED_AREA)

    assert [(row["feature_type"], row["category"]) for row in accepted] == [
        ("transit", "public_transport"),
        ("poi", "healthcare"),
        ("poi", "education"),
    ]


def test_run_ingestion_is_idempotent_and_writes_audit_manifest(tmp_path: Path) -> None:
    output = tmp_path / "features.jsonl"
    quarantine = tmp_path / "quarantine.jsonl"
    manifest = tmp_path / "manifest.json"

    first = run_ingestion(FIXTURE, output, quarantine, manifest, BOUNDED_AREA)
    second = run_ingestion(FIXTURE, output, quarantine, manifest, BOUNDED_AREA)

    lines = output.read_text().splitlines()
    assert first["accepted_count"] == second["accepted_count"] == 3
    assert len(lines) == 3
    assert len({json.loads(line)["feature_key"] for line in lines}) == 3
    assert second["source_kind"] == "offline_fixture"
    assert second["source_sha256"]


def test_bbox_rejects_invalid_bounds() -> None:
    try:
        BBox(south=13.8, west=100.5, north=13.7, east=100.6)
    except ValueError as error:
        assert "south" in str(error)
    else:
        raise AssertionError("invalid bbox should raise ValueError")


def test_fetch_overpass_uses_verified_tls_context(tmp_path: Path, monkeypatch) -> None:
    observed = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return b'{"elements": []}'

    def fake_urlopen(_request, **kwargs):
        observed.update(kwargs)
        return Response()

    monkeypatch.setattr(ingest, "urlopen", fake_urlopen)
    destination = tmp_path / "response.json"

    fetch_overpass(destination, BOUNDED_AREA)

    assert isinstance(observed["context"], ssl.SSLContext)
    assert observed["context"].verify_mode == ssl.CERT_REQUIRED
    assert observed["context"].check_hostname is True


def test_malformed_elements_are_quarantined_without_losing_valid_duplicate():
    valid = {"type": "node", "id": 10, "lat": 13.74, "lon": 100.51, "tags": {"highway": "bus_stop"}}
    elements = [
        None,
        {**valid, "tags": []},
        {**valid, "lat": None},
        valid,
        {**valid, "id": True},
        {**valid, "id": 11, "type": "way", "center": None},
        {**valid, "id": 12, "tags": {"amenity": []}},
    ]
    accepted, rejected = normalize_elements(elements, BOUNDED_AREA)
    assert [row["osm_id"] for row in accepted] == [10]
    assert len(rejected) == 6


def test_incomplete_overpass_response_preserves_existing_output(tmp_path):
    import pytest

    source = tmp_path / "response.json"
    output = tmp_path / "features.jsonl"
    output.write_text("previous snapshot\n")
    source.write_text(json.dumps({"elements": [], "remark": "runtime error: timeout"}))
    with pytest.raises(ValueError, match="incomplete"):
        run_ingestion(source, output, tmp_path / "quarantine", tmp_path / "manifest", BOUNDED_AREA)
    assert output.read_text() == "previous snapshot\n"


def test_failed_manifest_destination_preserves_entire_previous_batch(tmp_path):
    import pytest

    paths = [tmp_path / name for name in ("out.jsonl", "q.jsonl", "manifest.json")]
    run_ingestion(FIXTURE, *paths, BOUNDED_AREA)
    before = [p.read_bytes() for p in paths]
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    boundary = FIXTURE.with_name("radius_boundary.json")
    with pytest.raises(OSError):
        run_ingestion(boundary, paths[0], paths[1], blocked, BOUNDED_AREA)
    assert [p.read_bytes() for p in paths] == before


def test_batch_metadata_is_stable_and_distinguishes_upstream_time(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    payload = json.loads(FIXTURE.read_text())
    payload["generator"] = "Overpass API 0.7.62.11"
    payload["osm3s"] = {"timestamp_osm_base": "2026-11-27T09:53:59Z", "copyright": "ODbL"}
    monkeypatch.setattr(
        ingest, "urlopen", lambda *_args, **_kwargs: io.BytesIO(json.dumps(payload).encode())
    )
    fetch_overpass(source, BOUNDED_AREA)
    paths = [tmp_path / name for name in ("out.jsonl", "q.jsonl", "manifest.json")]
    first = run_ingestion(source, *paths, BOUNDED_AREA)
    second = run_ingestion(source, *paths, BOUNDED_AREA)
    assert first["batch_id"] == second["batch_id"]
    assert first["source_url"] == ingest.OVERPASS_URL
    assert first["license"] == "ODbL-1.0"
    assert first["upstream_timestamp_utc"] == "2026-11-27T09:53:59Z"
    assert first["pipeline_version"]
    assert len(first["normalizer_sha256"]) == 64
    assert first["normalized_sha256"] and first["quarantine_sha256"]


def test_publish_failure_after_first_replacement_rolls_back(tmp_path, monkeypatch):
    import pytest

    from bangkok_urban import batch

    paths = [tmp_path / name for name in ("out.jsonl", "q.jsonl", "manifest.json")]
    run_ingestion(FIXTURE, *paths, BOUNDED_AREA)
    before = [path.read_bytes() for path in paths]
    original_replace = batch.os.replace

    def fail_on_manifest(source, destination):
        if destination == paths[2]:
            raise OSError("injected late publish failure")
        original_replace(source, destination)

    monkeypatch.setattr(batch.os, "replace", fail_on_manifest)
    with pytest.raises(OSError, match="injected"):
        run_ingestion(FIXTURE.with_name("radius_boundary.json"), *paths, BOUNDED_AREA)
    assert [path.read_bytes() for path in paths] == before
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(path.name for path in paths)
