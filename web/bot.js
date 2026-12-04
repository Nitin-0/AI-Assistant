/*
 * bot.js — the Live2D character (Pixi.js + pixi-live2d-display with lip-sync).
 *
 * The server sends abstract names like motion "happy" / expression "blush".
 * MODEL below maps those names onto the actual model's motion groups and
 * expressions.
 *
 * USING YOUR OWN MODEL: put its runtime folder anywhere under web/models/
 * (e.g. web/models/ren/...model3.json). The server finds it automatically
 * and motions/expressions are guessed from their names. To fine-tune, add an
 * entry to MODEL_OVERRIDES below, keyed by the .model3.json file name.
 */

// Live2D's free official sample model "Haru" (Cubism 4), used when no local model exists
const HARU_URL = "https://cdn.jsdelivr.net/gh/guansss/pixi-live2d-display/test/assets/haru/haru_greeter_t03.model3.json";

// Optional hand-tuned maps for specific models: { "file.model3.json": { motions, expressions } }
const MODEL_OVERRIDES = {
  // "ren.model3.json": {
  //   motions: { idle: ["Idle", undefined], happy: ["TapBody", 0] },
  //   expressions: { smile: "Smile", sad: "Sad" },
  // },
};

const MODEL = {
  url: HARU_URL,

  // abstract motion -> [group, index]   (index undefined = random in group)
  motions: {
    idle:      ["Idle", undefined],
    happy:     ["Tap", 0],
    surprised: ["Tap", 1],
    shy:       ["Idle", 1],
    think:     ["Idle", 2],
    sad:       ["Idle", 2],
    angry:     ["Tap", 1],
  },

  // abstract expression -> model expression name (null = default face)
  expressions: {
    neutral:   null,
    smile:     "f04",
    sad:       "f03",
    angry:     "f02",
    surprised: "f05",
    blush:     "f06",
  },

  mouthParam: "ParamMouthOpenY", // used for fake lip-sync with browser voice
};

class Bot {
  constructor(canvas, statusEl) {
    this.canvas = canvas;
    this.statusEl = statusEl;
    this.model = null;
    this.app = null;
    this.ready = false;
    this.fakeMouth = 0;      // >0 while the browser's own voice is speaking
    this.hueFilter = null;
  }

