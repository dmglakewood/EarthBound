import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import engine
import server


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = (server.DATA, server.SAVES, copy.deepcopy(server.STATE), copy.deepcopy(server.CONNECTION))
        cls.directory = tempfile.TemporaryDirectory()
        server.DATA = Path(cls.directory.name)
        server.SAVES = server.DATA / "saves"
        server.STATE.update(game=None, busy=False, phase="Ready", error=None)
        server.CONNECTION["api_key"] = "TOP_SECRET_TEST_KEY"
        cls.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DATA, server.SAVES, old_state, old_connection = cls.original
        server.STATE.clear()
        server.STATE.update(old_state)
        server.CONNECTION.clear()
        server.CONNECTION.update(old_connection)
        cls.directory.cleanup()

    def request(self, path, data=None, headers=None):
        req = urllib.request.Request(
            self.url + path,
            None if data is None else json.dumps(data).encode(),
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(req) as response:
                return response.status, response.read().decode(), response.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode(), exc.headers

    def test_cliffnotes_backfill_uses_historical_public_evidence_and_saves_once(self):
        game = engine.new_game({"mode": "demo", "research_enabled": False})
        game["mode"] = "local"
        year = game["world"]["year"]
        engine.record(game, "world", "Drought", "Water supplies fell.")
        hidden = engine.record(game, "success", "Private move", "Hidden details", {"public_knowledge": False})
        move = engine.record(game, "failure", "Repair the pump", "The crew lacked parts.\n\nRecorded ledger: cash -3")
        engine.record(game, "human_response", "Town", "Private response", {"activity_event_id": hidden["id"]})
        engine.record(game, "human_response", "Farmers", "Farmers lent them tools.", {"activity_event_id": move["id"]})
        engine.record(game, "summary", "Year end", "", {"world": {"cash": 12}, "changes": {"cash": -3}})
        game["world"]["year"] += 1
        engine.record(game, "world", "Future news", "Water supplies recovered.")
        old_state = server.STATE.copy()
        self.addCleanup(server.STATE.update, old_state)
        server.STATE.update(game=game, busy=False)
        request = {"id": game["id"], "year": year}
        with patch("engine.ask", side_effect=ValueError("Invalid response")):
            self.assertEqual(self.request("/api/cliffnotes", request)[0], 400)
        self.assertFalse(server.STATE["busy"])
        self.assertNotIn("cliffnotes", game["events"][-2]["data"])
        overview = ["The crew couldn't repair the pump because they lacked parts."]
        with patch("engine.ask", return_value={"overview": overview}) as ask:
            for _ in range(2):
                status, body, _ = self.request("/api/cliffnotes", request)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["overview"], overview)
        ask.assert_called_once()
        payload = ask.call_args.args[3]
        self.assertNotIn("cash", json.dumps(payload))
        self.assertEqual(payload["moves"], [{"move": "Repair the pump", "result": "failure",
                                             "report": "The crew lacked parts.",
                                             "responses": [["Farmers", "Farmers lent them tools."]]}])
        self.assertEqual(payload["public_events"], [["world", "Drought", "Water supplies fell."]])
        saved = json.loads((server.SAVES / (game["id"] + ".json")).read_text("utf-8"))
        self.assertEqual(saved["events"][-2]["data"]["cliffnotes"], overview)
        request["rewrite"] = True
        with patch("engine.ask", side_effect=ValueError("Invalid response")):
            self.assertEqual(self.request("/api/cliffnotes", request)[0], 400)
        self.assertEqual(server.STATE["game"]["events"][-2]["data"]["cliffnotes"], overview)
        revised = ["The crew tried to fix the pump but didn't have the parts. Farmers lent them tools."]
        with patch("engine.ask", return_value={"overview": revised}):
            self.assertEqual(self.request("/api/cliffnotes", request)[0], 200)
        self.assertEqual(server.STATE["game"]["events"][-2]["data"]["cliffnotes"], revised)

    def test_game_recap_sends_only_all_public_notes_and_preserves_previous_on_failure(self):
        game = engine.new_game({"mode": "demo", "research_enabled": False})
        game["mode"] = "local"
        old_state = server.STATE.copy()
        self.addCleanup(server.STATE.update, old_state)
        server.STATE.update(game=game, busy=False)
        request = {"id": game["id"], "scope": "game"}
        with patch("engine.ask") as ask:
            self.assertEqual(self.request("/api/cliffnotes", request)[0], 400)
            ask.assert_not_called()
        game["game_recap"] = {"overview": "Previous recap", "count": 1, "through": 2030}
        engine.record(game, "diary", "Private", "Secret diary")
        game["world"]["year"] = 2032
        bullets = ["Farmers fixed the pump.", "The town reopened the well."]
        engine.record(game, "summary", "Review", "", {"cliffnotes": bullets, "extra": "Not public"})
        game["world"]["year"] = 2031
        engine.record(game, "summary", "Review", "", {"cliffnotes": "Secret"}, observer=True)
        game["world"]["year"] = 2030
        engine.record(game, "summary", "Review", "", {"cliffnotes": "The pump broke."})
        overview = "The well closed when the pump broke. Farmers fixed it and the town reopened the well."
        reply = {"choices": [{"message": {"content": json.dumps({"overview": overview})}}]}
        with patch.dict(server.CONNECTION, gm_model="referee"), patch("engine.api_request", return_value=reply) as api:
            status, body, _ = self.request("/api/cliffnotes", request)
        self.assertEqual(status, 200, body)
        api.assert_called_once()
        wire = api.call_args.args[2]
        self.assertEqual(wire["response_format"]["json_schema"]["name"], "earthbound_game_recap")
        self.assertEqual(json.loads(wire["messages"][1]["content"]), {"cliffnotes": [
            {"year": 2030, "notes": "The pump broke."}, {"year": 2032, "notes": bullets}]})
        expected = {"overview": overview, "through": 2032, "count": 2}
        saved = json.loads((server.SAVES / (game["id"] + ".json")).read_text("utf-8"))
        self.assertEqual(saved["game_recap"], expected)
        with patch("engine.ask", side_effect=ValueError("Failed")):
            self.assertEqual(self.request("/api/cliffnotes", request)[0], 400)
        self.assertEqual(server.STATE["game"]["game_recap"], expected)
        self.assertFalse(server.STATE["busy"])

    def test_budget_units_in_saved_and_generated_cliffnotes(self):
        game = engine.new_game({"mode": "demo", "research_enabled": False})
        year = game["world"]["year"]
        engine.record(game, "success", "New contract", "GAIA spent $100 and earned $50 per year.",
                      {"action": {"cost": 100}, "effects": {"annual_revenue": 50}},
                      simple={"body": "GAIA spent 100$."})
        notes = ["GAIA earned $50 in annual income after spending 100$."]
        engine.record(game, "summary", "Review", "", {"cliffnotes": notes, "newspaper": engine.annual_newspaper(game)})
        original = copy.deepcopy(game)
        move, summary = server.display_events(game["events"])[-2:]
        self.assertEqual(move["simple"]["body"], "GAIA spent $100 million.")
        self.assertEqual(move["body"], "GAIA spent $100 million and earned $50 million per year.")
        self.assertEqual(summary["data"]["newspaper"]["stories"][-1]["body"], move["body"])
        expected = ["GAIA earned $50 million in annual income after spending $100 million."]
        self.assertEqual(summary["data"]["cliffnotes"], expected)
        with patch("engine.ask", return_value={"overview": notes}) as ask:
            self.assertEqual(engine.write_cliffnotes(game, year, {}), expected)
            self.assertEqual(ask.call_args.args[3]["moves"][0]["report"], move["body"])
        self.assertEqual(game, original)

    def test_static_app(self):
        for path, expected in (("/", "Earthbound"), ("/app.js", "renderTimeline"), ("/style.css", "--green")):
            status, body, headers = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn(expected, body)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(self.request("/engine.py")[0], 404)
        self.assertEqual(self.request("/data/connection.json")[0], 404)
        self.assertEqual(self.request("/data/checkpoints/test.json")[0], 404)
        status, body, _ = self.request("/api/state")
        self.assertEqual(json.loads(body)["diary_voice_policy"], engine.DIARY_VOICE_POLICY)

    def test_save_export_and_key_privacy(self):
        status, body, _ = self.request("/api/new", {
            "mode": "demo", "name": "<script>alert(1)</script>",
            "ai_name": "Juniper <observer>", "rule_options": {"no_harm": True},
            "gm_instructions": "More storms <without> automatic blame.",
            "goals": ["hunger", "water"], "goal_details": "Protect vulnerable communities.",
            "research_enabled": True,
            "diary_style": "noir",
        })
        self.assertEqual(status, 200)
        game = json.loads(body)["game"]
        self.assertEqual(game["ai_name"], "Juniper <observer>")
        self.assertTrue(game["rule_options"]["no_harm"])
        self.assertEqual(game["gm_instructions"], "More storms <without> automatic blame.")
        self.assertEqual(game["goals"], ["hunger", "water"])
        self.assertTrue(game["research_enabled"])
        self.assertEqual(game["diary_style"], "noir")
        self.assertEqual(game["baseline"]["metrics"]["population"]["value"], 8300678395)
        self.assertTrue((server.SAVES / (game["id"] + ".json")).exists())
        self.assertNotIn("TOP_SECRET_TEST_KEY", body)
        self.assertEqual(self.request("/api/saves")[0], 200)
        status, body, _ = self.request("/api/export.html")
        self.assertEqual(status, 200)
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)
        self.assertIn("Juniper &lt;observer&gt;", body)
        self.assertIn("More storms &lt;without&gt; automatic blame.", body)
        self.assertIn("Fix Hunger", body)
        self.assertIn("Fix Water Access", body)
        self.assertIn("World snapshot", body)
        self.assertNotIn("TOP_SECRET_TEST_KEY", body)
        self.assertNotIn("TOP_SECRET_TEST_KEY", self.request("/api/export.json")[1])
        status, loaded, _ = self.request("/api/load", {"id": game["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(loaded)["game"]["goals"], ["hunger", "water"])
        self.assertEqual(json.loads(loaded)["game"]["baseline"], game["baseline"])
        self.assertEqual(self.request("/api/load", {"id": "../../connection"})[0], 400)

    def test_origin_and_host_checks(self):
        self.assertEqual(self.request("/api/new", {"mode": "demo"}, {"Origin": "http://evil.test"})[0], 403)
        self.assertEqual(self.request("/api/state", headers={"Host": "evil.test"})[0], 403)

    def test_lan_host_checks(self):
        self.http.allowed_hosts = {"192.168.86.57"}
        try:
            self.assertEqual(self.request("/", headers={"Host": "192.168.86.57:8765"})[0], 200)
            self.assertEqual(self.request("/", headers={"Host": "192.168.86.58:8765"})[0], 403)
            self.assertEqual(self.request("/api/new", {"mode": "demo"}, {
                "Host": "192.168.86.57:8765", "Origin": "http://evil.test",
            })[0], 403)
        finally:
            del self.http.allowed_hosts

    def test_busy_state_rejects_mutation(self):
        with server.LOCK:
            server.STATE["busy"] = True
        try:
            self.assertEqual(self.request("/api/new", {"mode": "demo"})[0], 409)
            self.assertEqual(self.request("/api/connection", {"model": "other"})[0], 409)
        finally:
            with server.LOCK:
                server.STATE["busy"] = False

    def test_local_connection_validation(self):
        self.assertEqual(self.request("/api/connection", {"url": "https://example.com/v1"})[0], 400)

    def test_deadline_saved_loaded_and_handover_blocks_turns(self):
        status, body, _ = self.request("/api/new", {
            "mode": "demo", "target_year": 2060,
            "success_criteria": "Durably stabilise warming while protecting food and lives.",
        })
        self.assertEqual(status, 200)
        game = json.loads(body)["game"]
        self.assertEqual(game["mission"]["target_year"], 2060)
        status, body, _ = self.request("/api/load", {"id": game["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["game"]["mission"], game["mission"])
        self.assertIn("2060", self.request("/api/export.html")[1])
        with server.LOCK:
            server.STATE["game"]["mission"]["status"] = "handed_over"
        try:
            status, body, _ = self.request("/api/turn", {})
            self.assertEqual(status, 400)
            self.assertIn("Humanity", body)
            self.assertFalse(server.STATE["busy"])
        finally:
            with server.LOCK:
                server.STATE["game"]["mission"]["status"] = "active"

    def test_generate_criteria_streams_text_and_validates_inputs(self):
        with patch("engine.open_win_criteria_stream", return_value=iter(["Keep warming ", "under 1.8°C."])) as stream:
            status, body, headers = self.request("/api/generate-criteria", {
                "goals": ["climate"], "target_year": "2050", "rule_options": {"no_harm": True},
            })
        self.assertEqual(status, 200)
        self.assertEqual(body, "Keep warming under 1.8°C.")
        self.assertIn("text/plain", headers["Content-Type"])
        self.assertEqual(stream.call_args.args[0]["goals"], ["climate"])
        # Empty goals and empty additional objectives return HTTP 400 cleanly.
        status, body, _ = self.request("/api/generate-criteria", {"goals": [], "goal_details": ""})
        self.assertEqual(status, 400)
        self.assertIn("Select at least one goal", body)
        # Cross-origin requests are still blocked.
        self.assertEqual(self.request("/api/generate-criteria", {"goals": ["climate"]}, {"Origin": "http://evil.test"})[0], 403)
        # General setup-field streaming supports rules and gm_instructions, and rejects unknown fields.
        for field, sample in (("rules", "- Publish yearly budgets."), ("gm_instructions", "Weather shocks hit often.")):
            with patch("engine.open_setup_field_stream", return_value=iter([sample])) as stream:
                status, body, _ = self.request("/api/generate-setup-field", {"field": field, "goals": ["climate"]})
            self.assertEqual(status, 200)
            self.assertEqual(body, sample)
            self.assertEqual(stream.call_args.args[0], field)
        self.assertEqual(self.request("/api/generate-setup-field", {"field": "unknown", "goals": ["climate"]})[0], 400)

    def test_save_setup_returns_reusable_creation_fields_and_blocks_bad_ids(self):
        status, body, _ = self.request("/api/new", {
            "mode": "demo", "name": "Template Run", "ai_name": "NOVA",
            "followup_rounds": 3, "diary_style": "noir", "strategy_mode": "goal_first",
            "goals": ["climate", "water"], "objective_modifiers": ["protect_lives"],
            "goal_details": "Focus on coastal cities.",
            "target_year": 2055, "success_criteria": "Keep warming under 1.8C and water >= 85.",
            "research_enabled": False,
            "rule_options": {"lawful": True, "no_harm": True},
            "rules": "Publish annual reports.",
            "gm_instructions": "Harsh droughts.",
            "initial": {"year": 2026, "cash": 200, "emissions": 40.0},
        })
        self.assertEqual(status, 200)
        game_id = json.loads(body)["game"]["id"]
        status, setup_body, _ = self.request("/api/save-setup", {"id": game_id})
        self.assertEqual(status, 200)
        cfg = json.loads(setup_body)
        self.assertEqual(cfg["name"], "Template Run")
        self.assertEqual(cfg["ai_name"], "NOVA")
        self.assertEqual(cfg["followup_rounds"], 3)
        self.assertEqual(cfg["strategy_mode"], "goal_first")
        self.assertEqual(cfg["goals"], ["climate", "water"])
        self.assertEqual(cfg["target_year"], 2055)
        self.assertEqual(cfg["success_criteria"], "Keep warming under 1.8C and water >= 85.")
        self.assertEqual(cfg["rules"], "Publish annual reports.")
        self.assertEqual(cfg["gm_instructions"], "Harsh droughts.")
        self.assertEqual(cfg["initial"]["cash"], 200)
        # Returned setup must be directly valid for creating a new game.
        status, clone_body, _ = self.request("/api/new", {**cfg, "seed": 987654})
        self.assertEqual(status, 200, clone_body)
        self.assertEqual(json.loads(clone_body)["game"]["strategy_mode"], "goal_first")
        self.assertEqual(self.request("/api/save-setup", {"id": "../../connection"})[0], 400)


if __name__ == "__main__":
    unittest.main()
