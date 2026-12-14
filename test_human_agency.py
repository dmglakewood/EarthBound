import copy
import json
import random
import unittest
from unittest.mock import patch

import adaptive
import engine
import outcomes


class HumanAgencyTests(unittest.TestCase):
    def game(self):
        return engine.new_game({"mode": "demo", "research_enabled": False})

    def proposer(self, game, key="government_a"):
        return {"side": "human", "actor_id": key, "name": game["simulation"]["humans"][key]["name"]}

    def compact_response(self, plan, context):
        schema, _ = adaptive.plan_wire_schema(context)
        wire = adaptive.compact_plan_wire_schema(schema, context)
        output = {key: copy.deepcopy(plan[key]) for key in wire["properties"]}
        if "action" in wire["properties"]:
            output["action"] = {key: copy.deepcopy(plan["action"][key])
                                for key in wire["properties"]["action"]["properties"]}
        return output

    def test_human_packet_does_not_supply_player_objectives_or_private_identity(self):
        game = self.game()
        game.update(ai_name="PRIVATE_SPONSOR", goal="PRIVATE_PLAYER_OBJECTIVE",
                    goals=["PRIVATE_GOAL"], objective_modifiers=["PRIVATE_PRIORITY"])
        game["mission"] = {"criteria": "PRIVATE_SUCCESS_CRITERIA"}
        game["simulation"]["strategy"]["approach"] = "PRIVATE_STRATEGY"
        game["projects"].append({"id": "PRIVATE_ASSET", "name": "PRIVATE_ASSET",
                                "capacity": dict.fromkeys(outcomes.CAPACITY, 0)})
        engine.record(game, "success", "PRIVATE_SPONSOR", "PRIVATE_SPONSOR owns PRIVATE_ASSET.",
                      {"public_knowledge": True})
        context = adaptive.human_plan_context(game, engine, self.proposer(game), False)
        text = json.dumps(context)
        for secret in ("PRIVATE_SPONSOR", "PRIVATE_PLAYER_OBJECTIVE", "PRIVATE_GOAL",
                       "PRIVATE_PRIORITY", "PRIVATE_SUCCESS_CRITERIA", "PRIVATE_STRATEGY", "PRIVATE_ASSET"):
            self.assertNotIn(secret, text)
        for key in ("ai_name", "goal", "goals", "mission", "objective_modifiers", "private_strategy"):
            self.assertNotIn(key, context)
        self.assertFalse(context["proposal_focus"]["identity_established"])

    def test_identification_is_local_to_each_government(self):
        game = self.game()
        first = game["simulation"]["humans"]["government_a"]
        first.update(knowledge="identified", evidence="This institution established attribution.")
        a = adaptive.human_plan_context(game, engine, self.proposer(game, "government_a"), False)
        b = adaptive.human_plan_context(game, engine, self.proposer(game, "government_b"), False)
        self.assertEqual(a["proposal_focus"]["subject"], game["ai_name"])
        self.assertTrue(a["proposal_focus"]["identity_established"])
        self.assertFalse(b["proposal_focus"]["identity_established"])
        self.assertNotIn("This institution established attribution.", json.dumps(b))
        self.assertNotEqual(a["proposing_human"]["jurisdiction"], b["proposing_human"]["jurisdiction"])

    def test_long_owned_history_shortlists_visible_projects_and_keeps_latest_result_once(self):
        game = self.game()
        proposer = self.proposer(game)
        owner = proposer["actor_id"]
        game["simulation"]["humans"][owner]["knowledge"] = "identified"
        game["projects"] = [
            {"id": f"p{i}", "owner": owner, "name": f"Programme {i}",
             "milestones": [{"summary": "Old narrative. " * 100}, {"summary": "Latest."}],
             "capacity": {"annual_revenue": 1}} for i in range(80)]
        game["projects"].append({"id": "PRIVATE", "owner": "government_b"})
        game["simulation"]["recent_results"] = [{"project_id": "p0", "proposer": proposer}]
        engine.record(game, "success", "Review", "Reported once.", {"proposer": proposer, "project_id": "p0"})
        context = adaptive.human_plan_context(game, engine, proposer, False)
        self.assertEqual(context["projects"][0]["id"], "p0")
        self.assertEqual(context["asset_summary"]["total_established_capacity"]["annual_revenue"], 80)
        self.assertEqual(len(context["project_ids"]), 80)
        self.assertEqual(len(context["recent_reports"]), 1)
        reply = self.compact_response(adaptive.demo_human_plan(game, proposer, False), context)
        with patch("engine.api_request", return_value={"choices": [{"message": {"content": json.dumps(reply)}}]}) as api:
            engine.ask({"gm_model": "test"}, "gm", adaptive.HUMAN_PROMPT, context)
        request = api.call_args.args[2]
        self.assertNotIn("PRIVATE", json.dumps(request))
        self.assertNotIn("Old narrative.", json.dumps(request))
        sent = json.loads(request["messages"][1]["content"])
        allowed = request["response_format"]["json_schema"]["schema"]["properties"]["action"]["properties"]["project_id"]["enum"]
        self.assertEqual(allowed, [None, *(p["id"] for p in sent["projects"] + sent["project_directory"])])

    def test_old_adaptive_save_gets_separate_governments_without_overwriting_memory(self):
        game = self.game()
        for key in ("government_a", "government_b", "government_c"):
            game["simulation"]["humans"].pop(key)
        game["simulation"]["humans"]["researchers"]["belief"] = "Preserve established actor memory."
        previous = copy.deepcopy(game["simulation"]["humans"]["researchers"])
        game["actor"]["factions"]["authorities"].update(knowledge="identified", evidence="Bloc-only evidence")
        adaptive.ensure(game)
        self.assertEqual(game["simulation"]["humans"]["researchers"], previous)
        for key in ("government_a", "government_b", "government_c"):
            human = game["simulation"]["humans"][key]
            self.assertNotEqual(human["knowledge"], "identified")
            self.assertNotIn("Bloc-only evidence", str(human))

    def test_unknown_human_demo_investigates_without_objective_rewards(self):
        game = self.game()
        proposer = self.proposer(game)
        plan = adaptive.demo_human_plan(game, proposer, False)
        self.assertEqual(plan["action"]["kind"], "investigation")
        self.assertNotIn(game["ai_name"], plan["action"]["intent"])
        action = {**plan["action"], "proposer": proposer}
        context = adaptive.packet(game, engine, action, gm=True, rng=random.Random(4))
        result = adaptive.demo_referee(game, action, context)
        self.assertTrue(all(not any(branch["effects"].values())
                            for branch in (result["success"], result["failure"])))

    def test_private_observations_are_retained_only_by_the_observing_actor(self):
        game = self.game()
        action = adaptive.demo_plan(game, False)["action"]
        context = adaptive.packet(game, engine, action, gm=True, rng=random.Random(2))
        branch = adaptive.demo_referee(game, action, context)["success"]
        actor_id = branch["reactions"][0]["actor_id"]
        branch["reactions"] = [{**branch["reactions"][0], "reaction": "investigate",
            "observed_evidence": "PRIVATE_RESEARCH_OBSERVATION",
            "attribution_evidence": "", "knowledge": "suspects", "public": False}]
        adaptive.apply_branch(game, engine, action, branch, context["effect_envelope"],
                              random.Random(3), True, "Major move", 60, 2)
        observer = adaptive.human_plan_context(game, engine, self.proposer(game, actor_id), False)
        other_id = next(key for key in game["simulation"]["humans"] if key != actor_id)
        other = adaptive.human_plan_context(game, engine, self.proposer(game, other_id), False)
        self.assertIn("PRIVATE_RESEARCH_OBSERVATION", json.dumps(observer))
        self.assertNotIn("PRIVATE_RESEARCH_OBSERVATION", json.dumps(other))
        self.assertFalse(observer["proposal_focus"]["identity_established"])

    def test_human_compact_wire_omits_fixed_metadata_and_expands_safely(self):
        game = self.game()
        proposer = self.proposer(game)
        context = adaptive.human_plan_context(game, engine, proposer, False)
        plan = adaptive.demo_human_plan(game, proposer, False)
        compact = self.compact_response(plan, context)
        self.assertEqual(set(compact), {"action"})
        self.assertNotIn("cost", compact["action"])
        expanded = adaptive.expand_plan_output(compact, context)
        engine.validate_model_schema(expanded, adaptive.PLAN_SCHEMA)
        adaptive.validate_plan(expanded, context)
        self.assertEqual(expanded["action"]["cost"], 0)
        self.assertEqual(expanded["diary"], "")
        self.assertEqual(expanded["human_response"], "continue")
        self.assertEqual(expanded["action"]["intent"], plan["action"]["intent"])

    def test_project_ids_are_constrained_for_ai_as_well_as_humans(self):
        game = self.game()
        context = adaptive.packet(game, engine)
        context.update(actor_ids=list(game["simulation"]["humans"]), project_ids=["owned-id"])
        schema, _ = adaptive.plan_wire_schema(context)
        self.assertEqual(schema["properties"]["action"]["properties"]["project_id"]["enum"],
                         [None, "owned-id"])

    def test_proposing_actor_always_knows_about_its_own_action(self):
        game = self.game()
        proposer = self.proposer(game)
        human = game["simulation"]["humans"][proposer["actor_id"]]
        human.update(vigilance=0, adaptation=0)
        action = adaptive.demo_human_plan(game, proposer, False)["action"]
        action.update(target_actor_ids=[], visibility="concealed", proposer=proposer)
        context = adaptive.packet(game, engine, action, gm=True, rng=random.Random(8))
        own = next(h for h in context["humans"] if h["id"] == proposer["actor_id"])
        self.assertTrue(own["noticing_opportunity"])

    def test_local_model_accepts_compact_human_action_without_player_metadata(self):
        game = self.game()
        proposer = self.proposer(game)
        context = adaptive.human_plan_context(game, engine, proposer, False)
        plan = adaptive.demo_human_plan(game, proposer, False)
        compact = self.compact_response(plan, context)
        reply = {"choices": [{"message": {"content": json.dumps(compact)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply) as api:
            result = engine.ask({"gm_model": "referee"}, "gm", adaptive.HUMAN_PROMPT, context)
        self.assertEqual(result["action"], plan["action"])
        self.assertEqual(result["diary"], "")
        self.assertEqual(set(api.call_args.args[2]["response_format"]["json_schema"]["schema"]["properties"]),
                         {"action", "_simple"})
        self.assertNotIn(game["goal"], api.call_args.args[2]["messages"][1]["content"])

    def test_malformed_structured_output_falls_back_without_weakening_checks(self):
        game = self.game()
        context = adaptive.packet(game, engine)
        context.update(actor_ids=list(game["simulation"]["humans"]), project_ids=[])
        plan = adaptive.demo_plan(game, False)
        bad = copy.deepcopy(plan)
        bad["action"]["cost"] = game["world"]["cash"] + 1
        response = lambda value: {"choices": [{"finish_reason": "stop",
                                               "message": {"content": json.dumps(value)}}]}
        replies = [
            engine.ModelOutputError("Strata structured output: model did not return valid JSON"),
            response(self.compact_response(bad, context)),
            response(self.compact_response(plan, context)),
        ]
        with patch("engine.api_request", side_effect=replies) as api:
            result = engine.ask({"model": "planner"}, "adaptive_player", adaptive.PLAYER_PROMPT, context)
        self.assertEqual(result, plan)
        self.assertEqual(api.call_count, 3)
        first, second, third = [call.args[2] for call in api.call_args_list]
        self.assertEqual(first["response_format"]["type"], "json_schema")
        self.assertEqual(second["response_format"]["type"], "json_object")
        self.assertEqual(third["response_format"]["type"], "json_object")
        self.assertIn("unaffordable", str(third["messages"]))


if __name__ == "__main__":
    unittest.main()
