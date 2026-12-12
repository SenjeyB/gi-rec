import unittest

from build_db import build, build_completeness


class BuildCompletenessTest(unittest.TestCase):
    def setUp(self):
        self.members = [{"weapon": 0, "sets": [[0, 4]]} for _ in range(4)]
        self.details = {"members": [{"main": [0, 0, 1], "subs": [0, 2, 1]} for _ in range(4)]}

    def test_equipment_is_independent_of_artifact_stats(self):
        self.assertEqual(build_completeness(self.members, self.details), {"hasArtifactStats": True})
        for field, value in (("weapon", None), ("sets", [])):
            with self.subTest(field=field):
                members = [*self.members[:3], {**self.members[3], field: value}]
                self.assertEqual(build_completeness(members, self.details),
                                 {"incomplete": True, "hasArtifactStats": True})
        self.assertEqual(build_completeness(self.members, {"members": []}), {})

    def test_stats_need_main_and_substats_for_every_member(self):
        for partial in ({"main": [0, 1], "subs": [3]}, {"main": [0, 0, 1], "subs": [0, 0]},
                        {"tot": [[0, 0.466]]}, {}, None):
            with self.subTest(partial=partial):
                details = self.details["members"][:3]
                if partial is not None:
                    details.append(partial)
                self.assertEqual(build_completeness(self.members, {"members": details}), {})

    def test_flags_follow_the_variant_after_sorting_and_ignore_source_assumptions(self):
        keys = ["luminecryo", "sucrose", "fischl", "bennett"]
        team = [{"name": key, "weapon": "test", "sets": {"test": 4}, "cons": 6, "refine": 1,
                 "main": ["atk%", "atk%", "cd"], "subs": {"cr": 4}} for key in keys]
        sim = {"id": None, "chars": keys, "team": team, "dps": 100000, "assumed": True, "reconstructed": True}
        partial = {**sim, "team": [*team[:3], {**team[3], "subs": {}}], "dps": 110000}
        run = {"id": "run", "origin": "dummy", "chars": keys, "team": team, "dps": 120000}
        db, *_ = build([sim, partial, run], {key: key for key in keys}, {})
        builds = db["teams"][0]["builds"]
        self.assertEqual([b["dps"] for b in builds], [120000, 110000, 100000])
        self.assertEqual([bool(b.get("incomplete")) for b in builds], [True, False, False])
        self.assertEqual([bool(b.get("hasArtifactStats")) for b in builds], [False, False, True])
        self.assertTrue(all("assumed" not in b for b in builds))
