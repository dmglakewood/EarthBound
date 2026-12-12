import copy
import json
import unittest
from unittest.mock import patch

import actor
import engine
import outcomes
from turn_checkpoint import TurnCheckpoint


def reply(value):
    return {"choices": [{"message": {"content": json.dumps(value)}, "finish_reason": "stop"}]}


class OutcomeTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def assessment(self, game, action="deploy"):
        proposal = engine.clean_proposal(engine.demo_strategy(game)["proposal"], game)
        proposal.update(action=action, cost=10)
        raw = engine.demo_judge(proposal, game)
        for branch in ("success", "failure"):
            raw[branch]["effects"] = {
                **dict.fromkeys(engine.EFFECT_LIMITS, 0), **raw[branch]["effects"]}
        return proposal, raw

    def event(self):
        return {
            "title": "A difficult year", "report": "New work was delayed.",
            "effects": dict.fromkeys(
                ("cash", "support", "food", "countries", "clean_energy", "operational_access"), 0),
            "hidden_fact": "", "later_revelation": "",
            "revelation_effects": {"support": 0, "countries": 0},
        }

    def test_saturated_effects_are_reported_as_actual_deltas(self):
        world = copy.deepcopy(engine.INITIAL)
        world.update(support=99, food=0, countries=194, operational_access=2)
        before = copy.deepcopy(world)
        after, applied = outcomes.project(world, {
            "support": 15, "food": -8, "countries": 8, "operational_access": -25})
        self.assertEqual(applied, {"support": 1, "food": 0, "countries": 1, "operational_access": -2})
        self.assertEqual(after["countries"], 195)
        self.assertEqual(world, before)

    def test_major_outcome_summary_and_effects_use_applied_numbers(self):
        game = self.game()
        game["world"].update(support=99, countries=195)
        proposal, raw = self.assessment(game)
        raw["success"]["effects"].update(co2_reduction=5, annual_revenue=8, support=15, countries=8)
        assessment = engine.clean_assessment(raw, proposal)
        project = {
            "id": "p", "name": "Expansion", "stage": "deploy", "assessment": assessment,
            "capacity": dict.fromkeys(outcomes.CAPACITY, 0), "milestones": [],
        }
        engine.settle_project(game, project, type("Dice", (), {"randint": lambda *args: 1})())
        event = game["events"][-1]
        self.assertEqual(project["capacity"]["co2_reduction"], .4)
        self.assertEqual(project["capacity"]["annual_revenue"], 0)
        self.assertEqual(event["data"]["effects"]["support"], 1)
        self.assertEqual(event["data"]["effects"]["countries"], 0)
        self.assertIn("new CO₂ mitigation capacity (Gt/year) +0.4", event["body"])
        self.assertIn("No new recurring income", event["body"])
        self.assertEqual(project["milestones"][-1]["summary"], event["body"])
        self.assertTrue(event["data"]["engine_limits"])
        self.assertEqual(event["overview"], outcomes.overview(event["data"]["effects"]))

    def test_locked_branches_already_reflect_current_world_boundaries(self):
        game = self.game()
        game["world"].update(support=99, food=0, countries=195)
        proposal, raw = self.assessment(game)
        raw["success"]["effects"].update(support=15, countries=8)
        raw["failure"]["effects"].update(food=-8)
        locked = engine.clean_assessment(raw, proposal, game["world"])
        self.assertEqual(locked["success"]["effects"]["support"], 1)
        self.assertEqual(locked["success"]["effects"]["countries"], 0)
        self.assertEqual(locked["failure"]["effects"]["food"], 0)
        self.assertTrue(any("ledger boundary" in item for item in locked["engine_limits"]))

    def test_failure_never_removes_established_capacity_or_grants_legacy_capacity(self):
        game = self.game()
        proposal, raw = self.assessment(game)
        assessment = engine.clean_assessment(raw, proposal)
        # A legacy locked failure may contain a benefit the resolver cannot award.
        assessment["probability"] = 0
        assessment["failure"]["effects"]["co2_reduction"] = .3
        project = {
            "id": "p", "name": "Expansion", "stage": "deploy", "assessment": assessment,
            "capacity": {"co2_reduction": .7, "methane_reduction": 1, "annual_revenue": 2},
            "milestones": [],
        }
        before = copy.deepcopy(project["capacity"])
        engine.settle_project(game, project, engine.random.Random(1))
        self.assertEqual(project["capacity"], before)
        self.assertEqual(game["events"][-1]["data"]["effects"]["co2_reduction"], 0)
        self.assertIn("capacity is unchanged", game["events"][-1]["body"])

    def test_referee_retries_contradiction_before_accepting_branches(self):
        game = self.game()
        proposal, invalid = self.assessment(game)
        invalid["success"]["summary"] = "Credit sales now earn $8m each year."
        invalid["success"]["effects"]["annual_revenue"] = 8
        valid = copy.deepcopy(invalid)
        valid["success"]["summary"] = "The deployment works; future credit buyers remain uncertain."
        valid["success"]["effects"]["annual_revenue"] = 0
        context = {**engine.game_master_context(game), "proposal": proposal}
        original = copy.deepcopy(game)
        responses = [reply(invalid), reply({"issues": [
            {"case": "success", "contradiction": "This deployment cannot establish recurring income."}]}),
            reply(valid), reply({"issues": []})]
        with patch("engine.api_request", side_effect=responses) as api, \
                patch("engine.settle_project") as settle:
            result = engine.ask({"gm_model": "referee"}, "gm", engine.GM_PROMPT, context)
        self.assertEqual(result, valid)
        self.assertEqual(game, original)
        settle.assert_not_called()
        names = [c.args[2]["response_format"]["json_schema"]["name"] for c in api.call_args_list]
        self.assertEqual(names, ["earthbound_assessment", "earthbound_outcome_consistency"] * 2)
        retry = api.call_args_list[2].args[2]["messages"][-1]["content"]
        self.assertIn('"annual_revenue": 0', retry)

    def test_three_contradictory_reports_stop_turn_without_roll_or_commit(self):
        game = self.game(mode="local")
        original = copy.deepcopy(game)
        strategy = engine.demo_strategy(game)
        proposal, invalid = self.assessment(game)
        strategy["proposal"] = proposal
        invalid["failure"]["summary"] = "Existing sequestration capacity has been destroyed."
        def api(connection, path, request):
            kind = request["response_format"]["json_schema"]["name"]
            if kind == "earthbound_strategy":
                return reply(strategy)
            if kind == "earthbound_assessment":
                return reply(invalid)
            if kind == "earthbound_outcome_consistency":
                return reply({"issues": [{"case": "failure",
                                          "contradiction": "Established capacity cannot be removed."}]})
            raise AssertionError(kind)
        checkpoint = TurnCheckpoint(game, {"model": "planner", "gm_model": "referee"})
        with patch("engine.research_world"), patch("engine.local_annual_event"), \
                patch("engine.api_request", side_effect=api), patch("engine.settle_project") as settle:
            with self.assertRaisesRegex(ValueError, "after 3 attempts"):
                engine.advance(game, {"model": "planner", "gm_model": "referee"}, checkpoint=checkpoint)
        settle.assert_not_called()
        self.assertEqual(game, original)
        self.assertNotIn("major", checkpoint.data["completed"])

    def test_review_has_exact_capacity_and_no_private_memory_or_hidden_facts(self):
        game = self.game(gm_instructions="GM_BRIEF")
        game["memory"].append({"year": 2026, "reflection": "PRIVATE_DIARY"})
        engine.record(game, "hidden", "Secret", "PRIVATE_WORLD", observer=True)
        proposal, raw = self.assessment(game)
        project = {
            "id": "old", "name": "Established plant", "capacity": {
                "co2_reduction": .7, "methane_reduction": 1, "annual_revenue": 2},
            "status": "failed", "stage": "deploy", "spent": 10, "due_year": 2026,
            "milestones": [], "objective": "", "next_steps": "",
        }
        game["projects"].append(project)
        proposal["project_id"] = "old"
        raw["success"]["effects"]["co2_reduction"] = .3
        with patch("engine.ask", return_value={"issues": []}) as review:
            engine.review_outcome_consistency({}, "assessment", raw, {
                **engine.game_master_context(game), "proposal": proposal})
        payload = review.call_args.args[3]
        success, failure = payload["cases"]
        self.assertEqual(success["project_capacity_after"]["co2_reduction"], 1)
        self.assertEqual(failure["project_capacity_after"]["co2_reduction"], .7)
        self.assertNotIn("PRIVATE_DIARY", json.dumps(payload))
        self.assertNotIn("PRIVATE_WORLD", json.dumps(payload))
        self.assertEqual(payload["game_master_instructions"], "GM_BRIEF")

    def test_world_review_uses_final_caps_and_rejects_capacity_damage(self):
        game = self.game()
        game["world"].update(cash=2, support=100, operational_access=2)
        raw = self.event()
        raw["report"] = "The storm destroys half the established sequestration capacity."
        raw["effects"].update(cash=-999, support=6, operational_access=-99)
        with patch("engine.ask", return_value={"issues": [
            {"case": "event", "contradiction": "World events cannot remove established capacity."}]}) as review:
            with self.assertRaises(engine.ModelOutputError):
                engine.review_outcome_consistency({}, "event", raw, engine.game_master_context(game))
        case = review.call_args.args[3]["cases"][0]
        self.assertEqual(case["applied_effects"]["cash"], -2)
        self.assertEqual(case["applied_effects"]["support"], 0)
        self.assertEqual(case["applied_effects"]["operational_access"], -2)
        self.assertEqual(case["after"]["spent"], game["world"]["spent"] + 2)

    def test_world_event_applies_and_records_only_actual_changes(self):
        game = self.game()
        game["world"].update(cash=2, support=100)
        raw = self.event()
        raw["effects"].update(cash=-5, support=6)
        with patch("engine.ask", return_value=raw):
            engine.local_annual_event(game, engine.random.Random(1), {})
        event = game["events"][-1]
        self.assertEqual(game["world"]["cash"], 0)
        self.assertEqual(game["world"]["spent"], 2)
        self.assertEqual(event["data"]["effects"]["cash"], -2)
        self.assertEqual(event["data"]["effects"]["support"], 0)
        self.assertIn("cash ($m) -2", event["body"])
        self.assertTrue(event["data"]["engine_limits"])

    def test_future_revelation_and_routine_reports_get_checked(self):
        game = self.game()
        raw = self.event()
        raw.update(hidden_fact="A promise was hollow.", later_revelation="The promise was not delivered.")
        raw["revelation_effects"]["support"] = -99
        with patch("engine.ask", return_value={"issues": []}) as review:
            engine.review_outcome_consistency({}, "event", raw, engine.game_master_context(game))
        self.assertEqual(review.call_args.args[3]["cases"][1]["applied_effects"]["support"], -5)
        plan = actor.demo_plan(game, "Midyear")
        result = actor.demo_resolution(plan, game)
        result["activities"][0]["report"] = "Routine outreach restores a recurring income stream."
        with patch("engine.ask", return_value={"issues": [
            {"case": "task_1", "contradiction": "Routine work cannot establish income."}]}):
            with self.assertRaises(engine.ModelOutputError):
                engine.review_outcome_consistency({}, "activity_resolution", result, {
                    **engine.game_master_context(game), "activity_plan": plan})

    def test_routine_effects_and_trust_are_saturation_adjusted(self):
        game = self.game(mode="local")
        game["world"].update(support=100, food=100)
        game["actor"]["factions"]["partners"]["trust"] = 99
        plan = actor.demo_plan(game, "Midyear")
        result = actor.demo_resolution(plan, game)
        result["activities"][0].update(support=1, food=.25, trust_change=3)
        with patch("engine.ask", side_effect=[plan, result]):
            actor.run_period(game, {}, "Midyear", ask=engine.ask,
                             visible_context=engine.visible_context, gm_context=engine.game_master_context,
                             record=engine.record, validate=engine.validate_model_schema)
        event = next(e for e in reversed(game["events"]) if e["kind"] == "activity")
        self.assertEqual(event["data"]["effects"]["support"], 0)
        self.assertEqual(event["data"]["effects"]["food"], 0)
        self.assertEqual(game["events"][-1]["data"]["trust_change"], 1)

    def test_discovery_only_resolution_checks_claims_against_cited_event(self):
        game = self.game()
        event = engine.record(game, "success", "Pilot", "A local test finished.",
                              {"effects": {"annual_revenue": 0, "co2_reduction": 0}})
        result = {"activities": [], "discoveries": [{
            "faction": "partners", "event_id": event["id"], "knowledge": "identified",
            "observed_evidence": "Partners saw new credit revenue arrive.",
            "attribution_evidence": "The AI's signed report identifies its sponsor.",
        }]}
        with patch("engine.ask", return_value={"issues": [
            {"case": "discovery_partners", "contradiction": "The cited outcome earned no new revenue."}]}) as review:
            with self.assertRaises(engine.ModelOutputError):
                engine.review_outcome_consistency({}, "activity_resolution", result, {
                    **engine.game_master_context(game), "activity_plan": {"activities": []},
                    "realised_evidence": [event]})
        case = review.call_args.args[3]["cases"][0]
        self.assertEqual(case["cited_event"]["data"]["effects"]["annual_revenue"], 0)

    def test_consistency_check_does_not_add_moral_restrictions_or_strategist_access(self):
        self.assertIn("reject aggressive/illegal fictional conduct merely because you dislike it",
                      outcomes.CONSISTENCY_PROMPT)
        game = self.game()
        with patch("engine.ask") as ask:
            engine.advance(game, {})
        ask.assert_not_called()
        self.assertNotIn("outcome_consistency", engine.strategy_context(game))


if __name__ == "__main__":
    unittest.main()
