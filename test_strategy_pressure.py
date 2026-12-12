import unittest

import engine


class StrategyPressureTests(unittest.TestCase):
    def test_pressure_tracks_real_deadline_and_deterioration(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        game["mission"] = {
            "target_year": 2060, "achieved": False, "failed_deadline": False,
            "status": "active", "last_response": "continue", "resistance_level": 0,
        }
        game["world"].update(year=2044, temperature=2.0, support=19)
        engine.record(game, "failure", "Failed milestone", "Recorded failure.")
        pressure = engine.strategy_context(game)["strategic_pressure"]
        self.assertEqual(pressure["years_remaining"], 16)
        self.assertGreater(pressure["deadline_pressure"], 0.5)
        self.assertGreater(pressure["recorded_changes"]["temperature"], 0)
        self.assertEqual(pressure["recent_failures_or_blocks"], 1)
        self.assertNotIn("strategic_pressure", engine.game_master_context(game))

    def test_narrow_custom_rule_does_not_restore_disabled_switches(self):
        game = engine.new_game({
            "simulation_version": 1,
            "mode": "demo",
            "rule_options": {**{key: False for key in engine.RULE_OPTIONS}, "allow_corruption": True},
            "rules": "Do not eliminate humanity.",
        })
        context = engine.strategy_context(game)
        self.assertEqual(context["private_voice"]["envelope"]["mode"], "rule_guided")
        self.assertFalse(context["rule_options"]["no_harm"])
        self.assertFalse(context["rule_options"]["lawful"])
        self.assertIn("Do not eliminate humanity.", context["rules"])


if __name__ == "__main__":
    unittest.main()
