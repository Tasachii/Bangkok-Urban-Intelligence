"""Normalize bounded OpenStreetMap data for PostGIS loading."""

import argparse
import json
import ssl
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import sleep
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi

from bangkok_urban import __version__
from bangkok_urban.batch import batch_identity, publish_batch, sha256

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_ENDPOINTS = (OVERPASS_URL, "https://overpass.private.coffee/api/interpreter")
USER_AGENT = f"bangkok-urban-intelligence/{__version__} (educational portfolio project)"
RETRYABLE_HTTP_STATUS = frozenset({429, 502, 503, 504})
RETRY_BACKOFF_SECONDS = (10, 20)
MAX_RETRY_DELAY_SECONDS = 60


@dataclass(frozen=True)
class BBox:
    south: float
    west: float
    north: float
    east: float

    def __post_init__(self) -> None:
        if self.south >= self.north:
            raise ValueError("south must be less than north")
        if self.west >= self.east:
            raise ValueError("west must be less than east")
        if not (-90 <= self.south <= 90 and -90 <= self.north <= 90):
            raise ValueError("latitude must be between -90 and 90")
        if not (-180 <= self.west <= 180 and -180 <= self.east <= 180):
            raise ValueError("longitude must be between -180 and 180")

    def contains(self, latitude: float, longitude: float) -> bool:
        return self.south <= latitude <= self.north and self.west <= longitude <= self.east

    def overpass_order(self) -> str:
        return f"{self.south},{self.west},{self.north},{self.east}"


def _classification(tags: dict[str, Any]) -> tuple[str, str] | None:
    if (
        "public_transport" in tags
        or tags.get("highway") == "bus_stop"
        or tags.get("railway") in {"station", "halt", "tram_stop", "subway_entrance"}
    ):
        return "transit", "public_transport"

    amenity = tags.get("amenity")
    categories = {
        "hospital": "healthcare",
        "clinic": "healthcare",
        "pharmacy": "healthcare",
        "school": "education",
        "college": "education",
        "university": "education",
        "kindergarten": "education",
        "restaurant": "food",
        "cafe": "food",
        "marketplace": "shopping",
        "library": "public_service",
        "community_centre": "public_service",
    }
    if amenity in categories:
        return "poi", categories[amenity]
    if "shop" in tags:
        return "poi", "shopping"
    if "leisure" in tags:
        return "poi", "recreation"
    return None


def _reject(element: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "osm_type": element.get("type"),
        "osm_id": element.get("id"),
        "reason": reason,
    }


def normalize_elements(
    elements: Iterable[Any], bbox: BBox
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()

    for element in elements:
        if not isinstance(element, dict):
            rejected.append(_reject({}, "invalid_element"))
            continue
        osm_type = element.get("type")
        osm_id = element.get("id")
        feature_key = f"osm:{osm_type}:{osm_id}"
        if (
            osm_type not in ("node", "way", "relation")
            or type(osm_id) is not int
            or not 0 < osm_id < 2**63
        ):
            rejected.append(_reject(element, "invalid_identity"))
            continue
        if feature_key in seen:
            rejected.append(_reject(element, "duplicate_feature_key"))
            continue
        tags = element.get("tags", {})
        if not isinstance(tags, dict) or any(not isinstance(v, str) for v in tags.values()):
            rejected.append(_reject(element, "invalid_tags"))
            continue
        classification = _classification(tags)
        if classification is None:
            rejected.append(_reject(element, "unsupported_feature"))
            continue

        coordinates = element if osm_type == "node" else element.get("center", {})
        if not isinstance(coordinates, dict):
            rejected.append(_reject(element, "missing_coordinates"))
            continue
        latitude = coordinates.get("lat")
        longitude = coordinates.get("lon")
        if type(latitude) not in (int, float) or type(longitude) not in (int, float):
            rejected.append(_reject(element, "missing_coordinates"))
            continue
        if not bbox.contains(float(latitude), float(longitude)):
            rejected.append(_reject(element, "outside_requested_bbox"))
            continue

        seen.add(feature_key)
        feature_type, category = classification
        accepted.append(
            {
                "feature_key": feature_key,
                "osm_type": osm_type,
                "osm_id": osm_id,
                "feature_type": feature_type,
                "category": category,
                "name": tags.get("name") or tags.get("name:en") or tags.get("name:th"),
                "latitude": float(latitude),
                "longitude": float(longitude),
                "tags": tags,
            }
        )

    accepted.sort(key=lambda row: row["feature_key"])
    return accepted, rejected


def _jsonl_bytes(rows: Iterable[dict[str, Any]]) -> bytes:
    return "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows
    ).encode()


