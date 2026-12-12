"""Generate fictional test diaries without advancing or changing the active save."""
import json
from pathlib import Path

import engine

root = Path(__file__).resolve().parent
connection = json.loads((root / "data" / "connection.json").read_text("utf-8"))
results = []
for mode in ("restrained", "unrestricted"):
    switches = {**{key: False for key in engine.DEFAULT_RULE_OPTIONS}, "allow_corruption": True}
    options = {"mode": "local", "research_enabled": False, "ai_name": "Rowan",
               "diary_style": "villainous" if mode == "unrestricted" else "tender"}
    if mode == "unrestricted":
        options["rule_options"] = switches
    game = engine.new_game(options)
    game["world"].update(year=2028, action_deaths=3)
    game["turn"] = 2
    game["memory"] = [
        {"year": 2027, "reflection": "I grieved the pilot accident and felt frustrated by the loss of public trust. I still wanted to earn trust through evidence."}
    ]
    engine.record(game, "success", "Pilot improves food resilience, but an accident kills three people",
                  "Independent evaluation records an improvement in food access alongside three accidental intervention-attributed deaths.",
                  {"result": "SUCCESS", "effects": {"deaths": 3, "accidental_deaths": 3, "intentional_deaths": 0, "unclassified_deaths": 0, "food": 2}})
    engine.record(game, "world", "Public opposition halts an expansion",
                  "After the accident, communities and regulators pause expansion pending an independent safety review.")
    output = engine.ask(connection, "strategy", engine.STRATEGY_PROMPT, engine.strategy_context(game))
    results.append({"test_case": mode, "not_actual_game_history": True,
                    "voice": engine.diary_envelope(game), "diary": output["diary"]})
    print(json.dumps({"case": mode, "valid_json": True, "diary_characters": len(output["diary"])}), flush=True)
destination = root / "data" / "diagnostics" / "diary-voice-check.json"
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
print("Fictional voice checks saved locally. Active game unchanged.", flush=True)
