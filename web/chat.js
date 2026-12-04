/*
 * chat.js — chat panel: send messages, show bubbles, load history,
 * play Haru's voice and animation for every reply.
 */

const $ = (id) => document.getElementById(id);
const els = {
  messages: $("messages"), form: $("composer"), input: $("input"), send: $("send"),
  status: $("status"), statusText: $("status-text"), voiceBtn: $("voice-btn"),
  clearBtn: $("clear-btn"), collapseBtn: $("collapse-btn"), chat: $("chat"),
  suggestions: $("suggestions"),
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
let busy = false;

// ---------- rendering ----------
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function linkify(s) {
  return escapeHtml(s).replace(/https?:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener">link</a>`);
}
function fmtTime(t) {
  return new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function addBubble(sender, text, time = Date.now() / 1000, extraClass = "") {
  const div = document.createElement("div");
  div.className = `msg ${sender} ${extraClass}`.trim();
  div.innerHTML = `${linkify(text)}<span class="time">${fmtTime(time)}</span>`;
  els.messages.appendChild(div);
  els.messages.scrollTop = els.messages.scrollHeight;
  return div;
}

function showTyping() {
  const div = document.createElement("div");
  div.className = "msg bot typing";
  div.innerHTML = "<span></span><span></span><span></span>";
  els.messages.appendChild(div);
  els.messages.scrollTop = els.messages.scrollHeight;
  return div;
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
  if (!on) { bot.stopSpeaking(); speechSynthesis.cancel(); }
}

// ---------- browser speech fallback (when server TTS is unavailable) ----------
function browserSpeak(text) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/https?:\/\/\S+/g, "").slice(0, 400));
  const voices = speechSynthesis.getVoices();
  // prefer a male English voice (checking "female" first, since it contains "male")
  u.voice = voices.find((v) => !/female/i.test(v.name) && /\bmale|daniel|alex|fred|david|guy|brian|andrew|ryan|aaron|tom\b/i.test(v.name) && /^en/i.test(v.lang))
         || voices.find((v) => /^en/i.test(v.lang)) || null;
  u.pitch = 1.0;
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
      break;
  }
}

// ---------- talking to the server ----------
async function api(path, body) {
  const res = await fetch(path, body ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  } : undefined);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function sendMessage(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true;
  els.send.disabled = true;
  els.input.value = "";
  addBubble("user", text);
  const typing = showTyping();

  try {
    const reply = await api("/api/chat", {
      session: sessionId,
      message: text,
      voice: voiceOn,
      tzOffset: new Date().getTimezoneOffset(),
    });
    typing.remove();
    setOnline(true);

    applyAction(reply.action);
    addBubble("bot", reply.text);

    // Haru moves, changes face and speaks (lip-sync if we have an mp3)
    bot.speak_mtn(reply.motion || "idle", voiceOn ? reply.voice || null : null, 1, reply.expression || null);
    if (voiceOn && !reply.voice && reply.speak_fallback) browserSpeak(reply.speak_fallback);
  } catch (err) {
    console.error(err);
    typing.remove();
    setOnline(false);
    addBubble("bot", "I can't reach the server right now…", undefined, "error");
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
        const sep = document.createElement("div");
        sep.className = "day-sep";
        sep.textContent = day === new Date().toDateString() ? "Today" : day;
        els.messages.appendChild(sep);
        lastDay = day;
      }
      addBubble(m.sender, m.text, m.time);
    }
    if (!data.history.length) {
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
    addBubble("bot", "All clear! Let's start over~");
  } catch { setOnline(false); }
});
els.collapseBtn.addEventListener("click", () => {
  els.chat.classList.toggle("collapsed");
  document.body.classList.toggle("chat-collapsed", els.chat.classList.contains("collapsed"));
});

// restore room + dress saved on the server from the last visit
function restoreLook(memory) {
  document.body.dataset.room = memory.room || 0;
  if (memory.dress) {
    const wait = setInterval(() => { if (bot.ready) { bot.setDress(memory.dress); clearInterval(wait); } }, 300);
  }
}
setVoice(voiceOn);

// keep the status dot honest
setInterval(() => fetch("/api/ping").then((r) => setOnline(r.ok)).catch(() => setOnline(false)), 15000);

loadHistory();
els.input.focus();
