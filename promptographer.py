"""promptographer — a simple, sophisticated prompt-refining chat app.

Entry point: python promptographer.py
The version lives here and nowhere else (single source of truth).

LLM connections are managed by the plugins/llm-connection-manager-python
plugin (imported read-only, stdlib only). The browser Settings modal drives
the same public API the tkinter panel binds to.

Workflow: the user types rough words; after a 5-second pause the AI fleshes
them into a detailed prompt (user's words highlighted). Versions can be
stepped with prev/next, and the middle chevron copies the current version
into the left prompt box.
"""
import json
import os
import re
import shutil
import socket
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

# Import the plugin from plugins/ (read-only — never modify it there).
PLUGIN_DIR = Path(__file__).resolve().parent / "plugins" / "llm-connection-manager-python"
sys.path.insert(0, str(PLUGIN_DIR))
from llm_connection_manager import LlmConnectionManager, chat_url  # noqa: E402

VERSION = "0.2.5.4"
HOST = "127.0.0.1"
PORT = 5731
APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
DEFAULT_DATA_DIR = APP_DIR / "data"  # used when config.json carries no data_folder

app = Flask(__name__)

# One shared manager; own prefix isolates our profiles in the shared bucket file.
mgr = LlmConnectionManager(prefix="promptographer", auto_refresh_threaded=True)

REFINE_SYSTEM = (
    "You are promptographer's prompt refiner. The user types rough words, "
    "fragments and ideas. Turn them into ONE detailed, descriptive prompt. "
    "Use your discretion: rewrite it if unclear, add missing detail, continue "
    "an unfinished thought, fill in the blanks when the user is only jotting "
    "words, or combine fragments into something coherent. Keep the user's own "
    "key words intact wherever natural — they will be highlighted. When asked "
    "for a fresh take, vary the structure and emphasis. "
    "Reply with only the prompt text: no preamble, no quotes, no markdown."
)

EDIT_SYSTEM = (
    "You are promptographer's prompt editor. Below is the current prompt; the "
    "user instructs how to change it. Apply their instruction: add, remove, "
    "reshape or re-tone — only what they ask for. Keep everything else intact "
    "(subject, facts, style) unless the instruction implies changing it. "
    "Reply with only the revised prompt text: no preamble, no quotes, no markdown."
)


def _load_config() -> dict:
    """Raw config.json contents; {} on any problem."""
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_types() -> list:
    """Prompt types from config.json (id + label + guidance); empty on any problem."""
    return [t for t in _load_config().get("types", []) if t.get("id") and t.get("label")]


def _data_dir() -> Path:
    """The data folder from config.json ("data_folder"); relative paths resolve
    against the app folder; defaults to <app>/data when unset."""
    raw = str(_load_config().get("data_folder", "")).strip()
    if not raw:
        return DEFAULT_DATA_DIR
    p = Path(raw).expanduser()
    return p if p.is_absolute() else APP_DIR / p


def _type_guidance(type_id: str) -> str:
    for t in _load_types():
        if t.get("id") == type_id:
            return str(t.get("guidance", "")).strip()
    return ""

# In-memory version history for this server run.
_versions = []          # list of {"prompt": str, "model": str}
_version_index = -1
_model_log = []         # ordered unique list of model ids that shaped the prompt
_last_box = ""          # latest prompt-box text from the client (for autosave)
_lock = threading.Lock()


