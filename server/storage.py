"""
Storage layer: plain JSON files on disk, no database.

data/
  sessions/<session_id>.json   one chat history + memory per browser
  unknown_queries.txt          messages the bot could not answer (future training data)
  audio/<sha1>.mp3             cached TTS files

There is no login. Each browser makes a random session id and keeps it
in localStorage, so every browser gets its own history.
"""

import json
import os
import re
import threading
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
AUDIO_DIR = os.path.join(DATA_DIR, "audio")
UNKNOWN_LOG = os.path.join(DATA_DIR, "unknown_queries.txt")

for _d in (SESSIONS_DIR, AUDIO_DIR):
    os.makedirs(_d, exist_ok=True)

# Session ids come from the browser, so only accept a safe shape.
# This also stops path tricks like "../../etc/passwd".
SESSION_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")

MAX_HISTORY = 500  # keep files small; oldest messages are dropped

_locks = {}
_locks_guard = threading.Lock()


def _lock_for(session_id):
    with _locks_guard:
        if session_id not in _locks:
            _locks[session_id] = threading.RLock()
        return _locks[session_id]


def valid_session(session_id):
    return bool(session_id) and bool(SESSION_RE.match(session_id))


def _path(session_id):
    return os.path.join(SESSIONS_DIR, session_id + ".json")


def _new_session(session_id):
    return {
        "id": session_id,
        "created": datetime.now().isoformat(timespec="seconds"),
        "memory": {
            "user_name": None,   # learned from "call me X"
            "dress": 0,          # current outfit / expression index
            "room": 0,           # current background index
        },
        "state": {
            "mode": None,        # e.g. "repeat" while in repeat-after-me mode
            "expecting": None,   # what the bot just asked, e.g. "mood"
            "last_intent": None,
            "last_topic": None,  # last thing looked up, for "tell me more"
        },
        "history": [],
    }


def load(session_id):
    with _lock_for(session_id):
        try:
            with open(_path(session_id), "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return _new_session(session_id)


def save(session):
    sid = session["id"]
    with _lock_for(sid):
        session["history"] = session["history"][-MAX_HISTORY:]
        tmp = _path(sid) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(session, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _path(sid))  # atomic: never leaves a half-written file


def add_message(session, sender, text, intent=None, reply_to=None):
    """Append a message to history and return its id."""
    mid = (session["history"][-1]["id"] + 1) if session["history"] else 1
    session["history"].append({
        "id": mid,
        "sender": sender,          # "user" or "bot"
        "text": text,
        "intent": intent,
        "reply_to": reply_to,
        "time": time.time(),
    })
    return mid


def clear_history(session_id):
    with _lock_for(session_id):
        fresh = _new_session(session_id)
        save(fresh)
        return fresh


_unknown_lock = threading.Lock()


def log_unknown(cleaned, raw):
    line = json.dumps({
        "time": datetime.now().isoformat(timespec="seconds"),
        "cleaned": cleaned,
        "raw": raw,
    }, ensure_ascii=False)
    with _unknown_lock:
        with open(UNKNOWN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
