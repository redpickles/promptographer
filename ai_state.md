# AI Project State

## Project Overview
`promptographer` — a simple, sophisticated chat app (Python/Flask), dark UI,
Koh Santepheap logo font. Dual chat panes: left = user input, right = AI-only.
LLM connectivity via the `llm-connection-manager-python` plugin (Settings modal).

## Stack & Architecture
- **Language/Framework:** Python 3 + Flask 3.x; frontend is plain HTML/CSS/JS; sessions persist in SQLite (`data/promptographer.db`, stdlib `sqlite3`)
- **Core Dependencies:** flask only; plugin is stdlib-only, imported read-only from `plugins/llm-connection-manager-python` via sys.path insert
- **Entrypoints:** `promptographer.py` (http://127.0.0.1:5731); `launch.bat` (venv + deps + run)
- **Data Flow:** Browser → `/api/refine` (Generate) / `/api/edit` (Edit) → `complete()` → OpenAI-compatible `/chat/completions` of the plugin's active connection; Settings modal → `/api/connections/*` → plugin public API

## Status & Constraints
- **Current Status:** Working v0.2.4.13, verified live against PolyStrata (gemma-4-26b-a4b): refine + edit cycle produces clean, revised prompts.
- **Known Blockers / Constraints:** None.

## Decisions & Gotchas
- `icon.svg` — app icon: lowercase gold "p" (gradient #f3e6c8→#c9a86a→#8a6d3b) on dark #0b0d12 rounded square; Koh Santepheap 700 latin subset embedded as base64 woff2 data-URI (~17 KB), so it renders correctly anywhere. Verified side-by-side against the live font.
- Version defined once in `promptographer.py` (`VERSION`), injected into the page.
- Single instance via pre-flight port check + OSError fallback in `main()`; a losing instance just opens the winner's URL.
- Plugin manager uses `prefix="promptographer"` and default JsonStore (`%APPDATA%\llm-connection-manager\connections.json`) — prefix isolates our profiles from other apps' `chatbox` bucket. Never modify `plugins/` (read-only rule).
- `auto_refresh_threaded=True` on the manager → add/save/switch/delete return immediately; frontend refetches state after ~0.7 s to pick up async model lists.
- Versions are in-memory only, lost on restart.
- `--no-browser` / `PROMPTOGRAMMER_NO_BROWSER=1` suppress auto browser open.
- Plugin semantics preserved: key masking first3…last2, blank-name rejection, "server listed no models" status.

## Latest Session Delta
- v0.2.4.13: fix — `.prompt-box` lacked `white-space: pre-wrap`, so newline-bearing text set programmatically (chevron import, library Edit/Duplicate, savedPrompt restore) collapsed its line breaks. Now matches `.ai-view`; point-form output survives the chevron import. `boxText()` (textContent) carries the newlines into refine.
- v0.2.4.12: vibe-coding guidance in `config.json` gains "Use concise point form." — `_load_types()` reads the file per request, so it's live without a restart (verified via /api/state). Gotcha: config edits need no restart; template/code edits do.
- v0.2.4.11: UI font is Poppins (Google Fonts link, weights 300/400/600, `display=swap`, not bundled) — body + the three text windows use `"Poppins", "Segoe UI", system-ui, …` (Segoe/Inter dropped from the stack). Koh Santepheap unchanged (logo, chevron, modal h2). Note: needs internet for the font; offline falls back to Segoe UI.
- v0.2.4.10: all three text windows (prompt box, live input, AI view) at 16px (v0.2.4.9 had set 18px); family/weight unchanged (Segoe UI stack, 300).
- v0.2.4.9: all three text windows (prompt box, live input, AI view) set to 18px (was 20/22/20); family/weight unchanged (Segoe UI stack, 300).
- v0.2.4.8: prompt box, live input and AI view now use the UI sans-serif font (same family as the pane headings) instead of Koh Santepheap; size/weight (20–22px, 300) unchanged. Koh Santepheap remains on the logo + modal h2 + chevron.
- v0.2.4.7: library Pin. `pinned` column (PRAGMA migration), `/api/library/pin` (set/unset), `/api/library` returns `pinned` and orders pinned-first (then id DESC). Card bar gains a pin icon before Edit (gold + filled head when pinned); clicking toggles and re-sorts locally. Verified: pin round-trip on a temp DB.
- v0.2.4.6: library search is token-AND — query split on whitespace, entry matches when every token appears in its cached lowercase haystack (prompt + style + tags); word order irrelevant ("woman car" now matches). Haystack built once per item object (`_hay`), so keystrokes are pure `indexOf` scans. Gotcha: `_hay` cache assumes text fields don't change without a refetch — true today (items refetched on modal open).
- v0.2.4.5: Style filter dropdown added before the rating filter ("All styles" + one option per `config.json` type label, plus any style found on library entries); exact-label match, resets on modal open. `renderLibrary` inlined into the open handler so options fill before first render.
- v0.2.4.4: fix — changing the filter state dropdown (Any/Rated/Unrated) didn't re-render the list (`syncFilterControls` only toggled control states); it now calls `renderLibRows()`. Star clicks route through the same path.
- v0.2.4.3: Lightroom-style rating filter replaces the dropdowns: `Filter: [=/≥/≤] [★★★★★ clickable threshold] [Any/Rated/Unrated]`. Stars greyed out unless state = Rated; click same star again clears threshold (0 = all rated). Same-net semantics as v0.2.4.1/2. Resets on modal open.
- v0.2.4.2: consolidated rating filter into one dropdown (All/Unrated/exactly N★/N★ or higher/N★ or lower) — superseded by v0.2.4.3 (too many options).
- v0.2.4.0: library ratings + info-badge removal. Library cards get a 1–5 star rating on the icon bar's left edge (gold stars, click to set; `rating` column on `library` with PRAGMA migration, `/api/library/rate` endpoint, rating returned by `/api/library`); clicking the already-lit star clears the rating to 0. The model-count badge on the prompt's "i" button was removed (popover unchanged). Verified: rate endpoint round-trips (rating 4 persisted).
- v0.2.3.7: library style chips get per-style colors — each type in `config.json` carries a `color` hex (all same saturation/brightness as the accent `#c9a86a`, hues: image gold, video blue, music violet, vibe-coding green, story red); frontend maps label→color and tints text + 14%-alpha background; unknown styles keep the accent.
- v0.2.3.6: library card prompt text is click-to-expand — clicking toggles the 3-line clamp off (full text, `white-space: pre-wrap`); clicking again collapses. Per-card independent toggle.
- v0.2.3.5: library cards gained a Duplicate icon (between Edit and Delete) — loads the prompt into the editor with the edit link cleared, so saving inserts a new copy instead of updating the source row.
- v0.2.3.4: saving while editing a library entry replaces that row instead of inserting a duplicate — the Edit icon records the source id, save sends it, server UPDATEs when present (**New** clears the link).
- v0.2.3.3: Edit-mode revisions replace the current version in place (`_versions[i] = entry`, index unchanged) instead of appending; **+** fresh takes still append a new version.
- v0.2.3.2: library cards gained a bottom-right bar with two icons — Edit (loads the saved prompt into the prompt box, closes the modal, autosaves) and Delete (confirm, then `/api/library/delete` removes the row).
- v0.2.3.1: library tags are LLM-generated (`TAG_SYSTEM` + `complete()`, comma-split, capped at 6) with `_auto_tags` keyword heuristic as fallback when the call fails; save button shows "Asking the model for tags…" while waiting. Modal is 90vw×90vh; cards in a responsive grid (`repeat(auto-fill, minmax(300px, 1fr))`); search bar filters prompt/style/tags client-side.
- v0.2.3.0: Library. `library` table (created_at/prompt/style/tags) in the same db. Save icon beside the prompt's "i" saves the current prompt box with the selected Style label + auto tags (first 6 distinct content words, stopwords dropped). Header **Library** button opens a modal listing saved prompts newest-first (prompt, style chip, tag chips, date). Endpoints: `/api/library/save`, `/api/library`.
- v0.2.2.4: bottom-bar label "Type:" renamed to "Style:". Header bars equalized (34px buttons, centered) in v0.2.2.3 follow-up.
- v0.2.2.3: SQLite store moved into `data/` (`DB_PATH` + auto `mkdir`). Copy-to-clipboard buttons added: beside the prompt's "i" icon (copies the prompt box) and right-aligned in the AI header (copies the shown AI version); both flash green on success, disabled state tracks box text / current version. Verified in-browser (clicks, disabled toggling, no console errors).
- v0.2.2.2: AI-pane nav is now ‹ prev / › next / **+** fresh take. › steps *forward* through history via new `/api/versions/forward` (mirror of prev; disabled at the newest); the old regenerate behaviour moved to the **+** button (`/api/versions/next`, unchanged server-side). Loop-error message now says "press +".
- v0.2.2.0: session persistence. `data/promptographer.db` (SQLite, sessions table: created_at/updated_at/data JSON). `_autosave()` upserts the newest row after every change (refine/edit/next/prev + client debounced `/api/session/save` on prompt-box edits, 900 ms); `_autoload()` restores the latest row into memory at import; `/api/state` carries `session` + `savedPrompt` so the UI boots restored. New button wipes memory + newest DB row. Library of saved prompts arrived in v0.2.3.0 as its own table.
- v0.2.1.3: "New" button beside the gear — `/api/session/new` wipes versions/model log/index under the lock; frontend confirms, then clears prompt box, live input, versions and log (AI view back to "Standing by."). Ignored while busy.
- v0.2.2.1: Edit mode no longer shows a hint text (the "Describe the change…" line is gone; the input placeholder is the only guide). The chevron's "Copied…" flash is unchanged.
- v0.2.1.2: prompt types. The generate-mode hint text is replaced by a "Type:" dropdown (Image / Video / Music generation, Vibe coding app, Story idea) fed from `config.json` via `/api/state`. The selected type's `guidance` is appended to REFINE_SYSTEM so the AI writes wording suited to that purpose; the type is stored per version and reused on › fresh takes. The chevron's "Copied…" message flashes for 2.5 s then restores the dropdown.
- v0.2.1.1: manual send — the 5-second idle trigger is gone; ❯ under ❮ sends the live input (mode-aware: /api/refine or /api/edit), disabled when empty or busy; hints/placeholders updated.
- v0.2.1.0: two input modes. Generate = refine-by-pause (unchanged). Edit = instruction-driven revision of the current AI version (`/api/edit`, `EDIT_SYSTEM`); each edit appends a version (`kind: "edit"`), › re-applies the edit with a fresh take. Toggle lives in the hint bar; in Edit mode instruction words are not highlighted.
- v0.2.0.8: repetition-degeneration guard. Requests carry `repeat_penalty: 1.1`; `_loops()` (same 6-word phrase ≥3×) triggers one retry at 1.3, then a friendly error. Loops on PolyStrata/gemma-4 are stochastic (same input sometimes clean, sometimes looped); server accepts `repeat_penalty` plus OpenAI `frequency_penalty`/`presence_penalty`.
- v0.2.0.7: fix leaked reasoning + runaway loop. `complete()` now sends `reasoning_effort: "none"` and `max_tokens: 1024`; empty content returns a friendly error instead of a blank version. Verified live: clean prompt, no thinking text.
- v0.2.0.5: fix Test Connection wiping the list — button sent GET to a POST endpoint (405 → HTML → `renderState({})`). Now passes `{}`; `api()` throws on any non-OK response instead of silently returning `{}`. Verified: connections persist across `/api/connections/test`.
- v0.2.0.3: model readout removed from AI pane head; prompt-box header gained a model-log icon (big italic "i" + count badge, popover listing models that shaped the prompt). Server keeps an ordered unique `_model_log`, appended per successful refine; `/api/versions/*` and `/api/refine` payloads now include `models`.
- v0.2.0.0: refine-by-pause workflow. 5s idle → `/api/refine` fleshes rough draft into a prompt (user words highlighted client-side, stopwords filtered, `**` stripped server-side); `/api/versions/next|prev` version stepping; ❮ chevron copies current version into prompt box + clears input. Verified full cycle against live LLM. Old `/api/chat` removed.

## Gotchas (verified the hard way)
- Flask caches templates when debug=False → **restart the server after template edits** (browser reload alone won't pick them up).
- The browser `api()` helper uses POST only when a body is passed; pass `{}` for bodyless POST endpoints (caused 405s once).
- A stale server on :5731 keeps stealing the port between turns — kill all `promptographer.py` processes before testing.
- Active LLM host is **PolyStrata 0.1.66** (Python, llama.cpp-style API) at 10.0.0.35:8080; gemma-4-26b-a4b thinks by default. Per-request `reasoning_effort: "none"` and `chat_template_kwargs: {"enable_thinking": false}` both suppress it (verified). The "Unsloth" connection (10.0.0.35:8888) was unreachable during testing.
- gemma-4 without a system prompt answers in agent-style JSON with a `thought` field — always send REFINE_SYSTEM.

## Immediate Next Actions
1. Optional: persist versions, streaming responses, error retry.