import unittest
from unittest.mock import patch

from build_db import build, load_localized, localized_char_names


class LocalizedNamesTest(unittest.TestCase):
    def setUp(self):
        self.names = {
            "mitya": {"name": "Mitya", "nameRu": "Митя"},
            "valeriy": {"name": "Valeriy", "nameRu": "Валерий"},
            "ayaka": {"name": "Ayaka"},
            "luminecryo": {"name": "MC (Cryo)"},
        }
        self.aliases = {**{key: key for key in self.names}, "kamisatoayaka": "ayaka"}

    def test_local_russian_names_override_english_names_in_source(self):
        source = {"mitya": "Mitya", "valeriy": "Valeriy", "kamisatoayaka": "Аяка"}
        chars = localized_char_names(self.names, self.aliases, source, "ru")
        self.assertEqual(chars, {"mitya": "Митя", "valeriy": "Валерий", "ayaka": "Аяка", "luminecryo": "ГГ (Крио)"})

    def test_english_names_and_missing_source_fallback_are_preserved(self):
        chars = localized_char_names(self.names, self.aliases, {"kamisatoayaka": "Kamisato Ayaka"}, "en")
        self.assertEqual(chars, {"mitya": "Mitya", "valeriy": "Valeriy", "ayaka": "Kamisato Ayaka", "luminecryo": "MC (Cryo)"})


class LocalizedWeaponsTest(unittest.TestCase):
    def test_blazing_lionfang_fallback_keeps_the_russian_catalog_name_if_present(self):
        english = {"12438": {"name": "Blazing Lionfang"}}
        russian = {"12438": {"name": "Blazing Lionfang"}}

        def catalog(kind):
            if kind == "weapon":
                return english, {"en": english, "ru": russian}
            return {}, {"en": {}, "ru": {}}

        with patch("build_db.game_catalog", side_effect=catalog):
            self.assertEqual(load_localized()["ru"]["weapons"]["blazinglionfang"], "Пламенный клык льва")
            russian["12438"]["name"] = "Новое название"
            self.assertEqual(load_localized()["ru"]["weapons"]["blazinglionfang"], "Новое название")


class LocalizedSetsTest(unittest.TestCase):
    def test_missing_set_translations_use_fallbacks_but_keep_catalog_translations(self):
        english = {"15047": {"name": "Scarlet Proof"}, "15048": {"name": "Heart of the Furnace"}}
        russian = {"15047": {"name": ""}, "15048": {"name": "Heart of the Furnace"}}

        def catalog(kind):
            if kind == "reliquary":
                return english, {"en": english, "ru": russian}
            return {}, {"en": {}, "ru": {}}

        with patch("build_db.game_catalog", side_effect=catalog):
            labels = load_localized()
            self.assertEqual(labels["ru"]["sets"], {
                "scarletproof": "Багряное доказательство", "heartofthefurnace": "Сердце горна"})
            self.assertEqual(labels["en"]["sets"], {
                "scarletproof": "Scarlet Proof", "heartofthefurnace": "Heart of the Furnace"})
            russian["15047"]["name"] = "Новое название"
            self.assertEqual(load_localized()["ru"]["sets"]["scarletproof"], "Новое название")

    def test_set_alias_resolves_before_grouping_builds(self):
        chars = ["luminecryo", "sucrose", "fischl", "bennett"]
        sims = [{"id": None, "chars": chars, "dps": 100000,
                 "team": [{"name": key, "cons": 6, "weapon": "", "refine": 1,
                           "sets": {set_key: 4} if key == "luminecryo" else {}} for key in chars]}
                for set_key in ("disenchantmentinthedeepshadow", "disenchantmentindeepshadow")]
        db, *_ = build(sims, {key: key for key in chars}, {})
        self.assertEqual(db["dict"]["sets"], ["disenchantmentindeepshadow"])
        self.assertEqual(db["stats"]["builds"], 1)
        self.assertEqual(db["teams"][0]["builds"][0]["sims"], 2)


if __name__ == "__main__":
    unittest.main()
