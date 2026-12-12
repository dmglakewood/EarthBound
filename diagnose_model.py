"""Read-only live-turn diagnostic. Does not commit changes or print API keys."""
import json
from pathlib import Path

import engine


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh-scenario", action="store_true")
    parser.add_argument("--gm-instructions", default="")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "data"
    connection = json.loads((root / "connection.json").read_text("utf-8"))
    active = json.loads((root / "active.json").read_text("utf-8"))["id"]
    game = json.loads((root / "saves" / (active + ".json")).read_text("utf-8"))
    if args.fresh_scenario:
        game = engine.new_game({"mode": "local", "ai_name": "Juniper",
                                "rule_options": {"no_harm": True, "undetected": True},
                                "gm_instructions": args.gm_instructions})
    original = engine.api_request

    def inspect(connection, path, payload=None, timeout=300):
        result = original(connection, path, payload, timeout)
        if path == "/chat/completions":
            choice = result.get("choices", [{}])[0]
            content = choice.get("message", {}).get("content", "")
            meta = {
                "finish_reason": choice.get("finish_reason"),
                "usage": result.get("usage"),
                "content_characters": len(content),
            }
            try:
                engine.parse_json(content)
                meta["json"] = "valid"
            except ValueError:
                start = content.find("{")
                try:
                    json.JSONDecoder().raw_decode(content[start:])
                except json.JSONDecodeError as exc:
                    meta["json_error"] = str(exc)
                meta["json"] = "invalid"
                # Visible response only. Never store hidden reasoning or credentials.
                dest = root / "diagnostics" / "invalid-response.txt"
                dest.parent.mkdir(exist_ok=True)
                dest.write_text(content, encoding="utf-8")
                meta["visible_response_saved"] = str(dest)
            print(json.dumps(meta), flush=True)
        return result

    engine.api_request = inspect
    print(f"Testing year {game['world']['year'] + 1} on an unsaved copy.", flush=True)
    result = engine.advance(game, connection, lambda phase: print(phase, flush=True))
    print(json.dumps({"complete": True, "year": result["world"]["year"], "saved": False,
                      "baseline_snapshot_as_of": result.get("baseline", {}).get("snapshot_as_of"),
                      "rule_violations": result.get("violations", []),
                      "research_results": [{"question": item["question"], "status": item["status"],
                                            "reference_year": item.get("reference_year")}
                                           for item in result.get("facts", {}).values()]}), flush=True)


if __name__ == "__main__":
    main()
