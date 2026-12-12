"""Load a fresh, provenance-labelled scenario baseline for each new experiment."""
import hashlib
import json
import math
from pathlib import Path
from datetime import datetime, timezone

DEFAULT_PATH = Path(__file__).resolve().parent / "default-baseline.json"


def load(path=None):
    path = DEFAULT_PATH if path is None else Path(path)
    try:
        raw = path.read_bytes()
        if len(raw) > 200_000:
            raise ValueError("Default baseline must be smaller than 200 KB.")
        def reject_constant(value):
            raise ValueError("Default baseline contains a non-finite number.")
        data = json.loads(raw.decode("utf-8-sig"), parse_constant=reject_constant)
        def validate(value, depth=0):
            if depth > 25:
                raise ValueError("Default baseline is nested too deeply.")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("Default baseline contains a non-finite number.")
            if isinstance(value, dict):
                for child in value.values():
                    validate(child, depth + 1)
            elif isinstance(value, list):
                for child in value:
                    validate(child, depth + 1)
        validate(data)
        if not isinstance(data, dict):
            raise ValueError("Default baseline must be a JSON object.")
        for key in ("metrics", "methodology", "human_needs_and_health"):
            if not isinstance(data.get(key), dict) or not data[key]:
                raise ValueError(f"Default baseline needs a nonempty {key} object.")
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Could not read default-baseline.json. Fix the file before starting a new experiment.") from exc
    return data, {
        "status": "user_provided_unverified", "source_file": "default-baseline.json",
        "source_note": "Player-supplied scenario data. Source URLs were not provided; figures have not been independently checked.",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "loaded_at": datetime.now(timezone.utc).isoformat(),
        "interpretation": "Frozen starting scenario context with mixed reference dates; not independently verified live data, not funds owned by the AI, and not automatically updated sector simulations.",
    }
