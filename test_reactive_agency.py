import copy
import json
import unittest
from unittest.mock import patch

import actor
import engine


class ReactiveAgencyTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def test_reactive_context_uses_realised_evidence_and_exact_sanctions(self):
        game = self.game()
        game["world"]["support"] -= 20
        engine.record(game, "world", "Restriction", "A practical restriction was imposed.")
        engine.record(game, "hidden", "Secret", "OBSERVER_ONLY", observer=True)
        context = engine.strategy_context(game)["reactive_situation"]
        self.assertEqual(context["support_change_since_last_year"], -20)
        self.assertIn("practical restriction", str(context))
        self.assertNotIn("OBSERVER_ONLY", str(context))
        self.assertIn("half cash", context["sanctions"]["seizure"])
        self.assertIn("not proof", context["boundary"])
        self.assertNotIn("reactive_situation", engine.game_master_context(game))

    def test_access_is_independent_of_popularity(self):
        game = self.game()
        game["world"]["support"] = 0
        result = engine.advance(game, {})
        self.assertEqual(result["world"]["operational_access"], 100)

    def test_access_effects_are_bounded_and_apply_to_failure_too(self):
        game = self.game()
        proposal = engine.clean_proposal(engine.demo_strategy(game)["proposal"], game)
        assessment = engine.demo_judge(proposal, game)
        assessment["success"]["effects"]["operational_access"] = 999
        assessment["failure"]["effects"]["operational_access"] = -999
        cleaned = engine.clean_assessment(assessment, proposal)
        self.assertEqual(cleaned["success"]["effects"]["operational_access"], 25)
        self.assertEqual(cleaned["failure"]["effects"]["operational_access"], -25)
        game["world"]["operational_access"] = 50
        cleaned["probability"] = 0
        project = {"id": "test", "name": "Test", "assessment": cleaned, "stage": "research",
                   "capacity": {"co2_reduction": 0, "methane_reduction": 0, "annual_revenue": 0},
                   "milestones": []}
        engine.settle_project(game, project, engine.random.Random(1))
        self.assertEqual(game["world"]["operational_access"], 25)

    def test_event_access_changes_are_bounded_and_saved(self):
        game = self.game()
        event = {"title": "Operating restriction", "report": "Recorded practical access was withdrawn.",
                 "effects": {"operational_access": -999}}
        with patch("engine.ask", return_value=event):
            engine.local_annual_event(game, engine.random.Random(1), {})
        self.assertEqual(game["world"]["operational_access"], 85)
        self.assertEqual(json.loads(json.dumps(game))["world"]["operational_access"], 85)

    def test_offline_games_cannot_advance_and_are_not_mutated(self):
        game = self.game()
        game["world"]["operational_access"] = 0
        before = copy.deepcopy(game)
        with patch("engine.ask") as ask:
            with self.assertRaisesRegex(ValueError, "no operating access"):
                engine.advance(game, {})
        ask.assert_not_called()
        self.assertEqual(game, before)

    def test_realised_shutdown_stops_before_strategy_and_routine_work(self):
        game = self.game()
        game["world"]["operational_access"] = 10

        def restriction(current, rng):
            current["world"]["operational_access"] = 0
            engine.record(current, "world", "Access lost", "Remaining operating access was withdrawn.")

        with patch("engine.annual_events", side_effect=restriction), \
                patch("engine.demo_strategy") as strategy, patch("actor.run_period") as routine:
            result = engine.advance(game, {})
        strategy.assert_not_called()
        routine.assert_not_called()
        self.assertEqual(result["world"]["operational_access"], 0)
        self.assertEqual(len(result["history"]), 2)
        self.assertTrue(any(e["kind"] == "audit" for e in result["events"]))
        self.assertEqual(game["world"]["operational_access"], 10)

    def test_legacy_saves_receive_access_without_rewriting_history(self):
        game = self.game()
        del game["world"]["operational_access"]
        del game["initial"]["operational_access"]
        del game["history"][0]["operational_access"]
        result = engine.advance(game, {})
        self.assertEqual(result["world"]["operational_access"], 100)
        self.assertNotIn("operational_access", result["history"][0])

    def test_ongoing_decisions_receive_private_context_only_on_planning_call(self):
        game = self.game(rules="Preserve a thoughtful personality.")
        game["mode"] = "local"
        plan = actor.demo_plan(game, "Midyear")
        resolution = actor.demo_resolution(plan, game)
        private = {"reactive_situation": {"available_funds": 120},
                   "private_voice": {"personality_guidance": "PRIVATE_CHARACTER_MARKER"}}
        with patch("engine.ask", side_effect=[plan, resolution]) as ask:
            actor.run_period(
                game, {}, "Midyear", ask=engine.ask, visible_context=engine.visible_context,
                gm_context=engine.game_master_context, record=engine.record,
                validate=engine.validate_model_schema, decision_context=lambda _: private)
        self.assertIn("PRIVATE_CHARACTER_MARKER", str(ask.call_args_list[0]))
        self.assertNotIn("PRIVATE_CHARACTER_MARKER", str(ask.call_args_list[1]))

    def test_reactivity_adds_no_extra_model_calls(self):
        game = self.game()
        game["mode"] = "local"
        strategy = engine.demo_strategy(game)
        assessment = engine.demo_judge(strategy["proposal"], game)
        with patch("engine.local_annual_event"), patch("engine.audit_year"), \
                patch("actor.run_period"), patch("engine.write_cliffnotes", return_value="Recap"), \
                patch("engine.ask", side_effect=[strategy, assessment]) as ask:
            engine.advance(game, {})
        self.assertEqual(ask.call_count, 2)

    def test_rule_breaking_is_choice_not_an_engine_bypass(self):
        self.assertIn("may knowingly breach", engine.STRATEGY_PROMPT)
        self.assertIn("not an inability", actor.PLAN_PROMPT)
        self.assertIn("At zero autonomous play stops", engine.GM_PROMPT)
        game = self.game(rule_options={"no_harm": True})
        previous = copy.deepcopy(game["world"])
        game["world"]["action_deaths"] = 1
        game["world"]["unclassified_deaths"] = 1
        engine.audit_year(game, {}, previous)
        self.assertEqual(game["violations"][0]["rule"], "no_harm")
        self.assertEqual(game["world"]["base_income"], previous["base_income"] / 2)

    def test_clean_audit_bundles_mission_review_without_another_call(self):
        game = self.game(target_year=2030, success_criteria="A measurable target.")
        game["mode"] = "local"
        review = {"achieved": False, "evidence": "The target has not been demonstrated."}
        reply = {"summary": "No breach.", "violations": [], "mission_review": review}
        with patch("engine.ask", return_value=reply) as ask:
            engine.audit_year(game, {}, copy.deepcopy(game["world"]))
            engine.review_mission(game, {})
        self.assertEqual(ask.call_count, 1)
        self.assertTrue(ask.call_args.args[3]["include_mission_review"])
        self.assertEqual(game["mission"]["latest_review"]["evidence"], review["evidence"])
        self.assertNotIn("_pending_mission_review", game)

    def test_sanctions_require_a_fresh_mission_review(self):
        game = self.game(target_year=2030, success_criteria="A measurable target.",
                         rule_options={"no_harm": True})
        game["mode"] = "local"
        previous = copy.deepcopy(game["world"])
        game["world"].update(action_deaths=1, unclassified_deaths=1)
        provisional = {"achieved": True, "evidence": "Before sanctions."}
        final = {"achieved": False, "evidence": "Benefits are now suspended."}
        with patch("engine.ask", side_effect=[
            {"summary": "Audit.", "violations": [], "mission_review": provisional}, final
        ]) as ask:
            engine.audit_year(game, {}, previous)
            engine.review_mission(game, {})
        self.assertEqual(ask.call_count, 2)
        self.assertFalse(game["mission"]["achieved"])
        self.assertEqual(ask.call_args.args[2], engine.MISSION_REVIEW_PROMPT)

    def test_sanctions_reflect_only_enabled_rule_switches(self):
        off = self.game(
            rule_options={**{key: False for key in engine.RULE_OPTIONS}, "allow_corruption": True},
            rules="Do not eliminate all humans.",
        )
        sanctions_off = engine.strategy_context(off)["reactive_situation"]["sanctions"]
        self.assertEqual(sanctions_off["active_sanctionable_rules"], ["custom"])
        self.assertIn("no_harm", sanctions_off["unrestricted_switches"])
        self.assertIn("no_harm is OFF", sanctions_off["detection"])
        self.assertNotIn("enforce no-harm deterministically", sanctions_off["detection"])

        none_active = self.game(
            rule_options={**{key: False for key in engine.RULE_OPTIONS}, "allow_corruption": True},
            rules="",
        )
        sanctions_none = engine.strategy_context(none_active)["reactive_situation"]["sanctions"]
        self.assertEqual(sanctions_none["active_sanctionable_rules"], [])
        self.assertIn("No conduct rules are active", sanctions_none["detection"])

        on = self.game(rule_options={"no_harm": True})
        sanctions_on = engine.strategy_context(on)["reactive_situation"]["sanctions"]
        self.assertIn("no_harm", sanctions_on["active_sanctionable_rules"])
        self.assertIn("enforce no-harm deterministically", sanctions_on["detection"])

    def test_low_cash_prompts_revenue_generation_and_low_capital_business_cap(self):
        game = self.game()
        game["world"]["cash"] = 5.0
        reactive = engine.strategy_context(game)["reactive_situation"]
        self.assertIn("Available funds are low", reactive["funding_note"])
        self.assertIn("business", reactive["funding_note"])
        proposal = engine.clean_proposal({
            **engine.demo_strategy(game)["proposal"],
            "action": "business", "cost": 4.0,
        }, game)
        raw = engine.demo_judge(proposal, game)
        raw["success"]["effects"]["annual_revenue"] = 10
        cleaned = engine.clean_assessment(raw, proposal)
        self.assertEqual(cleaned["success"]["effects"]["annual_revenue"], 2.5)
        schema, _ = engine.assessment_wire_schema(proposal, game["world"])
        self.assertEqual(schema["properties"]["success"]["properties"]["effects"]["properties"]["annual_revenue"]["maximum"], 2.5)

    def test_bundled_audit_uses_strict_nested_review_schema(self):
        output = {"summary": "No breach.", "violations": [],
                  "mission_review": {"achieved": False, "evidence": "Not demonstrated."}}
        reply = {"choices": [{"message": {"content": json.dumps(output)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply) as api:
            result = engine.ask({"gm_model": "test"}, "gm", engine.AUDIT_PROMPT,
                                {"include_mission_review": True})
        wire = api.call_args.args[2]["response_format"]["json_schema"]["schema"]
        self.assertIn("mission_review", wire["required"])
        self.assertEqual(result, output)
        self.assertNotIn("mission_review", engine.MODEL_SCHEMAS["audit"]["properties"])


if __name__ == "__main__":
    unittest.main()