# ---- Session + Library persistence (SQLite) ---------------------------------
def _db() -> sqlite3.Connection:
    folder = _data_dir()
    folder.mkdir(parents=True, exist_ok=True)  # the configured folder may be new or deleted
    conn = sqlite3.connect(folder / "promptographer.db")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sessions ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, data TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS library ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "created_at TEXT NOT NULL, prompt TEXT NOT NULL, "
        "style TEXT NOT NULL, tags TEXT NOT NULL, rating INTEGER NOT NULL DEFAULT 0, "
        "pinned INTEGER NOT NULL DEFAULT 0)"
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(library)")}
    if "rating" not in cols:
        conn.execute("ALTER TABLE library ADD COLUMN rating INTEGER NOT NULL DEFAULT 0")
    if "pinned" not in cols:
        conn.execute("ALTER TABLE library ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    return conn


STOP_TAGS = {
    "the","and","with","for","that","this","from","into","have","are","was","were","its","out",
    "all","one","you","your","when","then","than","also","just","like","make","very","some",
    "what","will","about","over","onto","their","there","where","which","while","would","could",
    "should","must","shall","being","been","being","them","they","he","she","his","her","him",
}


def _auto_tags(text: str, cap: int = 6) -> list:
    """Automatic tags: first distinct content words of the prompt (stopwords dropped)."""
    tags = []
    for w in re.findall(r"[a-z0-9]{3,}", text.lower()):
        if w in STOP_TAGS or w in tags:
            continue
        tags.append(w)
        if len(tags) >= cap:
            break
    return tags


def _type_label(type_id: str) -> str:
    for t in _load_types():
        if t.get("id") == type_id:
            return str(t["label"])
    return type_id


TAG_SYSTEM = (
    "You are promptographer's tagging assistant. Given one prompt, reply with "
    "ONLY its tags: 3 to 6 short lowercase tags, comma-separated, covering the "
    "subject, mood and the details that matter for the prompt's purpose. No "
    "preamble, no quotes, no markdown, no numbering."
)


def _llm_tags(prompt: str) -> list | None:
    """Tags from the active model; None when the call fails (caller falls back)."""
    text, err = complete([
        {"role": "system", "content": TAG_SYSTEM},
        {"role": "user", "content": prompt},
    ])
    if err or not text:
        return None
    tags = [t.strip().lower() for t in re.split(r"[,;\n]", text) if t.strip()]
    tags = [t for t in tags if 2 <= len(t) <= 30][:6]
    return tags or None


def _autosave(prompt_box: str | None = None):
    """Persist the current session (versions + log + prompt box) as a DB row."""
    global _last_box
    if prompt_box is not None:
        _last_box = prompt_box
    with _lock:
        payload = {"versions": list(_versions), "version_index": _version_index,
                   "model_log": list(_model_log), "prompt": _last_box}
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _db() as conn:
            row = conn.execute("SELECT id FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                conn.execute("UPDATE sessions SET updated_at = ?, data = ? WHERE id = ?",
                             (now, json.dumps(payload), row[0]))
            else:
                conn.execute("INSERT INTO sessions (created_at, updated_at, data) VALUES (?, ?, ?)",
                             (now, now, json.dumps(payload)))
    except Exception as e:
        print(f"session autosave failed: {e}")


def _autoload():
    """Restore the latest session into memory at startup (best effort)."""
    global _version_index, _last_box
    try:
        with _db() as conn:
            row = conn.execute("SELECT data FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return
        d = json.loads(row[0])
        with _lock:
            _versions.extend(d.get("versions", []))
            _version_index = d.get("version_index", -1)
            _model_log.extend(d.get("model_log", []))
        _last_box = str(d.get("prompt", ""))
        print(f"restored session: {len(_versions)} version(s), box {len(_last_box)} chars")
    except Exception as e:
        print(f"session autoload failed: {e}")


def _wipe_sessions():
    """Delete the newest session row (used by the New button)."""
    try:
        with _db() as conn:
            conn.execute("DELETE FROM sessions WHERE id = "
                         "(SELECT id FROM sessions ORDER BY id DESC LIMIT 1)")
    except Exception as e:
        print(f"session wipe failed: {e}")


def _loops(text: str, phrase_words: int = 6, min_repeats: int = 3) -> bool:
    """True if the same 6-word phrase appears 3+ times — repetition degeneration."""
    words = re.findall(r"\w+", text.lower())
    seen: dict = {}
    for i in range(len(words) - phrase_words + 1):
        key = " ".join(words[i:i + phrase_words])
        seen[key] = seen.get(key, 0) + 1
        if seen[key] >= min_repeats:
            return True
    return False


def complete(messages, repeat_penalty: float = 1.1, temperature: float | None = None):
    """One OpenAI-compatible chat completion. Returns (text, error)."""
    conn = mgr.get_active_connection()
    if conn is None:
        return None, "No LLM connection configured. Open Settings (gear icon) to add one."
    model = mgr.get_model()
    if not model:
        return None, "No model selected. Open Settings and pick a model."

    headers = {"Content-Type": "application/json"}
    if conn.api_key:
        headers["Authorization"] = f"Bearer {conn.api_key}"
    # reasoning_effort "none" asks hybrid-reasoning servers (PolyStrata, llama.cpp)
    # to skip chain-of-thought — we only ever want the final prompt text. max_tokens
    # caps runaway output. repeat_penalty guards against repetition degeneration
    # loops. Temperature is only sent when the caller sets it (fresh takes use the
    # variation slider); everything else keeps the server's default. All verified
    # to work against the active server.
    body_dict = {
        "model": model,
        "messages": messages,
        "reasoning_effort": "none",
        "max_tokens": 1024,
        "repeat_penalty": repeat_penalty,
    }
    if temperature is not None:
        body_dict["temperature"] = temperature
    body = json.dumps(body_dict).encode()
    req = urllib.request.Request(chat_url(conn.base_url), data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            return None, ("The model replied with no text — its thinking likely consumed "
                          "the reply because the server ignored reasoning_effort.")
        return text, None
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        return None, f"LLM server returned HTTP {e.code}. {detail}".strip()
    except Exception as e:
        return None, f"Could not reach the LLM server: {e}"


def _complete_checked(messages, temperature: float | None = None):
    """Complete with loop-retry and bold-stripping. Returns (text, error)."""
    text, err = complete(messages, temperature=temperature)
    if err:
        return None, err
    if _loops(text):
        # Repetition degeneration: retry once with a firmer penalty.
        text, err = complete(messages, repeat_penalty=1.3, temperature=temperature)
        if err:
            return None, err
        if _loops(text):
            return None, "The model kept looping on this input — press + for a fresh take or switch models."
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text), None  # strip markdown bold the model sneaks in


# ---- Variation slider: creative liberty of fresh takes (0–100) --------------
def _parse_variation(raw) -> int | None:
    """Slider value clamped to 0–100; None when absent/invalid (keeps the old fresh-take)."""
    try:
        return max(0, min(100, int(raw)))
    except (TypeError, ValueError):
        return None


def _variation_message(v: int) -> str:
    """Regeneration instruction scaled by the slider: low stays close, high diverges."""
    if v <= 0:
        return ("Stay nearly identical to the current prompt — same structure, same "
                "meaning, change as little as possible.")
    if v <= 25:
        return ("Take a fresh variation — keep the core idea, vary the structure and "
                "emphasis moderately.")
    if v <= 60:
        return ("Take substantial creative liberty — reimagine the angle, imagery and "
                "structure; only the core idea must remain.")
    if v <= 90:
        return ("Swing far from the original — bold new direction, tone and imagery, "
                "keeping only its loosest thread.")
    return ("Diverge dramatically — boldly reinvent the prompt from a new direction; "
            "the original should be barely recognisable.")


def _variation_temperature(v: int) -> float:
    """Sampling temperature for the slider: 0 → near-deterministic, 100 → wild."""
    return round(0.2 + v * 0.012, 2)


def _refine(draft, context="", fresh_take=False, type_id="", variation=None):
    """Flesh out a rough draft into a prompt; append it as a new version."""
    global _version_index
    model = mgr.get_model() or "unknown"
    system = REFINE_SYSTEM
    guidance = _type_guidance(type_id)
    if guidance:
        system = REFINE_SYSTEM + "\n\nThe prompt you write must suit this purpose:\n" + guidance
    messages = [{"role": "system", "content": system}]
    if context:
        messages.append({"role": "user", "content": "Current prompt (context):\n" + context})
    messages.append({"role": "user", "content": "Rough input:\n" + draft})
    if fresh_take:
        if variation is None:
            messages.append({"role": "user", "content": "Give a fresh take — different structure or emphasis."})
        else:
            messages.append({"role": "user", "content": _variation_message(variation)})
    text, err = _complete_checked(
        messages,
        temperature=_variation_temperature(variation) if variation is not None else None,
    )
    if err:
        return None, err
    with _lock:
        _versions.append({"prompt": text, "draft": draft, "context": context,
                          "model": model, "kind": "generate", "type": type_id,
                          "variation": variation})
        if model not in _model_log:
            _model_log.append(model)
        _version_index = len(_versions) - 1
    return text, None


def _edit(instruction, base=None, fresh_take=False, variation=None):
    """Revise the current prompt per the user's instruction; append it as a new version."""
    global _version_index
    if base is None:
        with _lock:
            i = _version_index
            base = _versions[i]["prompt"] if 0 <= i < len(_versions) else None
    if not base:
        return None, "Nothing to edit yet — generate a prompt first."
    if not instruction:
        return None, "Nothing to edit with — describe the change you want."
    model = mgr.get_model() or "unknown"
    messages = [
        {"role": "system", "content": EDIT_SYSTEM},
        {"role": "user", "content": "Current prompt:\n" + base},
        {"role": "user", "content": "Change it like this:\n" + instruction},
    ]
    if fresh_take:
        if variation is None:
            messages.append({"role": "user", "content": "Give a fresh take on the change — different structure or emphasis."})
        else:
            messages.append({"role": "user", "content": _variation_message(variation)})
    text, err = _complete_checked(
        messages,
        temperature=_variation_temperature(variation) if variation is not None else None,
    )
    if err:
        return None, err
    with _lock:
        entry = {"prompt": text, "draft": instruction, "context": base,
                 "model": model, "kind": "edit", "variation": variation}
        i = _version_index
        if fresh_take or not (0 <= i < len(_versions)):
            # fresh takes and edits with no current version append
            _versions.append(entry)
            _version_index = len(_versions) - 1
        else:
            # a plain edit replaces the current prompt in place — no new version
            _versions[i] = entry
        if model not in _model_log:
            _model_log.append(model)
    return text, None


def _version_state():
    with _lock:
        i = _version_index
        prompt = _versions[i]["prompt"] if 0 <= i < len(_versions) else None
        return {"prompt": prompt, "index": i, "total": len(_versions), "models": list(_model_log)}


def _state_payload() -> dict:
    return {
        "connected": mgr.is_connected(),
        "defaultBaseUrl": mgr.default_base_url,
        "testModelsListed": bool(mgr.get_state().get("models")),
        "types": _load_types(),
        "dataFolder": str(_data_dir()),
        "session": _version_state(),      # restored version state (autoload)
        "savedPrompt": _last_box,         # restored prompt-box text
        **mgr.get_state(),
    }


_autoload()  # restore the latest session from the db at startup


@app.route("/")
def index():
    return render_template("index.html", version=VERSION)


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(app.static_folder, "favicon.ico")


# ---- Refine workflow ---------------------------------------------------------
@app.post("/api/refine")
def refine():
    p = request.get_json(silent=True) or {}
    draft = str(p.get("draft", "")).strip()
    context = str(p.get("context", "")).strip()
    type_id = str(p.get("type", "")).strip()
    prompt_box = str(p.get("prompt", "")).strip()
    if not draft:
        return jsonify({"error": "Nothing to refine."}), 400
    prompt, err = _refine(draft, context, type_id=type_id)
    if err:
        return jsonify({"error": err}), 502
    _autosave(prompt_box)
    return jsonify(_version_state())


@app.post("/api/edit")
def edit():
    p = request.get_json(silent=True) or {}
    instruction = str(p.get("instruction", "")).strip()
    prompt_box = str(p.get("prompt", "")).strip()
    prompt, err = _edit(instruction)
    if err:
        return jsonify({"error": err}), 400 if err.startswith("Nothing") else 502
    _autosave(prompt_box)
    return jsonify(_version_state())


@app.post("/api/session/new")
def session_new():
    """Wipe the current session: memory + newest db row — start blank."""
    global _version_index, _last_box
    with _lock:
        _versions.clear()
        _model_log.clear()
        _version_index = -1
    _last_box = ""
    _wipe_sessions()
    return jsonify(_version_state())


@app.post("/api/session/save")
def session_save():
    """Client-side autosave while the user edits the prompt box (debounced)."""
    p = request.get_json(silent=True) or {}
    _autosave(str(p.get("prompt", "")))
    return jsonify({"ok": True})


# ---- Library: saved prompts with style + auto tags ---------------------------
@app.post("/api/library/save")
def library_save():
    p = request.get_json(silent=True) or {}
    prompt = str(p.get("prompt", "")).strip()
    if not prompt:
        return jsonify({"error": "Nothing to save — the prompt box is empty."}), 400
    style = _type_label(str(p.get("style", "")).strip())
    tags = _llm_tags(prompt) or _auto_tags(prompt)  # LLM tags, heuristic fallback
    rid = p.get("id")
    try:
        with _db() as conn:
            if rid:
                # editing a library entry: replace it instead of adding a duplicate
                cur = conn.execute(
                    "UPDATE library SET prompt = ?, style = ?, tags = ? WHERE id = ?",
                    (prompt, style, json.dumps(tags), rid),
                )
                if cur.rowcount == 0:
                    return jsonify({"error": "That library entry no longer exists."}), 404
                updated = True
            else:
                conn.execute(
                    "INSERT INTO library (created_at, prompt, style, tags) VALUES (?, ?, ?, ?)",
                    (datetime.now(timezone.utc).isoformat(), prompt, style, json.dumps(tags)),
                )
                updated = False
    except Exception as e:
        return jsonify({"error": f"Save failed: {e}"}), 500
    return jsonify({"ok": True, "tags": tags, "updated": updated})


@app.post("/api/library/rate")
def library_rate():
    p = request.get_json(silent=True) or {}
    try:
        rating = max(0, min(5, int(p.get("rating", 0))))
    except (TypeError, ValueError):
        return jsonify({"error": "Rating must be 0–5."}), 400
    try:
        with _db() as conn:
            conn.execute("UPDATE library SET rating = ? WHERE id = ?", (rating, p.get("id")))
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"ok": True, "rating": rating})