  async load() {
    if (!window.PIXI || !PIXI.live2d) {
      this.setStatus("Live2D libraries failed to load (are you online?)");
      return;
    }
    try {
      this.app = new PIXI.Application({
        view: this.canvas,
        resizeTo: this.canvas.parentElement,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, 2),
      });

      // prefer a model dropped into web/models/, fall back to Haru if it fails
      let local = null;
      try { local = (await (await fetch("/api/model")).json()).url; } catch { /* none */ }
      if (local) {
        try {
          this.setStatus("Loading your model…");
          this.model = await PIXI.live2d.Live2DModel.from(local, { autoInteract: false });
          MODEL.url = local;
        } catch (err) {
          console.error("Local model failed, falling back to Haru:", err);
          this.setStatus("Your model couldn't load (see console). Using Haru instead.");
          setTimeout(() => this.setStatus(""), 6000);
        }
      }
      if (!this.model) {
        this.model = await PIXI.live2d.Live2DModel.from(HARU_URL, { autoInteract: false });
        MODEL.url = HARU_URL;
      }
      if (MODEL.url !== HARU_URL) this.buildMaps();
      this.app.stage.addChild(this.model);
      this.model.anchor.set(0.5, 0.5);

      // colour filter used by "change dress"
      const CMF = PIXI.ColorMatrixFilter || (PIXI.filters && PIXI.filters.ColorMatrixFilter);
      if (CMF) {
        this.hueFilter = new CMF();
        this.model.filters = [this.hueFilter];
      }

      // tap the character -> she reacts
      this.model.interactive = true;
      this.model.on("pointertap", () => this.play("happy", null, 1, "smile"));

      // drive the mouth ourselves when using the browser's speech fallback
      this.model.internalModel.on("beforeModelUpdate", () => {
        if (this.fakeMouth > 0) {
          const v = 0.25 + Math.abs(Math.sin(performance.now() / 85)) * 0.75;
          this.model.internalModel.coreModel.setParameterValueById(MODEL.mouthParam, v);
        }
      });

      // eyes follow the pointer
      window.addEventListener("pointermove", (e) => this.model && this.model.focus(e.clientX, e.clientY));

      this.layout();
      window.addEventListener("resize", () => this.layout());
      new ResizeObserver(() => this.layout()).observe(this.canvas.parentElement);

      this.ready = true;
      if (this.statusEl.textContent.startsWith("Loading")) this.setStatus("");
    } catch (err) {
      console.error(err);
      this.setStatus("Could not load the Live2D model");
    }
  }

  /** For a model that isn't Haru: read its motion groups + expressions and map our names onto them. */
  buildMaps() {
    const settings = this.model.internalModel.settings;
    const groups = Object.keys(settings.motions || {});
    const exps = (settings.expressions || []).map((e) => e.Name || e.name).filter(Boolean);
    const find = (list, re) => list.find((n) => re.test(n));

    const idle = find(groups, /idle/i) || groups[0];
    const active = groups.filter((g) => g !== idle);
    const pickGroup = (re) => find(groups, re) || active[0] || idle;
    MODEL.motions = {
      idle:      [idle, undefined],
      happy:     [pickGroup(/happy|joy|smile|tap|body/i), undefined],
      surprised: [pickGroup(/surpri|shock|flick|tap/i), undefined],
      shy:       [pickGroup(/shy|blush|shake/i), undefined],
      think:     [idle, undefined],
      sad:       [pickGroup(/sad|cry|down/i), undefined],
      angry:     [pickGroup(/angry|mad|tap/i), undefined],
    };
    MODEL.expressions = {
      neutral:   null,
      smile:     find(exps, /smile|happy|joy|laugh|egao/i) || null,
      sad:       find(exps, /sad|cry|sorrow|kanashi/i) || null,
      angry:     find(exps, /angry|mad|ikari|annoy/i) || null,
      surprised: find(exps, /surpri|shock|odoroki/i) || null,
      blush:     find(exps, /blush|shy|tere|embarr/i) || null,
    };

    const file = MODEL.url.split("/").pop();
    const o = MODEL_OVERRIDES[file];
    if (o) {
      Object.assign(MODEL.motions, o.motions || {});
      Object.assign(MODEL.expressions, o.expressions || {});
    }
    console.info(`[bot] model ${file}\n  motion groups:`, groups, "\n  expressions:", exps,
                 "\n  using:", MODEL.motions, MODEL.expressions);
  }

  layout() {
    if (!this.model) return;
    const box = this.canvas.parentElement.getBoundingClientRect();
    const w = this.model.internalModel.originalWidth;
    const h = this.model.internalModel.originalHeight;
    // fit about 95% of stage height (character is shown from the knees up)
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
    if (!this.ready) return;
    const [group, index] = MODEL.motions[motion] || MODEL.motions.idle;
    const exp = expression && expression in MODEL.expressions ? MODEL.expressions[expression] : undefined;
    const opts = { volume, crossOrigin: "anonymous" };
    if (audio) opts.sound = audio;
    if (exp) opts.expression = exp;

    // priority 3 = FORCE so a new reply interrupts the previous one
    this.model.motion(group, index, 3, opts).then((ok) => {
      // motion couldn't start (e.g. group missing) -> still speak with lip-sync
      if (!ok && audio) this.model.speak(audio, { volume, expression: exp });
    });
    if (exp && !audio) {
      this.model.expression(exp);
      clearTimeout(this._expTimer);
      this._expTimer = setTimeout(() => this.model && this.model.expression(), 4000);
    }
  }

  /** Alias kept from the original project's API. */
  speak_mtn(motion, audio, volume, expression) {
    this.play(motion, audio, volume, expression);
  }

  stopSpeaking() {
    if (this.model && this.model.stopSpeaking) this.model.stopSpeaking();
    this.fakeMouth = 0;
  }

  /** "change dress": shift the outfit colours. */
  setDress(n) {
    if (!this.hueFilter) return;
    this.hueFilter.reset();
    if (n) this.hueFilter.hue((n * 45) % 360, false);
  }
}

window.bot = new Bot(document.getElementById("live2d"), document.getElementById("model-status"));
window.bot.load();
