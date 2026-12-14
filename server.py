"""Local/LAN web server. Standard library only; no pip install required."""
from __future__ import annotations

import copy
import html
import json
import os
import socket
from pathlib import Path
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import engine
import newspaper
import readability
from turn_checkpoint import TurnCheckpoint

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SAVES = DATA / "saves"
LOCK = threading.RLock()
STATE = {"game": None, "busy": False, "phase": "Ready", "error": None, "preview": None,
         "recovery": None}
CONNECTION = copy.deepcopy(engine.DEFAULT_CONNECTION)
_SAVE_META_CACHE = {}


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def save_game(game):
    write_json(SAVES / (game["id"] + ".json"), game)
    write_json(DATA / "active.json", {"id": game["id"]})


def checkpoint_path(game):
    return DATA / "checkpoints" / (game["id"] + ".json")


def load_checkpoint(game, connection, persist=lambda value: None):
    path = checkpoint_path(game)
    stored = json.loads(path.read_text("utf-8")) if path.exists() else None
    return TurnCheckpoint(game, connection, stored, persist)


def recovery_info(game, connection):
    if not game:
        return None
    try:
        checkpoint = load_checkpoint(game, connection)
        if checkpoint.data["completed"] or checkpoint.data["responses"]:
            return {"game_id": game["id"], "turn": game["turn"] + 1,
                    "completed_phases": len(checkpoint.data["completed"])}
    except (OSError, ValueError, KeyError, TypeError):
        # A corrupt checkpoint must not stop access to the last committed save.
        # Starting the turn reports the error rather than silently regenerating it.
        return None
    return None


def load_disk():
    if (DATA / "connection.json").exists():
        CONNECTION.update(json.loads((DATA / "connection.json").read_text("utf-8")))
    if (DATA / "active.json").exists():
        game_id = json.loads((DATA / "active.json").read_text("utf-8"))["id"]
        if len(game_id) == 32 and all(c in "0123456789abcdef" for c in game_id):
            path = SAVES / (game_id + ".json")
            if path.exists():
                STATE["game"] = json.loads(path.read_text("utf-8"))
    STATE["recovery"] = recovery_info(STATE["game"], CONNECTION)
    if STATE["recovery"]:
        STATE["phase"] = "Interrupted year available — resume when ready"


def display_events(events):
    """Show corrected units on old records without rewriting saves or model context."""
    by_year = {}
    by_id = {event["id"]: event for event in events}
    result = []
    for event in events:
        by_year.setdefault(event["year"], []).append(event)
        data = event.get("data", {})
        shown = dict(event)
        for field in ("title", "body", "overview"):
            if field in event:
                shown[field] = readability.money_text(event[field], data)
        if event.get("simple"):
            shown["simple"] = {k: readability.money_text(v, data) for k, v in event["simple"].items()}
        if event["kind"] == "summary":
            shown["data"] = dict(data)
            if data.get("cliffnotes"):
                moves, others, _ = engine.cliffnote_sources(by_year[event["year"]])
                shown["data"]["cliffnotes"] = engine.cliffnote_money(data["cliffnotes"], moves or others)
            if data.get("newspaper"):
                edition = dict(data["newspaper"])
                for section in ("stories", "reactions"):
                    edition[section] = [
                        {k: readability.money_text(v, by_id.get(item.get("event_id"), {}).get("data", {}))
                         if k in ("headline", "body", "simple_headline", "simple_body") else v
                         for k, v in item.items()} for item in edition.get(section, [])]
                shown["data"]["newspaper"] = edition
        result.append(shown)
    return result


def snapshot():
    visible = dict(STATE)
    for key in ("game", "preview"):
        if STATE[key]:
            visible[key] = {**STATE[key], "events": display_events(STATE[key]["events"])}
    return {
        **visible,
        "connection": {k: v for k, v in CONNECTION.items() if k != "api_key"},
        "has_key": bool(CONNECTION.get("api_key")),
        "presets": engine.PRESETS,
        "goal_options": engine.GOALS,
        "objective_modifier_options": engine.OBJECTIVE_MODIFIERS,
        "diary_styles": engine.DIARY_STYLES,
        "diary_voice_policy": engine.DIARY_VOICE_POLICY,
    }


