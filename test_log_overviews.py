import copy
import unittest
from unittest.mock import patch

import engine


class LogOverviewTests(unittest.TestCase):
    def test_overviews_preserve_text_and_separate_private_records(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        game["mode"] = "local"
        public = engine.record(game, "world", "Public event", "The entire original report.", {"support": -2})
        hidden = engine.record(game, "hidden", "Secret", "Observer secret.", observer=True)
        diary = engine.record(game, "diary", "Diary", "Private feelings.")
        research = engine.record(game, "research", "Reference data", "Source details.", {"status": "sourced"})
        originals = copy.deepcopy([public, hidden, diary])

        with patch("engine.ask") as ask:
            engine.add_log_overviews(game, [public, hidden, diary, research], {})
        ask.assert_not_called()
        for event, original in zip([public, hidden], originals):
            self.assertEqual(event["overview"], original["body"])
            self.assertEqual({k: v for k, v in event.items() if k != "overview"}, original)
        self.assertEqual(diary, originals[2])
        self.assertNotIn("overview", research)

    def test_long_entries_use_local_excerpt_without_overwriting_existing_recaps(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo"})
        game["mode"] = "local"
        events = [engine.record(game, "world", "One", "A change occurred. " + "Details " * 90),
                  engine.record(game, "world", "Two", "Original")]
        events[1]["overview"] = "Existing recap."
        with patch("engine.ask") as ask:
            engine.add_log_overviews(game, events, {})
        ask.assert_not_called()
        self.assertEqual(events[0]["overview"], "A change occurred. Read full entry for details.")
        self.assertEqual(events[1]["overview"], "Existing recap.")
        self.assertLessEqual(len(events[0]["overview"]), 320)

    def test_only_new_entries_are_summarised_when_advancing(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        old_ids = {e["id"] for e in game["events"]}
        game["mode"] = "local"
        strategy = engine.demo_strategy(game)
        assessment = engine.demo_judge(engine.clean_proposal(strategy["proposal"], game), game)
        with patch("engine.local_annual_event"), patch("engine.audit_year"), \
                patch("actor.run_period"), \
                patch("engine.ask", side_effect=[strategy, assessment, {"overview": ["The year saw a major effort to address the mandate."]}]), \
                patch("engine.add_log_overviews") as summarise:
            result = engine.advance(game, {})
        passed = summarise.call_args.args[1]
        self.assertTrue(passed)
        self.assertFalse(old_ids & {e["id"] for e in passed})
        self.assertEqual(result["events"][:len(game["events"])], game["events"])

    def test_demo_does_not_call_model(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo"})
        with patch("engine.ask") as ask:
            engine.add_log_overviews(game, game["events"], {})
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