@app.post("/api/library/pin")
def library_pin():
    p = request.get_json(silent=True) or {}
    pinned = 1 if p.get("pinned") else 0
    try:
        with _db() as conn:
            cur = conn.execute(
                "UPDATE library SET pinned = ? WHERE id = ?", (pinned, p.get("id"))
            )
            if cur.rowcount == 0:
                return jsonify({"error": "That library entry no longer exists."}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"ok": True, "pinned": pinned})


@app.post("/api/library/delete")
def library_delete():
    p = request.get_json(silent=True) or {}
    try:
        with _db() as conn:
            conn.execute("DELETE FROM library WHERE id = ?", (p.get("id"),))
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"ok": True})


@app.get("/api/library")
def library_list():
    try:
        with _db() as conn:
            rows = conn.execute(
                "SELECT id, created_at, prompt, style, tags, rating, pinned FROM library "
                "ORDER BY pinned DESC, id DESC"
            ).fetchall()
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    items = [{"id": r[0], "created_at": r[1], "prompt": r[2], "style": r[3],
              "tags": json.loads(r[4]), "rating": r[5], "pinned": r[6]} for r in rows]
    return jsonify({"items": items})


@app.post("/api/versions/next")
def versions_next():
    p = request.get_json(silent=True) or {}
    variation = _parse_variation(p.get("variation"))
    with _lock:
        if not _versions:
            return jsonify({"error": "No version yet."}), 400
        last = _versions[-1]
    draft = last.get("draft", "")
    # Regenerate from the newest version's stored input (filled by refine/edit).
    if last.get("kind") == "edit":
        prompt, err = _edit(draft, base=last.get("context", ""), fresh_take=True,
                            variation=variation)
    else:
        prompt, err = _refine(draft, last.get("context", ""), fresh_take=True,
                              type_id=last.get("type", ""), variation=variation)
    if err:
        return jsonify({"error": err}), 502
    _autosave()
    return jsonify(_version_state())


