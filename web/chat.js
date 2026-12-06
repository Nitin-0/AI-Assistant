/*
 * chat.js — chat panel: send messages, show bubbles, load history,
 * play Haru's voice and animation for every reply.
 */

const $ = (id) => document.getElementById(id);
const els = {
  messages: $("messages"), form: $("composer"), input: $("input"), send: $("send"),
  status: $("status"), statusText: $("status-text"), voiceBtn: $("voice-btn"),
  clearBtn: $("clear-btn"), collapseBtn: $("collapse-btn"), chat: $("chat"),
  suggestions: $("suggestions"), charBtn: $("char-btn"), avatarBtn: $("avatar-btn"),
};

// ---------- small storage helpers (localStorage can be blocked) ----------
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } },
};

// No login: each browser gets a random session id that it keeps.
function makeId() {
  const a = new Uint8Array(16);
  crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}
let sessionId = store.get("Haru.session", null);
if (!sessionId || !/^[a-zA-Z0-9_-]{8,64}$/.test(sessionId)) {
  sessionId = makeId();
  store.set("Haru.session", sessionId);
}

let voiceOn = store.get("Haru.voice", true);
let character = store.get("Haru.character", "male") === "female" ? "female" : "male";
let avatarOn = store.get("Haru.avatar", true) !== false;
// URL overrides, e.g.  /?character=female  or  /?avatar=off
const params = new URLSearchParams(location.search);
if (params.has("character")) character = params.get("character") === "female" ? "female" : "male";
if (params.has("avatar")) avatarOn = !/^(off|0|false|no|hide)$/i.test(params.get("avatar"));
let busy = false;
let plainAudio = null; // voice played without the avatar (when it's hidden)

// ---------- rendering ----------
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function linkify(s) {
  return escapeHtml(s).replace(/https?:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener">link</a>`);
}
function fmtTime(t) {
  return new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

// ---------- SAO-style message rendering ----------
const PLAYER_NAME = "You";
const BOT_NAME = "Haru";

const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};

function scrollDown() { els.messages.scrollTop = els.messages.scrollHeight; }

// SAO menu click sound (web/sfx/SAO_Menu_SFX.mp3); silently skipped if missing/blocked
const sfx = new Audio("sfx/SAO_Menu_SFX.mp3");
function playSfx() {
  try { sfx.currentTime = 0; sfx.play().catch(() => {}); } catch { /* ignore */ }
}

/** One message: name + time line, then the bubble. sender = "user" | "bot". */
function addBubble(sender, text, time = Date.now() / 1000, extraClass = "") {
  const mine = sender === "user";
  const row = el("div", `chat-msg${mine ? " mine" : ""}${extraClass ? " " + extraClass : ""}`);
  const meta = el("div", "chat-meta");
  meta.appendChild(el("span", "chat-name", mine ? PLAYER_NAME : BOT_NAME));
  meta.appendChild(el("span", "chat-time", fmtTime(time)));
  const bubble = el("div", "chat-bubble");
  bubble.innerHTML = linkify(text);   // escaped first, then links added
  row.appendChild(meta);
  row.appendChild(bubble);
  els.messages.appendChild(row);
  scrollDown();
  return row;
}

/** Centered italic line, e.g. day separators. */
function addSystem(text) {
  els.messages.appendChild(el("div", "chat-system", text));
  scrollDown();
}

/** "Haru is typing..." */
function showTyping() {
  const typing = el("div", "chat-typing", `${BOT_NAME} is typing`);
  typing.appendChild(el("span", "chat-typing-dots", "..."));
  els.messages.appendChild(typing);
  scrollDown();
  return typing;
}

function setOnline(ok) {
  els.status.classList.toggle("online", ok);
  els.status.classList.toggle("offline", !ok);
  els.statusText.textContent = ok ? "online" : "offline – is the server running?";
}

function setVoice(on) {
  voiceOn = on;
  store.set("Haru.voice", on);
  els.voiceBtn.setAttribute("aria-pressed", String(on));
  if (!on) { stopAllSpeech(); }
}

function stopAllSpeech() {
  bot.stopSpeaking();
  speechSynthesis.cancel();
  if (plainAudio) { plainAudio.pause(); plainAudio = null; }
}

// ---------- avatar on/off + male/female ----------
function setAvatar(on) {
  avatarOn = on;
  store.set("Haru.avatar", on);
  document.body.classList.toggle("avatar-hidden", !on);
  els.avatarBtn.setAttribute("aria-pressed", String(on));
  els.avatarBtn.title = on ? "Hide avatar" : "Show avatar";
  bot.setVisible(on);
  if (on) bot.setCharacter(character); // loads only if not loaded yet
}

function setCharacter(c) {
  character = c === "female" ? "female" : "male";
  store.set("Haru.character", character);
  els.charBtn.dataset.char = character;
  els.charBtn.title = `Switch to ${character === "male" ? "female" : "male"} character`;
  stopAllSpeech();
  if (avatarOn) bot.setCharacter(character);
}

// ---------- browser speech fallback (when server TTS is unavailable) ----------
function browserSpeak(text) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/https?:\/\/\S+/g, "").slice(0, 400));
  const voices = speechSynthesis.getVoices();
  // pick a voice matching the character ("female" is checked first since it contains "male")
  const en = voices.filter((v) => /^en/i.test(v.lang));
  const female = (v) => /female|samantha|zira|aria|jenny|ana\b|karen|moira|tessa|victoria|susan/i.test(v.name);
  const male = (v) => !/female/i.test(v.name) && /\bmale|daniel|alex|fred|david|guy|brian|andrew|ryan|aaron|tom\b/i.test(v.name);
  u.voice = en.find(character === "female" ? female : male) || en[0] || null;
  u.pitch = character === "female" ? 1.3 : 1.0;
  u.onstart = () => { bot.fakeMouth = 1; };
  u.onend = u.onerror = () => { bot.fakeMouth = 0; };
  speechSynthesis.speak(u);
}

