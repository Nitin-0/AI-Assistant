"""
Free text-to-speech with Microsoft Edge's online voices (edge-tts package).
No API key needed, but it does need internet.

Files are cached by a hash of (text + voice), so a repeated line is
generated once and reused. If edge-tts is missing or offline, this
returns None and the browser falls back to its own built-in voice.
"""

import asyncio
import hashlib
import os
import re

from storage import AUDIO_DIR

VOICE = os.environ.get("Haru_VOICE", "en-US-BrianNeural")  # casual, friendly male voice

try:
    import edge_tts
except ImportError:  # app still works, just without server voice
    edge_tts = None

# strip emoji and other symbols the voice would read out oddly
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿️‍]+", flags=re.UNICODE
)


def clean_for_voice(text):
    text = re.sub(r"<[^>]+>", " ", text)       # drop any HTML
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"https?://\S+", "a link", text)
    return re.sub(r"\s+", " ", text).strip()


async def _synth(text, voice, out_path):
    tmp = out_path + ".part"
    await edge_tts.Communicate(text, voice).save(tmp)
    os.replace(tmp, out_path)


def get_audio(text, voice=VOICE):
    """Return the mp3 file name (inside AUDIO_DIR) or None on failure."""
    if edge_tts is None:
        return None
    text = clean_for_voice(text)
    if not text:
        return None

    name = hashlib.sha1((voice + "|" + text).encode("utf-8")).hexdigest() + ".mp3"
    path = os.path.join(AUDIO_DIR, name)
    if os.path.isfile(path):
        return name

    try:
        asyncio.run(_synth(text, voice, path))
        return name
    except Exception as e:  # offline, service change, etc.
        print("[tts] failed:", e)
        return None