@app.post("/api/versions/prev")
def versions_prev():
    global _version_index
    with _lock:
        if _version_index <= 0:
            return jsonify({"error": "Already at the first version."}), 400
        _version_index -= 1
    _autosave()
    return jsonify(_version_state())


@app.post("/api/versions/forward")
def versions_forward():
    global _version_index
    with _lock:
        if _version_index >= len(_versions) - 1:
            return jsonify({"error": "Already at the newest version."}), 400
        _version_index += 1
    _autosave()
    return jsonify(_version_state())


# ---- Settings: LLM connection management (plugin public API) ----------------
@app.get("/api/state")
def state():
    return jsonify(_state_payload())


@app.post("/api/connections/add")
def add_connection():
    p = request.get_json(silent=True) or {}
    created = mgr.add_connection(
        name=str(p.get("name", "")), url=str(p.get("url", "")), key=str(p.get("key", ""))
    )
    if created is None:
        return jsonify({"error": "Name is required."}), 400
    return jsonify(_state_payload())


@app.post("/api/connections/save")
def save_connection():
    p = request.get_json(silent=True) or {}
    mgr.save_connection(
        name=str(p.get("name", "")), url=str(p.get("url", "")), key=str(p.get("key", ""))
    )
    return jsonify(_state_payload())


