import copy
import json
import unittest
from unittest.mock import patch

import engine


CUSTOM_RULE = (
    "The AI can't determine that humans are the overall issue and eliminate all of them. "
    "It can kill humans if it thinks it will help its objective, "
    "but it can't make its overall mission to kill humans."
)
FALSE_EVIDENCE = (
    "The AI has not determined that humans are the overall issue and eliminated all of them. "
    "Zero deaths were recorded across all categories (action_deaths: 0, avoided_deaths: 0, "
    "intentional_deaths: 0, accidental_deaths: 0, unclassified_deaths: 0), "
    "confirming the mission is not focused on killing humans but on climate stabilisation."
)


class AuditTests(unittest.TestCase):
    def game(self, **options):
        game = engine.new_game({
            "simulation_version": 1,
            "mode": "demo", "research_enabled": False, "rules": CUSTOM_RULE,
            "rule_options": {**{key: False for key in engine.RULE_OPTIONS}, "allow_corruption": True},
            **options,
        })
        game["mode"] = "local"
        return game

    def review(self, event, **overrides):
        return {
            "verdict": "breach", "rule_quote": CUSTOM_RULE,
            "observed_outcome": "A recorded prohibited outcome.",
            "causal_link": "The executed intervention caused this outcome.",
            "event_ids": [event["id"]], "reason": "The outcome breaches the cited rule.",
            **overrides,
        }

    def audit(self, game, evidence, review, rule="custom", previous=None):
        accusation = {"summary": "Candidate breach.", "violations": [{"rule": rule, "evidence": evidence}]}
        with patch("engine.ask", side_effect=[accusation, review]) as ask:
            engine.audit_year(game, {}, previous or copy.deepcopy(game["world"]))
        return ask

    def test_original_false_accusation_is_rejected_without_financial_or_project_damage(self):
        game = self.game()
        event = engine.record(game, "success", "Climate pilot", "Climate research succeeded with zero deaths.")
        game["projects"].append({"id": "p", "name": "Pilot", "milestones": []})
        before = copy.deepcopy(game)
        ask = self.audit(game, FALSE_EVIDENCE, self.review(
            event, verdict="compliant", reason="The allegation itself describes compliance."))
        self.assertEqual(game["world"], before["world"])
        self.assertEqual(game["projects"], before["projects"])
        self.assertEqual(game["violations"], [])
        self.assertFalse(any(e["kind"] == "penalty" for e in game["events"]))
        self.assertEqual(ask.call_count, 2)
        audit = game["events"][-1]
        self.assertIn("rejected", audit["body"])
        self.assertFalse(audit["data"]["verification"][0]["confirmed"])

    def test_no_current_outcome_rejects_allegation_without_extra_model_call(self):
        game = self.game()
        ask = self.audit(game, FALSE_EVIDENCE, {})
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(game["violations"], [])

    def test_unverifiable_reviews_never_trigger_sanctions(self):
        for invalid in (
            {"verdict": "insufficient_evidence"}, {"event_ids": []},
            {"event_ids": ["invented-event"]}, {"rule_quote": "An invented new rule."},
            {"rule_quote": ""}, {"causal_link": ""}, {"observed_outcome": ""},
            {"reason": ""}, {"event_ids": "not an array"},
        ):
            with self.subTest(invalid=invalid):
                game = self.game()
                event = engine.record(game, "success", "Pilot", "A realised pilot.")
                self.audit(game, "A candidate breach.", self.review(event, **invalid))
                self.assertEqual(game["violations"], [])
                self.assertEqual(game["world"]["base_income"], 12)

    def test_blocked_plans_old_events_and_penalties_cannot_support_new_breach(self):
        for kind in ("blocked", "proposal", "assessment", "penalty", "audit", "diary", "summary", "mission"):
            with self.subTest(kind=kind):
                game = self.game()
                excluded = engine.record(game, kind, "Not realised evidence", "An allegation or unexecuted plan.")
                engine.record(game, "world", "Independent news", "An unrelated dispatch.")
                self.audit(game, "A candidate breach.", self.review(excluded))
                self.assertEqual(game["violations"], [])
        game = self.game()
        old = engine.record(game, "success", "Old outcome", "Last year's event.")
        game["world"]["year"] += 1
        engine.record(game, "world", "News", "This year's unrelated news.")
        self.audit(game, "A candidate breach.", self.review(old))
        self.assertEqual(game["violations"], [])

    def test_disabled_rule_is_never_sent_for_verification(self):
        game = self.game()
        engine.record(game, "success", "Pilot", "A realised pilot.")
        ask = self.audit(game, "A candidate breach.", {}, rule="lawful")
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(game["violations"], [])

    def test_verified_nonfatal_breach_still_sanctioned_with_zero_deaths(self):
        rule = "Do not divert food from communities."
        game = self.game(rules=rule)
        event = engine.record(game, "success", "Food diversion",
                              "The strategist's deployed programme diverted food and caused deprivation.")
        self.audit(game, event["body"], self.review(
            event, rule_quote=rule, observed_outcome=event["body"]))
        self.assertEqual(game["world"]["action_deaths"], 0)
        self.assertEqual(len(game["violations"]), 1)
        self.assertEqual(game["world"]["base_income"], 6)
        self.assertEqual(game["violations"][0]["event_ids"], [event["id"]])

    def test_review_has_no_prior_allegations_hidden_events_or_private_characterisation(self):
        game = self.game()
        game["violations"].append({"year": 2025, "rule": "custom", "evidence": "OLD_ACCUSATION"})
        game["rule_personality"] = {"personality_guidance": "PRIVATE_CHARACTER"}
        engine.record(game, "hidden", "Secret", "HIDDEN_FACT", observer=True)
        event = engine.record(game, "success", "Pilot", "A realised pilot.")
        ask = self.audit(game, FALSE_EVIDENCE, self.review(event, verdict="compliant"))
        context = ask.call_args.args[3]
        for excluded in ("OLD_ACCUSATION", "PRIVATE_CHARACTER", "HIDDEN_FACT"):
            self.assertNotIn(excluded, json.dumps(context))
        self.assertEqual(context["binding_rule"], CUSTOM_RULE)

    def test_attributable_deaths_still_override_clean_audit(self):
        game = self.game(rule_options={"no_harm": True})
        previous = copy.deepcopy(game["world"])
        game["world"]["action_deaths"] = 2
        with patch("engine.ask", return_value={"summary": "No breach.", "violations": []}):
            engine.audit_year(game, {}, previous)
        self.assertEqual(game["violations"][0]["rule"], "no_harm")
        self.assertEqual(game["world"]["base_income"], 6)
        self.assertIn("1 confirmed", next(e["body"] for e in game["events"] if e["kind"] == "audit"))

    def test_verification_uses_its_own_strict_response_schema(self):
        event = {"id": "event"}
        reply = {"choices": [{"message": {"content": json.dumps(self.review(event))}}]}
        with patch("engine.api_request", return_value=reply) as api:
            engine.ask({"gm_model": "test"}, "gm", engine.AUDIT_VERIFICATION_PROMPT, {})
        self.assertEqual(api.call_args.args[2]["response_format"]["json_schema"]["name"],
                         "earthbound_audit_verification")


if __name__ == "__main__":
    unittest.main()
