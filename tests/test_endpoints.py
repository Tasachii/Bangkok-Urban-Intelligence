"""Check explicit endpoint selection and cached source provenance without network access."""

import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest

from bangkok_urban import ingest
from bangkok_urban.batch import batch_identity
from bangkok_urban.load import verified_batch

BBOX = ingest.BBox(13.73, 100.50, 13.76, 100.53)
PRIMARY = "https://overpass-api.de/api/interpreter"
ALTERNATE = "https://overpass.private.coffee/api/interpreter"
FIXTURE = Path(__file__).parent / "fixtures/osm_fixture.json"


def response_bytes():
    payload = json.loads(FIXTURE.read_text())
    payload["generator"] = "Overpass API 0.7.62.11"
    payload["osm3s"] = {"timestamp_osm_base": "2026-11-27T09:53:59Z", "copyright": "ODbL"}
    return json.dumps(payload).encode()


def mock_download(monkeypatch, outcomes):
    urls, waits = [], []
    responses = iter(outcomes)

    def urlopen(request, **_kwargs):
        urls.append(request.full_url)
        response = next(responses)
        if isinstance(response, BaseException):
            raise response
        return io.BytesIO(response)

    monkeypatch.setattr(ingest, "urlopen", urlopen)
    monkeypatch.setattr(ingest, "sleep", waits.append)
    return urls, waits


def paths(tmp_path):
    return [tmp_path / name for name in ("raw.json", "out.jsonl", "q.jsonl", "manifest.json")]


def test_default_download_and_manifest(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    urls, _ = mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX)
    metadata = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert urls == [PRIMARY]
    assert metadata["source_url"] == PRIMARY
    assert metadata["retrieved_at_utc"] is not None
    assert verified_batch(out, manifest, q)[1]["source_url"] == PRIMARY


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://example.com/api/interpreter",
        "http://overpass-api.de/api/interpreter",
        ALTERNATE + "?extra=1",
    ],
)
def test_disallowed_endpoint_is_rejected_before_request(tmp_path, monkeypatch, endpoint):
    raw = tmp_path / "raw.json"
    raw.write_bytes(b"previous response")
    urls, waits = mock_download(monkeypatch, [])
    with pytest.raises(ValueError, match="endpoint"):
        ingest.fetch_overpass(raw, BBOX, endpoint=endpoint)
    assert urls == [] and waits == []
    assert raw.read_bytes() == b"previous response"


