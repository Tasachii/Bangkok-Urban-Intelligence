"""Verify retry limits and publication safety without contacting Overpass."""

import errno
import io
import json
import ssl
import sys
from datetime import UTC, datetime
from email.message import Message
from email.utils import format_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from bangkok_urban import ingest

BBOX = ingest.BBox(13.73, 100.50, 13.76, 100.53)
FIXTURE = Path(__file__).parent / "fixtures/osm_fixture.json"


def http_error(status, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError(ingest.OVERPASS_URL, status, "mock response", headers, io.BytesIO())


def mocked_fetch(monkeypatch, responses):
    calls, waits = [], []
    outcomes = iter(responses)

    def open_response(request, **kwargs):
        calls.append((request, kwargs))
        outcome = next(outcomes)
        if isinstance(outcome, BaseException):
            raise outcome
        return io.BytesIO(outcome) if isinstance(outcome, bytes) else outcome

    monkeypatch.setattr(ingest, "urlopen", open_response)
    monkeypatch.setattr(ingest, "sleep", waits.append, raising=False)
    return calls, waits


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_transient_http_then_success(tmp_path, monkeypatch, status):
    raw = FIXTURE.read_bytes()
    calls, waits = mocked_fetch(monkeypatch, [http_error(status), raw])
    destination = tmp_path / "raw.json"
    ingest.fetch_overpass(destination, BBOX)
    assert destination.read_bytes() == raw
    assert len(calls) == 2 and waits == [10]
    assert all(kwargs["timeout"] == 90 for _, kwargs in calls)
    assert calls[0][0].data == calls[1][0].data
    assert all(kwargs["context"].verify_mode == ssl.CERT_REQUIRED for _, kwargs in calls)


@pytest.mark.parametrize("error", [TimeoutError("socket timed out"), URLError(TimeoutError())])
def test_network_timeout_then_success(tmp_path, monkeypatch, error):
    raw = FIXTURE.read_bytes()
    calls, waits = mocked_fetch(monkeypatch, [error, raw])
    destination = tmp_path / "raw.json"
    ingest.fetch_overpass(destination, BBOX)
    assert destination.read_bytes() == raw
    assert len(calls) == 2 and waits == [10]


def test_response_read_timeout_then_success(tmp_path, monkeypatch):
    class TimedOutResponse(io.BytesIO):
        def read(self, *args, **kwargs):
            raise TimeoutError("response read timed out")

    raw = FIXTURE.read_bytes()
    calls, waits = mocked_fetch(monkeypatch, [TimedOutResponse(), raw])
    destination = tmp_path / "raw.json"
    ingest.fetch_overpass(destination, BBOX)
    assert destination.read_bytes() == raw
    assert len(calls) == 2 and waits == [10]


@pytest.mark.parametrize("header,delay", [("35", 35), ("0", 10), ("invalid", 10), ("-1", 10)])
def test_retry_after_seconds(tmp_path, monkeypatch, header, delay):
    calls, waits = mocked_fetch(monkeypatch, [http_error(429, header), FIXTURE.read_bytes()])
    ingest.fetch_overpass(tmp_path / "raw.json", BBOX)
    assert len(calls) == 2 and waits == [delay]


def test_retry_after_http_date(tmp_path, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 27, 15, 0, 0, tzinfo=UTC)

    monkeypatch.setattr(ingest, "datetime", FixedDatetime)
    date = format_datetime(datetime(2026, 11, 27, 15, 0, 40, tzinfo=UTC), usegmt=True)
    calls, waits = mocked_fetch(monkeypatch, [http_error(503, date), FIXTURE.read_bytes()])
    ingest.fetch_overpass(tmp_path / "raw.json", BBOX)
    assert len(calls) == 2 and waits == [40]


def test_retry_waits_are_bounded_across_both_retries(tmp_path, monkeypatch):
    raw = FIXTURE.read_bytes()
    calls, waits = mocked_fetch(monkeypatch, [http_error(429, "60"), http_error(503, "60"), raw])
    destination = tmp_path / "raw.json"
    ingest.fetch_overpass(destination, BBOX)
    assert destination.read_bytes() == raw
    assert len(calls) == 3 and waits == [60, 60]


def test_retry_after_beyond_limit_stops_without_retrying_early(tmp_path, monkeypatch):
    destination = tmp_path / "raw.json"
    destination.write_bytes(b"previous snapshot")
    calls, waits = mocked_fetch(monkeypatch, [http_error(429, "120"), FIXTURE.read_bytes()])
    with pytest.raises(HTTPError) as caught:
        ingest.fetch_overpass(destination, BBOX)
    assert caught.value.code == 429
    assert len(calls) == 1 and waits == []
    assert destination.read_bytes() == b"previous snapshot"


def test_exhaustion_preserves_all_previous_artifacts(tmp_path, monkeypatch):
    raw, output, quarantine, manifest = [tmp_path / name for name in ("raw", "out", "q", "m")]
    raw.write_bytes(FIXTURE.read_bytes())
    ingest.run_ingestion(raw, output, quarantine, manifest, BBOX)
    paths = [raw, output, quarantine, manifest]
    original = [path.read_bytes() for path in paths]
    calls, waits = mocked_fetch(monkeypatch, [http_error(503) for _ in range(3)])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ingest",
            "--fetch-to",
            str(raw),
            "--output",
            str(output),
            "--quarantine",
            str(quarantine),
            "--manifest",
            str(manifest),
            "--bbox",
            "13.73",
            "100.50",
            "13.76",
            "100.53",
        ],
    )
    with pytest.raises(HTTPError) as caught:
        ingest.main()
    assert caught.value.code == 503
    assert len(calls) == 3 and waits == [10, 20]
    assert [path.read_bytes() for path in paths] == original
    assert set(tmp_path.iterdir()) == set(paths)


@pytest.mark.parametrize(
    "error",
    [
        http_error(400),
        http_error(401),
        http_error(403),
        http_error(404),
        http_error(408),
        http_error(500),
        URLError(ConnectionRefusedError()),
        URLError(OSError(errno.ENETUNREACH, "Network is unreachable")),
        URLError(ssl.SSLCertVerificationError()),
    ],
)
def test_permanent_transport_failure_is_not_retried(tmp_path, monkeypatch, error):
    destination = tmp_path / "raw.json"
    destination.write_bytes(b"previous snapshot")
    calls, waits = mocked_fetch(monkeypatch, [error, FIXTURE.read_bytes()])
    with pytest.raises(type(error)):
        ingest.fetch_overpass(destination, BBOX)
    assert len(calls) == 1 and waits == []
    assert destination.read_bytes() == b"previous snapshot"


@pytest.mark.parametrize(
    "payload",
    [b"not JSON", b'{"elements": {}}', b'{"elements": [], "remark": "runtime error: timeout"}'],
)
def test_invalid_response_is_not_retried(tmp_path, monkeypatch, payload):
    destination = tmp_path / "raw.json"
    destination.write_bytes(b"previous snapshot")
    calls, waits = mocked_fetch(monkeypatch, [payload, FIXTURE.read_bytes()])
    with pytest.raises((ValueError, json.JSONDecodeError)):
        ingest.fetch_overpass(destination, BBOX)
    assert len(calls) == 1 and waits == []
    assert destination.read_bytes() == b"previous snapshot"
