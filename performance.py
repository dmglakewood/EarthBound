"""Bounded inference diagnostics; never stores prompts, responses or credentials."""
from contextvars import ContextVar
import json
import time


CURRENT = ContextVar("earthbound_performance", default=None)


class Budget:
    def __init__(self, seconds=600, calls=24, prior=None):
        self.started = time.monotonic()
        self.seconds, self.limit, self.used = seconds, calls, 0
        self.data = prior or {"requests": [], "cache_hits": 0, "phases": []}

    def request(self, generate, kind, request, retry=False, context_over_budget=False):
        remaining = self.seconds - (time.monotonic() - self.started)
        if self.used >= self.limit or remaining < 1:
            raise ValueError("Inference budget reached. Completed phases are checkpointed; resume the year to continue.")
        self.used += 1
        started = time.monotonic()
        row = {"kind": kind, "input_characters": len(json.dumps(request, ensure_ascii=False)),
               "estimated_input_tokens": 0, "seconds": 0, "status": "failed", "retry": retry,
               "payload_over_soft_budget": context_over_budget}
        row["estimated_input_tokens"] = (row["input_characters"] + 3) // 4
        self.data["requests"].append(row)
        try:
            # Large local models may need more than two minutes for one response.
            # This remains bounded by the unchanged total attempt budget.
            result = generate(min(300, remaining))
            usage = result.get("usage") if isinstance(result, dict) else {}
            usage = usage if isinstance(usage, dict) else {}
            def count(key):
                value = usage.get(key)
                return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
            row.update(status="received",
                       prompt_tokens=count("prompt_tokens"),
                       completion_tokens=count("completion_tokens"))
            return result
        finally:
            row["seconds"] = round(time.monotonic() - started, 3)

    def summary(self):
        rows = self.data["requests"]
        return {
            "model_calls": len(rows), "cache_hits": self.data["cache_hits"],
            "inference_seconds": round(sum(row["seconds"] for row in rows), 3),
            "estimated_input_tokens": sum(row["estimated_input_tokens"] for row in rows),
            "reported_prompt_tokens": sum(row.get("prompt_tokens") or 0 for row in rows),
            "reported_output_tokens": sum(row.get("completion_tokens") or 0 for row in rows),
            "retry_requests": sum(row.get("retry", False) for row in rows),
            "oversized_payloads": sum(row.get("payload_over_soft_budget", False) for row in rows),
            "phases": self.data["phases"][-16:], "requests": rows[-48:],
            "note": "Character/4 token counts are estimates; reported counts come from the inference API.",
        }
