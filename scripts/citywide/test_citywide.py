"""Offline contract checks for citywide boundary names, point extraction and export."""

import copy
import json
import unittest
from pathlib import Path

from export import validate
from extract import feature_row, in_bounds, union_bounds
from feasibility import OFFICIAL_NAMES, district_key


class CitywideContractTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[2] / "docs/citywide/data/districts.json"
        self.payload = {**json.loads(path.read_text()), "consistent": True}

    def test_official_names(self):
        self.assertEqual(len(OFFICIAL_NAMES), 50)
        self.assertEqual(district_key("เขตคลองเตย"), "คลองเตย")

    def test_member_bbox_center(self):
        row = feature_row(
            "way",
            123,
            {"amenity": "school"},
            (100.4, 13.6, 100.6, 13.8),
            (100.3, 13.5, 100.7, 13.9),
        )
        self.assertEqual(row["feature_key"], "osm:way:123")
        self.assertEqual(row["category"], "education")
        self.assertAlmostEqual(row["longitude"], 100.5)
        self.assertAlmostEqual(row["latitude"], 13.7)
        self.assertEqual(row["point_method"], "member_bbox_center")

    def test_no_incomplete_geometry_center(self):
        self.assertIsNone(union_bounds([(0, 0, 1, 1), None]))
        self.assertIsNone(feature_row("relation", 1, {"shop": "supermarket"}, None, (0, 0, 2, 2)))
        self.assertTrue(in_bounds(0, 1, (0, 0, 1, 1)))
        self.assertFalse(in_bounds(2, 1, (0, 0, 1, 1)))

    def test_current_export(self):
        result = validate(self.payload)
        self.assertEqual(len(result["districts"]), 50)
        self.assertEqual(
            sum(d["poi_count"] for d in result["districts"]),
            result["metadata"]["candidate_counts"]["poi_count"],
        )

    def test_duplicate_district_rejected(self):
        payload = copy.deepcopy(self.payload)
        payload["districts"][0] = payload["districts"][1]
        with self.assertRaisesRegex(ValueError, "50 named districts"):
            validate(payload)

    def test_inconsistent_counts_rejected(self):
        payload = copy.deepcopy(self.payload)
        payload["districts"][0]["healthcare_count"] += 1
        with self.assertRaisesRegex(ValueError, "category totals"):
            validate(payload)

    def test_stale_mart_rejected(self):
        with self.assertRaisesRegex(ValueError, "stale or incomplete"):
            validate({**self.payload, "consistent": False})