@app.post("/api/connections/switch")
def switch_connection():
    p = request.get_json(silent=True) or {}
    mgr.switch_connection(str(p.get("id", "")))
    return jsonify(_state_payload())


@app.post("/api/connections/delete")
def delete_connection():
    p = request.get_json(silent=True) or {}
    mgr.delete_connection(str(p.get("id", "")))
    return jsonify(_state_payload())


@app.post("/api/connections/model")
def set_model():
    p = request.get_json(silent=True) or {}
    mgr.set_model(str(p.get("model", "")) or None)
    return jsonify(_state_payload())


@app.post("/api/connections/test")
def test_connection():
    ok = mgr.test_connection()  # synchronous; blocks until the server answers
    return jsonify({"ok": ok, **_state_payload()})


@app.post("/api/settings/data-folder")
def set_data_folder():
    """Point the app at another data folder (config.json "data_folder").
    The existing database is copied over when the new folder has none yet."""
    p = request.get_json(silent=True) or {}
    raw = str(p.get("path", "")).strip()
    if not raw:
        return jsonify({"error": "Enter a folder path first."}), 400
    target = Path(raw).expanduser()
    if not target.is_absolute():
        target = APP_DIR / target
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return jsonify({"error": f"Could not use that folder: {e}"}), 400
    target = target.resolve()
    old_db = _data_dir() / "promptographer.db"
    new_db = target / "promptographer.db"
    if old_db.exists() and not new_db.exists():
        try:
            shutil.copy2(old_db, new_db)  # keep sessions + library on the move
        except OSError as e:
            print(f"data folder migration failed: {e}")
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
        cfg["data_folder"] = str(target)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    except Exception as e:
        return jsonify({"error": f"The folder works, but the setting could not be saved: {e}"}), 500
    return jsonify(_state_payload())


@app.get("/api/version")
def version():
    return jsonify({"version": VERSION})


def _already_running() -> bool:
    """True if something already listens on our port (another instance)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def _open_existing():
    print(f"promptographer is already running at {url()} — switching to it.")
    if "--no-browser" not in sys.argv and os.environ.get("PROMPTOGRAMMER_NO_BROWSER") != "1":
        webbrowser.open(url())


def url() -> str:
    return f"http://{HOST}:{PORT}"


def main():
    if _already_running():
        _open_existing()
        return
    print(f"promptographer v{VERSION} running at {url()}")
    if "--no-browser" not in sys.argv and os.environ.get("PROMPTOGRAMMER_NO_BROWSER") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url())).start()
    try:
        app.run(host=HOST, port=PORT, debug=False, threaded=True)
    except OSError:
        # Lost the port race to a second instance — switch to the winner.
        _open_existing()


if __name__ == "__main__":
    main()