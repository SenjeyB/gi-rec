import json
import unittest
from unittest.mock import mock_open, patch

from build_db import build, merge_yshelper, single_target


class TargetCountTest(unittest.TestCase):
    def test_conflicting_target_counts(self):
        self.assertTrue(single_target({"targets": 1, "target_details": [{}]}))
        self.assertFalse(single_target({"targets": 1, "target_details": [{}, {}]}))
        self.assertFalse(single_target({"target_count": 2}, allow_unknown=True))
        self.assertFalse(single_target({"statistics": {"target_dps": {"1": {}, "2": {}}}}))
        self.assertFalse(single_target({}))
        self.assertTrue(single_target({}, allow_unknown=True))

    def test_exclude_before_averaging_or_picking_a_run(self):
        chars = list("abcd")
        team = [{"name": c, "cons": 0, "weapon": "", "refine": 1, "sets": {}} for c in chars]
        sim = {"chars": chars, "team": team, "targets": 1, "id": "one", "dps": 100000}
        multi = {**sim, "targets": 3, "id": "three", "dps": 300000}
        rows = [multi, sim, {**sim, "dps": 120000}, {**multi, "origin": "dummy"},
                {**sim, "origin": "dummy", "dps": 90000}]
        db, stats, *_ = build(rows, {c: c for c in chars}, {})
        self.assertEqual(db["stats"], {"teams": 1, "builds": 2, "sims": 2, "real": 1})
        self.assertEqual([v["dps"] for v in db["teams"][0]["builds"]], [110000, 90000])
        self.assertEqual(len(stats[0]), 2)

    def test_filter_before_merge_and_keep_original_detail_offsets(self):
        db, stats, *_ = build([], {}, {})
        members = [{"weapon": 0, "sets": [], "cons": 0, "refine": 1}] * 4
        one = {"origin": "yshelper", "src": "123", "targets": 1, "dps": 100000, "members": members}
        multi = {**one, "src": "456", "targets": 2, "dps": 200000}
        snapshot = {
            "generated": "test", "shardSize": 80, "source": "test",
            "dict": {**db["dict"], "chars": list("abcde"), "weapons": ["test"]},
            "weaponMeta": [{"rarity": 4}],
            "teams": [{"chars": [0, 1, 2, 3], "offset": 0, "builds": [multi]},
                      {"chars": [1, 2, 3, 4], "offset": 1, "builds": [multi, one]}],
        }
        with patch("builtins.open", mock_open(read_data=json.dumps(snapshot))):
            self.assertEqual(merge_yshelper(db, stats), 1)
        self.assertEqual(db["stats"], {"teams": 1, "builds": 1, "sims": 1, "real": 0})
        self.assertEqual(db["teams"][0]["builds"][0]["ys"], 2)
        self.assertEqual(stats, [[None]])
