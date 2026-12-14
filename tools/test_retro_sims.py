import unittest
from io import BytesIO
from unittest.mock import patch

from build_db import build
from import_community_sims import normalize_result, read_result, share_url


class CommunityImportTest(unittest.TestCase):
    def test_soldanto_share_and_database_routes(self):
        for path, endpoint in (("sh/abc", "share/abc"), ("db/abc", "share/db/abc")):
            url = "https://soldanto.com/" + path
            self.assertEqual(share_url(url + "?query=test"), url)
            with patch("urllib.request.urlopen", return_value=BytesIO(b"{}")) as fetch:
                self.assertEqual(read_result(url, None), {})
                self.assertEqual(fetch.call_args.args[0].full_url, "https://soldanto.com/api/" + endpoint)
        self.assertIsNone(share_url("https://sim.kqm.gg/db/abc"))
        self.assertIsNone(share_url("https://soldanto.com/db/no/key"))

    def test_automatic_and_explicit_warnings_preserve_separate_averages(self):
        def simulation(name, engine, dps):
            chars = [name, "columbina", "linnea", "illuga"]
            return {"id": None, "engine": engine, "targets": 1, "chars": chars, "dps": dps,
                    "team": [{"name": c, "cons": 0, "weapon": "", "refine": 1, "sets": {}} for c in chars]}
        rows = [simulation("zibai","wfpsim",200000), simulation("zibai","wfpsim",198000),
                simulation("zibai","kqmsim",189080), simulation("zibai","soldanto",185000),
                simulation("navia","wfpsim",170000),
                {**simulation("navia","wfpsim",175000), "dpsWarning": True}]
        db, *_ = build(rows, {c: c for s in rows for c in s["chars"]}, {})
        builds = [b for team in db["teams"] for b in team["builds"]]
        self.assertEqual([(b["dps"], b["sims"], b.get("dpsWarning", False)) for b in builds],
                         [(199000, 2, True), (189080, 1, False), (185000, 1, False),
                          (175000, 1, True), (170000, 1, False)])

    def test_odette_weapon_compensation_is_not_an_artifact_roll(self):
        names = {name: {} for name in ("odette", "mitya", "bennett", "xingqiu")}
        result = {
            "sim_version": "47a6bc7d609dcbc7c790b810638c8907ff9bc558", "target_details": [{}],
            "character_details": [{"name": name, "weapon": {"name": "lionsroar", "refine": 1}} for name in names],
            "statistics": {"dps": {"mean": 100000}},
            "config_file": (
                "odette add stats hp=4780 atk=311 atk%=0.466 atk%=0.466 cr=0.311;\n"
                "odette add stats def%=0.062*2 def=19.68*2 hp=253.94*2 hp%=0.0496*2 atk=16.54*2 "
                "atk%=0.0496*4 er=0.0551*2 em=19.82*2 cr=0.0331*10 cd=0.0662*12;\n"
                "odette add stats atk%=0.18 stellar-swirl%=0.24 cd=0.551 atk%=-0.413; // Новая ветвь р1;"),
        }
        def normalize():
            return normalize_result(result, names, "https://sim.kqm.gg/sh/test")["team"][0]

        odette = normalize()
        self.assertEqual(odette["weapon"], "newbough")
        self.assertEqual(odette["mods"], {"atk%": -0.233, "stellar-swirl%": 0.24, "cd": 0.551})
        self.assertTrue(odette["kqmArt"])
        result["config_file"] += "\nodette add stats em=19.82;"
        self.assertFalse(normalize()["kqmArt"])
