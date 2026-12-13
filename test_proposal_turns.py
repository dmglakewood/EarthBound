"""Shared proposal slots, bounded streaks and independent human attribution."""
import copy
import random
import unittest
from unittest.mock import Mock, patch

import adaptive
import engine
import outcomes
from turn_checkpoint import TurnCheckpoint


class ProposalTurnTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"mode": "demo", "research_enabled": False, **options})

    def test_fair_draw_boundary_and_no_third_consecutive_move(self):
        game = self.game()
        rng = Mock()
        rng.randint.side_effect = [50, 1, 51, 100]
        rng.choice.return_value = "communities"
        choices = [adaptive.choose_proposer(game, rng) for _ in range(6)]
        self.assertEqual([p["side"] for p in choices], ["ai", "ai", "human", "human", "ai", "human"])
        self.assertEqual([p["forced_switch"] for p in choices], [False, False, True, False, True, False])
        self.assertEqual(rng.randint.call_count, 4)

    def test_two_human_moves_force_ai_even_with_different_human_groups(self):
        game = self.game()
        rng = Mock()
        rng.randint.return_value = 100
        rng.choice.side_effect = ["communities", "ministries"]
        choices = [adaptive.choose_proposer(game, rng) for _ in range(3)]
        self.assertEqual([p["side"] for p in choices], ["human", "human", "ai"])
        self.assertTrue(choices[-1]["forced_switch"])
        self.assertIsNone(choices[-1]["selection_roll"])

    def test_streak_resets_at_year_start(self):
        game = self.game()
        game["simulation"]["proposal_streak"] = {"side": "ai", "count": 2}
        adaptive.annual_start(game, engine, random.Random(4))
        rng = Mock()
        rng.randint.return_value = 1
        chosen = adaptive.choose_proposer(game, rng)
        self.assertEqual(chosen["side"], "ai")
        self.assertFalse(chosen["forced_switch"])
        self.assertEqual(game["simulation"]["proposal_streak"]["count"], 1)

    def test_four_move_years_never_have_three_moves_in_a_row(self):
        all_sides = set()
        for seed in range(15):
            game = self.game(seed=seed, followup_rounds=3)
            for _ in range(2):
                game = engine.advance(game, {})
                moves = [e for e in game["events"] if e["year"] == game["world"]["year"]
                         and e["kind"] in ("success", "failure")]
                self.assertEqual(len(moves), 4)
                sides = [e["data"]["proposer"]["side"] for e in moves]
                all_sides.update(sides)
                for index in range(len(sides) - 2):
                    self.assertNotEqual(len(set(sides[index:index + 3])), 1)
                self.assertEqual(len([e for e in game["events"] if e["kind"] == "diary"
                                      and e["year"] == game["world"]["year"]]), 1)
        self.assertEqual(all_sides, {"ai", "human"})

    def test_human_context_has_own_interests_not_ai_or_gm_private_memory(self):
        game = self.game(gm_instructions="SECRET_GM")
        game["simulation"]["strategy"]["approach"] = "SECRET_AI"
        game["memory"].append({"year": 2026, "reflection": "SECRET_DIARY"})
        game["simulation"]["humans"]["industry"]["belief"] = "SECRET_OTHER_HUMAN"
        proposer = {"side": "human", "actor_id": "communities", "name": "Communities"}
        context = adaptive.human_plan_context(game, engine, proposer, False)
        content = str(context)
        for secret in ("SECRET_GM", "SECRET_AI", "SECRET_DIARY", "SECRET_OTHER_HUMAN"):
            self.assertNotIn(secret, content)
        self.assertEqual(context["proposing_human"]["interests"],
                         game["simulation"]["humans"]["communities"]["interests"])
        plan = adaptive.demo_human_plan(game, proposer, False)
        adaptive.validate_plan(plan, context)
        wire, limits = adaptive.plan_wire_schema(context)
        self.assertFalse(limits["diary_required"])
        self.assertEqual(wire["properties"]["action"]["properties"]["cost"]["const"], 0)
        for mutation in ("cost", "diary", "handover"):
            invalid = copy.deepcopy(plan)
            if mutation == "cost":
                invalid["action"]["cost"] = 1
            elif mutation == "diary":
                invalid["diary"] = "An AI diary"
            else:
                invalid["human_response"] = "handover"
            with self.assertRaises(ValueError):
                adaptive.validate_plan(invalid, context)

    def test_human_move_does_not_spend_ai_cash_or_give_ai_skills_or_blame(self):
        game = self.game(rule_options={"no_harm": True})
        before = copy.deepcopy(game)
        proposer = {"side": "human", "actor_id": "communities", "name": "Communities"}
        original = adaptive.demo_referee

        def referee(game, action, context):
            value = original(game, action, context)
            for branch in ("success", "failure"):
                value[branch]["effects"] = dict.fromkeys(adaptive.EFFECT_KEYS, 0)
                value[branch]["effects"].update(deaths=3, accidental_deaths=3)
                value[branch]["capability_changes"] = [
                    {"domain": "social", "delta": 3, "scope": "national", "evidence": "Human staff gained experience."}]
            return value

        with patch("adaptive.demo_referee", side_effect=referee):
            adaptive.resolve_move(game, {}, engine, random.Random(2), proposer=proposer)
        self.assertEqual(game["world"]["cash"], before["world"]["cash"])
        self.assertEqual(game["world"]["spent"], before["world"]["spent"])
        self.assertEqual(game["world"]["action_deaths"], before["world"]["action_deaths"])
        self.assertEqual(game["simulation"]["human_impacts"]["deaths"], 3)
        self.assertEqual(game["simulation"]["capabilities"], before["simulation"]["capabilities"])
        self.assertEqual(game["simulation"]["strategy"], before["simulation"]["strategy"])
        self.assertEqual(game["projects"][-1]["owner"], "communities")
        engine.audit_year(game, {}, before["world"])
        self.assertFalse(game["violations"])
        self.assertEqual(game.get("last_proposal"), before.get("last_proposal"))

    def test_human_project_revenue_is_not_credited_to_ai(self):
        game = self.game()
        game["projects"].append({"id": "human", "owner": "industry", "status": "active",
            "capacity": {**dict.fromkeys(outcomes.CAPACITY, 0), "annual_revenue": 50}})
        cash = game["world"]["cash"]
        adaptive.annual_start(game, engine, random.Random(2))
        self.assertEqual(game["world"]["cash"], cash + game["world"]["base_income"])

    def test_resume_keeps_the_same_main_proposer(self):
        game = self.game()
        checkpoint = TurnCheckpoint(game, {})
        with patch("adaptive.resolve_move", side_effect=ValueError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                engine.advance(game, {}, checkpoint=checkpoint)
        chosen = copy.deepcopy(checkpoint.data["game"]["_major_proposer"])
        stored = copy.deepcopy(checkpoint.data)
        resumed = engine.advance(game, {}, checkpoint=TurnCheckpoint(game, {}, stored))
        main = next(e for e in resumed["events"] if e["kind"] in ("success", "failure"))
        self.assertEqual(main["data"]["proposer"], chosen)
        self.assertNotIn("_major_proposer", resumed)


if __name__ == "__main__":
    unittest.main()
