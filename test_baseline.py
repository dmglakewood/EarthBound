import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import baseline
import engine


class BaselineTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def test_complete_player_snapshot_preserves_values_and_definitions(self):
        data, provenance = baseline.load()
        self.assertEqual(data["title"], "World snapshot")
        self.assertEqual(data["snapshot_as_of"], "2026-12-12")
        m = data["metrics"]
        self.assertEqual(m["population"]["value"], 8300678395)
        self.assertEqual(m["population"]["status"], "UN medium-variant projection")
        self.assertEqual(m["armed_conflicts"]["value"], 65)
        self.assertEqual(m["wars"]["value"], 13)
        self.assertIsNone(m["dictatorships"]["value"])
        self.assertEqual(m["dictatorships"]["proxy"]["value"], 61)
        self.assertEqual(m["world_gdp"]["value"], 111669432109121)
        self.assertEqual(len(m["nuclear_armed_states"]["countries"]), 9)
        self.assertEqual(data["human_needs_and_health"]["food"]["people_facing_hunger"]["value"], 645000000)
        self.assertIn("not additive", data["human_needs_and_health"]["interpretation_note"])
        self.assertEqual(provenance["status"], "user_provided_unverified")
        self.assertEqual(len(provenance["sha256"]), 64)

    def test_every_new_game_has_an_independent_snapshot_and_original_budget(self):
        first, second = self.game(), self.game()
        self.assertEqual(first["baseline"], second["baseline"])
        first["baseline"]["metrics"]["population"]["value"] = 1
        self.assertEqual(second["baseline"]["metrics"]["population"]["value"], 8300678395)
        self.assertEqual(second["world"]["cash"], 120)
        self.assertEqual(second["world"]["base_income"], 12)
        self.assertEqual(second["world"]["action_deaths"], 0)
        self.assertEqual(second["world"]["countries"], 8)  # Cooperation, not all countries on Earth.

    def test_both_ai_roles_receive_initial_context_not_live_source_claims(self):
        game = self.game()
        for context in (engine.visible_context(game), engine.game_master_context(game)):
            self.assertEqual(context["starting_world_baseline"]["data"], game["baseline"])
            self.assertEqual(context["starting_world_baseline"]["provenance"]["status"], "user_provided_unverified")
            self.assertEqual(context["real_world_facts"], [])
        self.assertTrue(any(e["kind"] == "baseline" for e in game["events"]))

    def test_existing_saves_are_not_retroactively_changed_by_baseline_file_edits(self):
        original = self.game()
        saved = json.loads(json.dumps(original))
        edited = copy.deepcopy(original["baseline"])
        edited["metrics"]["population"]["value"] = 8300678396
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "baseline.json"
            path.write_text(json.dumps(edited), encoding="utf-8")
            with patch("baseline.DEFAULT_PATH", path):
                future = self.game()
        self.assertEqual(future["baseline"]["metrics"]["population"]["value"], 8300678396)
        self.assertEqual(saved["baseline"]["metrics"]["population"]["value"], 8300678395)
        self.assertNotEqual(future["baseline_provenance"]["sha256"], saved["baseline_provenance"]["sha256"])

    def test_baseline_mortality_does_not_trigger_no_harm_sanctions(self):
        game = self.game(rule_options={"no_harm": True})
        engine.audit_year(game, {}, copy.deepcopy(game["world"]))
        self.assertEqual(game["violations"], [])
        self.assertEqual(game["world"]["action_deaths"], 0)

    def test_invalid_baseline_blocks_new_games_instead_of_silently_guessing(self):
        for raw in ('{"broken":', '[]', '{"metrics":{}}', '{"value":NaN}', '{"value":1e999}'):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "baseline.json"
                path.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    baseline.load(path)


if __name__ == "__main__":
    unittest.main()
