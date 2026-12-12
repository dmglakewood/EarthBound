import json
import unittest
from unittest.mock import patch

import engine
import newspaper
import server


class NewspaperTests(unittest.TestCase):
    def test_every_completed_year_gets_an_evidence_based_edition(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False})
        with patch("engine.ask") as ask:
            for _ in range(3):
                game = engine.advance(game, {})
        ask.assert_not_called()
        summaries = [e for e in game["events"] if e["kind"] == "summary"]
        self.assertEqual(len(summaries), 3)
        for event in summaries:
            edition = event["data"]["newspaper"]
            self.assertTrue(edition["stories"])
            ids = {s["event_id"] for s in edition["stories"] + edition["reactions"]}
            self.assertTrue(all(e["year"] == event["year"] for e in game["events"] if e["id"] in ids))

    def test_private_material_and_other_years_are_excluded(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo"})
        engine.record(game, "diary", "Private", "PRIVATE_DIARY")
        engine.record(game, "world", "Hidden", "OBSERVER_SECRET", observer=True)
        engine.record(game, "proposal", "Not executed", "UNEXECUTED_PLAN")
        engine.record(game, "human_response", "Communities / resist", "Residents remain worried.")
        public = engine.record(game, "world", "<script>headline</script>", "A flood damaged crops.")
        edition = newspaper.build(game["events"], game["world"]["year"])
        encoded = json.dumps(edition)
        for secret in ("PRIVATE_DIARY", "OBSERVER_SECRET", "UNEXECUTED_PLAN"):
            self.assertNotIn(secret, encoded)
        self.assertIn("Residents remain worried.", encoded)
        self.assertIn(public["id"], encoded)
        self.assertEqual(newspaper.build(game["events"], 2200)["stories"], [])

    def test_export_and_legacy_editions_escape_text(self):
        game = engine.new_game({"simulation_version": 1, "mode": "demo"})
        engine.record(game, "world", "<script>headline</script>", "A & B")
        summary = engine.record(game, "summary", "Review", "Ledger", {"world": {}, "changes": {}})
        rendered = newspaper.export_edition(summary, game["events"])
        self.assertIn("The Earthbound Gazette", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("The Earthbound Gazette", server.export_html(game))


if __name__ == "__main__":
    unittest.main()
