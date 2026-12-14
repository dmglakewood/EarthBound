import copy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

import engine
import facts


def sourced():
    return {
        "status": "sourced", "value": 8_000_000_000, "unit": "people",
        "reference_year": 2024, "country": "WLD", "indicator": "SP.POP.TOTL",
        "source": "World Bank public API", "source_url": facts.source_url("WLD", "SP.POP.TOTL"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "note": "Latest published observation, not a live count.",
    }


class ConnectorTests(unittest.TestCase):
    def row(self, year="2024", value=8_000_000_000):
        return {
            "date": year, "value": value, "countryiso3code": "WLD",
            "country": {"value": "World"}, "indicator": {"id": "SP.POP.TOTL", "value": "Population, total"},
            "unit": "",
        }

    def test_latest_real_observation_keeps_reference_year_and_units(self):
        rows = [self.row("2023", 7_900_000_000), self.row(),
                self.row("2999", 99), self.row("2025", None)]
        with patch("facts.download_json", return_value=[{"lastupdated": "2026-01-01"}, rows]):
            result = facts.lookup("WLD", "SP.POP.TOTL")
        self.assertEqual(result["value"], 8_000_000_000)
        self.assertEqual(result["reference_year"], 2024)
        self.assertEqual(result["unit"], "people")
        self.assertEqual(result["status"], "sourced")
        self.assertIn("api.worldbank.org", result["source_url"])

    def test_bad_rows_cannot_become_sourced_facts(self):
        malformed = self.row()
        malformed["indicator"] = "bad"
        other_country = self.row()
        other_country["countryiso3code"] = "CHN"
        for rows in ([self.row(value=None)], [self.row(value=float("nan"))],
                     [self.row(value=True)], [malformed], [other_country]):
            with patch("facts.download_json", return_value=[{}, rows]):
                with self.assertRaises(facts.FactLookupError):
                    facts.lookup("WLD", "SP.POP.TOTL")

    def test_model_cannot_supply_an_arbitrary_url(self):
        for country, indicator in (
            ("http://localhost", "SP.POP.TOTL"), ("WLD", "../../secrets"),
            ("WLD", "https://evil.test"), ("", ""),
        ):
            with self.assertRaises(facts.FactLookupError):
                facts.source_url(country, indicator)

    def test_cache_only_reuses_recent_source_records(self):
        fact = sourced()
        self.assertTrue(facts.cache_is_fresh(fact))
        fact["status"] = "estimate"
        self.assertFalse(facts.cache_is_fresh(fact))
        fact = sourced()
        fact["retrieved_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.assertFalse(facts.cache_is_fresh(fact))
        self.assertFalse(facts.cache_is_fresh({}))


class ResearchTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "local", **options})

    def requests(self):
        return {"requests": [{"question": "What is the latest reported world population?",
                              "country": "WLD", "indicator": "SP.POP.TOTL"}]}

    def test_source_success_never_calls_estimator_or_mutates_world(self):
        g = self.game()
        before = copy.deepcopy(g["world"])
        with patch("engine.ask", return_value=self.requests()) as model, patch("facts.lookup", return_value=sourced()) as lookup:
            engine.research_world(g, {}, lambda value: None)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(g["world"], before)
        self.assertEqual(g["facts"]["WLD:SP.POP.TOTL"]["status"], "sourced")
        self.assertEqual(engine.visible_context(g)["real_world_facts"][0]["value"], 8_000_000_000)
        self.assertTrue(any(e["kind"] == "research" for e in g["events"]))

    def test_full_turn_supplies_sourced_facts_to_both_roles(self):
        g = self.game(gm_instructions="PRIVATE_DIRECTOR_INSTRUCTIONS")
        roles = []
        def model(connection, role, system, payload):
            if system == engine.CLIFFNOTES_PROMPT:
                self.assertNotIn("real_world_facts", payload)
                return {"overview": ["A laboratory published its results independently this year."]}
            if system == engine.LOG_OVERVIEW_PROMPT:
                return {"entries": [{"id": e["id"], "overview": "Brief overview."}
                                    for e in payload["entries"]]}
            roles.append(role)
            if role == "research":
                self.assertNotIn("PRIVATE_DIRECTOR_INSTRUCTIONS", str(payload))
                return self.requests()
            self.assertEqual(payload["real_world_facts"][0]["status"], "sourced")
            if role == "strategy":
                self.assertNotIn("PRIVATE_DIRECTOR_INSTRUCTIONS", str(payload))
                return engine.demo_strategy(g)
            if role == "actor":
                self.assertNotIn("PRIVATE_DIRECTOR_INSTRUCTIONS", str(payload))
                return {"priority": "Follow up.", "adaptation": "", "next_priority": "", "activities": []}
            if system == engine.actor.RESOLUTION_PROMPT:
                return {"activities": [], "discoveries": []}
            if system == engine.EVENT_PROMPT:
                return {"title": "Independent progress", "report": "A lab publishes results.", "effects": {}}
            if system == engine.AUDIT_PROMPT:
                return {"summary": "No actual breach.", "violations": []}
            return engine.demo_judge(payload["proposal"], g)
        with patch("engine.ask", side_effect=model), patch("facts.lookup", return_value=sourced()):
            updated = engine.advance(g, {})
        self.assertEqual(roles, ["research", "gm", "strategy", "gm", "actor", "gm", "actor", "gm", "gm"])
        self.assertEqual(updated["turn"], 1)
        self.assertEqual(g["facts"], {})  # Atomic copy: original save is untouched.
        self.assertEqual(updated["facts"]["WLD:SP.POP.TOTL"]["reference_year"], 2024)

    def test_estimate_only_after_source_failure(self):
        g = self.game()
        order = []
        def model(connection, role, system, payload):
            order.append(role)
            if role == "research":
                return self.requests()
            return {"available": True, "value": 8_100_000_000, "unit": "people",
                    "reference_year": 2024, "explanation": "A rough, uncertain model-memory estimate."}
        def lookup(*args):
            order.append("source")
            raise facts.FactLookupError("Offline")
        with patch("engine.ask", side_effect=model), patch("facts.lookup", side_effect=lookup):
            engine.research_world(g, {}, lambda value: None)
        self.assertEqual(order, ["research", "source", "estimate"])
        result = g["facts"]["WLD:SP.POP.TOTL"]
        self.assertEqual(result["status"], "estimate")
        self.assertIsNone(result["source_url"])
        self.assertIn("UNVERIFIED ESTIMATE", g["events"][-1]["title"])

    def test_refresh_failure_prefers_older_source_over_estimate(self):
        g = self.game()
        old = sourced()
        old["retrieved_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        g["facts"]["WLD:SP.POP.TOTL"] = old
        with patch("engine.ask", return_value=self.requests()) as model, patch("facts.lookup", side_effect=facts.FactLookupError("Offline")):
            engine.research_world(g, {}, lambda value: None)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(g["facts"]["WLD:SP.POP.TOTL"]["value"], old["value"])
        self.assertEqual(g["facts"]["WLD:SP.POP.TOTL"]["retrieved_at"], old["retrieved_at"])
        self.assertIn("Refresh failed", g["facts"]["WLD:SP.POP.TOTL"]["note"])

    def test_fresh_cache_avoids_network(self):
        g = self.game()
        old_event_count = len(g["events"])
        g["facts"]["WLD:SP.POP.TOTL"] = sourced()
        with patch("engine.ask", return_value=self.requests()) as model, patch("facts.lookup") as lookup:
            engine.research_world(g, {}, lambda value: None)
        lookup.assert_not_called()
        self.assertEqual(model.call_count, 1)
        self.assertTrue(g["facts"]["WLD:SP.POP.TOTL"]["cache_hit"])
        self.assertEqual(len(g["events"]), old_event_count)

    def test_research_checks_only_every_three_turns(self):
        for turn in (2, 3, 5, 6, 8):
            g = self.game()
            g["turn"] = turn
            with patch("engine.ask") as model:
                engine.research_world(g, {}, lambda value: None)
            model.assert_not_called()
        for turn in (1, 4, 7):
            g = self.game()
            g["turn"] = turn
            with patch("engine.ask", return_value={"requests": []}) as model:
                engine.research_world(g, {}, lambda value: None)
            model.assert_called_once()

    def test_at_most_one_fact_per_check(self):
        g = self.game()
        requests = self.requests()
        requests["requests"] *= 3
        with patch("engine.ask", return_value=requests), patch("facts.lookup", return_value=sourced()) as lookup:
            engine.research_world(g, {}, lambda value: None)
        lookup.assert_called_once()

    def test_unknown_stays_unknown_when_estimate_is_not_defensible(self):
        g = self.game()
        estimate = {"available": False, "value": None, "unit": "", "reference_year": None, "explanation": "Unknown."}
        with patch("engine.ask", side_effect=[self.requests(), estimate]), patch("facts.lookup", side_effect=facts.FactLookupError("Unsupported")):
            engine.research_world(g, {}, lambda value: None)
        self.assertEqual(g["facts"]["WLD:SP.POP.TOTL"]["status"], "unavailable")
        self.assertIsNone(g["facts"]["WLD:SP.POP.TOTL"]["value"])

    def test_demo_disabled_and_empty_plans_do_not_fetch(self):
        for g in (self.game(mode="demo"), self.game(research_enabled=False)):
            with patch("engine.ask") as model, patch("facts.lookup") as lookup:
                engine.research_world(g, {}, lambda value: None)
            model.assert_not_called()
            lookup.assert_not_called()
        with patch("engine.ask", return_value={"requests": []}), patch("facts.lookup") as lookup:
            engine.research_world(self.game(), {}, lambda value: None)
        lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
