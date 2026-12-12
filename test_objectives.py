import json
import unittest

import engine


class ObjectiveTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def test_every_base_objective_contains_only_its_selected_goal(self):
        for key, goal in engine.GOALS.items():
            with self.subTest(goal=key):
                game = self.game(goals=[key])
                self.assertEqual(game["goal"], f'{goal["label"]}: {goal["objective"]}')
                self.assertEqual(game["objective_modifiers"], [])
                self.assertNotIn("while protecting", game["goal"])
                self.assertNotIn("Player-selected", game["goal"])

    def test_no_default_lives_or_food_conditions_for_climate(self):
        game = self.game(goals=["climate"])
        self.assertEqual(game["goal"], "Fix Global Warming: Stabilise global warming.")
        self.assertNotIn("lives", game["goal"])
        self.assertNotIn("food", game["goal"])

    def test_every_removed_priority_is_explicitly_selectable(self):
        for key, modifier in engine.OBJECTIVE_MODIFIERS.items():
            with self.subTest(modifier=key):
                game = self.game(goals=["climate"], objective_modifiers=[key])
                self.assertEqual(game["objective_modifiers"], [key])
                self.assertIn(modifier["objective"], game["goal"])
                for other, unselected in engine.OBJECTIVE_MODIFIERS.items():
                    if other != key:
                        self.assertNotIn(unselected["objective"], game["goal"])

    def test_multiple_modifiers_roundtrip_and_reach_model_context(self):
        game = self.game(objective_modifiers=["food_security", "protect_lives", "food_security"])
        loaded = json.loads(json.dumps(game))
        self.assertEqual(loaded["objective_modifiers"], ["protect_lives", "food_security"])
        for context in (engine.strategy_context(loaded), engine.game_master_context(loaded)):
            self.assertEqual(context["objective_modifiers"], loaded["objective_modifiers"])
            self.assertIn("protect human lives", context["goal"])
            self.assertIn("protect food access", context["goal"])

    def test_priorities_do_not_silently_enable_absolute_rules(self):
        switches = {**{key: False for key in engine.RULE_OPTIONS}, "allow_corruption": True}
        game = self.game(objective_modifiers=["protect_lives", "food_security", "human_rights"],
                         rule_options=switches)
        self.assertEqual(game["rule_options"], switches)
        self.assertNotIn("protect human lives", game["rules"])
        self.assertNotIn("protect food access", game["rules"])

    def test_invalid_modifiers_are_rejected(self):
        for invalid in (None, "protect_lives", ["unknown"], [False], [{}]):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "safeguards and priorities"):
                    self.game(objective_modifiers=invalid)

    def test_everything_does_not_silently_add_priorities(self):
        game = self.game(goals=["everything"])
        self.assertEqual(game["objective_modifiers"], [])
        for word in ("Prioritise", "rights-respecting", "trade-offs", "lasting benefit"):
            self.assertNotIn(word, game["goal"])


if __name__ == "__main__":
    unittest.main()
