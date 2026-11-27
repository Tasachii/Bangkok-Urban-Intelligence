#!/usr/bin/env python3
"""Extract relevant OSM point features from a Thailand PBF without network requests."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import osmium
from shapely.geometry import shape

from bangkok_urban.ingest import _classification

KEYS = ("public_transport", "highway", "railway", "amenity", "shop", "leisure")


def sha_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def in_bounds(lon, lat, bounds):
    west, south, east, north = bounds
    return west <= lon <= east and south <= lat <= north


def union_bounds(boxes):
    boxes = list(boxes)
    if not boxes or any(box is None for box in boxes):
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def way_box(way):
    coordinates = []
    for node in way.nodes:
        if not node.location.valid():
            return None
        coordinates.append((node.lon, node.lat))
    if not coordinates:
        return None
    xs, ys = zip(*coordinates, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def feature_row(osm_type, osm_id, tags, box, bounds):
    classification = _classification(tags)
    if classification is None or box is None:
        return None
    lon = (box[0] + box[2]) / 2
    lat = (box[1] + box[3]) / 2
    if not in_bounds(lon, lat, bounds):
        return None
    feature_type, category = classification
    return {
        "feature_key": f"osm:{osm_type}:{osm_id}",
        "osm_type": osm_type,
        "osm_id": osm_id,
        "feature_type": feature_type,
        "category": category,
        "name": tags.get("name") or tags.get("name:th") or tags.get("name:en"),
        "latitude": lat,
        "longitude": lon,
        "point_method": "node_location" if osm_type == "node" else "member_bbox_center",
    }


def select_candidates(pbf, output, bounds):
    selected = Counter()
    processor = osmium.FileProcessor(str(pbf)).with_filter(osmium.filter.KeyFilter(*KEYS))
    with osmium.BackReferenceWriter(
        str(output), str(pbf), overwrite=True, remove_tags=True, relation_depth=1
    ) as writer:
        for obj in processor:
            tags = dict(obj.tags)
            if _classification(tags) is None:
                continue
            if obj.is_node() and (
                not obj.location.valid() or not in_bounds(obj.lon, obj.lat, bounds)
            ):
                continue
            writer.add(obj)
            selected[obj.type_str()] += 1
    return dict(selected)


def point_features(subset, bounds):
    rows, missing = [], Counter()
    way_bounds, relations = {}, {}
    processor = osmium.FileProcessor(str(subset)).with_locations("flex_mem")
    for obj in processor:
        tags = dict(obj.tags)
        classification = _classification(tags)
        if obj.is_node():
            if classification and obj.location.valid():
                row = feature_row(
                    "node", obj.id, tags, (obj.lon, obj.lat, obj.lon, obj.lat), bounds
                )
                if row:
                    rows.append(row)
        elif obj.is_way():
            box = way_box(obj)
            way_bounds[obj.id] = box
            if classification:
                if box is None:
                    missing["way"] += 1
                else:
                    row = feature_row("way", obj.id, tags, box, bounds)
                    if row:
                        rows.append(row)
        elif obj.is_relation():
            relations[obj.id] = (tags, [(member.type, member.ref) for member in obj.members])
    locations = processor.node_location_storage
    relation_cache = {}

    def relation_box(relation_id, visiting):
        if relation_id in relation_cache:
            return relation_cache[relation_id]
        if relation_id in visiting or relation_id not in relations:
            return None
        _, members = relations[relation_id]
        boxes = []
        for kind, ref in members:
            if kind == "n":
                try:
                    loc = locations.get(ref)
                    box = (loc.lon, loc.lat, loc.lon, loc.lat) if loc.valid() else None
                except KeyError:
                    box = None
            elif kind == "w":
                box = way_bounds.get(ref)
            elif kind == "r":
                box = relation_box(ref, visiting | {relation_id})
            else:
                box = None
            boxes.append(box)
        relation_cache[relation_id] = union_bounds(boxes)
        return relation_cache[relation_id]

    for relation_id, (tags, _) in relations.items():
        if _classification(tags) is None:
            continue
        box = relation_box(relation_id, set())
        if box is None:
            missing["relation"] += 1
        else:
            row = feature_row("relation", relation_id, tags, box, bounds)
            if row:
                rows.append(row)
    rows.sort(key=lambda row: row["feature_key"])
    if len({r["feature_key"] for r in rows}) != len(rows):
        raise ValueError("Duplicate OSM identities")
    return rows, dict(missing)


def extract(pbf, work, boundary_report):
    report = json.loads(boundary_report.read_text())
    if sha_file(pbf) != report["source"]["sha256"] or report["unique_valid_districts"] != 50:
        raise ValueError("PBF or district verification mismatch")
    city = json.loads((work / "city_boundary.geojson").read_text())
    bounds = shape(city["geometry"]).bounds
    subset = work / "feature-candidates.osm.pbf"
    selected = select_candidates(pbf, subset, bounds)
    print(
        "Reference-complete candidate extract:",
        subset.stat().st_size,
        "bytes; selected:",
        selected,
        flush=True,
    )
    rows, missing = point_features(subset, bounds)
    output = work / "features.jsonl"
    with output.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    manifest = {
        "source": report["source"],
        "district_count": 50,
        "city_relation_id": report["city"]["osm_relation_id"],
        "bounds": list(bounds),
        "feature_count": len(rows),
        "source_candidates": selected,
        "source_candidate_scope": {
            "n": "city_bounding_rectangle",
            "w": "Thailand",
            "r": "Thailand",
        },
        "unlocated_countrywide": missing,
        "candidate_counts": dict(Counter(row["feature_type"] for row in rows)),
        "artifact_sha256": {
            name: sha_file(work / name)
            for name in ("city_boundary.geojson", "districts.geojson", "features.jsonl")
        },
        "extractor_sha256": sha_file(Path(__file__)),
    }
    identity = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    manifest["batch_id"] = hashlib.sha256(identity).hexdigest()
    (work / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(manifest, ensure_ascii=False), flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--boundary-report", type=Path, required=True)
    args = parser.parse_args()
    extract(args.pbf, args.work_dir, args.boundary_report)


if __name__ == "__main__":
    main()
