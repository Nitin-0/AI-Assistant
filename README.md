# Haru v2

A small, self-contained rule-based chat companion with an animated Live2D
character, free text-to-speech, chat history and conversation flow.
Rebuilt from scratch, inspired by the structure of the original VoiceAI-Haru:
**server → chat logic → storage**, plus a **Pixi.js + Live2D** front end.

No login, no database, no framework. Python standard library + one optional package.

## Run it

```bash
cd "Haruversion 2.0"
python3 -m venv .venv && source .venv/bin/activate   # optional but recommended
pip install -r requirements.txt                      # edge-tts (free voice)
python run.py
```

Open **http://127.0.0.1:8800** and say hi.

- Needs internet for: the Live2D libraries and model (CDN), voice (edge-tts),
  Wikipedia and BBC News. Chat rules, maths and time work offline.
- Without `edge-tts` installed, Haru uses your browser's built-in voice instead.
- Change port/host: `Haru_PORT=9000 Haru_HOST=0.0.0.0 python run.py`
- Change voices: edit `VOICES` in `server/config.py`
  (list voices: `edge-tts --list-voices`)

## Gemini AI (optional)

1. `pip install google-genai` (already in `requirements.txt`)
2. Get a key at https://aistudio.google.com/apikey
3. Paste it into `GEMINI_API_KEY` in **`server/config.py`**
4. Run the app. The startup banner shows `AI: Gemini gemini-flash-latest, mode 'fallback'`,
   followed by a one-time warning box reminding you the key is hardcoded.

`AI_MODE` in the same file controls how it's used:

| Mode | Behaviour |
|---|---|
| `fallback` (default) | Rules answer first; Gemini answers only what no rule matched |
| `always` | Gemini answers everything except commands (dress, room, mute, clear…) |
| `off` | Rules only |

Gemini sees the last 20 messages, knows the user's name and whether Haru is male or
female, and tags each reply with a mood that drives the avatar's motion and expression.
If the key is wrong or the request fails, Haru quietly falls back to the rule-based reply
(the error is printed in the terminal).

> ⚠️ The key is hardcoded for local testing only. Don't commit, zip or share the project
> with a real key in `server/config.py`.

## Avatar controls (chat header)

- **♂ / ♀**: switch between the male character (Natori) and the female one (Haru). The
  voice switches too.
- **👁**: hide the avatar; the chat moves to the centre. Rendering pauses while hidden, and
  voice still plays.
- Both choices are remembered in the browser. They can also be set in the URL:
  `/?character=female`, `/?avatar=off`

## How a message flows

```
You type ─► chat.js ──POST /api/chat──► server/app.py
                                            │
                              chat/engine.py
                                1. clean text (lowercase, no punctuation, drop "Haru,")
                                2. save your message to history
                                3. rules in order: context → commands → small talk → questions
                                4. first match wins, random line picked
                                5. no match → "I don't know what to say..." + log to unknown_queries.txt
                                6. save reply to history with its intent
                                            │
                              tts.py → mp3 (cached by hash)
                                            │
Haru animates + speaks ◄── JSON {text, intent, motion, expression, voice, action}
   (bot.speak_mtn → motion + lip-synced audio)
```

## Project layout

```
run.py                 start the server
server/
  app.py               HTTP server + routes (stdlib http.server)
  storage.py           JSON files: chat history, memory, unknown-query log
  tts.py               free voice via edge-tts, cached mp3 files
  chat/
    engine.py          the pipeline above
    rules.py           ALL patterns and replies — edit this to teach her new things
    tools.py           Wikipedia, BBC News RSS, safe calculator, time
web/
  index.html           page + CDN scripts (Pixi.js 7, pixi-live2d-display lip-sync fork)
  bot.js               Live2D character: load, motions, expressions, lip-sync
  chat.js              chat panel: bubbles, history, voice toggle, actions
  style.css
data/                  created on first run (git-ignored)
  sessions/<id>.json   history + memory per browser
  unknown_queries.txt  unanswered messages, one JSON object per line
  audio/               generated speech
```

## Things to try

| Type | Examples |
|---|---|
| Greeting / flow | `hi` → she asks your name or mood → answer her |
| Memory | `call me Sam`, `what's my name`, `forget my name` |
| Mood flow | `I'm sad` → offers a joke → `yes` |
| Jokes | `tell me a joke`, then `another one` |
| Time | `what time is it`, `what's the date`, `what day is it` |
| Maths | `what is 12*(3+4)`, `square root of 81`, `2^10`, `5 plus 7` |
| Wikipedia | `who is Marie Curie`, `what is a black hole` → `tell me more` |
| News | `latest news`, `tech news` → `more` |
| Commands | `repeat after me` (… `stop`), `change dress`, `change room`, `dance`, `mute`, `unmute`, `clear chat`, `help` |

Click the character to make her react. Her eyes follow your mouse.

## Teaching her new replies

Open `server/chat/rules.py` and add a `Rule` to the right list:

```python
Rule("fav_season", r"\bfavou?rite season\b",
     ["Spring! Cherry blossoms are the best.", "Autumn, for the cozy vibes~"],
     motion="happy", expression="smile"),
```

The reply can also be a function `(match, ctx) -> str | dict | None` when it needs
logic. `ctx.memory` is remembered across visits, and `ctx.expect("something")` tells the
engine what she just asked so the next message can be handled in `CONTEXT_RULES`.

Check `data/unknown_queries.txt` regularly. It lists what people said that she
didn't understand, which tells you which rules to add next (and is the dataset for any
future AI training).

## Using a different Live2D model

The bundled character is **Natori** (`web/models/natori/`), a male model from Live2D's
official free samples (Cubism 4), used under Live2D's
[Free Material License](https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html).
If `web/models/` is empty, the male character loads Natori from a CDN instead.
The female character is Live2D's sample model **Haru**, loaded from a CDN.

To use your own model, copy its **runtime** folder (the one that contains the
`.model3.json`, `.moc3`, textures, motions and expressions) anywhere under `web/models/`,
then restart the server and refresh the page:

```
web/models/ren/runtime/ren.model3.json   ← found automatically
```

- The server picks the first model it finds. With several models present, choose one with
  `ASUNA_MODEL=ren.model3.json python run.py`.
- Motions and expressions are mapped automatically by name (idle, happy, sad...). Open the
  browser console to see what the model contains and what was picked. To fine-tune, add an
  entry to `MODEL_OVERRIDES` at the top of `web/bot.js`.
- If your model fails to load, Natori is loaded from the CDN instead and the console says why.
- The renderer (pixi-live2d-display) supports Cubism 2–4 models. Cubism 5 models usually
  load, but newer drawing features (blend modes, offscreen drawing) aren't rendered, so
  some parts can look wrong.
- Lip-sync needs the model to define a `LipSync` group in its `.model3.json` (most official
  samples do).
- Only use models you have the rights to use. Live2D's free samples require accepting their
  Free Material License when you download them.

## Security notes

- No accounts. Each browser gets a random session id stored in localStorage.
  Anyone who can reach the server can chat, so keep it on `127.0.0.1` unless you mean to share it.
- Static files are locked to `web/`, voice files to exact hash names, and session ids to
  `[a-zA-Z0-9_-]`, so the server can't be used to read other files.
- Maths uses a whitelisted syntax tree, never `eval`.
