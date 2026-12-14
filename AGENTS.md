# Agent Guidelines

## Project Overview

**Earthbound** is a local-first, browser-based adaptive strategy game. A local OpenAI-compatible LLM (Strata, default `http://127.0.0.1:8085/v1`) plays an ongoing AI strategist while a separately prompted game master (GM) adjudicates open-ended moves and human reactions.

- **Zero external dependencies:** Python 3.10+ standard library only (`server.py` on `http://127.0.0.1:8765`) and vanilla frontend (`index.html`, `app.js`, `style.css`) with no build step.
- **Python runtime:** If `python` is not on `PATH` (avoid Windows Store stubs), `Start Game.ps1` uses `.runtime\python.exe` or `D:\AI\flux\required\strata\terminal\current\python\python.exe`.
- **Tests & benchmarks:** Run tests with `python -m unittest discover -s . -p "test_*.py"`. Use `python benchmark_game.py --years 30 --rounds 2` for scripted mechanics checks (no live LLM calls unless `--local` is passed).

## Architecture Map

- `server.py` — HTTP server, `/api/state`, saves (`data/saves/`), and turn checkpoints (`data/checkpoints/`). `data/` is gitignored and holds live saves and `connection.json` (contains API key—never log or expose it).
- `engine.py` & `adaptive.py` — Turn loop, LLM API client, strict schema validation, and rulesets. New experiments use **ruleset 2** (adaptive); older classic saves remain supported without history migration.
- `prompt_context.py` — Deterministic, local context selection (soft ~16,000-char target for optional context; never uses an extra summarizer LLM).
- `outcomes.py`, `actor.py`, `facts.py`, `baseline.py` — Dice/effects & consistency checks, independent human actors, World Bank lookups, and frozen baseline excerpts.
- `readability.py`, `newspaper.py`, `turn_checkpoint.py`, `performance.py` — Simple reading-mode summaries (inline in existing calls), year-end Gazette generation (no extra LLM call), crash-safe checkpoint recovery, and token/timing diagnostics.
- `index.html`, `app.js`, `style.css` — Browser UI, live turn previews, journal/spoiler filters, and Simple mode toggle.

## Core Design Invariants

- **Strict information boundaries:** Private strategist diaries and hidden player details must never leak into GM or unaware-human prompts; standing GM instructions must never be sent to the strategist; observer-only data stays behind the UI spoiler toggle.
- **Python owns truth:** Ledgers, budgets, pre-roll rubrics/effects, d100 rolls, deterministic sanctions, and JSON schema validation live in code. Never silently repair missing model decisions or fall back to demo mode on error.
- **Safe saves & backwards compatibility:** Committed saves remain untouched if a turn fails or times out (resume via checkpoints). Do not break loading older classic or adaptive saves.

## Restarting the Game Server

- You may launch `restart-game.bat` whenever a server restart is needed to pick up changes.
- **Launch it in a standalone visible window** on the user's computer (for example, `Start-Process -FilePath 'restart-game.bat'` in PowerShell) so the user can see the prompt—do not run it inline inside the agent's own shell.
- **Do not interrupt an active generation.** Before launching `restart-game.bat`, check whether the game is currently generating a turn or result (for example, by checking `busy` in `GET http://127.0.0.1:8765/api/state` if the server is running).
- If a generation is in progress, wait until it finishes (`busy` becomes `false`) before launching `restart-game.bat`.

## LLM Context Budget

- Keep the prompt and context sent to the LLM as compact as possible without sacrificing output quality or relevance.
- Include only the state, history, and details genuinely needed for the specific decision or generation step—prefer targeted local selection, concise fields, and excerpts (see `prompt_context.py`) over dumping full game logs or redundant payloads.
- Whenever adding or modifying LLM calls, actively trim unnecessary fields and verify that the remaining context is still sufficient to produce coherent, well-grounded results.

## Git Workflow

- Whenever the user asks to commit changes (or mentions committing), commit the changes to Git and also push them to the remote repository.
