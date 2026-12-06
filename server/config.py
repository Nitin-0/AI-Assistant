"""
App settings. Edit the values below.

Set GEMINI_API_KEY in `.env` (for local runs) or as an environment variable
before deploying. Never commit `.env` or a real key.
"""

import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv(path):
    """Load simple KEY=VALUE pairs from a .env file without overriding real env vars."""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[7:].strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key:
                os.environ.setdefault(key, val)


_load_dotenv(os.path.join(_ROOT, ".env"))

# ------------------------------------------------------------------ Gemini AI
# Get your key from https://aistudio.google.com/apikey and put it in `.env`.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "PASTE_YOUR_GEMINI_API_KEY_HERE")
GEMINI_MODEL = "gemini-flash-latest"

# Tried in order when the main model is busy (503), rate-limited (429) or unavailable.
# Lighter models are less crowded. Set to [] to disable the fallback.
GEMINI_FALLBACK_MODELS = ["gemini-flash-lite-latest"]

# Give up on a model after this many seconds and try the next one
# (an overloaded model can otherwise hang forever and freeze the chat).
GEMINI_TIMEOUT_SECONDS = 12

# "fallback" = rules answer first, Gemini only when no rule matches (cheap, fast)
# "always"   = Gemini answers everything except commands (dress, room, mute, clear...)
# "off"      = rules only, never call Gemini
AI_MODE = "fallback"

AI_HISTORY_MESSAGES = 20   # how many past messages Gemini sees (its "memory")
AI_MAX_REPLY_TOKENS = 300

# ------------------------------------------------------------------ Voices (edge-tts)
VOICES = {
    "male": "en-US-BrianNeural",
    "female": "en-US-AnaNeural",
}