// ---------- server actions ("change room", "mute", ...) ----------
function applyAction(action) {
  if (!action) return;
  switch (action.type) {
    case "room": document.body.dataset.room = action.value; break;
    case "dress": bot.setDress(action.value); break;
    case "voice": setVoice(!!action.value); break;
    case "clear":
      els.messages.innerHTML = "";
      addSystem("Chat history cleared");
      break;
  }
}

// ---------- talking to the server ----------
// Give up after 60s so the chat never stays stuck on the typing dots
async function api(path, body, timeoutMs = 60000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(path, {
      signal: ctrl.signal,
      ...(body ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      } : {}),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  } finally {
    clearTimeout(timer);
  }
}

async function sendMessage(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true;
  els.send.disabled = true;
  els.input.value = "";
  addBubble("user", text);
  playSfx();
  const typing = showTyping();

  try {
    const reply = await api("/api/chat", {
      session: sessionId,
      message: text,
      voice: voiceOn,
      character,
      tzOffset: new Date().getTimezoneOffset(),
    });
    typing.remove();
    setOnline(true);

    applyAction(reply.action);
    addBubble("bot", reply.text);

    // Haru moves, changes face and speaks (lip-sync if we have an mp3)
    // (if the avatar is hidden or still loading, the mp3 just plays on its own)
    const voice = voiceOn ? reply.voice || null : null;
    const played = bot.speak_mtn(reply.motion || "idle", voice, 1, reply.expression || null);
    if (voice && !played) {
      if (plainAudio) plainAudio.pause();
      plainAudio = new Audio(voice);
      plainAudio.play().catch(() => {});
    }
    if (voiceOn && !reply.voice && reply.speak_fallback) browserSpeak(reply.speak_fallback);
  } catch (err) {
    console.error(err);
    typing.remove();
    if (err.name === "AbortError") {
      addBubble("bot", "That took too long, sorry! Please try again.", undefined, "error");
    } else {
      setOnline(false);
      addBubble("bot", "I can't reach the server right now…", undefined, "error");
    }
  } finally {
    busy = false;
    els.send.disabled = false;
    els.input.focus();
  }
}

async function loadHistory() {
  try {
    const data = await api(`/api/history?session=${encodeURIComponent(sessionId)}`);
    setOnline(true);
    restoreLook(data.memory || {});
    let lastDay = "";
    for (const m of data.history) {
      const day = new Date(m.time * 1000).toDateString();
      if (day !== lastDay) {
        addSystem(day === new Date().toDateString() ? "Today" : day);
        lastDay = day;
      }
      addBubble(m.sender, m.text, m.time);
    }
    if (!data.history.length) {
      addSystem(`Direct message with ${BOT_NAME}`);
      addBubble("bot", "Hi! I'm Haru. Say hello, or type 'help' to see what I can do~");
    }
  } catch {
    setOnline(false);
  }
}

// ---------- wire up the UI ----------
els.form.addEventListener("submit", (e) => { e.preventDefault(); sendMessage(els.input.value); });
els.suggestions.addEventListener("click", (e) => {
  if (e.target.tagName === "BUTTON") sendMessage(e.target.textContent);
});
els.voiceBtn.addEventListener("click", () => setVoice(!voiceOn));
els.clearBtn.addEventListener("click", async () => {
  if (!confirm("Clear the whole chat history?")) return;
  try {
    await api("/api/clear", { session: sessionId });
    els.messages.innerHTML = "";
    addSystem("Chat history cleared");
    addBubble("bot", "All clear! Let's start over~");
    playSfx();
  } catch { setOnline(false); }
});
els.collapseBtn.addEventListener("click", () => {
  els.chat.classList.toggle("collapsed");
  document.body.classList.toggle("chat-collapsed", els.chat.classList.contains("collapsed"));
});

// restore room + dress saved on the server from the last visit
function restoreLook(memory) {
  document.body.dataset.room = memory.room || 0;
  bot.setDress(memory.dress || 0);
}

els.avatarBtn.addEventListener("click", () => setAvatar(!avatarOn));
els.charBtn.addEventListener("click", () => setCharacter(character === "male" ? "female" : "male"));

setVoice(voiceOn);
setCharacter(character);  // updates the button (model loads below only if avatar is on)
setAvatar(avatarOn);

// keep the status dot honest
setInterval(() => fetch("/api/ping").then((r) => setOnline(r.ok)).catch(() => setOnline(false)), 15000);

loadHistory();
els.input.focus();
