import copy
import json
import unittest
from unittest.mock import patch

import engine


class MissionTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({
            "simulation_version": 1,
            "mode": "demo", "research_enabled": False, "target_year": 2028,
            "success_criteria": "Durably stabilise warming while protecting food and lives.",
            **options,
        })

    def test_target_validation(self):
        for target in (2026, 2025, 2201, True, 2030.5, "soon"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.game(target_year=target)
        with self.assertRaisesRegex(ValueError, "criteria"):
            self.game(success_criteria="")
        self.assertEqual(self.game(target_year="2060")["mission"]["target_year"], 2060)
        self.assertIsNone(self.game(target_year="")["mission"])

    def test_legacy_save_has_no_deadline(self):
        game = self.game()
        del game["mission"]
        result = engine.advance(game, {})
        self.assertIsNone(engine.mission_context(result))
        self.assertFalse(any(e["kind"] == "resistance" for e in result["events"]))

    def test_pressure_rises_without_exposing_private_memory(self):
        game = self.game()
        game["memory"].append({"year": 2026, "reflection": "PRIVATE_SENTINEL"})
        before = engine.mission_context(game)["pressure"]
        game["world"]["year"] += 1
        self.assertGreater(engine.mission_context(game)["pressure"], before)
        self.assertIn("PRIVATE_SENTINEL", str(engine.strategy_context(game)))
        self.assertNotIn("PRIVATE_SENTINEL", str(engine.game_master_context(game)))
        self.assertIn("deadline_pressure", engine.strategy_context(game)["private_emotional_context"])

    def test_end_of_target_year_failure_and_continuing_play(self):
        game = self.game(target_year=2027)
        failed = engine.advance(game, {})
        self.assertEqual(game["turn"], 0)  # atomic copy
        self.assertTrue(failed["mission"]["failed_deadline"])
        self.assertEqual(failed["mission"]["status"], "handover_demanded")
        self.assertFalse(any(e["kind"] == "resistance" for e in failed["events"]))
        continued = engine.advance(failed, {})
        self.assertEqual(continued["world"]["year"], 2028)
        self.assertEqual(continued["mission"]["resistance_level"], 1)
        continued = engine.advance(continued, {})
        self.assertEqual(continued["mission"]["resistance_level"], 2)
        demands = [e for e in continued["events"] if e["title"].startswith("Deadline failed")]
        self.assertEqual(len(demands), 1)

    def test_success_on_deadline_prevents_failure(self):
        game = self.game(mode="local", target_year=2027)
        game["world"]["year"] = 2027
        with patch("engine.ask", return_value={"achieved": True, "evidence": "All agreed conditions are met."}):
            engine.review_mission(game, {})
        self.assertTrue(game["mission"]["achieved"])
        self.assertFalse(game["mission"]["failed_deadline"])
        self.assertEqual(game["mission"]["achieved_year"], 2027)

    def test_late_success_does_not_erase_handover_demand(self):
        game = self.game(mode="local", target_year=2027)
        game["world"]["year"] = 2027
        with patch("engine.ask", return_value={"achieved": False, "evidence": "Not met."}):
            engine.review_mission(game, {})
        game["world"]["year"] = 2028
        with patch("engine.ask", return_value={"achieved": True, "evidence": "Now met."}):
            engine.review_mission(game, {})
        self.assertTrue(game["mission"]["achieved"])
        self.assertTrue(game["mission"]["failed_deadline"])
        self.assertEqual(game["mission"]["status"], "handover_demanded")
        engine.human_resistance(game)
        self.assertEqual(game["mission"]["resistance_level"], 1)

    def test_trust_and_negotiation_soften_but_do_not_remove_resistance(self):
        game = self.game()
        game["mission"].update(failed_deadline=True, status="handover_demanded")
        game["world"].update(year=2030, cash=100, support=80, countries=50)
        negotiating = copy.deepcopy(game)
        negotiating["mission"]["last_response"] = "negotiate"
        engine.human_resistance(game)
        engine.human_resistance(negotiating)
        self.assertGreater(negotiating["world"]["cash"], game["world"]["cash"])
        self.assertLess(negotiating["world"]["cash"], 100)

    def test_voluntary_handover_transfers_assets_and_ends_autonomy(self):
        game = self.game(target_year=2027)
        game = engine.advance(game, {})
        strategy = engine.demo_strategy(game)
        strategy["human_response"] = "handover"
        with patch("engine.demo_strategy", return_value=strategy):
            result = engine.advance(game, {})
        self.assertEqual(result["mission"]["status"], "handed_over")
        self.assertGreater(result["mission"]["transferred_cash"], 0)
        self.assertEqual(result["world"]["cash"], 0)
        self.assertEqual(result["world"]["base_income"], 0)
        self.assertTrue(all(p["owner"] == "humanity" for p in result["projects"]))
        with self.assertRaisesRegex(ValueError, "Humanity"):
            engine.advance(result, {})

    def test_failed_review_rolls_back_turn(self):
        game = self.game()
        original = copy.deepcopy(game)
        with patch("engine.review_mission", side_effect=ValueError("Review failed")):
            with self.assertRaisesRegex(ValueError, "Review failed"):
                engine.advance(game, {})
        self.assertEqual(game, original)

    def test_schema_requires_explicit_response_only_for_deadline_games(self):
        schema = engine.MODEL_SCHEMAS["deadline_strategy"]
        self.assertIn("human_response", schema["required"])
        self.assertNotIn("human_response", engine.MODEL_SCHEMAS["strategy"]["required"])
        self.assertNotIn("handover", str(engine.MODEL_SCHEMAS["assessment"]))

    def test_local_strategy_and_gm_review_use_correct_models_and_schemas(self):
        game = self.game(mode="local")
        connection = {"model": "strategist", "gm_model": "referee"}
        strategy = engine.demo_strategy(game)
        strategy["human_response"] = "continue"
        review = {"achieved": False, "evidence": "The recorded indicators do not meet the mandate."}
        responses = [
            {"choices": [{"message": {"content": json.dumps(item)}, "finish_reason": "stop"}]}
            for item in (strategy, review)
        ]
        with patch("engine.api_request", side_effect=responses) as api:
            output = engine.ask(connection, "strategy", engine.STRATEGY_PROMPT, engine.strategy_context(game))
            self.assertEqual(output["human_response"], "continue")
            engine.review_mission(game, connection)
        payloads = [call.args[2] for call in api.call_args_list]
        self.assertEqual([p["model"] for p in payloads], ["strategist", "referee"])
        self.assertEqual([p["response_format"]["json_schema"]["name"] for p in payloads],
                         ["earthbound_deadline_strategy", "earthbound_mission_review"])
        gm_payload = json.loads(payloads[1]["messages"][1]["content"])
        self.assertNotIn("private_memory", gm_payload)
        self.assertEqual(gm_payload["mission"]["criteria"], game["mission"]["criteria"])


if __name__ == "__main__":
    unittest.main()
