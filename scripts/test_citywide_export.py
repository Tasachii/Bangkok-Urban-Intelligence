"""Check the committed citywide public data without downloading a PBF or using PostGIS."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("healthcare", "education", "food", "shopping", "public_service", "recreation")
DISTRICT_FIELDS = {
    "district_id",
    "name_th",
    "name_en",
    "area_km2",
    "transit_count",
    "poi_count",
    "transit_poi_pairs",
    "transit_with_poi_count",
    "poi_near_transit_count",
    "transit_density_km2",
    "poi_density_km2",
    "poi_near_transit_pct",
    "mean_pois_per_transit",
    "mean_nearest_poi_m",
    "geometry",
    *(key + "_count" for key in CATEGORIES),
}


class CitywidePublicDataTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "docs/citywide/data/districts.json").read_text())
        self.meta = self.data["metadata"]
        self.rows = self.data["districts"]

    def test_only_50_district_aggregates(self):
        self.assertEqual(set(self.data), {"metadata", "city_geometry", "districts"})
        self.assertEqual(len(self.rows), 50)
        self.assertEqual(len({row["district_id"] for row in self.rows}), 50)
        self.assertEqual(len({row["name_th"] for row in self.rows}), 50)
        for row in self.rows:
            self.assertEqual(set(row), DISTRICT_FIELDS)
            self.assertIn(row["geometry"]["type"], {"Polygon", "MultiPolygon"})
            self.assertGreater(row["area_km2"], 0)

    def test_counts_reconcile(self):
        counts = self.meta["candidate_counts"]
        self.assertEqual(
            counts["total_candidates"],
            counts["assigned"] + counts["outside_city"] + counts["unmatched_inside_city"],
        )
        self.assertEqual(sum(row["poi_count"] for row in self.rows), counts["poi_count"])
        self.assertEqual(sum(row["transit_count"] for row in self.rows), counts["transit_count"])
        self.assertEqual(
            sum(row["transit_poi_pairs"] for row in self.rows), self.meta["transit_poi_pairs"]
        )
        self.assertEqual(
            sum(row["poi_near_transit_count"] for row in self.rows),
            self.meta["poi_near_transit_count"],
        )
        for row in self.rows:
            self.assertEqual(row["poi_count"], sum(row[key + "_count"] for key in CATEGORIES))
            self.assertLessEqual(row["poi_near_transit_count"], row["poi_count"])

    def test_source_and_scope(self):
        manifest = json.loads((ROOT / "data/evidence/citywide-manifest.json").read_text())
        self.assertEqual(self.meta["source"], manifest["source"])
        self.assertEqual(self.meta["batch_id"], manifest["batch_id"])
        self.assertEqual(self.meta["source"]["license"], "ODbL-1.0")
        self.assertEqual(self.meta["scope"], "OSM district union")
        self.assertEqual(self.meta["radius_m"], 800)
        self.assertAlmostEqual(
            self.meta["city_area_km2"],
            self.meta["district_union_area_km2"] + self.meta["unassigned_city_area_km2"],
            places=5,
        )