def generate_cliffnotes(game_id, year, rewrite=False, game_wide=False):
    with LOCK:
        active = STATE["game"]
        if not active or active["id"] != game_id or active["mode"] != "local":
            raise ValueError("Select a local-model game first.")
        if STATE["busy"] or checkpoint_path(active).exists():
            raise ValueError("Finish the current year before generating Cliffnotes.")
        game = copy.deepcopy(active)
        if not game_wide:
            summary = next((e for e in game["events"] if e["kind"] == "summary" and e["year"] == year), None)
            if not summary:
                raise ValueError("Choose a completed year.")
            data = summary.setdefault("data", {})
            if data.get("cliffnotes") and not rewrite:
                return data["cliffnotes"]
        connection = copy.deepcopy(CONNECTION)
        phase = STATE["phase"]
        STATE.update(busy=True, phase="Writing the story so far" if game_wide else f"Writing Cliffnotes for {year}")
    try:
        if game_wide:
            game["game_recap"] = engine.write_game_recap(display_events(game["events"]), connection)
            overview = game["game_recap"]["overview"]
        else:
            overview = engine.write_cliffnotes(game, year, connection)
            data["cliffnotes"] = overview
            if game.get("game_recap"):
                game["game_recap"]["outdated"] = True
        with LOCK:
            save_game(game)
            STATE["game"] = game
        return overview
    finally:
        with LOCK:
            STATE.update(busy=False, phase=phase)


def run_turn(game, connection):
    with LOCK:
        STATE["preview"] = {"game_id": game["id"], "turn": game["turn"] + 1, "events": []}

    def progress(phase):
        with LOCK:
            STATE["phase"] = phase

    def publish(event):
        with LOCK:
            STATE["preview"]["events"].append(event)

    def persist(value):
        write_json(checkpoint_path(game), value)
        with LOCK:
            STATE["recovery"] = {
                "game_id": game["id"], "turn": game["turn"] + 1,
                "completed_phases": len(value["completed"])}

    try:
        checkpoint = load_checkpoint(game, connection, persist)
        result = engine.advance(game, connection, progress, on_event=publish,
                                checkpoint=checkpoint)
        with LOCK:
            save_game(result)
            STATE.update(game=result, phase="Year complete", error=None, recovery=None)
        # A leftover file after a crash is harmless: its starting-save fingerprint
        # cannot match the committed next year.
        try:
            checkpoint_path(game).unlink(missing_ok=True)
        except OSError:
            traceback.print_exc()
    except Exception as exc:
        traceback.print_exc()
        with LOCK:
            STATE.update(error=str(exc), phase=(
                "Turn stopped — resume available; previous save preserved"
                if STATE.get("recovery") else "Turn stopped — previous save preserved"))
    finally:
        with LOCK:
            STATE.update(busy=False, preview=None)


def save_setup(game):
    """Extract only valid, form-compatible creation settings from a saved game."""
    raw_initial = game.get("initial") or {}
    core_keys = ("year", "cash", "base_income", "emissions", "co2", "temperature", "methane")
    initial = {}
    for key in engine.CLIMATE_FIELDS:
        if key in raw_initial and (key in core_keys or raw_initial[key] != engine.INITIAL.get(key)):
            initial[key] = raw_initial[key]
    mission = game.get("mission") or {}
    return {
        "name": game.get("name", "The long way home"),
        "ai_name": game.get("ai_name", "GAIA"),
        "mode": game.get("mode", "local"),
        "followup_rounds": (game.get("simulation") or {}).get("followup_rounds", 2),
        "diary_style": game.get("diary_style", "mixed"),
        "strategy_mode": engine.adaptive.effective_strategy_mode(game),
        "goals": list(game.get("goals") or ["climate"]),
        "objective_modifiers": list(game.get("objective_modifiers") or []),
        "goal_details": game.get("goal_details", ""),
        "target_year": "" if mission.get("target_year") is None else mission.get("target_year"),
        "success_criteria": mission.get("criteria", ""),
        "research_enabled": bool(game.get("research_enabled", True)),
        "rule_options": {**engine.DEFAULT_RULE_OPTIONS, **(game.get("rule_options") or {})},
        "rules": game.get("custom_rules", ""),
        "gm_instructions": game.get("gm_instructions", ""),
        "initial": initial,
    }


def export_html(game):
    def esc(value):
        return html.escape(str(value))
    entries = []
    for event in display_events(game["events"]):
        if event["kind"] == "summary":
            entries.append(newspaper.export_edition(event, game["events"]))
            continue
        source_link = ""
        url = event.get("data", {}).get("source_url")
        if isinstance(url, str):
            parsed = urlparse(url)
            if event["data"].get("status") == "sourced" and parsed.scheme == "https" and parsed.hostname == "api.worldbank.org" and not parsed.username and not parsed.password:
                source_link = f'<p><a href="{esc(url)}" target="_blank" rel="noopener noreferrer">World Bank source ↗</a></p>'
        entries.append(
            f'<article class="{esc(event["kind"])}"><small>{event["year"]} · {esc(event["kind"])}'
            f'{" · OBSERVER ONLY" if event["observer_only"] else ""}</small>'
            f'<h2>{esc(event["title"])}</h2><p>{esc(event["body"])}</p>{source_link}'
            f'<details><summary>Recorded data</summary><pre>{esc(json.dumps(event["data"], indent=2, ensure_ascii=False))}</pre></details></article>'
        )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(game['name'])} — Earthbound journal</title><style>
