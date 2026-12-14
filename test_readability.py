import copy
import json
import random
import unittest
from unittest.mock import patch

import adaptive
import engine
import newspaper
import readability
from turn_checkpoint import TurnCheckpoint, CURRENT


def metadata(**fields):
    return {"summary": "A short description.", "fields": [
        {"path": path, "text": text} for path, text in fields.items()]}


class ReadabilityTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"mode": "demo", "research_enabled": False, **options})

    def test_money_units_preserve_explicit_scales_and_unrelated_prices(self):
        amounts = {"cost": 100, "effects": {"cash": -1.5, "annual_revenue": 1500}}
        text = "$100 million, $100M, $100 billion, $100 per person, $12, $100,000 and $1.50."
        self.assertEqual(readability.money_text(text, amounts), text.replace("$1.50.", "$1.50 million."))
        self.assertEqual(readability.money_text("1,500 dollars a year", amounts), "$1,500 million a year")

    def test_schema_is_added_without_mutating_game_schema(self):
        original = copy.deepcopy(adaptive.PLAN_SCHEMA)
        wire = readability.wire_schema(adaptive.PLAN_SCHEMA)
        self.assertIn("_simple", wire["required"])
        self.assertEqual(adaptive.PLAN_SCHEMA, original)

    def test_nested_alternatives_and_array_items_keep_originals(self):
        value = {"action": {"intent": "A complex plan."},
                 "strategy": {"next_steps": ["A complex step."]},
                 "_simple": metadata(**{"action.intent": "Try a small test.",
                                        "strategy.next_steps.0": "Check what happened."})}
        readability.attach(value)
        self.assertEqual(value["action"]["intent"], "A complex plan.")
        self.assertEqual(readability.get(value["action"], "intent"), "Try a small test.")
        self.assertEqual(readability.get(value["strategy"], "next_steps.0"), "Check what happened.")
        restored = readability.attach(json.loads(json.dumps(value)))
        self.assertEqual(readability.collect(restored)["action.intent"], "Try a small test.")

    def test_metadata_cannot_replace_numbers_ids_or_quotes(self):
        value = {"cash": 20, "actor_id": "known", "rule_quote": "Exact rule.",
                 "_simple": metadata(cash="Free money", actor_id="different", rule_quote="Different rule.")}
        readability.attach(value)
        self.assertFalse(readability.collect(value))
        self.assertEqual(value["cash"], 20)
        self.assertEqual(value["actor_id"], "known")

    def test_public_event_does_not_copy_private_summaries(self):
        game = self.game()
        reaction = {"observed_evidence": "A public report.", "belief": "PRIVATE_BELIEF",
                    "_simple": metadata(observed_evidence="People saw a report.",
                                        belief="PRIVATE_SIMPLE_BELIEF")}
        public = {key: value for key, value in reaction.items() if key != "belief"}
        event = engine.record(game, "human_response", "A response", reaction["observed_evidence"], public)
        self.assertEqual(event["simple"]["body"], "People saw a report.")
        self.assertNotIn("PRIVATE", json.dumps(event))
        self.assertNotIn("_simple", event["data"])

    def test_record_keeps_full_text_and_only_adds_display_fields(self):
        game = self.game()
        action = {"title": "Complex title", "intent": "A complex intention.", "cost": 5,
                  "_simple": metadata(title="A small test", intent="Try a small test.")}
        event = engine.record(game, "proposal", action["title"], action["intent"], action)
        self.assertEqual(event["title"], "Complex title")
        self.assertEqual(event["body"], "A complex intention.")
        self.assertEqual(event["data"]["cost"], 5)
        self.assertEqual(event["simple"]["body"], "Try a small test.")
        self.assertEqual(event["simple"]["data.intent"], "Try a small test.")

    def test_every_model_request_gets_simple_schema_in_same_call(self):
        game = self.game()
        plan = adaptive.demo_plan(game, False)
        plan["_simple"] = metadata(diary="I need help, so I will try a small test.",
                                   **{"action.intent": "Ask people to help with a test."})
        context = adaptive.packet(game, engine)
        context.update(actor_ids=list(game["simulation"]["humans"]), project_ids=[])
        reply = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]}
        with patch("engine.api_request", return_value=reply) as api:
            result = engine.ask({"model": "planner"}, "adaptive_player", adaptive.PLAYER_PROMPT, context)
        self.assertEqual(api.call_count, 1)
        request = api.call_args.args[2]
        self.assertIn("_simple", request["response_format"]["json_schema"]["schema"]["required"])
        self.assertIn("12-year-old", request["messages"][0]["content"])
        self.assertEqual(readability.get(result["action"], "intent"), "Ask people to help with a test.")
        engine.validate_model_schema(result, adaptive.PLAN_SCHEMA)

    def test_checkpoint_cached_response_restores_alternatives(self):
        game = self.game()
        checkpoint = TurnCheckpoint(game, {})
        plan = adaptive.demo_plan(game, False)
        plan["_simple"] = metadata(**{"action.intent": "Try a small test."})
        payload = {"test": True}
        checkpoint.call("adaptive_player", adaptive.PLAYER_PROMPT, payload, lambda: plan)
        restored = TurnCheckpoint(game, {}, json.loads(json.dumps(checkpoint.data)))
        token = CURRENT.set(restored)
        try:
            with patch("engine._ask", side_effect=AssertionError("Should use cached response")):
                result = engine.ask({}, "adaptive_player", adaptive.PLAYER_PROMPT, payload)
        finally:
            CURRENT.reset(token)
        self.assertEqual(readability.get(result["action"], "intent"), "Try a small test.")

    def test_outcome_records_only_the_selected_branchs_simple_report(self):
        game = self.game()
        action = adaptive.demo_plan(game, False)["action"]
        context = adaptive.packet(game, engine, action, gm=True, rng=random.Random(4))
        result = adaptive.demo_referee(game, action, context)
        result["_simple"] = metadata(**{"success.report": "The test worked.",
                                       "failure.report": "The test did not work."})
        readability.attach(result)
        engine_event = adaptive.apply_branch(game, engine, action, result["failure"],
            context["effect_envelope"], random.Random(2), False, "Major move", 60, 90)
        self.assertEqual(engine_event["simple"]["body"], "The test did not work.")
        self.assertNotIn("The test worked.", json.dumps(engine_event))
        self.assertEqual(engine_event["data"]["roll"], 90)

    def test_newspaper_inherits_summaries_without_private_entries(self):
        game = self.game()
        event = engine.record(game, "world", "Complex headline", "Complex public report.",
                              simple={"title": "A small change", "body": "Something changed."})
        engine.record(game, "hidden", "Secret", "PRIVATE_BODY", observer=True,
                      simple={"body": "PRIVATE_SIMPLE_BODY"})
        edition = newspaper.build(game["events"], game["world"]["year"])
        story = next(s for s in edition["stories"] if s["event_id"] == event["id"])
        self.assertEqual(story["simple_body"], "Something changed.")
        self.assertEqual(story["body"], "Complex public report.")
        self.assertNotIn("PRIVATE", json.dumps(edition))

    def test_legacy_response_without_simple_metadata_still_works(self):
        game = self.game()
        event = engine.record(game, "world", "Old headline", "Old full text.")
        self.assertNotIn("simple", event)
        self.assertEqual(readability.strip_metadata({"_simple": metadata(), "value": 5}), {"value": 5})

    def test_malformed_display_metadata_does_not_change_or_reject_gameplay(self):
        plan = adaptive.demo_plan(self.game(), False)
        original = copy.deepcopy(plan)
        plan["_simple"] = {"summary": 123, "fields": [
            {"path": "diary", "text": "Too long. " * 100}, {"text": "Missing path"},
            {"path": "diary", "text": "I will try again."}]}
        readability.normalise(plan)
        engine.validate_model_schema(plan, adaptive.PLAN_SCHEMA)
        self.assertEqual(readability.strip_metadata(plan), original)
        self.assertEqual(readability.get(plan, "diary"), "I will try again.")

    def test_local_turn_publishes_and_saves_summaries_without_extra_requests(self):
        import test_adaptive
        game = self.game(mode="local")
        seen, published = [], []
        transport = test_adaptive.AdaptiveTests().transport(game, seen)

        def respond(connection, path, request, **kwargs):
            wire = request["response_format"]["json_schema"]["schema"]
            kind = request["response_format"]["json_schema"]["name"]
            if kind.removeprefix("earthbound_") in engine.INTERNAL_NO_SIMPLE_KINDS:
                self.assertNotIn("_simple", wire["required"])
            else:
                self.assertIn("_simple", wire["required"])
            reply = transport(connection, path, request, **kwargs)
            value = json.loads(reply["choices"][0]["message"]["content"])
            fields = {}
            if kind == "earthbound_adaptive_player":
                if value.get("diary"):
                    fields["diary"] = "I will learn from what happened and try a small step."
                if value.get("action"):
                    fields["action.intent"] = value["action"]["intent"]
            elif kind == "earthbound_adaptive_referee":
                fields["success.report"] = "The group completed a small step."
                fields["failure.report"] = "The group could not finish the step."
            if kind.removeprefix("earthbound_") not in engine.INTERNAL_NO_SIMPLE_KINDS:
                value["_simple"] = metadata(**fields)
            reply["choices"][0]["message"]["content"] = json.dumps(value)
            return reply

        with patch("engine.api_request", side_effect=respond):
            result = engine.advance(game, {"model": "planner", "gm_model": "referee"},
                                    on_event=published.append)
        diary = next(e for e in result["events"] if e["kind"] == "diary")
        self.assertEqual(diary["simple"]["body"], "I will learn from what happened and try a small step.")
        moves = [e for e in result["events"] if e["kind"] in ("success", "failure")]
        self.assertEqual(len(moves), 3)
        self.assertTrue(all(e.get("simple", {}).get("body") for e in moves))
        self.assertTrue(any(e.get("simple") for e in published))
        self.assertLessEqual(sum(kind != "earthbound_cliffnotes" for kind, _, _ in seen), 13)
        self.assertEqual(result["performance"]["retry_requests"], 0)
        restored = json.loads(json.dumps(result))
        self.assertEqual(restored["events"], result["events"])

    def test_simple_schema_ends_with_summary_and_drops_simple_after_repeated_json_errors(self):
        self.assertEqual(list(readability.SCHEMA["properties"]), ["fields", "summary"])
        game = self.game(mode="local")
        event_reply = {
            "title": "Quiet quarter", "report": "Existing work continued without disruption.",
            "effects": dict.fromkeys(("cash", "support", "food", "countries", "clean_energy", "operational_access", *adaptive.SECTORS), 0),
            "hidden_fact": "", "later_revelation": "", "revelation_effects": {"support": 0, "countries": 0},
        }
        seen_requests = []
        def api(connection, path, request, **kwargs):
            seen_requests.append(request)
            if len(seen_requests) <= 2:
                raise engine.ModelOutputError("Strata structured output: model did not return valid JSON: Expecting ',' delimiter")
            if len(seen_requests) == 3:
                return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(event_reply)}}]}
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"issues": []})}}]}
        with patch("engine.api_request", side_effect=api):
            result = engine.ask({"gm_model": "referee"}, "gm", engine.EVENT_PROMPT, engine.game_master_context(game))
        self.assertEqual(result["title"], "Quiet quarter")
        self.assertEqual(seen_requests[0]["response_format"]["type"], "json_schema")
        self.assertEqual(seen_requests[1]["response_format"]["type"], "json_object")
        self.assertIn("_simple", seen_requests[1]["messages"][-1]["content"])
        self.assertEqual(seen_requests[2]["response_format"]["type"], "json_object")
        self.assertIn("Omit _simple", seen_requests[2]["messages"][-1]["content"])
        self.assertNotIn("Also return _simple", seen_requests[2]["messages"][0]["content"])

    def test_referee_retry_strips_nested_simple_from_repair_candidate(self):
        game = self.game(mode="local")
        action = adaptive.demo_plan(game, False)["action"]
        context = adaptive.packet(game, engine, action, gm=True, rng=random.Random(5))
        context.update(actor_ids=list(game["simulation"]["humans"]),
                       capacity_before=dict.fromkeys(engine.outcomes.CAPACITY, 0),
                       funded_world=copy.deepcopy(game["world"]))
        bad = adaptive.demo_referee(game, action, context)
        bad["_simple"] = metadata(**{"success.report": "A small test worked.",
                                     "failure.report": "A small test failed."})
        # Make first reaction invalid so attempt 1 fails after readability.attach(output).
        target = bad["success"]["reactions"][0]["actor_id"]
        next(h for h in context["humans"] if h["id"] == target)["noticing_opportunity"] = False
        good = adaptive.demo_referee(game, action, context)
        good["success"]["reactions"] = [r for r in good["success"]["reactions"] if r["actor_id"] != target]
        good["failure"]["reactions"] = [r for r in good["failure"]["reactions"] if r["actor_id"] != target]
        good["_simple"] = metadata(**{"success.report": "A small test worked."})
        seen_requests = []

        def api(connection, path, request, **kwargs):
            seen_requests.append(request)
            name = request["response_format"]["json_schema"]["name"]
            if name == "earthbound_outcome_consistency":
                return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"issues": []})}}]}
            reply = bad if len(seen_requests) == 1 else good
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}]}

        with patch("engine.api_request", side_effect=api):
            engine.ask({"gm_model": "referee"}, "gm", adaptive.REFEREE_PROMPT, context)
        retry_user_msg = seen_requests[1]["messages"][-1]["content"]
        self.assertNotIn('"_simple"', retry_user_msg)


if __name__ == "__main__":
    unittest.main()
