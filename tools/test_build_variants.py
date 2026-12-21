import copy
import unittest

from build_db import build, expand_variants


class BuildVariantsTest(unittest.TestCase):
    def setUp(self):
        members = [
            {"name": k, "cons": 0, "weapon": "old", "refine": 1, "sets": {"set": 4},
             "main": ["atk%", "atk%", "cd"], "subs": {"cr": 7}, "kqmArt": True}
            for k in ["a", "b", "c", "d"]
        ]
        self.base = {"key": "base", "chars": list("abcd"), "dps": 110000, "team": members, "targets": 1}
        self.group = {"base": "base", "char": "b", "relative": True, "kqmArt": True,
                      "rows": [["old", 1, 1.1, []], ["new", 5, 1.2, ["em", "em", "cr"]]]}
        self.data = {"version": 1, "weapons": [self.group], "constellations": []}

    def expand(self):
        return list(expand_variants([self.base], self.data))

    def test_scale_against_equipped_weapon_and_skip_reference(self):
        before = copy.deepcopy(self.base)
        sim, = self.expand()
        self.assertAlmostEqual(sim["dps"], 120000)
        self.assertTrue(sim["estimated"])
        self.assertEqual(self.base, before)
        self.assertEqual(sim["team"][0], before["team"][0])
        self.assertEqual(sim["team"][1]["weapon"], "new")
        self.assertEqual(sim["team"][1]["refine"], 5)
        self.assertEqual(sim["team"][1]["main"], ["em", "em", "cr"])
        self.assertEqual(sim["team"][1]["subs"], {})

    def test_mismatched_refinement_cannot_anchor_percentages(self):
        self.group["rows"][0][1] = 5
        with self.assertRaises(ValueError):
            self.expand()

    def test_extra_rolls_separate_from_standard_build(self):
        self.group.update(relative=False, rows=[["new", 1, 117000, []]])
        self.data["weapons"].append(dict(self.group, kqmArt=False, rows=[["new", 1, 128000, []]]))
        sims = self.expand()
        db, *_ = build(sims, {k: k for k in "abcd"}, {"new": {}, "old": {}})
        variants = db["teams"][0]["builds"]
        self.assertEqual([(v["dps"], v["kqmArt"]) for v in variants], [(128000, False), (117000, True)])
        self.assertTrue(all(v["weaponVariant"] == "b" and not v.get("estimated")
                            and not v.get("hasArtifactStats") and not v.get("incomplete") for v in variants))

    def test_explicit_bonus_rolls_replace_old_weapon_stats(self):
        self.base["team"][1].update(mods={"em": 100}, weaponProxy={"weapon": "proxy"})
        self.group["rows"][1].append({"cr": 6, "cd": 2, "atk%": 4, "er": 8})
        slot = self.expand()[0]["team"][1]
        self.assertNotIn("mods", slot)
        self.assertNotIn("weaponProxy", slot)
        self.assertEqual(sum(slot["subs"].values()), 40)
        self.assertEqual(slot["subs"]["cr"], 8)
        self.group["rows"][1][-1]["cr"] += 1
        with self.assertRaises(ValueError):
            self.expand()

    def test_constellation_is_independent_of_weapon_variants(self):
        self.data["constellations"] = [{"base": "base", "char": "d", "cons": 2, "dps": 157000}]
        constellation, weapon = self.expand()
        self.assertEqual(constellation["team"][3]["cons"], 2)
        self.assertEqual(constellation["team"][:3], self.base["team"][:3])
        self.assertEqual(weapon["team"][3]["cons"], 0)
