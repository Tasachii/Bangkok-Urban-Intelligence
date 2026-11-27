#!/usr/bin/env python3
"""Inspect city and district boundaries in an offline Thailand OSM extract."""

import argparse
import hashlib
import json
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import osmium
from pyproj import Transformer
from shapely import from_wkb, transform
from shapely.geometry import mapping
from shapely.ops import unary_union

# Names from the BMA district list, for validation only; all geometry and IDs come from OSM.
# https://monitor.bangkok.go.th/monitor/pub-district/index
OFFICIAL_NAMES = frozenset(
    [
        "คลองเตย",
        "คลองสาน",
        "คลองสามวา",
        "คันนายาว",
        "จตุจักร",
        "จอมทอง",
        "ดอนเมือง",
        "ดินแดง",
        "ดุสิต",
        "ตลิ่งชัน",
        "ทวีวัฒนา",
        "ทุ่งครุ",
        "ธนบุรี",
        "บางกอกน้อย",
        "บางกอกใหญ่",
        "บางกะปิ",
        "บางขุนเทียน",
        "บางเขน",
        "บางคอแหลม",
        "บางแค",
        "บางซื่อ",
        "บางนา",
        "บางบอน",
        "บางพลัด",
        "บางรัก",
        "บึงกุ่ม",
        "ปทุมวัน",
        "ประเวศ",
        "ป้อมปราบศัตรูพ่าย",
        "พญาไท",
        "พระโขนง",
        "พระนคร",
        "ภาษีเจริญ",
        "มีนบุรี",
        "ยานนาวา",
        "ราชเทวี",
        "ราษฎร์บูรณะ",
        "ลาดกระบัง",
        "ลาดพร้าว",
        "วังทองหลาง",
        "วัฒนา",
        "สวนหลวง",
        "สะพานสูง",
        "สัมพันธวงศ์",
        "สาทร",
        "สายไหม",
        "หนองแขม",
        "หนองจอก",
        "หลักสี่",
        "ห้วยขวาง",
    ]
)


def native_name(tags):
    return tags.get("name:th") or tags.get("name") or ""


def district_key(name):
    value = unicodedata.normalize("NFC", name).strip()
    for prefix in ("เขต", "อำเภอ"):
        if value.startswith(prefix):
            return value[len(prefix) :].strip()
    return value


def relations(pbf):
    return osmium.FileProcessor(str(pbf), osmium.osm.RELATION).with_filter(
        osmium.filter.KeyFilter("boundary")
    )


def scan_boundaries(pbf):
    cities, candidates = [], defaultdict(list)
    for relation in relations(pbf):
        tags = dict(relation.tags)
        if tags.get("boundary") != "administrative":
            continue
        key = district_key(native_name(tags))
        if tags.get("admin_level") == "4" and (
            tags.get("ISO3166-2") == "TH-10" or native_name(tags) == "กรุงเทพมหานคร"
        ):
            cities.append(
                {
                    "id": relation.id,
                    "tags": tags,
                    "members": [
                        {"type": m.type, "ref": m.ref, "role": m.role} for m in relation.members
                    ],
                }
            )
        elif tags.get("admin_level") == "6" and key in OFFICIAL_NAMES:
            candidates[key].append({"id": relation.id, "tags": tags})
    return cities, candidates


def extract_geometries(pbf, selected, working_dir):
    subset = working_dir / "boundary-relations.osm.pbf"
    with osmium.BackReferenceWriter(
        str(subset), str(pbf), overwrite=True, remove_tags=False, relation_depth=1
    ) as writer:
        for relation in relations(pbf):
            if relation.id in selected:
                writer.add(relation)
    print(f"Reference-complete boundary subset: {subset.stat().st_size:,} bytes", flush=True)
    factory = osmium.geom.WKBFactory()
    result = {}
    # Only the small relation subset needs a node-location index.
    for obj in osmium.FileProcessor(str(subset)).with_areas():
        if obj.is_area() and not obj.from_way() and obj.orig_id() in selected:
            result[obj.orig_id()] = from_wkb(bytes.fromhex(factory.create_multipolygon(obj)))
    return result


def file_provenance(pbf):
    sha, md5 = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with pbf.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
            md5.update(chunk)
    with osmium.io.Reader(str(pbf)) as reader:
        header = reader.header()
        timestamp = header.get("osmosis_replication_timestamp")
    return {
        "file": pbf.name,
        "bytes": pbf.stat().st_size,
        "sha256": sha.hexdigest(),
        "md5": md5.hexdigest(),
        "upstream_timestamp_utc": timestamp,
    }


