"""Unit checks for the public export contract (no database needed)."""

import copy
import json
import unittest
from pathlib import Path

from export_dashboard import validate


class ExportContractTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "docs/data/transit.json"
        self.payload = {**json.loads(path.read_text()), "consistent": True}

    def check_invalid(self, change, message):
        payload = copy.deepcopy(self.payload)
        change(payload)
        with self.assertRaisesRegex(ValueError, message):
            validate(payload)

    def test_published_dataset(self):
        data = validate(self.payload)
        self.assertEqual(len(data["transit"]), data["metadata"]["transit_count"])
        self.assertTrue(all("batch_id" not in row and "tags" not in row for row in data["transit"]))
        self.assertEqual(set(data), {"metadata", "transit"})

    def test_rejects_stale_mart(self):
        self.check_invalid(lambda p: p.update(consistent=False), "does not match")

    def test_rejects_fixture(self):
        self.check_invalid(
            lambda p: p["metadata"].update(source_kind="offline_fixture"), "actual OSM"
        )

    def test_rejects_extra_raw_field(self):
        self.check_invalid(lambda p: p["transit"][0].update(tags={}), "Unexpected")

    def test_rejects_bad_counts(self):
        self.check_invalid(lambda p: p["transit"][0].update(total=99999), "reconcile")

    def test_rejects_out_of_bounds(self):
        self.check_invalid(lambda p: p["transit"][0].update(lat=0), "outside published bounds")

    def test_rejects_duplicate_key(self):
        self.check_invalid(lambda p: p["transit"].__setitem__(1, p["transit"][0]), "duplicate")

    def test_rejects_missing_license(self):
        self.check_invalid(lambda p: p["metadata"].update(license=None), "license metadata")
