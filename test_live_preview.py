import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import server


class EnginePreviewTests(unittest.TestCase):
    def game(self):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})

    def test_completed_entries_arrive_before_turn_returns_without_mutating_save(self):
        game = self.game()
        original = copy.deepcopy(game)
        received = []

        def publish(event):
            self.assertEqual(game, original)
            received.append(event)

        result = engine.advance(game, {}, on_event=publish)
        new_entries = result["events"][len(game["events"]):]
        self.assertEqual([e["id"] for e in received], [e["id"] for e in new_entries])
        self.assertGreater(len(received), 5)
        self.assertTrue(all(e["year"] == game["world"]["year"] + 1 for e in received))
        received[0]["body"] = "Modified preview"
        self.assertNotEqual(new_entries[0]["body"], received[0]["body"])

    def test_failure_preserves_save_and_unsubscribes_callback(self):
        game = self.game()
        original = copy.deepcopy(game)
        received = []
        with patch("actor.run_period", side_effect=ValueError("Later phase failed")):
            with self.assertRaisesRegex(ValueError, "Later phase failed"):
                engine.advance(game, {}, on_event=received.append)
        self.assertTrue(received)
        self.assertEqual(game, original)
        count = len(received)
        engine.record(game, "world", "Outside turn", "No preview subscription.")
        self.assertEqual(len(received), count)

    def test_parallel_turns_do_not_share_callbacks(self):
        def run():
            received = []
            result = engine.advance(self.game(), {}, on_event=received.append)
            return received, result

        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs = list(pool.map(lambda _: run(), range(2)))
        first, second = [{e["id"] for e in entries} for entries, _ in outputs]
        self.assertFalse(first & second)
        for entries, result in outputs:
            self.assertTrue({e["id"] for e in entries}.issubset({e["id"] for e in result["events"]}))


class ServerPreviewTests(unittest.TestCase):
    def setUp(self):
        self.original = copy.deepcopy(server.STATE)
        self.game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        server.STATE.update(game=self.game, busy=True, error=None, preview=None)
        self.directory = tempfile.TemporaryDirectory()
        self.data_patch = patch("server.DATA", Path(self.directory.name))
        self.data_patch.start()

    def tearDown(self):
        self.data_patch.stop()
        self.directory.cleanup()
        server.STATE.clear()
        server.STATE.update(self.original)

    def test_preview_is_separate_from_committed_game_until_successful_save(self):
        seen = {}
        event = {"id": "draft", "year": 2027, "kind": "world", "title": "New dispatch",
                 "body": "A completed report.", "data": {}, "observer_only": False}

        def advance(game, connection, progress, on_event, checkpoint):
            progress("Next model call")
            on_event(event)
            seen.update(copy.deepcopy(server.snapshot()))
            result = copy.deepcopy(game)
            result["events"].append(event)
            result["turn"] += 1
            return result

        with patch("engine.advance", side_effect=advance), patch("server.save_game") as save:
            server.run_turn(self.game, {})
        self.assertEqual(seen["game"], self.game)
        self.assertEqual(seen["preview"]["events"], [event])
        self.assertEqual(seen["preview"]["game_id"], self.game["id"])
        self.assertEqual(seen["preview"]["turn"], self.game["turn"] + 1)
        self.assertEqual(seen["phase"], "Next model call")
        self.assertNotIn("New dispatch", server.export_html(seen["game"]))
        self.assertIsNone(server.STATE["preview"])
        self.assertFalse(server.STATE["busy"])
        self.assertEqual(server.STATE["game"]["events"][-1], event)
        save.assert_called_once_with(server.STATE["game"])

    def test_late_error_discards_preview_and_preserves_committed_game(self):
        def advance(game, connection, progress, on_event, checkpoint):
            on_event({"id": "draft", "body": "Not committed"})
            raise ValueError("Model failed")

        with patch("engine.advance", side_effect=advance), patch("server.save_game") as save, \
                patch("server.traceback.print_exc"):
            server.run_turn(self.game, {})
        save.assert_not_called()
        self.assertEqual(server.STATE["game"], self.game)
        self.assertEqual(server.STATE["error"], "Model failed")
        self.assertIsNone(server.STATE["preview"])
        self.assertFalse(server.STATE["busy"])

    def test_save_failure_also_discards_preview_without_committing(self):
        result = copy.deepcopy(self.game)
        result["turn"] += 1
        with patch("engine.advance", return_value=result), \
                patch("server.save_game", side_effect=OSError("Disk error")), \
                patch("server.traceback.print_exc"):
            server.run_turn(self.game, {})
        self.assertEqual(server.STATE["game"], self.game)
        self.assertIsNone(server.STATE["preview"])
        self.assertEqual(server.STATE["error"], "Disk error")


if __name__ == "__main__":
    unittest.main()
