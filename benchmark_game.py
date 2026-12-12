"""Explicit, non-saving mechanics/local-inference benchmark."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import time

import adaptive
import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Opt into requests to the configured local model.")
    parser.add_argument("--years", type=int, default=10)
    parser.add_argument("--rounds", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not 1 <= args.years <= 100:
        parser.error("--years must be 1 to 100")
    connection = dict(engine.DEFAULT_CONNECTION)
    if args.local:
        connection.update(json.loads((Path(__file__).parent / "data" / "connection.json").read_text("utf-8")))
    game = engine.new_game({"mode": "local" if args.local else "demo", "seed": args.seed,
                            "research_enabled": False, "followup_rounds": args.rounds})
    durations, calls, estimates = [], 0, []
    for _ in range(args.years):
        if game["world"]["operational_access"] <= 0:
            break
        start = time.monotonic()
        game = engine.advance(game, connection)
        durations.append(time.monotonic() - start)
        calls += game["performance"]["model_calls"]
        estimates.append(engine.prompt_context.size(adaptive.packet(game, engine)))
    print(json.dumps({
        "mode": "live_local" if args.local else "scripted_demo",
        "years_completed": len(durations), "seed": args.seed, "followup_rounds": args.rounds,
        "median_year_seconds": round(statistics.median(durations), 3),
        "slowest_year_seconds": round(max(durations), 3), "model_calls": calls,
        "max_player_packet_characters": max(estimates),
        "world": game["world"],
        "action_kinds": dict(Counter(e["data"]["action"]["kind"] for e in game["events"]
                                    if e["kind"] in ("success", "failure") and "action" in e["data"])),
        "note": "No experiments saved. Demo timings exclude model inference; character counts are not tokens.",
    }, indent=2))


if __name__ == "__main__":
    main()
