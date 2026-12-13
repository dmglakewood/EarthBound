import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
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


if __name__ == "__main__":
    unittest.main()
