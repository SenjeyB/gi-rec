import unittest
from unittest.mock import patch

from build_db import SUB_KEYS, audit_community_sim, game_catalog
from import_community_sims import normalize_result


class AnastasyaImportTest(unittest.TestCase):
    def team(self):
        subs = {key: 2 for key in SUB_KEYS}
        subs.update({"cr": 12, "cd": 12})
        return [{"name": name, "weapon": "lionsroar", "refine": 1, "subs": dict(subs), "mods": {}}
                for name in ("anastasya", "danica", "yaemiko", "odette")]

    def test_tsaritsa_alias_and_stellar_conduct(self):
        team = self.team()
        result = {
            "target_details": [{}], "statistics": {"dps": {"mean": 100000}},
            "character_details": [{"name": m["name"], "weapon": {"name": "lionsroar", "refine": 1}}
                                  for m in team],
            "config_file": (
                "tsaritsa add stats hp=4780 atk=311 atk%=0.466 atk%=0.466 cd=0.622;\n"
                "odette add stats hp=4780 atk=311 atk%=0.466 atk%=0.466 cd=0.622;\n"
                "odette add stats atk%=0.18 stellar-conduct%=0.24 cd=0.551 atk%=-0.413; // Ветвь р5"
            ),
        }
        sim = normalize_result(result, {m["name"]: {} for m in team}, "https://sim.kqm.gg/sh/test")
        self.assertEqual(sim["team"][0]["main"], ["atk%", "atk%", "cd"])
        odette = sim["team"][-1]
        self.assertEqual((odette["weapon"], odette["refine"]), ("newbough", 1))
        self.assertNotIn("unverifiedModifiers", odette)

    def test_event_weapon_requires_evidence_and_preserves_unrelated_stats(self):
        sim = {"team": self.team(), "engine": "kqmsim"}
        odette = sim["team"][-1]
        odette.update(weapon="exaiphanesblade", refine=5, mods={"em": 208, "atk": 20})
        audit_community_sim(sim)
        self.assertEqual(odette["weapon"], "exaiphanesblade")
        sim["config"] = "odette add stats em=208; //ивент р5;"
        audit_community_sim(sim)
        self.assertEqual(odette["weapon"], "silverlight")
        self.assertEqual(odette["unverifiedModifiers"], {"atk": 20})
        self.assertFalse(odette["kqmArt"])

    def test_danica_bonus_is_separate_from_rolls_and_needs_three_recipients(self):
        team = self.team()
        sim = {"team": team, "engine": "soldanto"}
        for m in team:
            if m["name"] != "danica":
                m["mods"]["atk"] = 400
        audit_community_sim(sim)
        self.assertFalse(team[0]["kqmArt"])
        team[1]["cons"] = 1
        audit_community_sim(sim)
        self.assertTrue(all(m["kqmArt"] for m in team))
        self.assertEqual(team[0]["mods"], {"atk": 400})
        team[0]["mods"]["em"] = 32
        audit_community_sim(sim)
        self.assertEqual(team[0]["unverifiedModifiers"], {"em": 32})
        team[0]["mods"].pop("atk")
        audit_community_sim(sim)
        self.assertFalse(team[-1]["kqmArt"])

    def test_missing_signature_is_restored_without_overwriting_catalog(self):
        game_catalog.cache_clear()
        self.addCleanup(game_catalog.cache_clear)
        with patch("build_db.fetch_json") as get:
            get.side_effect = lambda url: {"data": {"items": {"12517": {"name": "New title"}}}}
            weapons, loc = game_catalog("weapon")
        self.assertEqual(weapons["15517"]["rank"], 5)
        self.assertEqual(loc["ru"]["15517"]["name"], "Серебряный рассвет")
        self.assertEqual(loc["en"]["12517"]["name"], "New title")
