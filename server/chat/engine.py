"""
The chat pipeline. For every message:

  1. clean the text   (lowercase, strip punctuation, drop a leading "Haru,")
  2. save the user's message to history
  3. try rules in order: context -> commands -> small talk -> questions
  4. first match wins; the reply is picked at random from its lines
  5. no match -> "I don't know what to say..." and log to unknown_queries.txt
  6. save the bot's reply to history, tagged with its intent
"""

import random
import re

import config
import storage
from . import llm, rules

UNKNOWN_REPLIES = [
    "I don't know what to say...",
    "Hmm, I don't understand that yet. Try 'help' to see what I can do!",
    "Sorry, I'm not sure what you mean. I'm still learning!",
]

# Shorthand and contractions -> full words, so patterns stay simple.
NORMALIZE = [
    (r"\bwhat'?s\b", "what is"), (r"\bwho'?s\b", "who is"), (r"\bwhere'?s\b", "where is"),
    (r"\bhow'?s\b", "how is"), (r"\bit'?s\b", "it is"), (r"\bi'?m\b", "im"),
    (r"\byou'?re\b", "youre"), (r"\bdon'?t\b", "dont"), (r"\bcan'?t\b", "cant"),
    (r"\bu\b", "you"), (r"\bur\b", "your"), (r"\br\b", "are"), (r"\bpls|plz\b", "please"),
    (r"\bwanna\b", "want to"), (r"\bgonna\b", "going to"), (r"\bya\b", "you"),
]

BOT_CALL = re.compile(r"^\s*(?:hey|hi|ok|okay|oh)?\s*Haru\b[\s,!.:;~-]*", re.IGNORECASE)


class Context:
    """Everything a rule needs to know about this message and this user."""

    def __init__(self, session, raw, cleaned, tz_offset):
        self.session = session
        self.memory = session["memory"]
        self.state = session["state"]
        self.raw = raw
        self.cleaned = cleaned
        self.tz_offset = tz_offset
        self._expecting = None

    def expect(self, what):
        """Tell the engine the bot just asked something (conversation flow)."""
        self._expecting = what
        return None


def clean(text):
    """Return (raw_without_bot_call, cleaned) for a user message."""
    raw = re.sub(r"\s+", " ", text).strip()
    called = BOT_CALL.match(raw)
    if called:
        raw_stripped = raw[called.end():].strip()
        # keep "hi Haru" / "hey Haru" whole so it still counts as a greeting
        if raw_stripped or not re.match(r"^\s*(hey|hi)\b", raw, re.I):
            raw = raw_stripped
    low = raw.lower().replace("’", "'")
    for pat, rep in NORMALIZE:
        low = re.sub(pat, rep, low)
    low = re.sub(r"[?!,.\"“”]+", " ", low)  # strip punctuation
    low = low.replace("'", "")
    low = re.sub(r"\s+", " ", low).strip()
    return raw, low


def _run(rule_list, ctx):
    for rule in rule_list:
        target = ctx.raw.lower() if rule.use_raw else ctx.cleaned
        m = rule.regex.search(target)
        if not m:
            continue
        if callable(rule.reply):
            out = rule.reply(m, ctx)
            if out is None:
                continue  # rule passed, keep looking
        else:
            out = random.choice(rule.reply)
        if isinstance(out, str):
            out = {"text": out}
        out.setdefault("intent", rule.intent)
        out.setdefault("motion", rule.motion)
        if rule.expression and "expression" not in out:
            out["expression"] = rule.expression
        return out
    return None


def respond(session, message, tz_offset=0, character="male"):
    """Process one user message. Returns the reply dict sent to the browser."""
    raw, cleaned = clean(message)
    state = session["state"]
    user_mid = storage.add_message(session, "user", message, intent=None)

    ctx = Context(session, raw, cleaned, tz_offset)
    out = None

    if not cleaned:
        out = {"text": "Yes? I'm listening~", "intent": "bot_call", "motion": "happy"}

    # 1. conversation flow: modes and follow-ups
    if out is None and state.get("mode") == "repeat":
        out = rules.ctx_repeat(None, ctx)
        out.setdefault("intent", "repeat")
    if out is None and state.get("expecting"):
        out = _run(rules.CONTEXT_RULES.get(("expecting", state["expecting"]), []), ctx)

    # 2. commands always run locally (dress, room, mute, clear...)
    if out is None:
        out = _run(rules.COMMANDS, ctx)

    # AI_MODE "always": Gemini answers everything that isn't a command
    user_name = session["memory"].get("user_name")
    if out is None and config.AI_MODE == "always":
        out = llm.ask(session["history"], user_name, character)

    # 3-4. small talk, then questions (also the backup if Gemini failed)
    for group in (rules.SMALL_TALK, rules.QUESTIONS):
        if out is None:
            out = _run(group, ctx)

    # 5. nothing matched -> log it, ask Gemini, else "I don't know"
    if out is None:
        storage.log_unknown(cleaned, message)
        if config.AI_MODE == "fallback":
            out = llm.ask(session["history"], user_name, character)
    if out is None:
        out = {"text": random.choice(UNKNOWN_REPLIES), "intent": "unknown",
               "motion": "think", "expression": "surprised"}

    # update conversation state for the next turn
    # (modes like "repeat" are switched on/off by their own rules)
    state["expecting"] = ctx._expecting
    out.pop("keep_mode", None)
    state["last_intent"] = out["intent"]

    name = session["memory"].get("user_name") or "friend"
    out["text"] = out["text"].replace("{name}", name)
    if "speak" in out:
        out["speak"] = out["speak"].replace("{name}", name)

    # 6. save the bot's reply, tagged with intent
    if (out.get("action") or {}).get("type") == "clear":
        session["history"] = []
        session["state"].update({"expecting": None, "last_topic": None, "mode": None})
        user_mid = None
    bot_mid = storage.add_message(session, "bot", out["text"], intent=out["intent"],
                                  reply_to=user_mid)
    out["mid"] = bot_mid
    out["reply_to"] = user_mid
    return out
