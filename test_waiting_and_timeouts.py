import json
import unittest
import urllib.error
from unittest.mock import patch

import adaptive
import engine
import performance


class WaitingAndTimeoutTests(unittest.TestCase):
    def game(self):
        return engine.new_game({"mode": "demo", "research_enabled": False})

    def context(self, game, diary_only=False):
        context = adaptive.packet(game, engine)
        context.update(actor_ids=list(game["simulation"]["humans"]), project_ids=[], diary_only=diary_only)
        return context

    def test_zero_effort_wait_is_valid_but_zero_effort_attempt_is_not(self):
        game = self.game()
        context = self.context(game)
        plan = adaptive.demo_plan(game, False)
        plan["action"].update(wait=True, effort=0, cost=0)
        engine.validate_model_schema(plan, adaptive.PLAN_SCHEMA)
        adaptive.validate_plan(plan, context)
        plan["action"]["wait"] = False
        with self.assertRaisesRegex(ValueError, "at least 1 effort"):
            adaptive.validate_plan(plan, context)

    def test_diary_only_wire_never_asks_the_model_to_invent_an_action(self):
        game = self.game()
        context = self.context(game, diary_only=True)
        schema, _ = adaptive.plan_wire_schema(context)
        wire = adaptive.compact_plan_wire_schema(schema, context)
        self.assertEqual(set(wire["properties"]), {"diary", "strategy"})
        plan = adaptive.demo_plan(game, False)
        compact = {"diary": plan["diary"], "strategy": plan["strategy"]}
        expanded = adaptive.expand_plan_output(compact, context)
        engine.validate_model_schema(expanded, adaptive.PLAN_SCHEMA)
        adaptive.validate_plan(expanded, context)
        self.assertTrue(expanded["action"]["wait"])
        self.assertEqual(expanded["action"]["effort"], 0)
        self.assertEqual(expanded["action"]["cost"], 0)
        self.assertEqual(compact, {"diary": plan["diary"], "strategy": plan["strategy"]})

    def test_diary_only_live_response_is_accepted_on_first_attempt(self):
        game = self.game()
        context = self.context(game, diary_only=True)
        plan = adaptive.demo_plan(game, False)
        compact = {"diary": plan["diary"], "strategy": plan["strategy"]}
        reply = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(compact)}}]}
        with patch("engine.api_request", return_value=reply) as api:
            result = engine.ask({"model": "planner"}, "adaptive_player", adaptive.PLAYER_PROMPT, context)
        self.assertEqual(api.call_count, 1)
        self.assertTrue(result["action"]["wait"])
        self.assertEqual(result["action"]["effort"], 0)

    def test_diary_only_does_not_accept_an_explicit_competing_move(self):
        game = self.game()
        context = self.context(game, diary_only=True)
        plan = adaptive.demo_plan(game, False)
        expanded = adaptive.expand_plan_output(plan, context)
        self.assertEqual(expanded["action"], plan["action"])
        with self.assertRaisesRegex(ValueError, "diary only"):
            adaptive.validate_plan(expanded, context)

    def test_larger_per_request_timeout_stays_within_attempt_budget(self):
        for seconds, expected_maximum in ((600, 300), (70, 70)):
            captured = []
            budget = performance.Budget(seconds=seconds)
            budget.request(lambda timeout: captured.append(timeout) or {}, "adaptive_player", {})
            self.assertGreater(captured[0], expected_maximum - 1)
            self.assertLessEqual(captured[0], expected_maximum)
            self.assertEqual(budget.seconds, seconds)
            self.assertEqual(budget.limit, 24)

    def test_timeout_and_connection_failure_have_different_messages(self):
        connection = {"url": "http://127.0.0.1:8085/v1"}
        for error in (TimeoutError(), urllib.error.URLError(TimeoutError())):
            with patch("engine.urllib.request.build_opener") as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(ValueError, "timed out after 300s"):
                    engine.api_request(connection, "/chat/completions", {}, timeout=300)
        with patch("engine.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = urllib.error.URLError(ConnectionRefusedError())
            with self.assertRaisesRegex(ValueError, "Could not connect"):
                engine.api_request(connection, "/chat/completions", {})


if __name__ == "__main__":
    unittest.main()
