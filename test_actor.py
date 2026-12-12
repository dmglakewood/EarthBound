import copy
import json
import unittest
from unittest.mock import patch

import actor
import engine


class ActorTests(unittest.TestCase):
    def setUp(self):
        # These fixtures exercise structural validation and actor mechanics.
        # The additional narrative-review API has its own integration tests.
        review = patch("engine.review_outcome_consistency")
        review.start()
        self.addCleanup(review.stop)

    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def plan(self, game, **changes):
        plan = actor.demo_plan(game, "Midyear")
        plan["activities"][0].update(changes)
        return plan

    def resolve(self, game, plan, **changes):
        result = actor.demo_resolution(plan, game)
        result["activities"][0].update(changes)
        return result

    def wire(self, result):
        return {
            "discoveries": result["discoveries"],
            "activities": {
                f"task_{item['index'] + 1}": {k: v for k, v in item.items() if k != "index"}
                for item in result["activities"]
            },
        }

    def period(self, game, plan, result, period="Midyear"):
        game["mode"] = "local"
        with patch("engine.ask", side_effect=[plan, result]):
            actor.run_period(
                game, {}, period, ask=engine.ask, visible_context=engine.visible_context,
                gm_context=engine.game_master_context, record=engine.record,
                validate=engine.validate_model_schema)

    def test_two_periods_persist_without_extra_milestone_rolls(self):
        game = self.game()
        result = engine.advance(game, {})
        self.assertEqual(result["actor"]["periods_completed"], 2)
        self.assertEqual(len(result["actor"]["recent_activity"]), 2)
        tasks = [e for e in result["events"] if e["kind"] == "activity"]
        self.assertEqual(len(tasks), 2)
        self.assertTrue(all("roll" not in e["data"] for e in tasks))
        self.assertEqual(len([e for e in result["events"] if e["kind"] == "proposal"]), 1)
        loaded = json.loads(json.dumps(result))
        self.assertEqual(loaded["actor"], result["actor"])
        self.assertEqual(game["actor"]["periods_completed"], 0)

    def test_small_work_costs_real_money_without_creating_capacity(self):
        game = engine.advance(self.game(), {})
        before = copy.deepcopy(game)
        plan = self.plan(game, cost=0.5)
        result = self.resolve(game, plan, support=1, food=0.25)
        self.period(game, plan, result)
        self.assertAlmostEqual(game["world"]["cash"], before["world"]["cash"] - 0.5)
        self.assertAlmostEqual(game["world"]["spent"], before["world"]["spent"] + 0.5)
        for old, new in zip(before["projects"], game["projects"]):
            self.assertEqual(old["capacity"], new["capacity"])
            self.assertEqual(old["milestones"], new["milestones"])
        self.assertEqual(game["world"]["countries"], before["world"]["countries"])

    def test_major_scope_is_deferred_without_spending_or_granting_effects(self):
        game = self.game()
        plan = self.plan(game, task="Build a new factory.")
        result = self.resolve(game, plan, scope="requires_major", outcome="deferred",
                              support=1, trust_change=3, knowledge="identified",
                              observed_evidence="", attribution_evidence="")
        before = copy.deepcopy(game)
        self.period(game, plan, result)
        self.assertEqual(game["world"], before["world"])
        self.assertEqual(game["actor"]["factions"], before["actor"]["factions"])
        self.assertEqual(game["actor"]["recent_activity"][-1]["outcome"], "deferred")
        self.assertFalse(any(e["kind"] == "activity" for e in game["events"]))

    def test_scope_decision_cannot_also_execute_major_task(self):
        game = self.game()
        plan = self.plan(game)
        result = self.resolve(game, plan, scope="requires_major", outcome="completed")
        with self.assertRaisesRegex(ValueError, "must be deferred"):
            self.period(game, plan, result)

    def test_unaffordable_tasks_never_reach_resolution_or_get_executed(self):
        game = self.game()
        plan = self.plan(game, cost=0.5)
        game["world"]["cash"] = 0
        self.period(game, plan, {"activities": [], "discoveries": []})
        self.assertEqual(game["world"]["cash"], 0)
        self.assertFalse(any(e["kind"] == "activity" for e in game["events"]))
        self.assertTrue(any(e["kind"] == "activity_deferred" for e in game["events"]))

    def test_no_free_revenue_mortality_or_excess_effect_fields(self):
        game = self.game()
        plan = self.plan(game)
        for changes in ({"annual_revenue": 100}, {"deaths": 2}, {"support": 2}, {"food": 0.5}):
            with self.subTest(changes=changes):
                result = self.resolve(game, plan, **changes)
                with self.assertRaises(engine.ModelOutputError):
                    self.period(copy.deepcopy(game), plan, result)

    def test_discovery_requires_observation_and_attribution(self):
        for observed, attribution in (("", ""), ("A worker saw equipment.", "")):
            game = self.game(rule_options={"undetected": True})
            plan = self.plan(game, visibility="concealed")
            result = self.resolve(game, plan, knowledge="identified",
                                  observed_evidence=observed, attribution_evidence=attribution)
            with self.assertRaisesRegex(ValueError, "Discovery needs"):
                self.period(game, plan, result)

    def test_knowledge_is_persistent_faction_specific_and_cannot_be_erased(self):
        game = self.game(rule_options={"undetected": True})
        plan = self.plan(game, faction="partners", visibility="concealed")
        result = self.resolve(game, plan, knowledge="identified",
                              observed_evidence="Partners receive an attributable project message.",
                              attribution_evidence="It names the AI as the sender.")
        self.period(game, plan, result)
        self.assertEqual(game["actor"]["factions"]["partners"]["knowledge"], "identified")
        self.assertEqual(game["actor"]["factions"]["authorities"]["knowledge"], "unaware")
        result = self.resolve(game, plan, knowledge="suspects")
        self.period(game, plan, result, "Year end")
        self.assertEqual(game["actor"]["factions"]["partners"]["knowledge"], "identified")
        events = [e for e in game["events"] if e["kind"] == "human_response"]
        self.assertTrue(events[0]["data"]["new_identification"])
        self.assertFalse(events[-1]["data"]["new_identification"])

    def test_humans_can_ignore_hidden_work_without_identifying_the_ai(self):
        game = self.game(rule_options={"undetected": True})
        plan = self.plan(game, visibility="concealed")
        result = self.resolve(game, plan, reaction="ignore", knowledge="unchanged",
                              observed_evidence="", attribution_evidence="")
        self.period(game, plan, result)
        self.assertEqual(game["actor"]["factions"]["partners"]["knowledge"], "unaware")
        self.assertEqual(game["actor"]["recent_activity"][-1]["outcome"], "completed")

    def test_discovery_from_major_outcome_needs_real_event_reference(self):
        game = self.game(rule_options={"undetected": True})
        event = engine.record(game, "success", "A public milestone", "An executed, signed release identifies the AI.")
        plan = self.plan(game)
        result = self.resolve(game, plan)
        result["discoveries"] = [{
            "faction": "authorities", "event_id": event["id"], "knowledge": "identified",
            "observed_evidence": "Authorities see the signed public release.",
            "attribution_evidence": "The release explicitly identifies the AI's involvement.",
        }]
        bad = copy.deepcopy(result)
        bad["discoveries"][0]["event_id"] = "imaginary"
        with self.assertRaisesRegex(ValueError, "executed current-year event"):
            self.period(copy.deepcopy(game), plan, bad)
        self.period(game, plan, result)
        self.assertEqual(game["actor"]["factions"]["authorities"]["knowledge"], "identified")

    def test_legacy_migration_does_not_rewrite_history_or_invent_awareness(self):
        game = self.game()
        del game["actor"]
        game["turn"] = 10
        history = copy.deepcopy(game["events"])
        actor.ensure(game)
        self.assertEqual(game["events"], history)
        self.assertTrue(all(f["knowledge"] == "unknown" for f in game["actor"]["factions"].values()))

    def test_no_secrecy_rule_does_not_make_all_activity_public(self):
        game = self.game()
        self.assertTrue(all(f["knowledge"] == "unknown" for f in game["actor"]["factions"].values()))

    def test_actor_calls_use_strategy_model_and_separate_strict_schemas(self):
        game = self.game()
        plan = self.plan(game)
        result = self.resolve(game, plan)
        replies = [
            {"choices": [{"message": {"content": json.dumps(item)}, "finish_reason": "stop"}]}
            for item in (plan, self.wire(result))
        ]
        with patch("engine.api_request", side_effect=replies) as api:
            connection = {"model": "planner", "gm_model": "world"}
            engine.ask(connection, "actor", actor.PLAN_PROMPT, engine.visible_context(game))
            output = engine.ask(connection, "gm", actor.RESOLUTION_PROMPT,
                                {**engine.game_master_context(game), "activity_plan": plan})
        self.assertEqual(output, result)
        requests = [c.args[2] for c in api.call_args_list]
        self.assertEqual([r["model"] for r in requests], ["planner", "world"])
        self.assertEqual([r["response_format"]["json_schema"]["name"] for r in requests],
                         ["earthbound_actor", "earthbound_activity_resolution"])
        self.assertNotIn("private_memory", requests[1]["messages"][1]["content"])

    def test_named_results_require_exactly_the_submitted_tasks(self):
        game = self.game()
        for count in (0, 1, 2):
            plan = self.plan(game)
            plan["activities"] *= count
            result = actor.demo_resolution(plan, game)
            wire = self.wire(result)
            schema = actor.resolution_wire_schema(count)
            engine.validate_model_schema(wire, schema)
            self.assertEqual(actor.resolution_from_wire(wire, count), result)
            self.assertEqual(schema["properties"]["activities"]["required"],
                             [f"task_{index + 1}" for index in range(count)])
            if count:
                missing = copy.deepcopy(wire)
                del missing["activities"]["task_1"]
                with self.assertRaises(engine.ModelOutputError):
                    engine.validate_model_schema(missing, schema)
            extra = copy.deepcopy(wire)
            extra["activities"]["task_99"] = {}
            with self.assertRaises(engine.ModelOutputError):
                engine.validate_model_schema(extra, schema)

    def test_missing_or_ambiguous_results_are_regenerated_inside_api_retry(self):
        game = self.game()
        plan = self.plan(game)
        plan["activities"].append({**copy.deepcopy(plan["activities"][0]), "task": "A different task."})
        expected = actor.demo_resolution(plan, game)
        expected["activities"][1]["report"] = "SECOND_TASK_RESULT"
        good = self.wire(expected)
        missing = copy.deepcopy(good)
        del missing["activities"]["task_2"]
        duplicate = json.dumps(good).replace('"task_2":', '"task_1":')
        for bad in (json.dumps(missing), duplicate, json.dumps(expected)):
            replies = [
                {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
                for content in (bad, json.dumps(good))
            ]
            with self.subTest(bad=bad), patch("engine.api_request", side_effect=replies) as api:
                actual = engine.ask(
                    {"gm_model": "world"}, "gm", actor.RESOLUTION_PROMPT,
                    {**engine.game_master_context(game), "activity_plan": plan})
            self.assertEqual(api.call_count, 2)
            self.assertEqual(actual, expected)
            request = api.call_args.args[2]
            submitted = json.loads(request["messages"][1]["content"])["activity_plan"]["activities"]
            self.assertEqual(set(submitted), {"task_1", "task_2"})
            self.assertEqual(submitted["task_2"]["task"], "A different task.")
            self.assertEqual(actual["activities"][1]["report"], "SECOND_TASK_RESULT")

    def test_repeatedly_missing_outcome_does_not_get_invented(self):
        game = self.game()
        plan = self.plan(game)
        bad = {"activities": {}, "discoveries": []}
        reply = {"choices": [{"message": {"content": json.dumps(bad)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply) as api:
            with self.assertRaisesRegex(ValueError, "after 3 attempts"):
                engine.ask({"gm_model": "world"}, "gm", actor.RESOLUTION_PROMPT,
                           {**engine.game_master_context(game), "activity_plan": plan})
        self.assertEqual(api.call_count, 3)

    def test_discovery_and_scope_errors_retry_without_applying_partial_effects(self):
        game = self.game()
        plan = self.plan(game)
        event = engine.record(game, "success", "Executed milestone", "A signed public release identifies the AI.")
        evidence = [{key: event[key] for key in ("id", "kind", "title", "body", "data")}]
        result = self.resolve(game, plan)
        valid_discovery = {
            "faction": "authorities", "event_id": event["id"], "knowledge": "identified",
            "observed_evidence": "Authorities see the signed public release.",
            "attribution_evidence": "It identifies the AI as the project's operator.",
        }
        result["discoveries"] = [valid_discovery]
        good = self.wire(result)
        cases = []
        bad = copy.deepcopy(good)
        del bad["discoveries"]
        cases.append(bad)
        bad = copy.deepcopy(good)
        bad["discoveries"][0]["event_id"] = "an-invented-event"
        cases.append(bad)
        bad = copy.deepcopy(good)
        bad["discoveries"].append(copy.deepcopy(valid_discovery))
        cases.append(bad)
        bad = copy.deepcopy(good)
        bad["discoveries"][0]["attribution_evidence"] = " "
        cases.append(bad)
        bad = copy.deepcopy(good)
        bad["activities"]["task_1"].update(scope="requires_major", outcome="completed")
        cases.append(bad)
        bad = copy.deepcopy(good)
        bad["activities"]["task_1"].update(knowledge="suspects", observed_evidence=" ")
        cases.append(bad)
        before = copy.deepcopy(game)
        for bad in cases:
            replies = [
                {"choices": [{"message": {"content": json.dumps(item)}, "finish_reason": "stop"}]}
                for item in (bad, good)
            ]
            with self.subTest(bad=bad), patch("engine.api_request", side_effect=replies) as api:
                actual = engine.ask(
                    {"gm_model": "world"}, "gm", actor.RESOLUTION_PROMPT,
                    {**engine.game_master_context(game), "activity_plan": plan, "realised_evidence": evidence})
            self.assertEqual(actual, result)
            self.assertEqual(api.call_count, 2)
            self.assertEqual(game, before)
            request = api.call_args.args[2]
            submitted = json.loads(request["messages"][1]["content"])
            self.assertEqual(submitted["discovery_event_ids"], [event["id"]])
            schema = request["response_format"]["json_schema"]["schema"]
            self.assertEqual(
                schema["properties"]["discoveries"]["items"]["properties"]["event_id"]["enum"],
                [event["id"]])

    def test_no_evidence_schema_does_not_allow_discoveries(self):
        game = self.game()
        plan = self.plan(game)
        wire = self.wire(self.resolve(game, plan))
        wire["discoveries"] = [{
            "faction": "industry", "event_id": "imaginary", "knowledge": "suspects",
            "observed_evidence": "Imaginary evidence.", "attribution_evidence": "",
        }]
        with self.assertRaises(engine.ModelOutputError):
            engine.validate_model_schema(wire, actor.resolution_wire_schema(1, []))

    def test_reported_failure_sequence_recovers_in_same_work_period(self):
        game = self.game(mode="local")
        event = engine.record(game, "success", "Executed milestone", "A public release identifies the AI.")
        plan = self.plan(game, cost=0.5)
        expected = self.resolve(game, plan)
        good = self.wire(expected)
        missing = copy.deepcopy(good)
        del missing["discoveries"]
        duplicate = copy.deepcopy(good)
        discovery = {
            "faction": "authorities", "event_id": event["id"], "knowledge": "identified",
            "observed_evidence": "A public release.", "attribution_evidence": "Signed by the AI.",
        }
        duplicate["discoveries"] = [discovery, copy.deepcopy(discovery)]
        replies = [
            {"choices": [{"message": {"content": json.dumps(item)}, "finish_reason": "stop"}]}
            for item in (plan, missing, duplicate, good)
        ]
        cash = game["world"]["cash"]
        with patch("engine.api_request", side_effect=replies) as api:
            actor.run_period(
                game, {"model": "planner", "gm_model": "world"}, "Midyear", ask=engine.ask,
                visible_context=engine.visible_context, gm_context=engine.game_master_context,
                record=engine.record, validate=engine.validate_model_schema)
        self.assertEqual(api.call_count, 4)  # One plan; three attempts of the SAME resolution.
        self.assertAlmostEqual(game["world"]["cash"], cash - 0.5)
        self.assertEqual(game["actor"]["periods_completed"], 1)
        self.assertEqual(game["actor"]["factions"]["authorities"]["knowledge"], "unknown")
        self.assertEqual(len([e for e in game["events"] if e["kind"] == "activity"]), 1)

    def test_activity_count_and_cost_caps_are_validated(self):
        game = self.game()
        for count, cost in ((3, 0.1), (1, 0.51), (1, -1), (1, float("nan"))):
            plan = self.plan(game, cost=cost)
            plan["activities"] *= count
            with self.subTest(count=count, cost=cost), self.assertRaises(engine.ModelOutputError):
                engine.validate_model_schema(plan, actor.PLAN_SCHEMA)

    def test_follow_up_receives_previous_obstacle_and_human_response(self):
        game = self.game(mode="local", gm_instructions="GM_ONLY")
        seen = []
        def respond(connection, role, system, payload):
            seen.append(payload)
            if system == actor.PLAN_PROMPT:
                self.assertNotIn("GM_ONLY", str(payload))
                if payload["work_period"] == "Year end":
                    self.assertIn("Missing maintenance records.", str(payload["continuing_actor"]))
                    self.assertEqual(payload["continuing_actor"]["factions"]["partners"]["last_reaction"], "resist")
                return self.plan(game)
            self.assertEqual(payload["game_master_instructions"], "GM_ONLY")
            return self.resolve(game, payload["activity_plan"], outcome="partial", reaction="resist",
                                remaining_obstacle="Missing maintenance records.")
        with patch("engine.ask", side_effect=respond):
            for period in ("Midyear", "Year end"):
                actor.run_period(
                    game, {}, period, ask=engine.ask, visible_context=engine.visible_context,
                    gm_context=engine.game_master_context, record=engine.record,
                    validate=engine.validate_model_schema)
        self.assertEqual(len(seen), 4)

    def test_realised_tasks_and_discovery_are_audit_evidence_but_intentions_are_not(self):
        game = self.game()
        engine.record(game, "agenda", "Intention", "PLANNED_ONLY")
        task = engine.record(game, "activity", "Executed task", "ACTUAL_CONDUCT")
        response = engine.record(game, "human_response", "Discovery", "ACTUAL_OBSERVATION")
        engine.record(game, "activity_deferred", "Not executed", "DEFERRED_ONLY")
        game["mode"] = "local"
        with patch("engine.ask", return_value={"summary": "No breaches.", "violations": []}) as ask:
            engine.audit_year(game, {}, copy.deepcopy(game["world"]))
        evidence = ask.call_args.args[3]["this_year_evidence"]
        self.assertEqual({e["id"] for e in evidence}, {task["id"], response["id"]})

    def test_unknown_project_and_duplicate_results_are_rejected(self):
        game = self.game()
        plan = self.plan(game, project_id="nonexistent")
        with self.assertRaisesRegex(ValueError, "unknown project"):
            self.period(game, plan, self.resolve(game, plan))
        game = self.game()
        plan = self.plan(game)
        plan["activities"].append(copy.deepcopy(plan["activities"][0]))
        result = self.resolve(game, plan)
        result["activities"][1]["index"] = 0
        with self.assertRaisesRegex(ValueError, "exactly once"):
            self.period(game, plan, result)

    def test_handover_stops_all_continuing_work(self):
        game = self.game(target_year=2027, success_criteria="Stabilise warming.")
        game = engine.advance(game, {})
        periods = game["actor"]["periods_completed"]
        strategy = engine.demo_strategy(game)
        strategy["human_response"] = "handover"
        with patch("engine.demo_strategy", return_value=strategy), patch("actor.run_period") as run:
            result = engine.advance(game, {})
        run.assert_not_called()
        self.assertEqual(result["actor"]["periods_completed"], periods)

    def test_bad_follow_up_rolls_back_the_entire_turn(self):
        game = self.game()
        before = copy.deepcopy(game)
        original = actor.run_period
        def fail_second(*args, **kwargs):
            if args[2] == "Year end":
                raise ValueError("Follow-up failed.")
            return original(*args, **kwargs)
        with patch("actor.run_period", side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, "Follow-up failed"):
                engine.advance(game, {})
        self.assertEqual(game, before)


if __name__ == "__main__":
    unittest.main()
