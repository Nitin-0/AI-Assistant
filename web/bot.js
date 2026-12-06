/*
 * bot.js — the Live2D character (Pixi.js + pixi-live2d-display with lip-sync).
 *
 * Two characters, switchable from the chat header:
 *   male   -> a model you put in web/models/ (Natori is bundled), else Natori from CDN
 *   female -> Haru, Live2D's free sample, from CDN
 *
 * The server sends abstract names like motion "happy" / expression "blush".
 * Each character maps those names onto its own motion groups and expressions.
 * For models other than Haru the maps are guessed from their names; to
 * fine-tune, add an entry to MODEL_OVERRIDES keyed by the .model3.json file name.
 */

const HARU_URL = "https://cdn.jsdelivr.net/gh/guansss/pixi-live2d-display/test/assets/haru/haru_greeter_t03.model3.json";
const NATORI_CDN_URL = "https://cdn.jsdelivr.net/gh/Live2D/CubismWebSamples@develop/Samples/Resources/Natori/Natori.model3.json";

// Hand-tuned maps for Haru (her expressions have no descriptive names)
const HARU_MAPS = {
  motions: {
    idle: ["Idle", undefined], happy: ["Tap", 0], surprised: ["Tap", 1],
    shy: ["Idle", 1], think: ["Idle", 2], sad: ["Idle", 2], angry: ["Tap", 1],
  },
  expressions: { neutral: null, smile: "f04", sad: "f03", angry: "f02", surprised: "f05", blush: "f06" },
};

// Optional hand-tuned maps for other models: { "file.model3.json": { motions, expressions } }
const MODEL_OVERRIDES = {
  // "ren.model3.json": {
  //   motions: { idle: ["Idle", undefined], happy: ["TapBody", 0] },
  //   expressions: { smile: "Smile", sad: "Sad" },
  // },
};

const MOUTH_PARAM = "ParamMouthOpenY"; // used for fake lip-sync with browser voice

class Bot {
  constructor(canvas, statusEl) {
    this.canvas = canvas;
    this.statusEl = statusEl;
    this.app = null;
    this.model = null;
    this.maps = HARU_MAPS;
    this.character = null;   // "male" | "female" currently shown
    this.ready = false;      // true when a model is on stage and can animate
    this.visible = true;
    this.fakeMouth = 0;      // >0 while the browser's own voice is speaking
    this.hueFilter = null;
    this.dress = 0;
    this._loadId = 0;        // guards against two switches racing each other
  }

  /** Create the Pixi app once. Returns false if the libraries didn't load. */
  init() {
    if (this.app) return true;
    if (!window.PIXI || !PIXI.live2d) {
      this.setStatus("Live2D libraries failed to load (are you online?)");
      return false;
    }
    this.app = new PIXI.Application({
      view: this.canvas,
      resizeTo: this.canvas.parentElement,
      backgroundAlpha: 0,
      antialias: true,
      autoDensity: true,
      resolution: Math.min(window.devicePixelRatio || 1, 2),
    });
    const CMF = PIXI.ColorMatrixFilter || (PIXI.filters && PIXI.filters.ColorMatrixFilter);
    if (CMF) { this.hueFilter = new CMF(); this.setDress(this.dress); }

    window.addEventListener("pointermove", (e) => this.model && this.model.focus(e.clientX, e.clientY));
    window.addEventListener("resize", () => this.layout());
    new ResizeObserver(() => this.layout()).observe(this.canvas.parentElement);
    return true;
  }

  async maleUrl() {
    try {
      const local = (await (await fetch("/api/model")).json()).url;
      if (local) return local;
    } catch { /* no local model */ }
    return NATORI_CDN_URL;
  }

  /** Load (or switch to) a character: "male" or "female". */
  async setCharacter(character) {
    if (!this.init()) return;
    if (character === this.character && (this.ready || this._loading)) return;
    const id = ++this._loadId;
    this._loading = true;
    this.character = character;
    this.ready = false;
    this.setStatus(`Loading ${character === "female" ? "Haru (female)" : "Haru (male)"}…`);

    let url = character === "female" ? HARU_URL : await this.maleUrl();
    let model = null;
    try {
      model = await PIXI.live2d.Live2DModel.from(url, { autoInteract: false });
    } catch (err) {
      console.error(`Model failed (${url}):`, err);
      if (character === "male" && url !== NATORI_CDN_URL) {   // local model broken -> CDN Natori
        url = NATORI_CDN_URL;
        try { model = await PIXI.live2d.Live2DModel.from(url, { autoInteract: false }); } catch (e) { console.error(e); }
      }
    }
    if (id !== this._loadId) { if (model) model.destroy(); return; } // a newer switch won
    this._loading = false;
    if (!model) { this.setStatus("Could not load the Live2D model"); return; }

    // swap the old model out
    if (this.model) {
      this.app.stage.removeChild(this.model);
      this.model.destroy();
    }
    this.model = model;
    this.maps = url === HARU_URL ? HARU_MAPS : this.buildMaps(model, url);
    this.app.stage.addChild(model);
    model.anchor.set(0.5, 0.5);
    if (this.hueFilter) model.filters = [this.hueFilter];

    // tap the character -> reaction
    model.interactive = true;
    model.on("pointertap", () => this.play("happy", null, 1, "smile"));

    // drive the mouth ourselves when using the browser's speech fallback
    model.internalModel.on("beforeModelUpdate", () => {
      if (this.fakeMouth > 0) {
        const v = 0.25 + Math.abs(Math.sin(performance.now() / 85)) * 0.75;
        model.internalModel.coreModel.setParameterValueById(MOUTH_PARAM, v);
      }
    });

    this.layout();
    this.ready = true;
    this.setStatus("");
  }