def test_alternate_retries_same_endpoint_and_cached_provenance(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    transient = HTTPError(ALTERNATE, 502, "mock gateway", {}, io.BytesIO())
    urls, waits = mock_download(monkeypatch, [transient, response_bytes()])
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    first = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert urls == [ALTERNATE, ALTERNATE] and waits == [10]
    assert first["source_url"] == ALTERNATE
    assert first["retrieved_at_utc"] is not None
    assert verified_batch(out, manifest, q)[1]["source_url"] == ALTERNATE
    # Replay with a new manifest path; the receipt, not a default, supplies provenance.
    second = ingest.run_ingestion(raw, out, q, tmp_path / "new-manifest.json", BBOX)
    assert second["source_url"] == ALTERNATE
    assert second["retrieved_at_utc"] == first["retrieved_at_utc"]
    assert second["batch_id"] == first["batch_id"]
    assert len(urls) == 2


def test_legacy_cache_uses_matching_manifest(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    urls, _ = mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    first = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    raw.with_name(raw.name + ".source.json").unlink()
    second = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert second["source_url"] == first["source_url"] == ALTERNATE
    assert second["batch_id"] == first["batch_id"]
    assert urls == [ALTERNATE]


def test_unbound_real_cache_is_not_relabelled(tmp_path):
    raw, out, q, manifest = paths(tmp_path)
    raw.write_bytes(response_bytes())
    with pytest.raises(ValueError, match="provenance"):
        ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert not any(path.exists() for path in (out, q, manifest))


def test_cached_receipt_mismatch_preserves_previous_outputs(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    ingest.run_ingestion(raw, out, q, manifest, BBOX)
    before = [path.read_bytes() for path in (out, q, manifest)]
    raw.write_bytes(response_bytes() + b"\n")
    with pytest.raises(ValueError, match="provenance"):
        ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert [path.read_bytes() for path in (out, q, manifest)] == before


def test_loader_rejects_unlisted_source_even_with_recomputed_batch_id(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    metadata = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    metadata["source_url"] = "https://example.com/api/interpreter"
    metadata["batch_id"] = batch_identity(metadata)
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="provenance"):
        verified_batch(out, manifest, q)


def test_cached_cli_cannot_choose_endpoint(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    raw.write_bytes(FIXTURE.read_bytes())
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ingest",
            "--source",
            str(raw),
            "--output",
            str(out),
            "--quarantine",
            str(q),
            "--manifest",
            str(manifest),
            "--bbox",
            "13.73",
            "100.50",
            "13.76",
            "100.53",
            "--endpoint",
            ALTERNATE,
        ],
    )
    with pytest.raises(SystemExit):
        ingest.main()
    assert not out.exists()


def test_fixture_keeps_null_source_provenance(tmp_path):
    _, out, q, manifest = paths(tmp_path)
    metadata = ingest.run_ingestion(FIXTURE, out, q, manifest, BBOX)
    assert metadata["source_kind"] == "offline_fixture"
    assert metadata["source_url"] is None and metadata["retrieved_at_utc"] is None
    assert metadata["accepted_count"] == 3 and metadata["rejected_count"] == 4


def test_failed_new_download_preserves_raw_and_receipt(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    ingest.run_ingestion(raw, out, q, manifest, BBOX)
    receipt = raw.with_name(raw.name + ".source.json")
    files = [raw, receipt, out, q, manifest]
    previous = [path.read_bytes() for path in files]
    failures = [HTTPError(PRIMARY, 502, "mock gateway", {}, io.BytesIO()) for _ in range(3)]
    urls, waits = mock_download(monkeypatch, failures)
    with pytest.raises(HTTPError):
        ingest.fetch_overpass(raw, BBOX, endpoint=PRIMARY)
    assert urls == [PRIMARY] * 3 and waits == [10, 20]
    assert [path.read_bytes() for path in files] == previous


def test_fetch_cli_records_selected_endpoint(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    urls, _ = mock_download(monkeypatch, [response_bytes()])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ingest",
            "--fetch-to",
            str(raw),
            "--output",
            str(out),
            "--quarantine",
            str(q),
            "--manifest",
            str(manifest),
            "--bbox",
            "13.73",
            "100.50",
            "13.76",
            "100.53",
            "--endpoint",
            ALTERNATE,
        ],
    )
    ingest.main()
    assert urls == [ALTERNATE]
    assert json.loads(manifest.read_text())["source_url"] == ALTERNATE


def test_same_bytes_from_different_endpoints_have_distinct_batch_identity(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    mock_download(monkeypatch, [response_bytes(), response_bytes()])
    ingest.fetch_overpass(raw, BBOX)
    first = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    ingest.fetch_overpass(raw, BBOX, endpoint=ALTERNATE)
    second = ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert first["source_sha256"] == second["source_sha256"]
    assert first["normalized_sha256"] == second["normalized_sha256"]
    assert first["batch_id"] != second["batch_id"]


def test_legacy_manifest_with_mismatched_raw_is_refused(tmp_path, monkeypatch):
    raw, out, q, manifest = paths(tmp_path)
    mock_download(monkeypatch, [response_bytes()])
    ingest.fetch_overpass(raw, BBOX)
    ingest.run_ingestion(raw, out, q, manifest, BBOX)
    raw.with_name(raw.name + ".source.json").unlink()
    previous = [path.read_bytes() for path in (out, q, manifest)]
    raw.write_bytes(response_bytes() + b"\n")
    with pytest.raises(ValueError, match="provenance"):
        ingest.run_ingestion(raw, out, q, manifest, BBOX)
    assert [path.read_bytes() for path in (out, q, manifest)] == previous
