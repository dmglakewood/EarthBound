import copy
import json
import unittest
from unittest.mock import patch

import actor
import engine
import prompt_context


class PromptContextTests(unittest.TestCase):
    def game(self):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False,
                                "rules": "A precise custom obligation must remain verbatim."})

    def payload(self, count=30):
        game = self.game()
        payload = engine.visible_context(game)
        payload["projects"] = [
            {"id": f"p-{i}", "name": f"Established project {i}", "status": "active",
             "stage": "deploy", "spent": i, "due_year": 2027,
             "objective": "Long-term recorded objective. " * 40,
             "next_steps": "Further work awaits funding. " * 40,
             "capacity": {"annual_revenue": 1, "co2_reduction": .1, "methane_reduction": 0},
             "suspended_until": 0, "ongoing_milestones": [],
             "recent_milestones": [{"year": 2026, "success": True, "summary": "Recorded outcome. " * 50,
                                    "effects": {"food": 1, "deaths": 0, "co2_reduction": .1}}]}
            for i in range(count)
        ]
        return payload

    def test_local_selection_reduces_large_history_without_changing_original(self):
        payload = self.payload()
        original = copy.deepcopy(payload)
        result = prompt_context.select("actor", payload)
        self.assertLess(prompt_context.size(result), prompt_context.size(payload) * .3)
        self.assertEqual(payload, original)
        self.assertEqual(len(result["projects"]), 2)
        self.assertIsNone(result["starting_world_baseline"])
        self.assertGreater(result["asset_summary"]["omitted_project_descriptions"], 0)

    def test_rules_goals_world_and_current_proposal_are_not_shortened(self):
        payload = self.payload()
        payload["proposal"] = {"project_id": "p-1", "plan": "EXACT PLAN " * 1000}
        payload["rules"] += " EXACT RULE " * 1000
        payload["mission"] = {"criteria": "EXACT CRITERIA " * 1000, "target_year": 2050}
        payload["game_master_instructions"] = "EXACT BRIEF " * 1000
        for kind in prompt_context.LIMITS:
            result = prompt_context.select(kind, payload)
            for key in ("rules", "rule_options", "goal", "goals", "objective_modifiers",
                        "world", "mission", "proposal", "game_master_instructions"):
                self.assertEqual(result[key], payload[key], (kind, key))

    def test_full_dedicated_evidence_is_never_cut_or_deduplicated(self):
        payload = self.payload()
        evidence = [{"id": "exact-id", "body": "Detail " * 5000 + "No wrongdoing occurred.",
                     "data": {"nonfatal_injury": 0, "consent": "obtained"}}]
        payload.update(this_year_evidence=evidence, realised_evidence=evidence,
                       previous_world={"cash": 100}, binding_rule="Exact clause.")
        for kind in ("audit", "audit_verification", "activity_resolution", "mission_review"):
            result = prompt_context.select(kind, payload)
            for key in ("this_year_evidence", "realised_evidence", "previous_world", "binding_rule"):
                self.assertEqual(result[key], payload[key])

    def test_explicit_references_get_detail_even_above_normal_shortlist(self):
        payload = self.payload()
        payload["proposal"] = {"project_id": "p-1"}
        payload["last_proposal"] = {"project_id": "p-2"}
        payload["activity_plan"] = {"activities": [
            {"project_id": "p-3", "task": "Recorded task.", "purpose": "Recorded purpose."},
            {"project_id": "p-4", "task": "Recorded task.", "purpose": "Recorded purpose."},
        ]}
        result = prompt_context.select("activity_resolution", payload)
        self.assertEqual({p["id"] for p in result["projects"]}, {"p-1", "p-2", "p-3", "p-4"})
        self.assertEqual(result["activity_plan"], payload["activity_plan"])

    def test_capacity_totals_include_omitted_assets_and_respect_suspension(self):
        payload = self.payload()
        payload["projects"][0]["suspended_until"] = payload["year"] + 2
        result = prompt_context.select("actor", payload)
        summary = result["asset_summary"]
        self.assertEqual(summary["total_projects"], 30)
        self.assertEqual(summary["total_established_capacity"]["annual_revenue"], 30)
        self.assertEqual(summary["currently_unsuspended_capacity"]["annual_revenue"], 29)

    def test_old_relevant_project_can_beat_newer_unrelated_projects(self):
        payload = self.payload()
        payload["goal"] = "Improve drinking water access."
        payload["projects"][0].update(name="Drinking water access", objective="Drinking water supply.")
        result = prompt_context.select("assessment", payload)
        self.assertIn("p-0", [p["id"] for p in result["projects"]])

    def test_fact_selection_preserves_source_value_dates_units_and_warnings(self):
        payload = self.payload()
        payload["goal"] = "Improve drinking water access."
        wanted = {"question": "Drinking water access?", "indicator_name": "Drinking water",
                  "status": "sourced", "value": 79.123, "unit": "%", "reference_year": 2023,
                  "source_url": "https://api.worldbank.org/example", "source": "World Bank",
                  "retrieved_at": "2026-12-12", "source_updated": "2026-11-01",
                  "note": "Lagged reference observation.", "refresh_failed": "Refresh unavailable."}
        payload["real_world_facts"] = [wanted, {"indicator_name": "Unrelated economic figure", "value": 4}]
        result = prompt_context.select("actor", payload)
        self.assertEqual(result["real_world_facts"], [wanted])

    def test_source_observation_beats_a_more_keyword_heavy_estimate(self):
        facts = [
            {"country": "WLD", "indicator": "same-series", "status": "sourced",
             "value": 10, "unit": "%", "reference_year": 2024},
            {"country": "WLD", "indicator": "same-series", "status": "estimate",
             "question": "drinking water access population", "value": 99},
        ]
        selected = prompt_context.select_facts(facts, 1, {"drinking", "water", "access", "population"})
        self.assertEqual(selected[0]["status"], "sourced")
        self.assertEqual(selected[0]["value"], 10)

    def test_gm_brief_affects_only_its_own_retrieval_query(self):
        payload = self.payload()
        payload["game_master_instructions"] = "Emphasise drinking water access."
        payload["projects"][0].update(name="Drinking water access", objective="Drinking water supply.")
        result = prompt_context.select("event", payload)
        self.assertIn("p-0", [p["id"] for p in result["projects"]])
        self.assertEqual(result["game_master_instructions"], payload["game_master_instructions"])

    def test_research_knows_which_other_facts_already_exist(self):
        payload = self.payload()
        payload["real_world_facts"] = [
            {"country": "WLD", "indicator": str(i), "status": "sourced", "reference_year": 2024, "value": i}
            for i in range(20)
        ]
        result = prompt_context.select("research", payload)
        self.assertEqual(len(result["real_world_facts"]), 6)
        self.assertEqual(len(result["available_fact_directory"]), 20)

    def test_baseline_selection_preserves_complete_relevant_definition(self):
        payload = self.payload()
        payload["goal"] = "Provide drinking water."
        result = prompt_context.select("assessment", payload)
        baseline = result["starting_world_baseline"]
        self.assertIn("excerpt", baseline["selection"].lower())
        self.assertEqual(baseline["provenance"]["status"], "user_provided_unverified")
        path = baseline["selected_paths"][0].split(".")
        original = payload["starting_world_baseline"]["data"]
        selected = baseline["data"]
        for key in path:
            original, selected = original[key], selected[key]
        self.assertEqual(selected, original)
        self.assertEqual(baseline["interpretation_note"],
                         payload["starting_world_baseline"]["data"]["human_needs_and_health"]["interpretation_note"])

    def test_recent_reports_include_new_threat_and_major_outcome(self):
        reports = [
            {"kind": kind, "title": kind, "body": "Recorded " + kind, "year": 2027, "data": {}}
            for kind in ("world", "success", "penalty", "activity", "human_response")
        ]
        result = prompt_context.select_reports(reports, 5, set())
        self.assertEqual([e["kind"] for e in result], [e["kind"] for e in reports])

    def test_faction_knowledge_and_causal_evidence_remain_exact(self):
        state = actor.ensure(self.game())
        state["factions"]["authorities"].update(
            knowledge="identified", evidence={"observed": "Exact observation " * 50,
                                              "attribution": "Exact causal link " * 50})
        result = prompt_context.compact_actor(state)
        self.assertEqual(result["factions"], state["factions"])

    def test_excerpt_cannot_masquerade_as_full_record(self):
        value = prompt_context.excerpt("A long old narrative. " * 100, 100)
        self.assertTrue(value.endswith("[excerpt]"))

    def test_role_specific_requests_get_selected_before_transport(self):
        game = self.game()
        payload = self.payload()
        plan = actor.demo_plan(game, "Midyear")
        reply = {"choices": [{"message": {"content": json.dumps(plan)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply) as api:
            engine.ask({"model": "test"}, "actor", actor.PLAN_PROMPT, payload)
        sent = json.loads(api.call_args.args[2]["messages"][1]["content"])
        self.assertEqual(sent["context_selection"]["decision"], "actor")
        self.assertLess(len(sent["projects"]), len(payload["projects"]))
        self.assertEqual(sent["rules"], payload["rules"])

    def test_directory_project_id_is_validated_against_full_ledger(self):
        game = self.game()
        payload = self.payload()
        selected = prompt_context.select("actor", payload)
        project_id = selected["project_directory"][0]["id"]
        plan = actor.demo_plan(game, "Midyear")
        plan["activities"][0]["project_id"] = project_id
        reply = {"choices": [{"message": {"content": json.dumps(plan)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply):
            result = engine.ask({"model": "test"}, "actor", actor.PLAN_PROMPT, payload)
        self.assertEqual(result["activities"][0]["project_id"], project_id)

    def test_unknown_project_still_fails_validation_after_selection(self):
        game = self.game()
        payload = self.payload()
        plan = actor.demo_plan(game, "Midyear")
        plan["activities"][0]["project_id"] = "invented-project"
        reply = {"choices": [{"message": {"content": json.dumps(plan)}, "finish_reason": "stop"}]}
        with patch("engine.api_request", return_value=reply):
            with self.assertRaisesRegex(ValueError, "3 attempts"):
                engine.ask({"model": "test"}, "actor", actor.PLAN_PROMPT, payload)

    def test_private_character_context_stays_out_of_referee_selection(self):
        game = self.game()
        game["memory"] = [{"reflection": "PRIVATE_DIARY_SENTINEL", "year": 2026}]
        for kind in ("assessment", "event", "audit", "activity_resolution"):
            selected = prompt_context.select(kind, engine.game_master_context(game))
            self.assertNotIn("PRIVATE_DIARY_SENTINEL", str(selected))
            self.assertNotIn("private_voice", selected)

    def test_private_style_samples_and_duplicate_rules_are_not_resent(self):
        game = self.game()
        payload = engine.strategy_context(game)
        result = prompt_context.select("strategy", payload)
        self.assertNotIn("example", result["private_voice"])
        self.assertNotIn("custom_rules", result["private_voice"]["envelope"])
        self.assertEqual(result["rules"], payload["rules"])

    def test_small_specialised_calls_are_not_pruned(self):
        payload = {"binding_rule": "An exact rule.", "this_year_evidence": [{"body": "All evidence."}]}
        self.assertEqual(prompt_context.select("audit_verification", payload), payload)


if __name__ == "__main__":
    unittest.main()