  /** For a model that isn't Haru: read its motion groups + expressions and map our names onto them. */
  buildMaps(model, url) {
    const settings = model.internalModel.settings;
    const groups = Object.keys(settings.motions || {});
    const exps = (settings.expressions || []).map((e) => e.Name || e.name).filter(Boolean);
    const find = (list, re) => list.find((n) => re.test(n));

    const idle = find(groups, /idle/i) || groups[0];
    const active = groups.filter((g) => g !== idle);
    const pickGroup = (re) => find(groups, re) || active[0] || idle;
    const maps = {
      motions: {
        idle:      [idle, undefined],
        happy:     [pickGroup(/happy|joy|smile|tap|body/i), undefined],
        surprised: [pickGroup(/surpri|shock|flick|tap/i), undefined],
        shy:       [pickGroup(/shy|blush|shake/i), undefined],
        think:     [idle, undefined],
        sad:       [pickGroup(/sad|cry|down/i), undefined],
        angry:     [pickGroup(/angry|mad|tap/i), undefined],
      },
      expressions: {
        neutral:   null,
        smile:     find(exps, /smile|happy|joy|laugh|egao/i) || null,
        sad:       find(exps, /sad|cry|sorrow|kanashi/i) || null,
        angry:     find(exps, /angry|mad|ikari|annoy/i) || null,
        surprised: find(exps, /surpri|shock|odoroki/i) || null,
        blush:     find(exps, /blush|shy|tere|embarr/i) || null,
      },
    };
    const file = decodeURIComponent(url.split("/").pop());
    const o = MODEL_OVERRIDES[file];
    if (o) {
      Object.assign(maps.motions, o.motions || {});
      Object.assign(maps.expressions, o.expressions || {});
    }
    console.info(`[bot] model ${file}\n  motion groups:`, groups, "\n  expressions:", exps,
                 "\n  using:", maps.motions, maps.expressions);
    return maps;
  }

  /** Show/hide the avatar. Rendering pauses while hidden to save CPU/battery. */
  setVisible(visible) {
    this.visible = visible;
    if (!this.app) return;
    if (visible) { this.app.start(); this.layout(); } else { this.app.stop(); this.stopSpeaking(); }
  }

  layout() {
    if (!this.model || !this.visible) return;
    const box = this.canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const w = this.model.internalModel.originalWidth;
    const h = this.model.internalModel.originalHeight;
    // character fills the stage height (shown from roughly the knees up)
    const scale = Math.min((box.height * 1.15) / h, (box.width * 0.95) / w);
    this.model.scale.set(scale);
    this.model.x = box.width / 2;
    this.model.y = box.height / 2 + h * scale * 0.08;
  }

  setStatus(text) {
    this.statusEl.textContent = text;
    this.statusEl.classList.toggle("hidden", !text);
  }

  /** Play a motion + optional audio (with real lip-sync) + optional expression. */
  play(motion = "idle", audio = null, volume = 1, expression = null) {
    if (!this.ready || !this.visible) return false;
    const model = this.model;
    const [group, index] = this.maps.motions[motion] || this.maps.motions.idle;
    const exp = expression && expression in this.maps.expressions ? this.maps.expressions[expression] : undefined;
    const opts = { volume, crossOrigin: "anonymous" };
    if (audio) opts.sound = audio;
    if (exp) opts.expression = exp;

    // priority 3 = FORCE so a new reply interrupts the previous one
    model.motion(group, index, 3, opts).then((ok) => {
      // motion couldn't start (e.g. group missing) -> still speak with lip-sync
      if (!ok && audio) model.speak(audio, { volume, expression: exp });
    });
    if (exp && !audio) {
      model.expression(exp);
      clearTimeout(this._expTimer);
      this._expTimer = setTimeout(() => this.model === model && model.expression(), 4000);
    }
    return true;
  }

  /** Alias kept from the original project's API. Returns false if nothing could play. */
  speak_mtn(motion, audio, volume, expression) {
    return this.play(motion, audio, volume, expression);
  }

  stopSpeaking() {
    if (this.model && this.model.stopSpeaking) this.model.stopSpeaking();
    this.fakeMouth = 0;
  }

  /** "change dress": shift the outfit colours. */
  setDress(n) {
    this.dress = n || 0;
    if (!this.hueFilter) return;
    this.hueFilter.reset();
    if (this.dress) this.hueFilter.hue((this.dress * 45) % 360, false);
  }
}

// chat.js decides which character to load (and whether to show it at all)
window.bot = new Bot(document.getElementById("live2d"), document.getElementById("model-status"));
