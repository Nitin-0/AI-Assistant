"""
HTTP server (Python standard library only, no framework).

Routes
  GET  /                      -> web/index.html
  GET  /<file>                -> static files from web/
  GET  /api/history?session=  -> chat history for this browser
  POST /api/chat              -> send a message, get Haru's reply (JSON)
  POST /api/clear             -> wipe this browser's history
  GET  /voice/<sha1>.mp3      -> generated speech
  GET  /api/ping              -> health check

No login: the browser sends its own random session id.
"""

import json
import mimetypes
import os
import re
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import storage  # noqa: E402
import tts  # noqa: E402
from chat import engine, llm  # noqa: E402

WEB_DIR = os.path.join(storage.ROOT, "web")
VOICE_RE = re.compile(r"^/voice/([0-9a-f]{40}\.mp3)$")
MAX_BODY = 16 * 1024
MAX_MESSAGE = 1000
LOCK_WAIT_SECONDS = 20  # max wait for this browser's previous message to finish

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

# one lock per session so two tabs can't corrupt the same history file
_session_locks = {}
_guard = threading.Lock()


def session_lock(sid):
    with _guard:
        return _session_locks.setdefault(sid, threading.Lock())


def find_local_model():
    """First Live2D model settings file under web/models/, as a URL path, or None.
    Set ASUNA_MODEL=<file name> to choose one when several are present."""
    models_dir = os.path.join(WEB_DIR, "models")
    wanted = os.environ.get("ASUNA_MODEL")
    found = []
    for root, _dirs, files in os.walk(models_dir):
        for f in files:
            if f.endswith(".model3.json") or f.endswith(".model.json"):
                found.append(os.path.join(root, f))
    if wanted:
        found = [p for p in found if os.path.basename(p) == wanted] or found
    if not found:
        return None
    rel = os.path.relpath(sorted(found)[0], WEB_DIR).replace(os.sep, "/")
    return "/" + "/".join(quote(part) for part in rel.split("/"))


class Handler(BaseHTTPRequestHandler):
    server_version = "HaruV2/2.0"

    # ------------------------------------------------------------ helpers
    def log_message(self, fmt, *args):
        line = fmt % args
        if "/api/ping" not in line:
            sys.stderr.write("  %s\n" % line)

    def send_json(self, data, status=HTTPStatus.OK):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, cache="no-cache"):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            return self.send_error(HTTPStatus.NOT_FOUND)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    # ------------------------------------------------------------ GET
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path

        if path == "/api/ping":
            return self.send_json({"status": "ok", "tts": tts.edge_tts is not None})

        if path == "/api/model":
            return self.send_json({"url": find_local_model()})

        if path == "/api/history":
            sid = (parse_qs(url.query).get("session") or [""])[0]
            if not storage.valid_session(sid):
                return self.send_json({"error": "bad session"}, HTTPStatus.BAD_REQUEST)
            s = storage.load(sid)
            return self.send_json({"history": s["history"], "memory": s["memory"]})

        voice = VOICE_RE.match(path)
        if voice:  # only exact hash names: no way to reach other files
            return self.send_file(os.path.join(storage.AUDIO_DIR, voice.group(1)),
                                  cache="public, max-age=86400")

        # static files, locked inside web/
        rel = "index.html" if path in ("", "/") else unquote(path).lstrip("/")
        full = os.path.realpath(os.path.join(WEB_DIR, rel))
        if not full.startswith(os.path.realpath(WEB_DIR) + os.sep) or not os.path.isfile(full):
            return self.send_error(HTTPStatus.NOT_FOUND)
        return self.send_file(full)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        path = urlparse(self.path).path
        data = self.read_json()
        if not isinstance(data, dict):
            return self.send_json({"error": "bad request"}, HTTPStatus.BAD_REQUEST)

        sid = str(data.get("session", ""))
        if not storage.valid_session(sid):
            return self.send_json({"error": "bad session"}, HTTPStatus.BAD_REQUEST)

        if path == "/api/clear":
            lock = session_lock(sid)
            if not lock.acquire(timeout=LOCK_WAIT_SECONDS):
                return self.send_json({"error": "busy, try again"}, HTTPStatus.SERVICE_UNAVAILABLE)
            try:
                storage.clear_history(sid)
            finally:
                lock.release()
            return self.send_json({"status": "ok"})

        if path != "/api/chat":
            return self.send_error(HTTPStatus.NOT_FOUND)

        message = str(data.get("message", "")).strip()[:MAX_MESSAGE]
        if not message:
            return self.send_json({"error": "empty message"}, HTTPStatus.BAD_REQUEST)
        want_voice = bool(data.get("voice"))
        tz_offset = data.get("tzOffset", 0)
        character = "female" if data.get("character") == "female" else "male"

        # One message at a time per browser (protects the history file).
        # If the previous message is still being answered, don't wait forever.
        lock = session_lock(sid)
        if not lock.acquire(timeout=LOCK_WAIT_SECONDS):
            return self.send_json({
                "text": "I'm still thinking about your last message... give me a moment and try again!",
                "intent": "busy", "motion": "think", "expression": None,
            })
        try:
            session = storage.load(sid)
            reply = engine.respond(session, message, tz_offset, character)
            storage.save(session)
        finally:
            lock.release()

        # voice is generated outside the lock (it can take a second)
        speak_text = reply.pop("speak", reply["text"])
        if want_voice and reply["intent"] != "unknown":
            name = tts.get_audio(speak_text, voice=config.VOICES[character])
            if name:
                reply["voice"] = "/voice/" + name
            else:
                reply["speak_fallback"] = speak_text  # browser speaks it instead
        return self.send_json(reply)


def main():
    host = os.environ.get("Haru_HOST", "127.0.0.1")
    port = int(os.environ.get("Haru_PORT", "8800"))
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"\n  Haru v2 is running →  http://{host}:{port}\n"
          f"  TTS: {'edge-tts (online)' if tts.edge_tts else 'browser voice (pip install edge-tts for better voice)'}\n"
          f"  AI:  Gemini {llm.status()}\n"
          f"  Data: {storage.DATA_DIR}\n  Press Ctrl+C to stop.\n", flush=True)
    llm.startup_warning()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Bye!")


if __name__ == "__main__":
    main()
