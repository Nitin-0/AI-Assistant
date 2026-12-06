"""
Gemini AI replies (google-genai SDK). Used by engine.py according to config.AI_MODE.
Returns the same reply shape as the rules: {text, intent, motion, expression}.
If the key is missing, the package isn't installed, or the call fails, it returns
None and the bot falls back to its normal rule-based reply.
"""

import os
import re
import warnings

import config

# google-auth prints noisy warnings on Python 3.9; they don't affect us
warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\..*")
warnings.filterwarnings("ignore", message=r".*OpenSSL.*")

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None

PLACEHOLDER = "PASTE_YOUR_GEMINI_API_KEY_HERE"
MOODS = {"happy": "smile", "sad": "sad", "surprised": "surprised",
         "angry": "angry", "shy": "blush", "think": None}

_client = None


def key_is_set():
    k = (config.GEMINI_API_KEY or "").strip()
    return bool(k) and k != PLACEHOLDER


def enabled():
    return config.AI_MODE != "off" and genai is not None and key_is_set()


def status():
    """One line for the startup banner."""
    if config.AI_MODE == "off":
        return "off (AI_MODE = 'off')"
    if genai is None:
        return "not installed (pip install google-genai)"
    if not key_is_set():
        return "no key (set GEMINI_API_KEY in .env or environment)"
    fb = [m for m in getattr(config, "GEMINI_FALLBACK_MODELS", []) if m]
    return f"{config.GEMINI_MODEL}" + (f" (fallback: {', '.join(fb)})" if fb else "") + \
           f", mode '{config.AI_MODE}'"


def _get_client():
    global _client
    if _client is None:
        # Hard time limit per request: an overloaded model can otherwise stall forever
        # and freeze the chat. On timeout we move on to the next (lighter) model.
        timeout_ms = int(getattr(config, "GEMINI_TIMEOUT_SECONDS", 12) * 1000)
        _client = genai.Client(api_key=config.GEMINI_API_KEY.strip(),
                               http_options=types.HttpOptions(timeout=timeout_ms))
    return _client


def _system_prompt(character, user_name):
    gender = "young man" if character == "male" else "young woman"
    prompt = (
        f"You are Haru, a friendly, cheerful {gender} who is the user's chat companion, "
        "shown as an animated anime avatar that speaks your replies out loud. "
        "Reply in 1-3 short, warm, casual sentences. No markdown, no lists, no emoji spam. "
        "Begin EVERY reply with exactly one mood tag from: "
        "[happy] [sad] [surprised] [angry] [shy] [think]. Example: [happy] That sounds fun!"
    )
    if user_name:
        prompt += f" The user's name is {user_name}."
    return prompt


# Errors worth trying the next (lighter) model for: overloaded, rate-limited,
# model missing/unsupported for this key, or server hiccups.
_RETRYABLE = re.compile(r"\b(503|429|404|500|502|504)\b|UNAVAILABLE|RESOURCE_EXHAUSTED|"
                        r"NOT_FOUND|overloaded|high demand|DEADLINE_EXCEEDED|timed? ?out|"
                        r"timeout|ReadTimeout|ConnectTimeout|ConnectError", re.I)


def _generate(contents, system_prompt):
    """Try the main model, then each fallback model. Returns reply text or None."""
    models = [config.GEMINI_MODEL] + [m for m in getattr(config, "GEMINI_FALLBACK_MODELS", [])
                                      if m and m != config.GEMINI_MODEL]
    for i, model in enumerate(models):
        try:
            response = _get_client().models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    max_output_tokens=config.AI_MAX_REPLY_TOKENS,
                    temperature=0.9,
                ),
            )
            text = (response.text or "").strip()
            if i > 0:
                print(f"[gemini] answered by fallback model {model}", flush=True)
            if text:
                return text
            # empty reply (e.g. blocked by safety filters): no point retrying elsewhere
            return None
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"  # timeouts often have an empty message
            if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                print("[gemini] API key not valid. Check GEMINI_API_KEY in .env or environment", flush=True)
                return None  # same key for every model, so stop here
            nxt = models[i + 1] if i + 1 < len(models) else None
            if nxt and _RETRYABLE.search(msg):
                print(f"[gemini] {model} unavailable ({msg[:80]}...) -> trying {nxt}", flush=True)
                continue
            print(f"[gemini] {model} failed:", msg[:300], flush=True)
            return None
    return None


def ask(history, user_name=None, character="male"):
    """history = session['history'], already including the new user message."""
    if not enabled():
        return None

    contents = []
    for m in history[-config.AI_HISTORY_MESSAGES:]:
        role = "user" if m["sender"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=m["text"])]))
    while contents and contents[0].role != "user":  # Gemini wants a user turn first
        contents.pop(0)
    if not contents:
        return None

    text = _generate(contents, _system_prompt(character, user_name))
    if not text:
        return None

    tag = re.match(r"\s*\[(\w+)\]\s*", text)
    mood = tag.group(1).lower() if tag and tag.group(1).lower() in MOODS else "happy"
    if tag:
        text = text[tag.end():].strip()
    text = re.sub(r"\*\*?|__", "", text)  # strip stray markdown
    return {"text": text, "intent": "ai", "motion": mood, "expression": MOODS[mood]}


def startup_warning():
    """Printed once when the server starts, if a key is hardcoded."""
    if not key_is_set() or os.environ.get("GEMINI_API_KEY"):
        return
    k = config.GEMINI_API_KEY.strip()
    masked = k[:4] + "…" + k[-4:] if len(k) > 10 else "****"
    y, r, b, z = "\033[93m", "\033[91m", "\033[1m", "\033[0m"
    print(f"""{y}
   ╔════════════════════════════════════════════════════════════╗
   ║  {r}{b}⚠  HEADS UP: API KEY HARDCODED IN server/config.py  ⚠{z}{y}     ║
   ║                                                            ║
   ║  Key in use: {masked:<46}║
   ║                                                            ║
   ║  • Fine for local testing, NOT for real use.               ║
   ║  • Don't commit, zip, or share this project with the key.  ║
   ║  • Leaked keys get abused and billed to YOU.               ║
   ║  • Later: move it to an env var (GEMINI_API_KEY).          ║
   ╚════════════════════════════════════════════════════════════╝{z}
""", flush=True)
