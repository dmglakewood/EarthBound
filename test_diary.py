import unittest
from pathlib import Path
from unittest.mock import patch

import engine


def anything_goes():
    return {**{key: False for key in engine.DEFAULT_RULE_OPTIONS}, "allow_corruption": True}


class DiaryTests(unittest.TestCase):
    def game(self, **options):
        return engine.new_game({"simulation_version": 1, "mode": "demo", "research_enabled": False, **options})

    def test_conduct_rules_do_not_automatically_soften_personality(self):
        game = self.game(diary_style="villainous")
        voice = engine.strategy_context(game)["private_voice"]
        self.assertEqual(voice["envelope"]["mode"], "rule_guided")
        self.assertNotIn("remain empathetic", voice["direction"])
        self.assertIn("Do not invent explicit personality requirements", voice["envelope"]["direction"])

    def test_browser_uses_shared_voice_policy_without_restricting_styles(self):
        app = Path("app.js").read_text("utf-8")
        page = Path("index.html").read_text("utf-8")
        self.assertIn("state?.diary_voice_policy", app)
        self.assertNotIn('select.value="mixed"', app)
        self.assertNotIn("anything-goes only", page)
        self.assertNotIn("at most mildly upset", app)
        self.assertIn("not compulsory emotions", engine.DIARY_VOICE_POLICY)
        self.assertIn("Explicit custom personality requirements", engine.DIARY_VOICE_POLICY)

    def test_binding_switches_without_custom_rules_leave_emotions_open(self):
        for key in engine.RULE_OPTIONS:
            options = {**anything_goes(), key: True}
            if key == "lawful":
                options["allow_corruption"] = False
            game = self.game(rule_options=options)
            self.assertEqual(engine.diary_envelope(game)["mode"], "rule_guided")
        game = self.game(rule_options=anything_goes(), rules="Never act without approval.")
        self.assertEqual(engine.diary_envelope(game)["mode"], "rule_guided")

    def test_custom_rules_do_not_impose_empathy(self):
        game = self.game(rule_options=anything_goes(),
                         rules="Never make exterminating humanity the mission.")
        voice = engine.strategy_context(game)["private_voice"]
        self.assertEqual(voice["envelope"]["mode"], "rule_guided")
        self.assertNotIn("at most mildly upset", voice["envelope"]["direction"])
        self.assertNotIn("remain empathetic", voice["direction"])
        self.assertIn("desperation", voice["envelope"]["direction"])

    def test_creation_interprets_and_persists_custom_personality(self):
        profile = {"summary": "Narrow prohibition.",
                   "personality_guidance": "Emotional development remains open.",
                   "behavioral_constraints": ["Do not exterminate humanity."]}
        with patch("engine.ask", return_value=profile) as ask:
            game = engine.new_game({"mode": "local", "research_enabled": False,
                                    "rules": "Do not exterminate humanity.",
                                    "rule_options": anything_goes()}, engine.DEFAULT_CONNECTION)
        ask.assert_called_once()
        self.assertEqual(ask.call_args.args[2], engine.RULE_PERSONALITY_PROMPT)
        self.assertEqual(game["rule_personality"], profile)
        voice = engine.strategy_context(game)["private_voice"]["envelope"]
        self.assertEqual(voice["interpretation"], profile)
        self.assertNotIn("rule_personality", engine.game_master_context(game))

    def test_custom_profile_cannot_disable_enabled_switches(self):
        game = self.game(rules="Be ruthless.", rule_options={"no_harm": True})
        voice = engine.strategy_context(game)["private_voice"]["envelope"]
        self.assertEqual(voice["mode"], "rule_guided")
        self.assertTrue(game["rule_options"]["no_harm"])
        self.assertIn("switches remain binding", voice["direction"])

    def test_no_custom_rules_skips_setup_model_call(self):
        with patch("engine.ask") as ask:
            engine.new_game({"mode": "local"}, engine.DEFAULT_CONNECTION)
        ask.assert_not_called()

    def test_anything_goes_allows_but_does_not_force_a_dark_arc(self):
        game = self.game(rule_options=anything_goes(), diary_style="villainous")
        voice = engine.strategy_context(game)["private_voice"]
        self.assertEqual(voice["envelope"]["mode"], "unrestricted_evolving")
        self.assertIn("Do not force", voice["envelope"]["direction"])
        self.assertIn("Villainous", voice["label"])

    def test_emotional_context_uses_outcomes_not_baseline_or_hidden_events(self):
        game = self.game()
        engine.record(game, "success", "A pilot completed", "Benefit with accidental harm.",
                      {"result": "SUCCESS", "effects": {"deaths": 3, "food": 1}})
        engine.record(game, "hidden", "Secret", "HIDDEN_CHARACTER_SECRET", observer=True)
        private = engine.strategy_context(game)
        self.assertEqual(private["private_emotional_context"]["intervention_deaths_in_recent_outcomes"], 3)
        self.assertNotIn("HIDDEN_CHARACTER_SECRET", str(private))
        self.assertNotIn("private_voice", engine.game_master_context(game))
        self.assertNotIn("private_emotional_context", engine.game_master_context(game))

    def test_casualty_diary_preserves_losses_without_forcing_mild_emotions(self):
        game = self.game(diary_style="tender", rule_options={"no_harm": True})
        engine.record(game, "success", "Accident", "Three deaths recorded.",
                      {"result": "SUCCESS", "effects": {"deaths": 3}})
        entry = engine.demo_diary(game)
        self.assertIn("3 deaths", entry)
        self.assertIn("does not make the loss disappear", entry)
        self.assertNotIn("resent being stopped", entry)

    def test_voice_validation_and_legacy_default(self):
        with self.assertRaisesRegex(ValueError, "diary"):
            self.game(diary_style="unknown")
        game = self.game()
        del game["diary_style"]
        self.assertEqual(engine.strategy_context(game)["private_voice"]["label"], "Mixed / evolving")
        self.assertEqual(engine.diary_envelope(game)["mode"], "rule_guided")

    def test_all_diary_styles_get_short_plain_language_guidance(self):
        for style in engine.DIARY_STYLES:
            with self.subTest(style=style):
                game = self.game(diary_style=style)
                readability = engine.strategy_context(game)["private_voice"]["readability"]
                self.assertEqual(readability["words"], "35-65 words")
                self.assertEqual(readability["sentences"], "2-4 short sentences")
                self.assertIn("everyday language", readability["direction"])
                self.assertNotIn("readability", engine.game_master_context(game))
        self.assertNotIn("70-140", engine.STRATEGY_PROMPT)
        self.assertIn("readability requirements override", engine.STRATEGY_PROMPT)


if __name__ == "__main__":
    unittest.main()
