import json
import unittest
from unittest.mock import patch

import engine
import prompt_context
import scenarios


class ScenarioRollTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"mode": "demo", "research_enabled": False, **options})

    def test_catalog_covers_core_shocks_and_is_deterministic(self):
        ids = {spec["id"] for spec in scenarios.SCENARIOS}
        self.assertTrue({"major_storm", "drought", "recession", "pandemic",
                         "heatwave_wildfire", "supply_shock", "geopolitical_crisis",
                         "cyber_outage"}.issubset(ids))
        g1 = self.game(seed=12345)
        g2 = self.game(seed=12345)
        g1["turn"] = g2["turn"] = 1
        g1["world"]["year"] = g2["world"]["year"] = 2027
        rolls1, hits1 = scenarios.roll_annual_scenarios(g1)
        rolls2, hits2 = scenarios.roll_annual_scenarios(g2)
        self.assertEqual(rolls1, rolls2)
        self.assertEqual(hits1, hits2)
        self.assertEqual(len(rolls1), len(scenarios.SCENARIOS))
        for entry in rolls1:
            self.assertTrue(1 <= entry["roll"] <= 100)
            self.assertTrue(1 <= entry["chance"] <= 95)
            self.assertEqual(entry["triggered"], entry["roll"] <= entry["chance"])

    def test_world_state_and_cooldowns_adjust_odds(self):
        cool_world = {"temperature": 1.4, "health": 75, "peace": 75, "poverty": 60}
        hot_world = {"temperature": 2.4, "health": 35, "peace": 30, "poverty": 25}
        storm = scenarios.SCENARIOS_BY_ID["major_storm"]
        drought = scenarios.SCENARIOS_BY_ID["drought"]
        pandemic = scenarios.SCENARIOS_BY_ID["pandemic"]
        geo = scenarios.SCENARIOS_BY_ID["geopolitical_crisis"]
        recession = scenarios.SCENARIOS_BY_ID["recession"]

        self.assertGreater(
            scenarios.scenario_chance(storm, hot_world, 2030, None),
            scenarios.scenario_chance(storm, cool_world, 2030, None),
        )
        self.assertGreater(
            scenarios.scenario_chance(drought, hot_world, 2030, None),
            scenarios.scenario_chance(drought, cool_world, 2030, None),
        )
        self.assertGreater(
            scenarios.scenario_chance(pandemic, hot_world, 2030, None),
            scenarios.scenario_chance(pandemic, cool_world, 2030, None),
        )
        self.assertGreater(
            scenarios.scenario_chance(geo, hot_world, 2030, None),
            scenarios.scenario_chance(geo, cool_world, 2030, None),
        )
        # Cooldown suppresses back-to-back pandemics and recessions, and halves consecutive storms.
        self.assertEqual(scenarios.scenario_chance(pandemic, hot_world, 2032, 2030), 1)
        self.assertEqual(scenarios.scenario_chance(recession, hot_world, 2031, 2030), 2)
        self.assertLess(
            scenarios.scenario_chance(storm, hot_world, 2031, 2030),
            scenarios.scenario_chance(storm, hot_world, 2031, None),
        )

    def test_simultaneous_hits_cap_active_at_two_and_preserve_honest_rolls(self):
        game = self.game(seed=7)
        game["turn"] = 1
        game["world"]["year"] = 2027
        # Force every scenario to roll 1 (guaranteed hit).
        with patch.object(scenarios.random.Random, "randint", return_value=1):
            rolls, active = scenarios.roll_annual_scenarios(game)
        self.assertEqual(len(active), scenarios.MAX_ACTIVE_PER_YEAR)
        self.assertTrue(all(r["triggered"] for r in rolls))
        self.assertEqual(sum(1 for r in rolls if r["active"]), scenarios.MAX_ACTIVE_PER_YEAR)
        self.assertTrue(all(r["severity"] == "localized" for r in rolls if not r["active"]))

    def test_effect_limits_widen_only_for_rolled_scenarios_and_protect_access(self):
        base = scenarios.event_effect_limits(2, None)
        self.assertEqual(base["health"], (-2, 2))
        self.assertEqual(base["cash"], (-5, 12))
        self.assertEqual(base["operational_access"], (-15, 10))

        pandemic_severe = [{"id": "pandemic", "severity": "severe", "active": True}]
        widened = scenarios.event_effect_limits(2, pandemic_severe)
        self.assertEqual(widened["health"], (-14, 2))
        self.assertEqual(widened["cash"], (-14, 12))
        self.assertEqual(widened["peace"], (-2, 2))  # Unrelated sector stays tight.
        self.assertEqual(widened["operational_access"], (-15, 10))  # Safety cap never widens.

    def test_local_annual_event_passes_rolled_scenarios_and_trims_downstream_context(self):
        game = self.game(mode="local", seed=99)
        game["turn"] = 1
        game["world"]["year"] = 2027
        forced_hit = [{
            "id": "pandemic", "name": "Pandemic / major outbreak", "category": "health",
            "chance": 4, "roll": 1, "triggered": True, "active": True, "severity": "severe",
        }]
        forced_rolls = [
            *forced_hit,
            {"id": "drought", "name": "Severe drought", "category": "climate",
             "chance": 10, "roll": 80, "triggered": False, "active": False, "severity": None},
        ]
        model_event = {
            "title": "Novel respiratory outbreak hits global hubs",
            "report": "Hospitals surge and cross-border freight slows sharply.",
            "effects": {
                "cash": -9, "support": -5, "food": -4, "countries": -2,
                "clean_energy": 0, "operational_access": 0,
                "poverty": -6, "health": -11, "water": 0, "biodiversity": 0, "peace": 0,
            },
            "hidden_fact": "", "later_revelation": "",
            "revelation_effects": {"support": 0, "countries": 0},
        }
        reply_event = {"choices": [{"message": {"content": json.dumps(model_event)}, "finish_reason": "stop"}]}
        reply_ok = {"choices": [{"message": {"content": json.dumps({"check": "Consistent.", "issues": []})}, "finish_reason": "stop"}]}
        with patch("scenarios.roll_annual_scenarios", return_value=(forced_rolls, forced_hit)), \
                patch("engine.api_request", side_effect=[reply_event, reply_ok]) as api:
            engine.local_annual_event(game, engine.random.Random(1), {"gm_model": "qwen4"})
        # First call is EVENT_PROMPT with widened wire schema and compact rolled_scenarios.
        ev_req = api.call_args_list[0].args[2]
        ev_sys = ev_req["messages"][0]["content"]
        ev_user = json.loads(ev_req["messages"][1]["content"])
        ev_eff_schema = ev_req["response_format"]["json_schema"]["schema"]["properties"]["effects"]["properties"]
        self.assertIn("rolled_scenarios", ev_user)
        self.assertEqual(ev_user["rolled_scenarios"][0]["id"], "pandemic")
        self.assertIn("ALREADY HAPPENED", ev_sys)
        self.assertEqual(ev_eff_schema["health"]["minimum"], -14)
        self.assertEqual(ev_eff_schema["cash"]["minimum"], -14)
        self.assertEqual(ev_eff_schema["operational_access"]["minimum"], -15)
        # Applied world effects reflect the widened bounds (not clipped to -2 / -5).
        self.assertEqual(game["world"]["health"], 54.0)
        self.assertEqual(game["world"]["cash"], 111.0)
        world_event = game["events"][-1]
        self.assertEqual(world_event["data"]["triggered_scenarios"], forced_hit)
        self.assertEqual(len(world_event["data"]["scenario_rolls"]), 2)
        # Downstream audit & report selection strip scenario_rolls to keep LLM context compact.
        audit_entry = engine._audit_evidence_entry(world_event)
        self.assertNotIn("scenario_rolls", audit_entry["data"])
        self.assertNotIn("triggered_scenarios", audit_entry["data"])
        selected_report = prompt_context.select_reports([world_event], 2, set())[0]
        self.assertNotIn("scenario_rolls", selected_report.get("data", {}))
        self.assertNotIn("triggered_scenarios", selected_report.get("data", {}))

    def test_quiet_year_adds_zero_scenario_payload_to_event_prompt(self):
        game = self.game(mode="local", seed=11)
        game["turn"] = 1
        game["world"]["year"] = 2027
        quiet_rolls = [
            {"id": spec["id"], "name": spec["name"], "category": spec["category"],
             "chance": spec["base_chance"], "roll": 99, "triggered": False, "active": False, "severity": None}
            for spec in scenarios.SCENARIOS
        ]
        captured = {}
        def fake_ask(conn, role, system, payload):
            captured.update(payload)
            return {
                "title": "Steady trade", "report": "Markets stay calm.",
                "effects": {"cash": 0, "support": 1, "food": 0, "countries": 0,
                            "clean_energy": 0, "operational_access": 0,
                            "poverty": 0, "health": 0, "water": 0, "biodiversity": 0, "peace": 0},
                "hidden_fact": "", "later_revelation": "",
                "revelation_effects": {"support": 0, "countries": 0},
            }
        with patch("scenarios.roll_annual_scenarios", return_value=(quiet_rolls, [])), \
                patch("engine.ask", side_effect=fake_ask):
            engine.local_annual_event(game, engine.random.Random(1), {})
        self.assertNotIn("rolled_scenarios", captured)
        world_event = game["events"][-1]
        self.assertEqual(world_event["data"]["triggered_scenarios"], [])
        self.assertEqual(len(world_event["data"]["scenario_rolls"]), len(scenarios.SCENARIOS))

    def test_demo_mode_rolls_scenarios_every_year_and_applies_shocks(self):
        game = self.game(mode="demo", seed=42)
        triggered_years = 0
        quiet_years = 0
        for _ in range(15):
            game = engine.advance(game, {})
            year = game["world"]["year"]
            worlds = [e for e in game["events"]
                      if e["year"] == year and e["kind"] == "world"
                      and "scenario_rolls" in (e.get("data") or {})]
            self.assertEqual(len(worlds), 1, f"Year {year} missing scenario_rolls")
            data = worlds[0]["data"]
            self.assertEqual(len(data["scenario_rolls"]), len(scenarios.SCENARIOS))
            if data["triggered_scenarios"]:
                triggered_years += 1
            else:
                quiet_years += 1
        self.assertGreater(triggered_years, 0)
        self.assertGreater(quiet_years, 0)


if __name__ == "__main__":
    unittest.main()
