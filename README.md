# promptographer

A simple, sophisticated chat app with a dark, elegant interface. The logo
uses the [Koh Santepheap](https://fonts.google.com/specimen/Koh+Santepheap)
typeface for a refined, high-design feel.

## Features
- **Two input modes** (toggle in the bottom bar):
  - **Generate**: pick a **Type** (Image generation, Video generation, Music
    generation, Vibe coding app, Story idea) from the dropdown, type rough words
    in the live input; ❯ sends them to the AI, which fleshes them into one
    detailed prompt written for that purpose (rewrite, add detail, continue,
    fill blanks — its discretion). Your words stay highlighted in gold inside
    the AI's text.
  - **Edit**: describe a change ("make it darker, add rain"); ❯ sends it and
    the AI revises the current prompt per your instruction instead of
    generating from your words.
- **Version navigation**: ‹ / › step through versions; **+** asks the AI for a
  fresh take on the same draft (a new version is appended).
- **Chevrons**: ❮ copies the current AI version into the left prompt box and
  clears the input; ❯ (below ❮) sends your text to the AI.
- **Model log**: the icon at the top right of the prompt box lists every model
  that has shaped the prompt (each refine appends its model; duplicates are not
  repeated)
- **Copy buttons**: beside the prompt's **i** icon, one copies the prompt box to
  the clipboard; the AI pane's copy icon sits at its right edge and copies the
  shown AI version — both flash green on success
- **Reasoning off, capped replies**: refine requests ask the server to skip
  chain-of-thought (`reasoning_effort: "none"`), cap the reply length and set a
  repetition penalty; a reply that still degenerates into loops is retried once
  with a firmer penalty. Hybrid-reasoning models return just the prompt — no
  leaked thinking, no runaway loops
- **Session autosave / autoload**: every user or AI change (refine, edit, fresh
  take, version stepping, prompt-box edits) is saved to `data/promptographer.db`
  (SQLite); the latest session is restored automatically at startup — prompt
  box, versions and log included
- **New** (top-right, beside the gear): wipes the session — prompt box, AI view,
  all versions and the newest DB row clear — and starts fresh and blank
  (asks to confirm first)
- **Two panes**: left = prompt box (80%) + live input (20%), right = AI view;
  both in Koh Santepheap, no chat bubbles
- **LLM connection via the `llm-connection-manager-python` plugin**: Settings
  modal (gear icon) manages profiles for any OpenAI-compatible server —
  add / save / switch / forget, model dropdown, Test connection
- Automatic browser launch; settings opens itself when nothing is configured
- **Single instance**: starting a second copy detects the running one, opens
  it in the browser and exits instead of binding the port twice
- Windows launcher (`launch.bat`) manages `.venv/` and reinstalls dependencies
  only when `requirements.txt` changes

## Requirements
- Python 3 (on PATH) and an OpenAI-compatible LLM server to talk to

## Run it
Double-click `launch.bat`. First run creates `.venv/`, installs Flask, and
opens http://127.0.0.1:5731. Close the console window to stop.

Manually:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python promptographer.py
```

Pass `--no-browser` (or set `PROMPTOGRAMMER_NO_BROWSER=1`) to skip the
automatic browser tab.

## First use
1. Click the gear icon (Settings — LLM Connection).
2. Add a connection: name + base URL (e.g. `http://localhost:11434`) + optional API key.
3. Press **Test connection**, pick a model, close Settings.
4. Choose a **Type** in the bottom bar (it tells the AI what the prompt is for),
   type rough words in the bottom-left input and press **❯**; the AI writes
   a full prompt on the right (your words highlighted). Switch the bottom bar
   to **Edit** to instruct changes to the current prompt instead.
5. Use ‹ / › to step through versions and **+** for a fresh take; press ❮ to
   copy the current one into the prompt box and start the next round.

Connection profiles persist under the `promptographer` prefix in
`%APPDATA%\llm-connection-manager\connections.json`, shared safely with other
apps using the same plugin.

## Project layout
| File | Purpose |
|---|---|
| `promptographer.py` | Flask app, LLM chat calls, version (single source of truth) |
| `config.json` | Prompt types for the Generate dropdown — edit labels/guidance freely; the server re-reads it on every request |
| `data/promptographer.db` | SQLite session store (autosaved; latest session autoloads at startup) — created automatically |
| `templates/index.html` | Dual-pane chat UI + Settings modal (HTML/CSS/JS) |
| `static/` | Static assets — drop `favicon.ico` here (served at `/favicon.ico`) |
| `plugins/llm-connection-manager-python/` | Connection-profile plugin (read-only; imported, never edited) |
| `requirements.txt` | Dependencies (Flask only; plugin is stdlib-only) |
| `launch.bat` | venv setup + launch script |