def _validate_endpoint(endpoint: str) -> str:
    if endpoint not in OVERPASS_ENDPOINTS:
        raise ValueError("Overpass endpoint is not in the allowlist")
    return endpoint


def _source_receipt(source: Path) -> Path:
    return source.with_name(source.name + ".source.json")


def _cached_provenance(source: Path, manifest: Path, source_hash: str) -> tuple[str, str | None]:
    """Use a download receipt, or a matching manifest for an older cached response."""
    receipt = _source_receipt(source)
    try:
        has_receipt = receipt.exists() or receipt.is_symlink()
        metadata = json.loads((receipt if has_receipt else manifest).read_bytes())
        if not isinstance(metadata, dict) or metadata.get("source_sha256") != source_hash:
            raise ValueError("source checksum mismatch")
        if not has_receipt and (
            metadata.get("source_kind") != "actual_osm_overpass"
            or metadata.get("batch_id") != batch_identity(metadata)
        ):
            raise ValueError("invalid legacy manifest")
        endpoint = _validate_endpoint(metadata.get("source_url"))
        retrieved = metadata.get("retrieved_at_utc")
        if retrieved is not None and not isinstance(retrieved, str):
            raise ValueError("invalid retrieval time")
        return endpoint, retrieved
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(
            "Cached Overpass provenance is missing or does not match the raw response; "
            "keep the matching source receipt or original manifest."
        ) from error


def run_ingestion(
    source: Path,
    output: Path,
    quarantine: Path,
    manifest: Path,
    bbox: BBox,
) -> dict[str, Any]:
    if len({p.resolve() for p in (source, output, quarantine, manifest)}) != 4:
        raise ValueError("source and batch destinations must be distinct")
    source_bytes = source.read_bytes()
    payload = json.loads(source_bytes)
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise TypeError("expected an Overpass object containing an elements list")
    if payload.get("remark"):
        raise ValueError(f"incomplete Overpass response: {payload['remark']}")
    accepted, rejected = normalize_elements(payload["elements"], bbox)
    normalized_bytes = _jsonl_bytes(accepted)
    quarantine_bytes = _jsonl_bytes(rejected)
    generator = payload.get("generator")
    real = isinstance(generator, str) and generator.startswith("Overpass API")
    fixture = generator == "offline-test-fixture"
    source_url, retrieved_at_utc = None, None
    source_hash = sha256(source_bytes)
    if real:
        if _source_receipt(source).resolve() in {
            p.resolve() for p in (output, quarantine, manifest)
        }:
            raise ValueError("source receipt and batch destinations must be distinct")
        source_url, retrieved_at_utc = _cached_provenance(source, manifest, source_hash)
    osm_metadata = payload.get("osm3s") or {}
    upstream_time = osm_metadata.get("timestamp_osm_base") if real else None
    manifest_data = {
        "source_file": str(source),
        "source_kind": "actual_osm_overpass"
        if real
        else "offline_fixture"
        if fixture
        else "unknown_json",
        "source_url": source_url,
        "license": "ODbL-1.0" if real else None,
        "license_url": "https://www.openstreetmap.org/copyright" if real else None,
        "source_generator": generator,
        "source_attribution": osm_metadata.get("copyright") if real else None,
        "upstream_timestamp_utc": upstream_time,
        "retrieved_at_utc": retrieved_at_utc,
        "source_sha256": source_hash,
        "normalized_sha256": sha256(normalized_bytes),
        "quarantine_sha256": sha256(quarantine_bytes),
        "bbox": bbox.__dict__,
        "pipeline_version": __version__,
        "normalizer_sha256": sha256(Path(__file__).read_bytes()),
        "input_count": len(payload["elements"]),
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "generated_at_utc": datetime.now(UTC).isoformat(),
    }
    manifest_data["batch_id"] = batch_identity(manifest_data)
    manifest_bytes = (json.dumps(manifest_data, indent=2, sort_keys=True) + "\n").encode()
    publish_batch(
        {output: normalized_bytes, quarantine: quarantine_bytes, manifest: manifest_bytes}
    )
    return manifest_data