def geojson_feature(item, geometry):
    tags = item["tags"]
    return {
        "type": "Feature",
        "properties": {
            "osm_relation_id": item["id"],
            "name": tags.get("name"),
            "name_th": native_name(tags),
            "name_en": tags.get("name:en"),
            "admin_level": tags.get("admin_level"),
            "ref": tags.get("ref"),
            "wikidata": tags.get("wikidata"),
        },
        "geometry": mapping(geometry),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--md5", type=Path, required=True, help="Geofabrik checksum file")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    assert len(OFFICIAL_NAMES) == 50
    source = file_provenance(args.pbf)
    expected_md5 = args.md5.read_text().split()[0]
    if source["md5"] != expected_md5:
        raise SystemExit("Geofabrik source checksum mismatch")
    source.update(source_url=args.source_url, license="ODbL-1.0", md5_verified=True)
    print("Source:", json.dumps(source), flush=True)
    print("Scanning administrative relations", flush=True)
    cities, candidates = scan_boundaries(args.pbf)
    print("Cities:", [(item["id"], native_name(item["tags"])) for item in cities], flush=True)
    print(
        "District name candidates:",
        len(candidates),
        "names;",
        sum(map(len, candidates.values())),
        "relations",
        flush=True,
    )
    if len(cities) != 1:
        raise SystemExit(f"Expected one Bangkok admin-level-4 relation; found {len(cities)}")
    city = cities[0]
    selected = {city["id"]} | {item["id"] for items in candidates.values() for item in items}
    geometries = extract_geometries(args.pbf, selected, args.output_dir)
    city_geom = geometries.get(city["id"])
    if city_geom is None or city_geom.is_empty or not city_geom.is_valid:
        raise SystemExit("Bangkok boundary missing or invalid")
    projected = Transformer.from_crs(4326, 32647, always_xy=True).transform
    districts, issues = [], []
    for name in sorted(OFFICIAL_NAMES):
        matching = []
        for item in candidates[name]:
            geom = geometries.get(item["id"])
            if (
                geom is not None
                and not geom.is_empty
                and geom.is_valid
                and city_geom.covers(geom.representative_point())
            ):
                matching.append((item, geom))
        if len(matching) != 1:
            issues.append(
                {
                    "name": name,
                    "candidates": [x["id"] for x in candidates[name]],
                    "valid_in_city": [x[0]["id"] for x in matching],
                }
            )
        else:
            districts.append(matching[0])
    city_m = transform(city_geom, projected, interleaved=False)
    district_m = [transform(geom, projected, interleaved=False) for _, geom in districts]
    merged_m = unary_union(district_m)
    # Union, overlap and gaps use a local metre-based projection rather than degrees squared.
    coverage = {
        "city_area_km2": city_m.area / 1e6,
        "district_union_km2": merged_m.area / 1e6,
        "city_not_covered_km2": city_m.difference(merged_m).area / 1e6,
        "district_outside_city_km2": merged_m.difference(city_m).area / 1e6,
        "district_overlap_km2": max(0, sum(g.area for g in district_m) - merged_m.area) / 1e6,
    }
    city_subareas = {
        m["ref"] for m in city["members"] if m["role"] == "subarea" and m["type"] == "r"
    }
    district_ids = {item["id"] for item, _ in districts}
    extra_subareas = city_subareas - district_ids
    extra_info = []
    for relation in relations(args.pbf):
        if relation.id in extra_subareas:
            tags = dict(relation.tags)
            extra_info.append(
                {
                    "osm_relation_id": relation.id,
                    "name": native_name(tags),
                    "admin_level": tags.get("admin_level"),
                }
            )
    gap = city_geom.difference(unary_union([geom for _, geom in districts]))
    gap_parts = list(gap.geoms) if gap.geom_type == "MultiPolygon" else [gap]
    coverage["gap_components"] = [
        {
            "area_km2": transform(part, projected, interleaved=False).area / 1e6,
            "bounds": part.bounds,
        }
        for part in sorted(gap_parts, key=lambda piece: piece.area, reverse=True)
        if not part.is_empty
    ]
    report = {
        "source": source,
        "city": {
            "osm_relation_id": city["id"],
            "name": native_name(city["tags"]),
            "admin_level": city["tags"]["admin_level"],
            "iso3166_2": city["tags"].get("ISO3166-2"),
            "member_roles": dict(Counter(m["role"] for m in city["members"])),
            "bounds": city_geom.bounds,
        },
        "official_district_count": len(OFFICIAL_NAMES),
        "unique_valid_districts": len(districts),
        "districts_in_city_subarea_members": len(city_subareas.intersection(district_ids)),
        "extra_city_subarea_members": extra_info,
        "districts": [
            {**geojson_feature(item, geom)["properties"], "area_km2": m.area / 1e6}
            for (item, geom), m in zip(districts, district_m, strict=True)
        ],
        "issues": issues,
        "coverage": coverage,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        "Coverage:",
        json.dumps(coverage),
        "districts:",
        len(districts),
        "issues:",
        issues,
        flush=True,
    )
    if issues or len(districts) != 50:
        raise SystemExit("District boundary feasibility incomplete; see report")
    if len({item["id"] for item, _ in districts}) != 50:
        raise SystemExit("Duplicate district relations")
    (args.output_dir / "city_boundary.geojson").write_text(
        json.dumps(geojson_feature(city, city_geom), ensure_ascii=False)
    )
    (args.output_dir / "districts.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [geojson_feature(item, geom) for item, geom in districts],
            },
            ensure_ascii=False,
        )
    )
    print("Extracted 50 distinct valid district polygons and the Bangkok boundary.", flush=True)


if __name__ == "__main__":
    main()