body{{background:#101a1b;color:#e5eee5;font:16px/1.65 system-ui;max-width:900px;margin:50px auto;padding:0 24px}}
article{{background:#172426;border-left:3px solid #8ca9af;padding:22px;margin:15px 0;border-radius:8px}}
.diary{{border-color:#a4afb3}}.proposal{{border-color:#c9b1f0}}.assessment{{border-color:#e8b65f}}
.success{{border-color:#a6d89a}}.failure,.blocked,.penalty{{border-color:#f39b92}}.audit{{border-color:#e8b65f}}.hidden{{border-style:dashed}}
small{{color:#a7b8b8}}a{{color:#93c4d0}}h2{{font-size:20px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}}
p{{white-space:pre-wrap}}summary{{cursor:pointer}}
.newspaper{{background:#f1ead9;color:#24251f;border:1px solid #c4bba6;border-radius:0;font-family:Georgia,serif}}
.newspaper header{{text-align:center;border-bottom:4px double #24251f}}
.newspaper h1{{font-size:40px;margin:10px 0}}.newspaper section{{border-bottom:1px solid #b9b09d;padding:14px 0}}
.newspaper small{{color:#555548}}.newspaper h2{{font-family:Georgia,serif;font-weight:bold}}
</style>
<h1>{esc(game['name'])}</h1><p>Earthbound · {esc(game['mode'])} mode · seed {game['seed']} · strategist {esc(game.get('ai_name', 'GAIA'))}</p>
<p>Fictional simulation, not a climate forecast. Includes private character diaries and observer-only facts.
Diaries and rationales are generated self-report, not hidden model reasoning.</p>{''.join(entries)}</html>"""


class Handler(BaseHTTPRequestHandler):
    def valid_host(self):
        try:
            allowed = {"127.0.0.1", "localhost", "::1"}
            allowed.update(getattr(self.server, "allowed_hosts", ()))
            return urlparse("http://" + self.headers.get("Host", "")).hostname in allowed
        except ValueError:
            return False

    def log_message(self, fmt, *args):
        if not self.path.startswith("/api/state"):
            super().log_message(fmt, *args)

    def send(self, status, payload, mime="application/json; charset=utf-8", filename=None):
        body = json.dumps(payload, ensure_ascii=False).encode() if mime.startswith("application/json") else (payload.encode() if isinstance(payload, str) else payload)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if not self.valid_host():
                return self.send(403, {"error": "Only this server's Host headers are accepted."})
            parsed = urlparse(self.path)
            path = parsed.path
            with LOCK:
                if path == "/api/state":
                    return self.send(200, snapshot())
                if path == "/api/saves":
                    items = []
                    seen = set()
                    for file in SAVES.glob("*.json"):
                        try:
                            stat = file.stat()
                            stamp = (stat.st_mtime_ns, stat.st_size)
                            key = str(file)
                            seen.add(key)
                            cached = _SAVE_META_CACHE.get(key)
                            if cached and cached[0] == stamp:
                                items.append(cached[1])
                                continue
                            g = json.loads(file.read_text("utf-8"))
                            meta = {"id": g["id"], "name": g["name"], "year": g["world"]["year"],
                                    "mode": g["mode"], "modified": stat.st_mtime}
                            _SAVE_META_CACHE[key] = (stamp, meta)
                            items.append(meta)
                        except (OSError, ValueError, KeyError):
                            continue
                    for stale in list(_SAVE_META_CACHE):
                        if stale not in seen:
                            _SAVE_META_CACHE.pop(stale, None)
                    return self.send(200, sorted(items, key=lambda x: x["modified"], reverse=True))
                if path in ("/api/export.json", "/api/export.html"):
                    game = STATE["game"]
                    if not game:
                        raise ValueError("Start a game first.")
                    if path.endswith(".json"):
                        return self.send(200, game, filename="earthbound-save.json")
                    return self.send(200, export_html(game), "text/html; charset=utf-8", "earthbound-journal.html")
            static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
            if path in static:
                name, mime = static[path]
                return self.send(200, (ROOT / name).read_bytes(), mime + "; charset=utf-8")
            self.send(404, {"error": "Not found"})
        except ValueError as exc:
            self.send(400, {"error": str(exc)})
        except Exception:
            traceback.print_exc()
            self.send(500, {"error": "Could not read local data. See the server terminal."})

    def do_POST(self):
        try:
            if not self.valid_host():
                return self.send(403, {"error": "Only this server's Host headers are accepted."})
            # Prevent other websites from issuing requests to the local game.
            expected = f"http://{self.headers.get('Host', '')}"
            if self.headers.get("Origin") not in (None, expected):
                return self.send(403, {"error": "Cross-origin requests are not allowed."})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send(415, {"error": "Use application/json."})
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Invalid request size.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            path = urlparse(self.path).path
            if path == "/api/cliffnotes":
                overview = generate_cliffnotes(body.get("id"), body.get("year"), body.get("rewrite") is True,
                                               game_wide=body.get("scope") == "game")
                return self.send(200, {"overview": overview})
            if path == "/api/models":
                with LOCK:
                    connection = {**CONNECTION, **{k: v for k, v in body.items() if k in CONNECTION and k != "api_key"}}
                    if body.get("api_key"):
                        connection["api_key"] = body["api_key"]
                return self.send(200, {"models": engine.get_models(connection)})
            if path == "/api/save-setup":
                game_id = body.get("id", "")
                if not isinstance(game_id, str) or len(game_id) != 32 or any(c not in "0123456789abcdef" for c in game_id):
                    raise ValueError("Invalid save ID.")
                file = SAVES / (game_id + ".json")
                if not file.exists():
                    raise ValueError("Save not found.")
                return self.send(200, save_setup(json.loads(file.read_text("utf-8"))))
            if path in ("/api/generate-criteria", "/api/generate-setup-field"):
                with LOCK:
                    connection = copy.deepcopy(CONNECTION)
                if path == "/api/generate-criteria":
                    chunks = engine.open_win_criteria_stream(body, connection)
                else:
                    chunks = engine.open_setup_field_stream(body.get("field", ""), body, connection)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
                self.end_headers()
                try:
                    for piece in chunks:
                        self.wfile.write(piece.encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                return
            with LOCK:
                if STATE["busy"]:
                    return self.send(409, {"error": "A year is being simulated. Wait until it finishes."})
                if path == "/api/connection":
                    updated = {**CONNECTION, **{k: v for k, v in body.items() if k in CONNECTION and k != "api_key"}}
                    if body.get("api_key"):
                        updated["api_key"] = str(body["api_key"])
                    if body.get("clear_key"):
                        updated["api_key"] = ""
                    engine.validate_connection(updated)
                    write_json(DATA / "connection.json", updated)
                    CONNECTION.update(updated)
                    STATE["recovery"] = recovery_info(STATE["game"], CONNECTION)
                    return self.send(200, {"ok": True})
                if path == "/api/new":
                    game = engine.new_game(body, CONNECTION)
                    save_game(game)
                    STATE.update(game=game, phase="Ready", error=None, preview=None, recovery=None)
                    return self.send(200, snapshot())
                if path == "/api/load":
                    game_id = body.get("id", "")
                    if not isinstance(game_id, str) or len(game_id) != 32 or any(c not in "0123456789abcdef" for c in game_id):
                        raise ValueError("Invalid save ID.")
                    file = SAVES / (game_id + ".json")
                    if not file.exists():
                        raise ValueError("Save not found.")
                    game = json.loads(file.read_text("utf-8"))
                    save_game(game)
                    recovery = recovery_info(game, CONNECTION)
                    STATE.update(game=game, error=None, preview=None, recovery=recovery,
                                 phase="Interrupted year available — resume when ready" if recovery else "Save loaded")
                    return self.send(200, snapshot())
                if path == "/api/turn":
                    if not STATE["game"]:
                        raise ValueError("Start a game first.")
                    if (STATE["game"].get("mission") or {}).get("status") == "handed_over":
                        raise ValueError("Humanity now controls this experiment. Autonomous play has ended.")
                    if STATE["game"]["world"].get("operational_access", 100) <= 0:
                        raise ValueError("The strategist has no operating access. Autonomous play has ended.")
                    STATE.update(busy=True, phase="Starting the next year", error=None, preview=None)
                    threading.Thread(target=run_turn, args=(copy.deepcopy(STATE["game"]), copy.deepcopy(CONNECTION)), daemon=True).start()
                    return self.send(202, {"ok": True})
            self.send(404, {"error": "Not found"})
        except (ValueError, TypeError) as exc:
            self.send(400, {"error": str(exc)})
        except Exception:
            traceback.print_exc()
            self.send(500, {"error": "Local server error. See the server terminal; previous save preserved."})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1", help="Use 0.0.0.0 to allow LAN connections.")
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    try:
        load_disk()
    except (ValueError, OSError, KeyError) as exc:
        print(f"Could not restore active save: {exc}")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.allowed_hosts = set()
    if args.host == "0.0.0.0":
        server.allowed_hosts.update(socket.gethostbyname_ex(socket.gethostname())[2])
    else:
        server.allowed_hosts.add(args.host)
    if args.open_browser:
        import webbrowser
        threading.Timer(0.5, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")).start()
    print(f"\nEARTHBOUND — http://127.0.0.1:{args.port}\nKeep this window open. Ctrl+C stops the server.\n")
    for address in sorted(server.allowed_hosts - {"127.0.0.1"}):
        print(f"LAN access: http://{address}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
