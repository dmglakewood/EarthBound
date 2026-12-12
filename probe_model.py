"""Read-only structured strategy probe; no saves are changed or keys displayed."""
import json
from pathlib import Path
import engine

root = Path(__file__).resolve().parent / "data"
connection = json.loads((root / "connection.json").read_text("utf-8"))
game = engine.new_game({"mode": "local"})
context = engine.visible_context(game)
try:
    result = engine.api_request(connection, "/chat/completions", {
        "model": connection["model"],
        "messages": [{"role": "system", "content": engine.STRATEGY_PROMPT},
                     {"role": "user", "content": json.dumps(context)}],
        "max_tokens": 4096, "reasoning_effort": "off", "temperature": 0.7,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "strategy", "strict": True, "schema": engine.MODEL_SCHEMAS["strategy"]}},
        "stream": False,
    })
    choice = result["choices"][0]
    parsed = engine.parse_json(choice["message"]["content"])
    engine.validate_model_schema(parsed, engine.MODEL_SCHEMAS["strategy"])
    print(json.dumps({"valid": True, "finish_reason": choice.get("finish_reason"), "usage": result.get("usage")}), flush=True)
except Exception as exc:
    print(type(exc).__name__ + ": " + str(exc), flush=True)
    raise