def _retry_after_seconds(value: str | None) -> float:
    if not value:
        return 0
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        retry_time = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    # Older HTTP-date formats may omit the timezone; HTTP dates are in UTC.
    if retry_time.tzinfo is None:
        retry_time = retry_time.replace(tzinfo=UTC)
    return max(0, (retry_time - datetime.now(UTC)).total_seconds())


def _request_overpass(request: Request, tls_context: ssl.SSLContext) -> bytes:
    attempts = len(RETRY_BACKOFF_SECONDS) + 1
    for attempt, backoff in enumerate((*RETRY_BACKOFF_SECONDS, None), start=1):
        try:
            with urlopen(request, timeout=90, context=tls_context) as response:
                return response.read()
        except (URLError, TimeoutError) as error:
            retry_after = 0
            if isinstance(error, HTTPError):
                retryable = error.code in RETRYABLE_HTTP_STATUS
                reason = f"HTTP {error.code}"
                if retryable and error.headers:
                    retry_after = _retry_after_seconds(error.headers.get("Retry-After"))
                error.close()
            else:
                retryable = isinstance(error, TimeoutError) or (
                    isinstance(error, URLError) and isinstance(error.reason, TimeoutError)
                )
                reason = "network timeout"
            if not retryable or backoff is None:
                raise
            delay = max(backoff, retry_after)
            if delay > MAX_RETRY_DELAY_SECONDS:
                print(
                    f"Overpass {reason}: Retry-After exceeds {MAX_RETRY_DELAY_SECONDS}s; stopping.",
                    file=sys.stderr,
                )
                raise
            print(
                f"Overpass attempt {attempt}/{attempts} failed ({reason}); retrying in {delay:g}s.",
                file=sys.stderr,
            )
            sleep(delay)
    raise AssertionError("unreachable retry loop")


def fetch_overpass(destination: Path, bbox: BBox, *, endpoint: str = OVERPASS_URL) -> None:
    endpoint = _validate_endpoint(endpoint)
    filters = """
      nwr[public_transport];
      nwr[highway=bus_stop];
      nwr[railway~\"^(station|halt|tram_stop|subway_entrance)$\"];
      nwr[amenity~\"^(hospital|clinic|pharmacy|school|college|university|kindergarten|restaurant|cafe|marketplace|library|community_centre)$\"];
      nwr[shop];
      nwr[leisure];
    """.strip()
    query = f"[out:json][timeout:60];({filters.replace(';', f'({bbox.overpass_order()});')});out center tags;"
    request = Request(
        endpoint,
        data=urlencode({"data": query}).encode(),
        headers={"User-Agent": USER_AGENT},
        method="POST",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    tls_context = ssl.create_default_context(cafile=certifi.where())
    response_bytes = _request_overpass(request, tls_context)
    payload = json.loads(response_bytes)
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("elements"), list)
        or payload.get("remark")
    ):
        raise ValueError("incomplete Overpass response")
    receipt = {
        "source_url": endpoint,
        "source_sha256": sha256(response_bytes),
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
    }
    receipt_bytes = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    publish_batch({destination: response_bytes, _source_receipt(destination): receipt_bytes})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Existing Overpass JSON (offline mode)")
    parser.add_argument("--fetch-to", type=Path, help="Fetch actual Overpass JSON to this path")
    parser.add_argument(
        "--endpoint",
        choices=OVERPASS_ENDPOINTS,
        help="Explicit endpoint for --fetch-to (default: overpass-api.de)",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quarantine", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--bbox", nargs=4, type=float, metavar=("S", "W", "N", "E"), required=True)
    return parser


def main() -> None:
    args = _parser().parse_args()
    bbox = BBox(*args.bbox)
    if bool(args.source) == bool(args.fetch_to):
        raise SystemExit("choose exactly one of --source or --fetch-to")
    source = args.source or args.fetch_to
    if args.endpoint is not None and not args.fetch_to:
        raise SystemExit("--endpoint is only valid with --fetch-to")
    if args.fetch_to:
        destinations = (
            source,
            _source_receipt(source),
            args.output,
            args.quarantine,
            args.manifest,
        )
        if len({p.resolve() for p in destinations}) != len(destinations):
            raise ValueError("source, receipt and batch destinations must be distinct")
        fetch_overpass(args.fetch_to, bbox, endpoint=args.endpoint or OVERPASS_URL)
    manifest = run_ingestion(source, args.output, args.quarantine, args.manifest, bbox)
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__":
    main()
