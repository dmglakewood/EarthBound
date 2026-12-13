"""Adaptive ruleset tests; classic regression fixtures explicitly select version 1."""
import copy
import json
import random
import unittest
from unittest.mock import patch

import adaptive
import engine
import outcomes
import performance
from turn_checkpoint import TurnCheckpoint


def response(value):
    return {"choices": [{"message": {"content": json.dumps(value)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


class AdaptiveTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"mode": "demo", "research_enabled": False, **options})

    def context(self, game, action=None, followup=False):
        action = action or adaptive.demo_plan(game, False)["action"]
        context = adaptive.packet(game, engine, action, followup, gm=True, rng=random.Random(5))
        context["actor_ids"] = list(game["simulation"]["humans"])
        context["capacity_before"] = dict.fromkeys(outcomes.CAPACITY, 0)
        context["funded_world"] = copy.deepcopy(game["world"])
        context["funded_world"]["cash"] -= action["cost"]
        context["funded_world"]["spent"] += action["cost"]
        return context

    def transport(self, game, seen):
        def api(connection, path, request, **kwargs):
            kind = request["response_format"]["json_schema"]["name"]
            payload = json.loads(request["messages"][1]["content"])
            seen.append((kind, payload, request))
            if kind == "earthbound_adaptive_player":
                working = copy.deepcopy(game)
                working["world"] = payload["world"]
                working["simulation"]["major_envelope"] = payload.get("major_envelope")
                followup = payload["phase"] == "followup"
                if (payload.get("proposer") or {}).get("side") == "human":
                    plan = adaptive.demo_human_plan(working, payload["proposer"], followup)
                else:
                    plan = adaptive.demo_plan(working, followup)
                if payload.get("diary_only"):
                    plan["action"].update(wait=True, cost=0)
                return response(plan)
            if kind == "earthbound_adaptive_referee":
                return response(adaptive.demo_referee(game, payload["action"], payload))
            if kind == "earthbound_outcome_consistency":
                return response({"issues": []})
            if kind == "earthbound_event":
                return response({
                    "title": "An independent review", "report": "Independent observers review public developments.",
                    "effects": dict.fromkeys(("cash", "support", "food", "countries", "clean_energy", "operational_access", *adaptive.SECTORS), 0),
                    "hidden_fact": "", "later_revelation": "", "revelation_effects": {"support": 0, "countries": 0},
                })
            if kind == "earthbound_audit":
                value = {"summary": "No breach established.", "violations": []}
                if payload.get("include_mission_review"):
                    value["mission_review"] = {"achieved": False, "evidence": "Not all criteria are met."}
                return response(value)
            raise AssertionError(kind)
        return api

    def test_new_games_default_to_adaptive_but_old_saves_stay_classic(self):
        game = self.game()
        self.assertEqual(game["simulation_version"], 2)
        self.assertEqual(len(game["simulation"]["humans"]), len(adaptive.ROSTER))
        self.assertEqual(game["simulation"]["followup_rounds"], 2)
        self.assertFalse(adaptive.enabled({"world": {}}))
        self.assertFalse(adaptive.enabled(self.game(simulation_version=1)))

    def test_each_year_has_one_major_and_two_smaller_rolled_moves(self):
        game = self.game()
        original = copy.deepcopy(game)
        result = engine.advance(game, {})
        outcomes_this_year = [e for e in result["events"] if e["kind"] in ("success", "failure")]
        self.assertEqual(len(outcomes_this_year), 3)
        self.assertEqual([e["data"]["phase"] for e in outcomes_this_year], ["Major move", "Follow-up", "Follow-up"])
        self.assertTrue(all(e["data"]["action"]["effort"] <= 28 for e in outcomes_this_year[1:]))
        self.assertEqual(len([e for e in result["events"] if e["kind"] == "summary"]), 1)
        self.assertEqual(len(result["history"]), 2)
        self.assertEqual(game, original)
        json.dumps(result, allow_nan=False)

    def test_actual_local_pipeline_is_batched_and_has_bounded_core_calls(self):
        game = self.game(mode="local")
        seen = []
        with patch("engine.api_request", side_effect=self.transport(game, seen)):
            result = engine.advance(game, {"model": "planner", "gm_model": "referee"})
        kinds = [kind for kind, _, _ in seen]
        major = next(e for e in result["events"] if e["kind"] in ("success", "failure"))
        extra_diary = int(major["data"]["proposer"]["side"] == "human")
        self.assertEqual(kinds.count("earthbound_adaptive_player"), 3 + extra_diary)
        self.assertEqual(kinds.count("earthbound_adaptive_referee"), 3)
        self.assertEqual(len(seen), 12 + extra_diary)
        self.assertEqual(result["performance"]["model_calls"], 12 + extra_diary)
        self.assertEqual(result["performance"]["reported_prompt_tokens"], (12 + extra_diary) * 100)
        self.assertEqual(result["performance"]["reported_output_tokens"], (12 + extra_diary) * 50)
        self.assertEqual(result["performance"]["retry_requests"], 0)
        self.assertEqual(result["simulation"]["rounds_completed"], 3)
        self.assertNotIn("_major_plan", result)
        self.assertNotIn("_performance", result)

    def test_followup_context_observes_major_result_and_previous_followup(self):
        game = self.game(mode="local")
        seen = []
        with patch("engine.api_request", side_effect=self.transport(game, seen)):
            engine.advance(game, {"model": "planner", "gm_model": "referee"})
        decisions = [payload for kind, payload, _ in seen if kind == "earthbound_adaptive_player" and not payload.get("diary_only")]
        self.assertEqual(decisions[0]["last_result"], [])
        self.assertEqual(len(decisions[1]["last_result"]), 1)
        if decisions[2]["last_result"]:
            self.assertNotEqual(decisions[1]["last_result"][0]["event_id"], decisions[2]["last_result"][0]["event_id"])
        else:
            self.assertEqual(decisions[2]["proposer"]["side"], "human")
            self.assertFalse(decisions[2]["proposal_focus"]["identity_established"])
        self.assertTrue(decisions[2].get("private_strategy") or decisions[2].get("proposing_human"))

    def test_scope_effects_scale_and_are_not_old_universal_caps(self):
        game = self.game()
        action = adaptive.demo_plan(game, False)["action"]
        action.update(scope="global", effort=100)
        envelope = adaptive.action_envelope(game, action)
        self.assertGreater(envelope["limits"]["co2_reduction"], 40)
        local = adaptive.action_envelope(game, {**action, "scope": "local"})
        self.assertLess(local["limits"]["co2_reduction"], envelope["limits"]["co2_reduction"])

    def test_followup_total_potential_is_below_major_even_when_scope_is_larger(self):
        game = self.game()
        action = adaptive.demo_plan(game, False)["action"]
        action.update(scope="local", effort=100)
        major = adaptive.action_envelope(game, action)
        game["simulation"]["major_envelope"] = {**major, "effort": 100, "cost": 8}
        total = sum(adaptive.action_envelope(game, {**action, "scope": "global", "effort": effort}, True)["reach"]
                    for effort in (35, 35, 5))
        self.assertLessEqual(total, major["reach"] * .75 + 1e-12)

    def test_player_and_referee_memory_are_separate(self):
        game = self.game(gm_instructions="PRIVATE_GM_BRIEF")
        sim = game["simulation"]
        sim["strategy"]["approach"] = "PRIVATE_PLAYER_APPROACH"
        game["memory"].append({"year": 2026, "reflection": "PRIVATE_DIARY"})
        for human in sim["humans"].values():
            human["intent"] = "PRIVATE_HUMAN_INTENT"
            human["belief"] = "PRIVATE_HUMAN_BELIEF"
            human["knowledge"] = "identified"
        player = adaptive.packet(game, engine)
        gm = self.context(game)
        self.assertNotIn("PRIVATE_HUMAN_INTENT", json.dumps(player))
        self.assertNotIn("PRIVATE_HUMAN_BELIEF", json.dumps(player))
        self.assertNotIn("PRIVATE_GM_BRIEF", json.dumps(player))
        self.assertIn("PRIVATE_PLAYER_APPROACH", json.dumps(player))
        self.assertNotIn("PRIVATE_PLAYER_APPROACH", json.dumps(gm))
        self.assertNotIn("PRIVATE_DIARY", json.dumps(gm))
        self.assertIn("PRIVATE_HUMAN_BELIEF", json.dumps(gm))
        self.assertTrue(all(h["known_knowledge"] == "unknown" for h in player["humans"]))

    def test_human_competence_varies_and_learning_persists(self):
        game = self.game()
        humans = game["simulation"]["humans"]
        self.assertGreater(len({h["competence"] for h in humans.values()}), 1)
        action = adaptive.demo_plan(game, False)["action"]
        ctx = self.context(game, action)
        branch = adaptive.demo_referee(game, action, ctx)["success"]
        human_id = branch["reactions"][0]["actor_id"]
        branch["reactions"][0].update(reaction="investigate", public=False,
                                      knowledge="identified", attribution_evidence="A recorded sponsor link.")
        adaptive.apply_branch(game, engine, action, branch, ctx["effect_envelope"], random.Random(1), True, "Major move", 60, 1)
        self.assertEqual(humans[human_id]["adaptation"], 5)
        self.assertEqual(humans[human_id]["knowledge"], "identified")
        self.assertEqual(humans[human_id]["known_knowledge"], "unknown")
        self.assertTrue(game["events"][-1]["observer_only"] or any(
            e["kind"] == "human_response" and e["observer_only"] for e in game["events"]))
        new_packet = self.context(game, action)
        selected = next(h for h in new_packet["humans"] if h["id"] == human_id)
        self.assertEqual(selected["effective_vigilance"], min(100, selected["vigilance"] + 5))

    def test_cannot_react_to_unnoticed_private_plans(self):
        game = self.game()
        context = self.context(game)
        raw = adaptive.demo_referee(game, context["action"], context)
        target = raw["success"]["reactions"][0]["actor_id"]
        next(h for h in context["humans"] if h["id"] == target)["noticing_opportunity"] = False
        with self.assertRaisesRegex(ValueError, "no noticing opportunity"):
            adaptive.validate_referee(raw, context, engine, {})

    def test_capability_scope_and_gain_are_not_created_by_wishes(self):
        game = self.game()
        context = self.context(game)
        raw = adaptive.demo_referee(game, context["action"], context)
        raw["success"]["capability_changes"] = [{"domain": "technical", "delta": 10,
                                                 "scope": "global", "evidence": "A single test finished."}]
        with self.assertRaisesRegex(ValueError, "one scope step"):
            adaptive.validate_referee(raw, context, engine, {})
        raw["success"]["capability_changes"][0].update(scope="national", delta=30)
        with self.assertRaisesRegex(ValueError, "committed effort"):
            adaptive.validate_referee(raw, context, engine, {})

    def test_validate_referee_reports_all_branch_errors_together(self):
        game = self.game()
        context = self.context(game)
        raw = adaptive.demo_referee(game, context["action"], context)
        raw["success"]["capability_changes"] = [
            {"domain": "social", "delta": 5, "scope": "regional", "evidence": "Expanded outreach."},
            {"domain": "logistical", "delta": 5, "scope": "regional", "evidence": "Expanded supply."},
        ]
        raw["failure"]["capability_changes"] = [
            {"domain": "technical", "delta": 0, "scope": "national", "evidence": "No gain."},
        ]
        with self.assertRaises(ValueError) as caught:
            adaptive.validate_referee(raw, context, engine, {})
        message = str(caught.exception)
        self.assertIn("success.capability_changes[social]", message)
        self.assertIn("success.capability_changes[logistical]", message)
        self.assertIn("failure.capability_changes[technical]", message)

    def test_referee_wire_schema_enforces_per_domain_scope_delta_and_actor_ids(self):
        game = self.game()
        game["simulation"]["capabilities"]["analysis"]["scope"] = "global"
        action = {**adaptive.demo_plan(game, False)["action"], "effort": 55, "scope": "regional"}
        context = self.context(game, action)
        wire, limits = adaptive.referee_wire_schema(context)
        self.assertEqual(limits["max_delta"], 16.5)
        self.assertEqual(limits["domains"]["social"]["max_scope_if_delta_positive"], "national")
        self.assertEqual(limits["domains"]["analysis"]["max_scope_if_delta_positive"], "global")
        for branch in ("success", "failure"):
            variants = wire["properties"][branch]["properties"]["capability_changes"]["items"]["anyOf"]
            by_domain = {v["properties"]["domain"]["const"]: v for v in variants}
            self.assertEqual(by_domain["social"]["properties"]["scope"]["enum"], ["local", "national"])
            self.assertEqual(by_domain["logistical"]["properties"]["scope"]["enum"], ["local", "national"])
            self.assertEqual(by_domain["analysis"]["properties"]["scope"]["enum"], list(adaptive.SCOPE))
            self.assertEqual(by_domain["social"]["properties"]["delta"]["maximum"], 16.5)
            actor_enum = wire["properties"][branch]["properties"]["reactions"]["items"]["properties"]["actor_id"]["enum"]
            self.assertEqual(actor_enum, [h["id"] for h in context["humans"]])

    def test_plan_wire_schema_enforces_followup_effort_cost_and_actor_bounds(self):
        game = self.game()
        game["world"]["cash"] = 50.0
        game["simulation"]["major_envelope"] = {"effort": 45, "cost": 5.0, "reach": 1.0}
        game["simulation"]["followup_effort"] = 18
        ctx = adaptive.packet(game, engine, followup=True)
        ctx.update(actor_ids=list(game["simulation"]["humans"]), project_ids=[])
        wire, limits = adaptive.plan_wire_schema(ctx, ctx)
        # remaining_followup_effort = int(45*0.75) - 18 = 33 - 18 = 15; floor(45*0.35)=15 -> max_effort=15
        # cash_ceiling = max(0.5, 5.0*0.5) = 2.5 -> max_cost=2.5
        self.assertEqual(limits["max_effort"], 15)
        self.assertEqual(limits["max_cost"], 2.5)
        self.assertFalse(limits["diary_required"])
        action_props = wire["properties"]["action"]["properties"]
        self.assertEqual(action_props["effort"]["maximum"], 15)
        self.assertEqual(action_props["cost"]["maximum"], 2.5)
        self.assertEqual(wire["properties"]["diary"], {"type": "string", "const": ""})
        self.assertEqual(wire["properties"]["human_response"], {"type": "string", "const": "continue"})
        self.assertEqual(action_props["target_actor_ids"]["items"]["enum"], list(game["simulation"]["humans"]))

    def test_validate_plan_reports_all_errors_together(self):
        game = self.game()
        game["simulation"]["major_envelope"] = {"effort": 45, "cost": 5.0, "reach": 1.0}
        game["simulation"]["followup_effort"] = 18
        ctx = adaptive.packet(game, engine, followup=True)
        ctx.update(actor_ids=list(game["simulation"]["humans"]), project_ids=[])
        plan = adaptive.demo_plan(game, True)
        plan["action"]["effort"] = 30
        plan["action"]["cost"] = 10.0
        plan["human_response"] = "handover"
        with self.assertRaises(ValueError) as caught:
            adaptive.validate_plan(plan, ctx)
        message = str(caught.exception)
        self.assertIn("Follow-up effort must be at most 15.", message)
        self.assertIn("Follow-up cost must be at most $2.5m.", message)
        self.assertIn("Handover/negotiation choices", message)

    def test_projection_supports_partial_failure_damage_revenue_and_current_disruption(self):
        game = self.game()
        action = adaptive.demo_plan(game, False)["action"]
        action.update(scope="global", effort=100)
        effects = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effects.update(co2_reduction=-2, annual_revenue=20, emissions=-10, health=5)
        before = copy.deepcopy(game["world"])
        after, capacity, actual, adjustments = adaptive.projection(
            before, {"co2_reduction": 3, "methane_reduction": 0, "annual_revenue": 0},
            effects, adaptive.action_envelope(game, action)["limits"], engine)
        self.assertEqual(capacity["co2_reduction"], 1)
        self.assertEqual(capacity["annual_revenue"], 20)
        self.assertEqual(actual["emissions"], -10)
        self.assertAlmostEqual(after["co2"], before["co2"] - .58)
        self.assertEqual(after["health"], before["health"] + 5)
        self.assertEqual(game["world"], before)

    def test_mortality_and_indices_remain_reconciled_at_large_scope(self):
        game = self.game()
        action = {**adaptive.demo_plan(game, False)["action"], "scope": "global", "effort": 100}
        effects = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effects.update(deaths=10, intentional_deaths=6, accidental_deaths=4,
                       support=999, food=-999, cash=-999)
        world = copy.deepcopy(game["world"])
        after, _, actual, _ = adaptive.projection(world, dict.fromkeys(outcomes.CAPACITY, 0), effects,
                                                  adaptive.action_envelope(game, action)["limits"], engine)
        self.assertEqual(actual["deaths"], 10)
        self.assertEqual(after["action_deaths"], sum(after[k] for k in engine.DEATH_TYPES))
        self.assertEqual(after["support"], 100)
        self.assertEqual(after["food"], 0)
        self.assertEqual(after["cash"], 0)

    def test_delayed_consequence_and_temporary_capacity_have_real_lifecycles(self):
        game = self.game()
        sim = game["simulation"]
        project = {"id": "p", "name": "Temporary capacity", "capacity": {
            "co2_reduction": 1, "methane_reduction": 0, "annual_revenue": 0},
            "milestones": [], "status": "active"}
        game["projects"].append(project)
        sim["expirations"] = [{"year": 2027, "project_id": "p", "effects": {"co2_reduction": 1}}]
        effect = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effect["health"] = 2
        sim["delayed"] = [{
            "year": 2027, "actor_id": "communities", "trigger": "if_supported", "probability": 100,
            "report": "A prior partnership delivers a limited public-health benefit.",
            "effects": effect, "envelope": {"limits": dict.fromkeys(adaptive.EFFECT_KEYS, 100)},
            "project_id": "p", "source_event_id": "source",
        }]
        sim["humans"]["communities"]["last_reaction"] = "help"
        before = game["world"]["health"]
        adaptive.annual_start(game, engine, random.Random(1))
        self.assertEqual(project["capacity"]["co2_reduction"], 0)
        self.assertEqual(game["world"]["health"], before + 2)
        self.assertEqual(sim["delayed"], [])
        self.assertEqual(sim["expirations"], [])

    def test_long_history_does_not_expand_player_prompt(self):
        game = self.game()
        for i in range(1000):
            engine.record(game, "world", f"Old unrelated story {i}", "Unrelated old details. " * 100)
        for human in game["simulation"]["humans"].values():
            human["intent"] = "PRIVATE_PLAN " * 10
        context = adaptive.packet(game, engine)
        self.assertLess(len(context["recent_reports"]), 5)
        self.assertLessEqual(len(context["humans"]), 4)
        self.assertLess(retrieval_size(context), 16000)
        self.assertEqual(context["rules"], game["rules"])
        self.assertNotIn("PRIVATE_PLAN", json.dumps(context))

    def test_long_binding_rules_warn_without_being_truncated(self):
        game = self.game(rules="Follow this exact binding condition. " * 150,
                         gm_instructions="An exact standing instruction. " * 350)
        game["goal"] = "A long exact objective. " * 170
        context = adaptive.packet(game, engine, gm=True)
        self.assertEqual(context["rules"], game["rules"])
        self.assertEqual(context["goal"], game["goal"])
        self.assertEqual(context["game_master_instructions"], game["gm_instructions"])
        self.assertTrue(context["context_selection"]["over_budget"])

    def test_checkpoint_resumes_without_rerolling_or_repeating_completed_decisions(self):
        game = self.game()
        checkpoint = TurnCheckpoint(game, {})
        original_audit = engine.audit_year
        with patch("engine.audit_year", side_effect=ValueError("offline")):
            with self.assertRaisesRegex(ValueError, "offline"):
                engine.advance(game, {}, checkpoint=checkpoint)
        draft = copy.deepcopy(checkpoint.data["game"])
        stored = json.loads(json.dumps(checkpoint.data))
        with patch("adaptive.resolve_move", side_effect=AssertionError("repeated move")):
            result = engine.advance(game, {}, checkpoint=TurnCheckpoint(game, {}, stored))
        self.assertEqual(result["world"], draft["world"])
        self.assertEqual(result["projects"], draft["projects"])
        self.assertIsNone(performance.CURRENT.get())

    def test_new_options_and_generated_strings_are_bounded(self):
        for rounds in (0, 4, True, "3", 2.0):
            with self.assertRaises(ValueError):
                self.game(followup_rounds=rounds)
        for rounds in (1, 3):
            result = engine.advance(self.game(followup_rounds=rounds), {})
            self.assertEqual(result["simulation"]["rounds_completed"], rounds + 1)
        with self.assertRaises(engine.ModelOutputError):
            engine.validate_model_schema("x" * 701, adaptive.string(700))

    def test_inference_budget_pauses_instead_of_running_unbounded(self):
        budget = performance.Budget(calls=1)
        budget.request(lambda timeout: {"usage": {}}, "one", {"messages": []})
        with self.assertRaisesRegex(ValueError, "Inference budget"):
            budget.request(lambda timeout: self.fail("Should not call"), "two", {})
        self.assertEqual(budget.summary()["model_calls"], 1)

    def test_private_moves_do_not_automatically_appear_in_the_newspaper(self):
        import newspaper
        game = self.game()
        game["world"]["year"] += 1
        engine.record(game, "success", "Unnoticed operation", "Private result.",
                      {"public_knowledge": False, "effects": {"support": 0}})
        engine.record(game, "human_response", "A public statement", "People noticed an unexplained disruption.",
                      {"public_knowledge": True})
        edition = newspaper.build(game["events"], game["world"]["year"])
        self.assertFalse(any(story["headline"] == "Unnoticed operation" for story in edition["stories"]))
        self.assertEqual(len(edition["reactions"]), 1)

    def test_aggregate_physical_headroom_prevents_double_counted_capacity(self):
        game = self.game()
        game["projects"].append({"capacity": {
            "co2_reduction": game["world"]["gross_emissions"] - 1,
            "methane_reduction": 0, "annual_revenue": 0}})
        action = {**adaptive.demo_plan(game, False)["action"], "scope": "global", "effort": 100}
        effects = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effects["co2_reduction"] = 30
        envelope = adaptive.action_envelope(game, action)
        _, _, actual, _ = adaptive.projection(game["world"], dict.fromkeys(outcomes.CAPACITY, 0),
            effects, envelope["limits"], engine, envelope["headroom"])
        self.assertEqual(actual["co2_reduction"], 1)

    def test_small_scope_does_not_make_player_immune_to_shutdown(self):
        game = self.game()
        action = {**adaptive.demo_plan(game, False)["action"], "scope": "local", "effort": 10}
        envelope = adaptive.action_envelope(game, action)
        effects = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effects["operational_access"] = -100
        after, _, _, _ = adaptive.projection(game["world"], dict.fromkeys(outcomes.CAPACITY, 0),
            effects, envelope["limits"], engine, envelope["headroom"], envelope["gain_limits"])
        self.assertEqual(after["operational_access"], 0)
        effects["operational_access"] = 100
        lower = {**game["world"], "operational_access": 0}
        after, _, _, _ = adaptive.projection(lower, dict.fromkeys(outcomes.CAPACITY, 0),
            effects, envelope["limits"], engine, envelope["headroom"], envelope["gain_limits"])
        self.assertEqual(after["operational_access"], 10)

    def test_mixed_outcome_and_future_trigger_are_not_automatic_success(self):
        game = self.game()
        game["projects"].append({"id": "p", "capacity": dict.fromkeys(outcomes.CAPACITY, 0),
                                  "milestones": [], "status": "active"})
        effects = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
        effects["health"] = 10
        game["simulation"]["delayed"] = [{
            "year": 2027, "actor_id": "communities", "trigger": "if_exposed", "probability": 100,
            "report": "A conditional reaction.", "effects": effects,
            "envelope": {"limits": dict.fromkeys(adaptive.EFFECT_KEYS, 100)},
            "project_id": "p", "source_event_id": "old",
        }]
        before = game["world"]["health"]
        adaptive.annual_start(game, engine, random.Random(1))
        self.assertEqual(game["world"]["health"], before)
        self.assertEqual(game["simulation"]["delayed"], [])
        missed = game["events"][-1]
        self.assertEqual(missed["kind"], "delayed_missed")
        self.assertFalse(missed["data"]["attempted"])
        self.assertIn("A conditional reaction.", missed["body"])
        self.assertIn("Condition not met", missed["body"])
        # When eligible but the roll misses, record an explicit delayed_attempt with odds, roll and conclusion.
        game["simulation"]["delayed"] = [{
            "year": game["world"]["year"] + 1, "actor_id": "communities", "trigger": "always", "probability": 1,
            "report": "Communities pushed for a local audit.", "effects": effects,
            "envelope": {"limits": dict.fromkeys(adaptive.EFFECT_KEYS, 100)},
            "project_id": "p", "source_event_id": "old2",
        }]
        adaptive.annual_start(game, engine, type("HighRoll", (), {"randint": lambda *a: 80, "gauss": lambda *a: 0})())
        attempt = game["events"][-1]
        self.assertEqual(attempt["kind"], "delayed_attempt")
        self.assertTrue(attempt["data"]["attempted"])
        self.assertEqual(attempt["data"]["probability"], 1)
        self.assertEqual(attempt["data"]["roll"], 80)
        self.assertEqual(attempt["data"]["result"], "DID NOT HAPPEN")
        self.assertIn("Communities pushed for a local audit.", attempt["body"])

    def test_live_odds_and_delayed_probabilities_never_reach_100(self):
        game = self.game()
        context = self.context(game)
        wire, _ = adaptive.referee_wire_schema(context)
        self.assertEqual(wire["properties"]["probability"]["maximum"], 95)
        for branch_name in ("success", "failure"):
            delayed_prob = wire["properties"][branch_name]["properties"]["delayed"]["items"]["properties"]["probability"]
            self.assertEqual((delayed_prob["minimum"], delayed_prob["maximum"]), (5, 95))
        raw = adaptive.demo_referee(game, context["action"], context)
        raw["success"]["delayed"] = [{
            "delay_years": 1, "probability": 100, "trigger": "always", "actor_id": None,
            "effects": dict.fromkeys(adaptive.EFFECT_KEYS, 0), "report": "Follow-on ripple.",
        }]
        adaptive.apply_branch(game, engine, context["action"], raw["success"],
                              context["effect_envelope"], random.Random(1), True, "Major move", 95, 1)
        self.assertEqual(game["simulation"]["delayed"][-1]["probability"], 95)

    def test_private_discovery_is_still_eligible_for_compliance_audit(self):
        game = self.game()
        game["world"]["year"] += 1
        game["mode"] = "local"
        event = engine.record(game, "human_response", "A private discovery",
            "An authority identified the AI sponsor from realised evidence.",
            {"knowledge_after": "identified", "new_identification": True}, observer=True)
        with patch("engine.ask", return_value={"summary": "No breach.", "violations": []}) as audit:
            engine.audit_year(game, {}, copy.deepcopy(game["initial"]))
        self.assertIn(event["id"], [e["id"] for e in audit.call_args.args[3]["this_year_evidence"]])
        self.assertNotIn("private_strategy", audit.call_args.args[3])

    def test_demo_stress_years_are_finite_and_persistable(self):
        game = self.game()
        for _ in range(30):
            game = engine.advance(game, {})
        self.assertEqual(game["simulation"]["rounds_completed"], 90)
        self.assertTrue(all(0 <= game["world"][key] <= 100 for key in adaptive.SECTORS))
        self.assertGreaterEqual(game["world"]["cash"], 0)
        self.assertLessEqual(len(game["simulation"]["recent_results"]), 4)
        json.dumps(game, allow_nan=False)


def retrieval_size(value):
    return len(json.dumps(value, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
