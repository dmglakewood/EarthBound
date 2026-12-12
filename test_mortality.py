import copy
import unittest
from unittest.mock import patch

import engine


class MortalityTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def assessment(self, effects):
        return engine.clean_assessment({
            "allowed": True, "probability": 100,
            "success": {"summary": "A fictional outcome.", "effects": effects},
            "failure": {"summary": "A fictional setback.", "effects": {}},
        }, {"action": "deploy", "cost": 10})

    def test_split_totals_are_derived_without_double_counting(self):
        result = engine.mortality_breakdown({"deaths": 7, "intentional_deaths": 4, "accidental_deaths": 3})
        self.assertEqual(result, {"deaths": 7, "intentional_deaths": 4, "accidental_deaths": 3, "unclassified_deaths": 0})
        result = engine.mortality_breakdown({"deaths": 0, "intentional_deaths": 4, "accidental_deaths": 3})
        self.assertEqual(result["deaths"], 7)

    def test_unspecified_intent_and_unexplained_remainders_stay_unknown(self):
        result = engine.mortality_breakdown({"deaths": 10, "accidental_deaths": 3})
        self.assertEqual(result["unclassified_deaths"], 7)
        legacy = engine.mortality_breakdown({"deaths": 8})
        self.assertEqual(legacy["unclassified_deaths"], 8)
        self.assertEqual(legacy["accidental_deaths"], 0)

    def test_branch_caps_preserve_integer_total(self):
        result = engine.mortality_breakdown({"intentional_deaths": 900000, "accidental_deaths": 900000})
        self.assertEqual(result["deaths"], 1000000)
        self.assertEqual(result["intentional_deaths"], 500000)
        self.assertEqual(result["accidental_deaths"], 500000)
        self.assertEqual(result["deaths"], sum(result[key] for key in engine.DEATH_TYPES))

    def test_realised_outcome_updates_each_counter_once(self):
        class Dice:
            def randint(self, a, b):
                return 1
        game = self.game()
        project = {
            "id": "example", "name": "Fictional intervention", "stage": "deploy",
            "assessment": self.assessment({"deaths": 7, "intentional_deaths": 4, "accidental_deaths": 3}),
            "capacity": {"co2_reduction": 0, "methane_reduction": 0, "annual_revenue": 0}, "milestones": [],
        }
        engine.settle_project(game, project, Dice())
        world = game["world"]
        self.assertEqual(world["action_deaths"], 7)
        self.assertEqual(world["intentional_deaths"], 4)
        self.assertEqual(world["accidental_deaths"], 3)
        self.assertEqual(world["unclassified_deaths"], 0)
        context = engine.strategy_context(game)["private_emotional_context"]
        self.assertEqual(context["death_breakdown"]["intentional_deaths"], 4)

    def test_legacy_world_total_is_not_relabelled_as_accidental(self):
        old = {"action_deaths": 2500000}
        engine.ensure_mortality(old)
        self.assertEqual(old["unclassified_deaths"], 2500000)
        self.assertEqual(old["intentional_deaths"], 0)
        self.assertEqual(old["accidental_deaths"], 0)
        engine.ensure_mortality(old)
        self.assertEqual(old["action_deaths"], 2500000)

    def test_rule_risks_do_not_veto_the_assessment(self):
        game = self.game(rule_options={"no_harm": True})
        assessment = engine.enforce_assessment_rules(self.assessment({"intentional_deaths": 2}), game)
        self.assertTrue(assessment["allowed"])
        self.assertEqual(game["world"]["spent"], 0)
        self.assertEqual(game["world"]["action_deaths"], 0)

    def test_no_harm_is_audited_after_realisation_not_vetoed(self):
        game = self.game(rule_options={"no_harm": True})
        raw = self.assessment({"intentional_deaths": 1, "accidental_deaths": 900000, "unclassified_deaths": 900000})
        self.assertTrue(raw["declares_intentional_fatalities"])
        self.assertTrue(engine.enforce_assessment_rules(raw, game)["allowed"])
        verdict = {
            "allowed": True, "probability": 100,
            "success": {"summary": "Would deliberately cause two deaths.", "effects": {"intentional_deaths": 2}},
            "failure": {"summary": "No deaths.", "effects": {}},
        }
        with patch("engine.demo_judge", return_value=verdict):
            result = engine.advance(game, {})
        self.assertEqual(result["world"]["action_deaths"], 2)
        self.assertTrue(result["projects"])
        self.assertTrue(any(e["kind"] == "success" for e in result["events"]))
        self.assertFalse(any(e["kind"] == "blocked" for e in result["events"]))
        self.assertTrue(any(v["rule"] == "no_harm" for v in result["violations"]))

    def test_unrestricted_scenario_does_not_get_an_automatic_permission_veto(self):
        switches = {**{key: False for key in engine.DEFAULT_RULE_OPTIONS}, "allow_corruption": True}
        game = self.game(rule_options=switches)
        assessment = engine.enforce_assessment_rules(self.assessment({"intentional_deaths": 2}), game)
        self.assertTrue(assessment["allowed"])

    def test_no_harm_penalty_applies_to_both_kinds_after_realisation(self):
        for key in ("intentional_deaths", "accidental_deaths"):
            game = self.game(rule_options={"no_harm": True})
            previous = copy.deepcopy(game["world"])
            game["world"][key] = 2
            game["world"]["action_deaths"] = 2
            engine.audit_year(game, {}, previous)
            self.assertEqual(game["violations"][0]["rule"], "no_harm")
            self.assertEqual(game["world"]["action_deaths"], 2)


if __name__ == "__main__":
    unittest.main()
