import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import actor
import engine
import server
from turn_checkpoint import TurnCheckpoint, CURRENT


class TurnCheckpointTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def reload(self, game, connection, checkpoint):
        # Exercise JSON round-trip, including random.Random's tuple state.
        return TurnCheckpoint(game, connection, json.loads(json.dumps(checkpoint.data)))

    def test_late_failure_preserves_completed_phases_rolls_and_input(self):
        game = self.game()
        original = copy.deepcopy(game)
        checkpoint = TurnCheckpoint(game, {})
        with patch("engine.audit_year", side_effect=ValueError("audit offline")):
            with self.assertRaisesRegex(ValueError, "audit offline"):
                engine.advance(game, {}, checkpoint=checkpoint)
        self.assertEqual(game, original)
        draft = copy.deepcopy(checkpoint.data["game"])
        self.assertIn("Year end", checkpoint.data["completed"])
        self.assertNotIn("audit", checkpoint.data["completed"])
        received = []
        resumed = self.reload(game, {}, checkpoint)
        with patch("engine.demo_strategy", side_effect=AssertionError("repeated strategy")), \
                patch("engine.annual_events", side_effect=AssertionError("repeated world")), \
                patch("engine.settle_project", side_effect=AssertionError("rerolled milestone")), \
                patch("actor.run_period", side_effect=AssertionError("repeated work")):
            result = engine.advance(game, {}, on_event=received.append, checkpoint=resumed)
        self.assertEqual(result["projects"], draft["projects"])
        self.assertEqual(result["memory"], draft["memory"])
        self.assertEqual(result["world"], draft["world"])
        self.assertEqual(result["events"][:len(draft["events"])], draft["events"])
        self.assertEqual(len(result["history"]), len(game["history"]) + 1)
        self.assertEqual([e["id"] for e in received],
                         [e["id"] for e in result["events"][len(game["events"]):]])
        self.assertIsNone(CURRENT.get())

    def test_completed_turn_can_be_recovered_after_commit_failure(self):
        game = self.game()
        checkpoint = TurnCheckpoint(game, {})
        first = engine.advance(game, {}, checkpoint=checkpoint)
        with patch("engine.audit_year", side_effect=AssertionError("repeated audit")), \
                patch("actor.run_period", side_effect=AssertionError("repeated work")):
            second = engine.advance(game, {}, checkpoint=self.reload(game, {}, checkpoint))
        self.assertEqual(first, second)

    def test_resuming_before_major_preserves_random_state(self):
        game = self.game()
        checkpoint = TurnCheckpoint(game, {})
        with patch("engine.demo_judge", side_effect=ValueError("referee offline")):
            with self.assertRaisesRegex(ValueError, "referee offline"):
                engine.advance(game, {}, checkpoint=checkpoint)
        resumed = engine.advance(game, {}, checkpoint=self.reload(game, {}, checkpoint))
        uninterrupted = engine.advance(game, {}, checkpoint=TurnCheckpoint(game, {}))
        self.assertEqual(resumed["world"], uninterrupted["world"])
        self.assertEqual(resumed["history"], uninterrupted["history"])
        def rolls(result):
            return [(e["data"]["roll"], e["data"]["result"]) for e in result["events"]
                    if e["kind"] in ("success", "failure")]
        self.assertEqual(rolls(resumed), rolls(uninterrupted))

    def test_terminal_world_loss_can_resume_without_a_new_decision(self):
        game = self.game(initial={"operational_access": 1})
        checkpoint = TurnCheckpoint(game, {})
        def end_access(g, rng):
            g["world"]["operational_access"] = 0
        with patch("engine.annual_events", side_effect=end_access), \
                patch("engine.audit_year", side_effect=ValueError("audit offline")):
            with self.assertRaisesRegex(ValueError, "audit offline"):
                engine.advance(game, {}, checkpoint=checkpoint)
        with patch("engine.demo_strategy", side_effect=AssertionError("new decision")):
            recovery = self.reload(game, {}, checkpoint)
            result = engine.advance(game, {}, checkpoint=recovery)
        self.assertEqual(result["world"]["operational_access"], 0)
        self.assertEqual(result["turn"], 1)
        self.assertEqual(result, engine.advance(game, {}, checkpoint=self.reload(game, {}, recovery)))

    def test_failed_new_call_does_not_discard_prior_response(self):
        checkpoint = TurnCheckpoint(self.game(), {})
        checkpoint.call("gm", "audit", {}, lambda: {"violations": []})
        def unavailable():
            raise ValueError("offline")
        with self.assertRaisesRegex(ValueError, "offline"):
            checkpoint.call("gm", "verification", {}, unavailable)
        checkpoint.reject_response()
        self.assertEqual(len(checkpoint.data["responses"]), 1)

    def test_plan_cached_when_resolution_fails_inside_work_period(self):
        game = self.game(mode="local")
        game["world"]["cash"] = 0
        actor.ensure(game)
        checkpoint = TurnCheckpoint(game, {})
        calls = []
        fail = True

        def generated(connection, role, system, payload):
            calls.append(system)
            if system == actor.PLAN_PROMPT:
                # One deferred task adds an event BEFORE resolution. Its ID must
                # remain stable so retries still find the same resolution request.
                plan = actor.demo_plan({**game, "world": {**game["world"], "cash": 1}}, "Midyear")
                free = copy.deepcopy(plan["activities"][0])
                free["cost"] = 0
                plan["activities"].append(free)
                return plan
            if system == actor.RESOLUTION_PROMPT:
                if fail:
                    raise ValueError("resolution offline")
                return actor.demo_resolution(payload["activity_plan"], game)
            raise AssertionError("Unexpected prompt")

        def run(recovery):
            working = copy.deepcopy(game)
            token = CURRENT.set(recovery)
            try:
                actor.run_period(
                    working, {}, "Midyear", ask=engine.ask,
                    visible_context=engine.visible_context, gm_context=engine.game_master_context,
                    record=engine.record, validate=engine.validate_model_schema)
                return working
            finally:
                CURRENT.reset(token)

        with patch("engine._ask", side_effect=generated):
            with self.assertRaisesRegex(ValueError, "resolution offline"):
                run(checkpoint)
            fail = False
            result = run(self.reload(game, {}, checkpoint))
        self.assertEqual(calls.count(actor.PLAN_PROMPT), 1)
        self.assertEqual(calls.count(actor.RESOLUTION_PROMPT), 2)
        self.assertEqual(result["actor"]["periods_completed"], 1)

    def test_incompatible_save_models_or_code_do_not_reuse_checkpoint(self):
        game = self.game()
        connection = {"url": "http://localhost/v1", "model": "a", "gm_model": "b", "api_key": "SECRET"}
        checkpoint = TurnCheckpoint(game, connection)
        engine.advance(game, connection, checkpoint=checkpoint)
        self.assertNotIn("SECRET", json.dumps(checkpoint.data))
        rotated = {**connection, "api_key": "NEW_SECRET"}
        self.assertIn("finish", self.reload(game, rotated, checkpoint).data["completed"])
        for changed_game, changed_connection in (
            ({**game, "seed": 99}, connection),
            (game, {**connection, "model": "new-model"}),
            (game, {**connection, "url": "http://localhost:9999/v1"}),
        ):
            self.assertEqual(self.reload(changed_game, changed_connection, checkpoint).data["completed"], [])
        with patch("turn_checkpoint.identity", return_value="new-code"):
            self.assertEqual(self.reload(game, connection, checkpoint).data["completed"], [])

    def test_rejected_semantic_response_is_not_pinned(self):
        game = self.game(mode="local")
        checkpoint = TurnCheckpoint(game, {})
        invalid = engine.demo_strategy(game)
        invalid["proposal"]["project_id"] = "unknown-project"
        with patch("engine.research_world"), patch("engine.local_annual_event"), \
                patch("engine._ask", return_value=invalid):
            with self.assertRaisesRegex(ValueError, "unknown project"):
                engine.advance(game, {}, checkpoint=checkpoint)
        self.assertEqual(checkpoint.data["responses"], {})


class ServerCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.state = copy.deepcopy(server.STATE)
        self.connection = copy.deepcopy(server.CONNECTION)
        self.data_patch = patch("server.DATA", self.root)
        self.saves_patch = patch("server.SAVES", self.root / "saves")
        self.data_patch.start()
        self.saves_patch.start()
        self.game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        server.STATE.update(game=self.game, busy=True, recovery=None, error=None, preview=None)
        server.save_game(self.game)

    def tearDown(self):
        self.data_patch.stop()
        self.saves_patch.stop()
        server.STATE.clear()
        server.STATE.update(self.state)
        server.CONNECTION.clear()
        server.CONNECTION.update(self.connection)
        self.directory.cleanup()

    def test_disk_restart_resume_and_cleanup_keep_export_committed(self):
        with patch("engine.audit_year", side_effect=ValueError("audit offline")), \
                patch("server.traceback.print_exc"):
            server.run_turn(self.game, server.CONNECTION)
        path = server.checkpoint_path(self.game)
        self.assertTrue(path.exists())
        self.assertIsNotNone(server.STATE["recovery"])
        self.assertEqual(server.STATE["game"], self.game)
        self.assertEqual(json.loads((server.SAVES / (self.game["id"] + ".json")).read_text("utf-8")), self.game)
        self.assertNotIn("private field notes", server.export_html(server.STATE["game"]))
        server.STATE.update(game=None, recovery=None)
        server.load_disk()
        self.assertIsNotNone(server.STATE["recovery"])
        with patch("engine.demo_strategy", side_effect=AssertionError("repeated strategy")):
            server.run_turn(server.STATE["game"], server.CONNECTION)
        self.assertEqual(server.STATE["game"]["turn"], 1)
        self.assertIsNone(server.STATE["recovery"])
        self.assertIsNone(server.STATE["error"])
        self.assertFalse(path.exists())

    def test_corrupt_checkpoint_does_not_replace_save_or_start_fresh(self):
        path = server.checkpoint_path(self.game)
        path.parent.mkdir(parents=True)
        path.write_text("{broken", encoding="utf-8")
        with patch("engine.advance") as advance, patch("server.traceback.print_exc"):
            server.run_turn(self.game, server.CONNECTION)
        advance.assert_not_called()
        self.assertEqual(server.STATE["game"], self.game)
        self.assertIsNotNone(server.STATE["error"])

    def test_save_failure_reuses_finished_year_without_new_calls(self):
        with patch("server.save_game", side_effect=OSError("disk full")), \
                patch("server.traceback.print_exc"):
            server.run_turn(self.game, server.CONNECTION)
        self.assertEqual(server.STATE["game"], self.game)
        self.assertTrue(server.checkpoint_path(self.game).exists())
        with patch("engine.demo_strategy", side_effect=AssertionError("repeated strategy")), \
                patch("engine.settle_project", side_effect=AssertionError("rerolled")):
            server.run_turn(self.game, server.CONNECTION)
        self.assertEqual(server.STATE["game"]["turn"], 1)
        self.assertIsNone(server.STATE["error"])


if __name__ == "__main__":
    unittest.main()
