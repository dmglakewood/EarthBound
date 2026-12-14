"""Private, uncommitted turn recovery. Never stores connection credentials."""
import copy
from contextvars import ContextVar
import hashlib
import json
from pathlib import Path
import performance


CURRENT = ContextVar("earthbound_turn_checkpoint", default=None)
_CODE_HASH_CACHE = {}
_CODE_FILES = (
    "engine.py", "actor.py", "facts.py", "baseline.py",
    "prompt_context.py", "newspaper.py", "outcomes.py", "turn_checkpoint.py",
    "adaptive.py", "performance.py", "readability.py",
)


def digest(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False,
        separators=(",", ":")).encode("utf-8")).hexdigest()


def _code_hashes():
    root = Path(__file__).resolve().parent
    result = {}
    for name in _CODE_FILES:
        path = root / name
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        cached = _CODE_HASH_CACHE.get(name)
        if cached and cached[0] == stamp:
            result[name] = cached[1]
        else:
            file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            _CODE_HASH_CACHE[name] = (stamp, file_hash)
            result[name] = file_hash
    return result


def identity(game, connection):
    return digest({"game": game, "code": _code_hashes(), "connection": {
        key: connection.get(key) for key in ("url", "model", "gm_model")}})


class TurnCheckpoint:
    def __init__(self, game, connection, stored=None, persist=lambda value: None):
        expected = identity(game, connection)
        self.data = copy.deepcopy(stored) if (
            isinstance(stored, dict) and stored.get("version") == 1
            and stored.get("identity") == expected) else {
                "version": 1, "identity": expected, "completed": [],
                "game": None, "rng": None, "responses": {},
            }
        self.persist = persist
        self.last_response = None

    def done(self, phase, game, rng):
        self.data.update(
            game=copy.deepcopy(game), rng=rng.getstate(),
            completed=[*self.data["completed"], phase], responses={})
        self.persist(self.data)
        self.last_response = None

    def call(self, role, system, payload, generate):
        # A failed request must not invalidate an earlier, successful call in
        # this phase (for example the audit before a verification timeout).
        self.last_response = None
        key = digest({"role": role, "system": system, "payload": payload})
        if key in self.data["responses"]:
            meter = performance.CURRENT.get()
            if meter:
                meter.data["cache_hits"] += 1
            self.last_response = key
            return copy.deepcopy(self.data["responses"][key])
        result = generate()
        self.data["responses"][key] = copy.deepcopy(result)
        self.persist(self.data)
        self.last_response = key
        return result

    def reject_response(self):
        """Do not pin a schema-valid response rejected by a later semantic check."""
        if self.last_response is not None:
            self.data["responses"].pop(self.last_response, None)
            self.persist(self.data)
            self.last_response = None
