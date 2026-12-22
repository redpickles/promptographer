# AI Project State

## Project Overview
`promptographer` — a simple, sophisticated chat app (Python/Flask), dark UI,
Koh Santepheap logo font. Dual chat panes: left = user input, right = AI-only.
LLM connectivity via the `llm-connection-manager-python` plugin (Settings modal).

## Stack & Architecture
- **Language/Framework:** Python 3 + Flask 3.x; frontend is plain HTML/CSS/JS; sessions persist in SQLite (`data/promptographer.db` by default — folder configurable via `data_folder` in config.json; stdlib `sqlite3`)
- **Core Dependencies:** flask only; plugin is stdlib-only, imported read-only from `plugins/llm-connection-manager-python` via sys.path insert
- **Entrypoints:** `promptographer.py` (http://127.0.0.1:5731); `launch.bat` (venv + deps + run)
- **Data Flow:** Browser → `/api/refine` (Generate) / `/api/edit` (Edit) / `/api/versions/next` (+ fresh take) → `complete()` → OpenAI-compatible `/chat/completions` of the plugin's active connection; Settings modal → `/api/connections/*` → plugin public API

## Status & Constraints
- **Current Status:** Working v0.2.5.4 — refine/edit/fresh-take cycle verified live (active connection: qwen4 strata); data-folder setting verified end-to-end (switch + db copy + autosave into new folder).
- **Known Blockers / Constraints:** None.

## Decisions & Gotchas
- `icon.svg` — app icon: lowercase gold "p" (gradient #f3e6c8→#c9a86a→#8a6d3b) on dark #0b0d12 rounded square; Koh Santepheap 700 latin subset embedded as base64 woff2 data-URI (~17 KB), so it renders correctly anywhere. Verified side-by-side against the live font.
- Version defined once in `promptographer.py` (`VERSION`), injected into the page.
- Single instance via pre-flight port check + OSError fallback in `main()`; a losing instance just opens the winner's URL.
- Plugin manager uses `prefix="promptographer"` and default JsonStore (`%APPDATA%\llm-connection-manager\connections.json`) — prefix isolates our profiles from other apps' `chatbox` bucket. Never modify `plugins/` (read-only rule).
- `auto_refresh_threaded=True` on the manager → add/save/switch/delete return immediately; frontend refetches state after ~0.7 s to pick up async model lists.
- `--no-browser` / `PROMPTOGRAMMER_NO_BROWSER=1` suppress auto browser open.
- Plugin semantics preserved: key masking first3…last2, blank-name rejection, "server listed no models" status.
- Variation slider value is UI-only (resets to 25 on reload); sent per fresh take as `variation`, stored on the version entry for history.

## Latest Session Delta
- Config-only (no version bump): new type "lyrics" (Lyrics, #69c9c2) in config.json — guidance instructs complete lyrics organized in standard sections ([verse]/[chorus]/[bridge], plus [intro]/[outro]/repeats as the music serves).
- v0.2.5.4: "Data folder" setting in Settings (gear) — `data_folder` key in config.json drives `_data_dir()` (relative → app dir; default `<app>/data`); `/api/settings/data-folder` validates + mkdirs, copies the existing db to the new folder, persists the key (types preserved); `_db()` mkdirs on every open. Modal title is now plain "Settings". Verified: default folder, empty-path 400, switch + db copy + autosave-into-new-db, restore.
- v0.2.5.3: rewrite guidance — if the user writes in point form, the rewrite mirrors point form; AI picks how many points suffice.
- v0.2.5.2: new config.json type "rewrite" (Rewrite) — detects technical vs artistic prompts, fixes spelling/grammar unless intentional, clearer+concise for technical, elegant for artistic.
- v0.2.5.1: ❮ chevron import switches to Edit mode (`setMode("edit")`) — the imported prompt is now something to instruct; transient hint reworded.
- v0.2.5.0: variation slider beside **+** (AI header) — creative liberty of fresh takes. Range 0–100, default 25; numeric label rides under the knob (updates on `input`), reset icon snaps back to 25. `/api/versions/next` takes `variation` → `_variation_message()` bands (≤0 identical / ≤25 moderate / ≤60 substantial / ≤90 bold / >90 dramatic) + `_variation_temperature()` (0→0.2 … 100→1.4) sent as `temperature` in `complete()`; refine/edit keep server-default temp.
- Older deltas: `docs/history.md` (newest first; mirrors git subjects plus extra detail).

## Gotchas (verified the hard way)
- Flask caches templates when debug=False → **restart the server after template edits** (browser reload alone won't pick them up).
- The browser `api()` helper uses POST only when a body is passed; pass `{}` for bodyless POST endpoints (caused 405s once).
- A stale server on :5731 keeps stealing the port between turns — kill all `promptographer.py` processes before testing.
- LLM hosts seen: PolyStrata 0.1.66 (llama.cpp-style, 10.0.0.35:8080) — gemma-4 thinks by default; `reasoning_effort: "none"` and `chat_template_kwargs: {"enable_thinking": false}` both suppress it. Current active connection: qwen4 strata.
- gemma-4 without a system prompt answers in agent-style JSON with a `thought` field — always send REFINE_SYSTEM.

## Immediate Next Actions
1. Optional: streaming responses, error retry, persist the slider value per session.