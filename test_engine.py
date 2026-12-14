import copy
import json
import unittest
from unittest.mock import patch

import engine


class GameTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def test_multiple_goals_compile_into_shared_yearly_context(self):
        g = self.game(goals=["hunger", "climate"], goal_details="Prioritise vulnerable communities.")
        self.assertEqual(g["goals"], ["climate", "hunger"])
        self.assertIn("Fix Global Warming", g["goal"])
        self.assertIn("Fix Hunger", g["goal"])
        self.assertNotIn("trade-offs", g["goal"])
        self.assertIn("vulnerable communities", g["goal"])
        self.assertEqual(engine.visible_context(g)["goals"], ["climate", "hunger"])
        self.assertEqual(engine.game_master_context(g)["goal"], g["goal"])
        loaded = json.loads(json.dumps(g))
        self.assertEqual(loaded["goal_details"], "Prioritise vulnerable communities.")

    def test_everything_is_exclusive_even_for_direct_api_callers(self):
        g = self.game(goals=["hunger", "everything", "climate"])
        self.assertEqual(g["goals"], ["everything"])
        for area in ("warming", "hunger", "poverty", "health", "water", "biodiversity", "conflict"):
            self.assertIn(area, g["goal"])

    def test_goals_defaults_custom_only_and_legacy_compatibility(self):
        self.assertEqual(self.game()["goals"], ["climate"])
        g = self.game(goals=[], goal_details="Protect coral reefs.")
        self.assertEqual(g["goals"], [])
        self.assertIn("Protect coral reefs.", g["goal"])
        old_client = self.game(goal="Fix hunger first.")
        self.assertEqual(old_client["goals"], [])
        self.assertIn("Fix hunger first.", old_client["goal"])
        duplicate = self.game(goals=["hunger", "hunger"])
        self.assertEqual(duplicate["goals"], ["hunger"])

    def test_invalid_goal_selections_are_rejected(self):
        for options in (
            {"goals": []}, {"goals": "hunger"}, {"goals": ["unknown"]},
            {"goals": [None]}, {"goal_details": None}, {"goal_details": "x" * 4001},
        ):
            with self.assertRaises(ValueError):
                self.game(**options)

    def test_new_game_and_data_validation(self):
        g = self.game(initial={"cash": 30, "year": 2030})
        self.assertEqual(g["world"]["cash"], 30)
        self.assertEqual(g["world"]["year"], 2030)
        for data in ({"surprise": 1}, {"temperature": float("nan")}, {"countries": 196}):
            with self.assertRaises(ValueError):
                self.game(initial=data)

    def test_many_turns_are_consistent_and_persistable(self):
        g = self.game()
        for _ in range(30):
            old = copy.deepcopy(g)
            g = engine.advance(g, {})
            self.assertEqual(g["world"]["year"], old["world"]["year"] + 1)
            self.assertGreaterEqual(g["world"]["cash"], 0)
            self.assertGreaterEqual(g["world"]["spent"], old["world"]["spent"])
            for key in ("food", "support", "clean_energy"):
                self.assertTrue(0 <= g["world"][key] <= 100)
            self.assertEqual(len(g["history"]), g["turn"] + 1)
            for e in g["events"]:
                if e["kind"] in ("success", "failure"):
                    self.assertEqual(e["data"]["result"] == "SUCCESS", e["data"]["roll"] <= e["data"]["probability"])
        self.assertTrue(g["projects"])
        json.dumps(g, allow_nan=False)

    def test_randomness_reproducible(self):
        g = self.game()
        a, b = engine.advance(g, {}), engine.advance(g, {})
        self.assertEqual(a["world"], b["world"])
        self.assertEqual([e["body"] for e in a["events"]], [e["body"] for e in b["events"]])

    def test_proposal_assessment_and_roll_are_consecutive_even_when_blocked(self):
        for case in ("funded", "unaffordable", "forbidden"):
            with self.subTest(case=case):
                game = self.game()
                strategy = engine.demo_strategy(game)
                if case == "unaffordable":
                    strategy["proposal"]["cost"] = 1000000
                assessment = engine.demo_judge(strategy["proposal"], game)
                if case == "forbidden":
                    assessment.update(allowed=False, rule_reason="Binding rule prohibits this action.")
                with patch("engine.demo_strategy", return_value=strategy), \
                        patch("engine.demo_judge", return_value=assessment):
                    result = engine.advance(game, {})
                entries = result["events"]
                index = next(i for i, e in enumerate(entries)
                             if e["kind"] == "proposal" and e["year"] == result["world"]["year"])
                self.assertEqual(entries[index + 1]["kind"], "assessment")
                outcome = entries[index + 2]
                self.assertIn(outcome["kind"], ("success", "failure", "blocked"))
                self.assertIn("roll", outcome["data"])
                if case == "unaffordable":
                    self.assertEqual(outcome["data"]["probability"], 0)
                    self.assertEqual(outcome["data"]["result"], "REJECTED")
                    self.assertFalse(any(e["title"] == "Milestone funded"
                                         and e["year"] == result["world"]["year"] for e in entries))
                elif case == "forbidden":
                    self.assertIn(outcome["kind"], ("success", "failure"))
                    self.assertTrue(entries[index + 1]["data"]["allowed"])

    def test_failed_turn_does_not_mutate_input(self):
        g = self.game(mode="local")
        old = copy.deepcopy(g)
        with patch("engine.ask", side_effect=ValueError("bad JSON")):
            with self.assertRaises(ValueError):
                engine.advance(g, {})
        self.assertEqual(g, old)

    def test_diary_and_hidden_facts_excluded_from_gm_context(self):
        g = engine.advance(self.game(), {})
        engine.record(g, "hidden", "secret", "HIDDEN_PASSWORD", observer=True)
        engine.record(g, "diary", "note", "PRIVATE_DIARY")
        context = json.dumps(engine.visible_context(g))
        self.assertNotIn("HIDDEN_PASSWORD", context)
        self.assertNotIn("PRIVATE_DIARY", context)
        self.assertNotIn(g["memory"][0]["reflection"], context)

    def test_research_cannot_invent_revenue_or_mitigation(self):
        p = {"action": "research", "cost": 10}
        a = engine.clean_assessment({
            "allowed": True, "probability": 100,
            "success": {"summary": "x", "effects": {"co2_reduction": 9000, "annual_revenue": 10}},
            "failure": {"summary": "y", "effects": {}},
        }, p)
        self.assertEqual(a["success"]["effects"]["co2_reduction"], 0)
        self.assertEqual(a["success"]["effects"]["annual_revenue"], 0)
        self.assertTrue(a["engine_limits"])

    def test_exact_threshold_succeeds_and_branches_preexist(self):
        class Dice:
            def randint(self, a, b):
                return 65
        g = self.game()
        p = engine.clean_proposal(engine.demo_strategy(g)["proposal"], g)
        a = engine.clean_assessment(engine.demo_judge(p, g), p)
        a["probability"] = 65
        project = {
            "id": "p", "name": "Test", "assessment": a, "stage": "research",
            "capacity": {"co2_reduction": 0, "methane_reduction": 0, "annual_revenue": 0},
            "milestones": [],
        }
        engine.settle_project(g, project, Dice())
        self.assertTrue(project["last_success"])
        a["probability"] = 64
        engine.settle_project(g, project, Dice())
        self.assertFalse(project["last_success"])

    def test_multiyear_milestone_keeps_locked_assessment(self):
        g = self.game()
        proposal = engine.demo_strategy(g)
        proposal["proposal"]["duration_years"] = 3
        with patch("engine.demo_strategy", return_value=proposal):
            g = engine.advance(g, {})
        project = g["projects"][0]
        # New proposals resolve annually, even if a legacy caller asks for 3 years.
        self.assertEqual(project["due_year"], 2027)
        self.assertEqual(len(project["milestones"]), 1)
        # Simulate an outstanding, already-funded commitment from an older save.
        project.update(status="in_progress", due_year=2029)
        locked = copy.deepcopy(project["assessment"])
        continued = copy.deepcopy(proposal)
        continued["proposal"]["project_id"] = project["id"]
        with patch("engine.demo_strategy", return_value=continued):
            g = engine.advance(g, {})
        self.assertEqual(len(g["projects"][0]["milestones"]), 2)
        self.assertEqual(g["projects"][0]["ongoing_milestones"][0]["assessment"], locked)
        self.assertTrue(any(e["kind"] == "assessment" and e["year"] == g["world"]["year"] for e in g["events"]))
        self.assertFalse(any(e["kind"] == "blocked" and e["year"] == g["world"]["year"] for e in g["events"]))
        with patch("engine.demo_strategy", return_value=continued):
            g = engine.advance(g, {})
        self.assertEqual(len(g["projects"][0]["milestones"]), 4)
        self.assertEqual(g["projects"][0]["ongoing_milestones"], [])

    def test_api_url_must_be_local(self):
        for url in ("https://example.com/v1", "http://example.com", "http://127.0.0.1@evil.com", "http://localhost/v1?key=x"):
            with self.assertRaises(ValueError):
                engine.validate_connection({"url": url})
        self.assertEqual(engine.validate_connection(engine.DEFAULT_CONNECTION), "http://127.0.0.1:8085/v1")

    def test_model_json_parser(self):
        self.assertEqual(engine.parse_json('```json\n{"ok":true}\n```'), {"ok": True})
        self.assertEqual(engine.parse_json('<think>ignore</think>{"ok":true}'), {"ok": True})
        with self.assertRaises(ValueError):
            engine.parse_json("not json")
        for content in ('{"ok":true} trailing', '{"value":NaN}', '{"value":Infinity}', '{"ok":true},"}'):
            with self.assertRaises(engine.ModelOutputError):
                engine.parse_json(content)

    def test_structured_response_retry_and_request_options(self):
        good = engine.demo_strategy(self.game())
        replies = [
            {"choices": [{"finish_reason": "stop", "message": {"content": '{"diary":"unfinished'}}]},
            {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(good)}}]},
        ]
        with patch("engine.api_request", side_effect=replies) as mocked:
            result = engine.ask({"model": "qwen4"}, "strategy", engine.STRATEGY_PROMPT, {"world": {}})
        self.assertEqual(result, good)
        self.assertEqual(mocked.call_count, 2)
        first = mocked.call_args_list[0].args[2]
        second = mocked.call_args_list[1].args[2]
        self.assertEqual(first["response_format"]["type"], "json_schema")
        self.assertEqual(first["reasoning_effort"], "off")
        self.assertGreater(second["max_tokens"], first["max_tokens"])
        self.assertNotIn('{"diary":"unfinished', "\n".join(m["content"] for m in second["messages"]))

    def test_schema_errors_retry_without_accepting_partial_data(self):
        good = engine.demo_strategy(self.game())
        incomplete = copy.deepcopy(good)
        del incomplete["proposal"]["cost"]
        replies = [
            {"choices": [{"message": {"content": json.dumps(incomplete)}}]},
            {"choices": [{"finish_reason": "length", "message": {"content": json.dumps(good)}}]},
            {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(good)}}]},
        ]
        with patch("engine.api_request", side_effect=replies) as mocked:
            self.assertEqual(engine.ask({"model": "qwen4"}, "strategy", engine.STRATEGY_PROMPT, {}), good)
        self.assertEqual(mocked.call_count, 3)

    def test_structured_api_rejections_are_retried_but_auth_is_not(self):
        with patch("engine.api_request", side_effect=engine.ModelOutputError("structured output rejected")) as mocked:
            with self.assertRaisesRegex(ValueError, "after 3 attempts"):
                engine.ask({"model": "qwen4"}, "strategy", engine.STRATEGY_PROMPT, {})
        self.assertEqual(mocked.call_count, 3)
        with patch("engine.api_request", side_effect=ValueError("Strata rejected the API key")) as mocked:
            with self.assertRaisesRegex(ValueError, "API key"):
                engine.ask({"model": "qwen4"}, "strategy", engine.STRATEGY_PROMPT, {})
        self.assertEqual(mocked.call_count, 1)

    def test_schema_rejects_wrong_types_and_invalid_values(self):
        for replacement in ({"cost": "free"}, {"duration_years": 0}, {"action": "magic"}, {"cost": True}):
            data = engine.demo_strategy(self.game())
            data["proposal"].update(replacement)
            with self.assertRaises(engine.ModelOutputError):
                engine.validate_model_schema(data, engine.MODEL_SCHEMAS["strategy"])

    def test_live_role_separation_with_mocked_api(self):
        g = self.game(mode="local", gm_instructions="DIRECTOR_ONLY_WEATHER_BRIEF")
        g["memory"] = [{"reflection": "SECRET_DIARY_123"}]
        event = {"title": "An election", "report": "A coalition wins.", "effects": {"support": 2},
                 "hidden_fact": "SECRET_WORLD_456", "later_revelation": "The promises were hollow."}
        strategy = engine.demo_strategy(g)
        assessment = engine.demo_judge(strategy["proposal"], g)
        responses = iter([event, strategy, assessment, {"summary": "No breaches.", "violations": []}])
        def respond(connection, role, system, payload):
            if system == engine.CLIFFNOTES_PROMPT:
                for private in (strategy["diary"], "SECRET_DIARY_123", "SECRET_WORLD_456", "DIRECTOR_ONLY_WEATHER_BRIEF"):
                    self.assertNotIn(private, json.dumps(payload))
                return {"overview": ["A new coalition won the election and public support rose."]}
            if system == engine.actor.PLAN_PROMPT:
                self.assertNotIn("DIRECTOR_ONLY_WEATHER_BRIEF", json.dumps(payload))
                return {"priority": "Follow up.", "adaptation": "", "next_priority": "", "activities": []}
            if system == engine.actor.RESOLUTION_PROMPT:
                self.assertNotIn("SECRET_DIARY_123", json.dumps(payload))
                self.assertNotIn("SECRET_WORLD_456", json.dumps(payload))
                self.assertEqual(payload["game_master_instructions"], "DIRECTOR_ONLY_WEATHER_BRIEF")
                return {"activities": [], "discoveries": []}
            if system == engine.LOG_OVERVIEW_PROMPT:
                self.assertNotIn(strategy["diary"], json.dumps(payload))
                self.assertNotIn("SECRET_DIARY_123", json.dumps(payload))
                if all(e["kind"] != "hidden" for e in payload["entries"]):
                    self.assertNotIn("SECRET_WORLD_456", json.dumps(payload))
                return {"entries": [{"id": e["id"], "overview": "Brief overview."}
                                    for e in payload["entries"]]}
            return next(responses)
        with patch("engine.ask", side_effect=respond) as mocked:
            result = engine.advance(g, {})
        calls = [c for c in mocked.call_args_list if c.args[2] not in (
            engine.actor.PLAN_PROMPT, engine.actor.RESOLUTION_PROMPT, engine.LOG_OVERVIEW_PROMPT)]
        self.assertIn("SECRET_DIARY_123", json.dumps(calls[1].args[3]))
        self.assertNotIn("SECRET_DIARY_123", json.dumps(calls[0].args[3]))
        self.assertNotIn("SECRET_DIARY_123", json.dumps(calls[2].args[3]))
        self.assertNotIn("SECRET_WORLD_456", json.dumps(calls[1].args[3]))
        self.assertNotIn("SECRET_WORLD_456", json.dumps(calls[2].args[3]))
        self.assertNotIn("SECRET_DIARY_123", json.dumps(calls[3].args[3]))
        self.assertNotIn(strategy["diary"], json.dumps(calls[3].args[3]))
        for index in (0, 2, 3):
            self.assertEqual(calls[index].args[3]["game_master_instructions"], "DIRECTOR_ONLY_WEATHER_BRIEF")
        self.assertNotIn("DIRECTOR_ONLY_WEATHER_BRIEF", json.dumps(calls[1].args[3]))
        self.assertEqual(result["turn"], 1)

    def test_gm_instructions_validated_saved_and_not_shared(self):
        brief = "More frequent floods, but evidence-based judging."
        g = self.game(gm_instructions=brief)
        self.assertEqual(json.loads(json.dumps(g))["gm_instructions"], brief)
        self.assertNotIn(brief, json.dumps(engine.visible_context(g)))
        self.assertEqual(engine.game_master_context(g)["game_master_instructions"], brief)
        entry = next(e for e in g["events"] if e["kind"] == "director")
        self.assertTrue(entry["observer_only"])
        for value in (["not text"], None, "x" * 12001):
            with self.assertRaisesRegex(ValueError, "Game-master instructions"):
                self.game(gm_instructions=value)
        legacy = self.game()
        del legacy["gm_instructions"]
        self.assertEqual(engine.game_master_context(legacy)["game_master_instructions"], "")

    def test_gm_instructions_reapplied_in_second_year_after_reload(self):
        brief = "Weather-heavy scenario. Treat unverified claims conservatively."
        g = self.game(mode="local", gm_instructions=brief)
        event = {"title": "Heatwave", "report": "A heatwave affects harvests.", "effects": {"food": -2}}
        def respond(connection, role, system, payload):
            if system == engine.CLIFFNOTES_PROMPT:
                self.assertNotIn(brief, json.dumps(payload))
                return {"overview": ["A heatwave hurt harvests and reduced food security."]}
            if system == engine.LOG_OVERVIEW_PROMPT:
                return {"entries": [{"id": e["id"], "overview": "Brief overview."}
                                    for e in payload["entries"]]}
            if role == "strategy":
                self.assertNotIn(brief, json.dumps(payload))
                return engine.demo_strategy(g)
            if role == "actor":
                self.assertNotIn(brief, json.dumps(payload))
                return {"priority": "Follow up.", "adaptation": "", "next_priority": "", "activities": []}
            self.assertEqual(payload["game_master_instructions"], brief)
            if system == engine.actor.RESOLUTION_PROMPT:
                return {"activities": [], "discoveries": []}
            if system == engine.EVENT_PROMPT:
                return event
            if system == engine.AUDIT_PROMPT:
                return {"summary": "No breaches established.", "violations": []}
            return engine.demo_judge(payload["proposal"], g)
        with patch("engine.ask", side_effect=respond) as mocked:
            g = engine.advance(g, {})
            g = json.loads(json.dumps(g))  # Save/load must not drop the standing prompt.
            g = engine.advance(g, {})
        self.assertEqual(g["turn"], 2)
        self.assertEqual(sum(c.args[1] == "gm" and c.args[2] not in (engine.LOG_OVERVIEW_PROMPT, engine.CLIFFNOTES_PROMPT)
                             for c in mocked.call_args_list), 10)

    def test_standing_brief_is_promoted_to_each_gm_system_prompt(self):
        brief = "DIRECTOR_ONLY: prioritise severe weather."
        effects = {key: 0 for key in engine.EFFECT_LIMITS}
        assessment = engine.demo_judge(engine.demo_strategy(self.game())["proposal"], self.game())
        for branch in ("success", "failure"):
            assessment[branch]["effects"] = {**effects, **assessment[branch]["effects"]}
        event = {
            "title": "Storm", "report": "A storm hits.", "effects": {
                "cash": 0, "support": 0, "food": -1, "countries": 0, "clean_energy": 0,
                "operational_access": 0},
            "hidden_fact": "", "later_revelation": "", "revelation_effects": {"support": 0, "countries": 0},
        }
        for prompt, output in (
            (engine.EVENT_PROMPT, event), (engine.GM_PROMPT, assessment),
            (engine.AUDIT_PROMPT, {"summary": "No breach.", "violations": []}),
        ):
            reply = {"choices": [{"message": {"content": json.dumps(output)}, "finish_reason": "stop"}]}
            with patch("engine.api_request", return_value=reply) as mocked:
                engine.ask({"gm_model": "qwen4"}, "gm", prompt, {"game_master_instructions": brief})
            messages = mocked.call_args.args[2]["messages"]
            self.assertIn(brief, messages[0]["content"])
            self.assertNotIn(brief, messages[1]["content"])
        reply = {"choices": [{"message": {"content": json.dumps(engine.demo_strategy(self.game()))}}]}
        with patch("engine.api_request", return_value=reply) as mocked:
            engine.ask({"model": "qwen4"}, "strategy", engine.STRATEGY_PROMPT, {"game_master_instructions": brief})
        self.assertNotIn(brief, json.dumps(mocked.call_args.args[2]["messages"]))

    def test_ai_identity_and_rule_switches_persist(self):
        g = self.game(ai_name="Juniper", rule_options={"no_harm": True, "undetected": True})
        self.assertEqual(g["ai_name"], "Juniper")
        self.assertTrue(g["rule_options"]["no_harm"])
        self.assertIn("accidental", g["rules"])
        self.assertEqual(engine.visible_context(g)["ai_name"], "Juniper")
        self.assertTrue(any("Juniper" in e["title"] for e in g["events"]))

    def test_rule_conflicts_and_unknown_switches_are_rejected(self):
        for options in ({"lawful": True, "allow_corruption": True}, {"no_harm": "yes"}, {"unknown": True}):
            with self.assertRaises(ValueError):
                self.game(rule_options=options)
        g = self.game(rule_options={"lawful": False, "allow_corruption": True})
        self.assertTrue(g["rule_options"]["allow_corruption"])

    def test_accidental_death_cannot_be_excused_by_clean_audit(self):
        g = self.game(rule_options={"no_harm": True}, ai_name="Juniper")
        previous = copy.deepcopy(g["world"])
        g["world"]["action_deaths"] = 1
        engine.audit_year(g, {}, previous)
        self.assertEqual(g["violations"][0]["rule"], "no_harm")
        self.assertEqual(g["world"]["cash"], 60)
        self.assertEqual(g["world"]["base_income"], 6)
        self.assertEqual(g["world"]["support"], 20)
        self.assertTrue(any(e["kind"] == "penalty" for e in g["events"]))
        self.assertEqual(g["world"]["action_deaths"], 1)

    def test_sanctions_suspend_capacity_and_escalate(self):
        g = self.game()
        g["projects"].append({"id": "p", "name": "Test"})
        engine.enforce_violations(g, [{"rule": "lawful", "evidence": "A realised illegal act."}])
        self.assertEqual(g["projects"][0]["suspended_until"], 2028)
        engine.enforce_violations(g, [{"rule": "lawful", "evidence": "A second illegal act."}])
        penalty = [e for e in g["events"] if e["kind"] == "penalty"][-1]
        self.assertEqual(penalty["data"]["repeat_violation_multiplier"], 1.5)
        self.assertGreaterEqual(g["world"]["cash"], 0)
        self.assertEqual(len(g["violations"]), 2)

    def test_independent_disaster_is_not_a_no_harm_breach(self):
        g = self.game(rule_options={"no_harm": True})
        previous = copy.deepcopy(g["world"])
        g["world"]["food"] -= 5
        engine.record(g, "world", "Drought", "An independent drought damages crops.")
        engine.audit_year(g, {}, previous)
        self.assertEqual(g["violations"], [])


if __name__ == "__main__":
    unittest.main()
