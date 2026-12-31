"use strict";

// Mixer page: channel strips, spectrum, preamp gain, EQ and compressor.
// Uses el(), $, api(), toast() and pausedText() from app.js. No libraries, no internet needed.

(() => {
  const MINUS = "\u2212";
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const now = () => performance.now();
  const pad2 = (n) => String(n).padStart(2, "0");

  function fmt(value, digits = 1, unit = "") {
    if (value == null || Number.isNaN(value)) return "\u2013";
    if (value <= -89.5 && unit === " dB") return MINUS + "\u221e";
    const text = Math.abs(value).toFixed(digits);
    const sign = Number(text) === 0 ? "" : value < 0 ? MINUS : "";
    return sign + text + unit;
  }
  const signed = (value, digits = 1, unit = "") =>
    value == null ? "\u2013" : (Number(Math.abs(value).toFixed(digits)) > 0 && value > 0 ? "+" : "") + fmt(value, digits, unit);
  const hz = (f) => (f >= 1000 ? (f / 1000).toFixed(f >= 10000 ? 1 : 2).replace(/\.?0+$/, "") + " kHz" : Math.round(f) + " Hz");

  // The console's fader taper: slider position (0..1) to decibels and back.
  const faderToDb = (f) => (f >= 0.5 ? f * 40 - 30 : f >= 0.25 ? f * 80 - 50 : f >= 0.0625 ? f * 160 - 70 : f * 480 - 90);
  const dbToFader = (d) => (d >= -10 ? (d + 30) / 40 : d >= -30 ? (d + 50) / 80 : d >= -60 ? (d + 70) / 160 : (d + 90) / 480);

  // ------------------------------------------------------------ what the page knows

  let snap = null;      // last /api/channels
  let live = null;      // last /api/live
  let selected = 1;
  try { selected = Number(sessionStorage.getItem("mixer-channel")) || 1; } catch (e) { /* private mode */ }
  let ceilingDb = 5;

  // A control the person is moving keeps showing their value for a moment,
  // so the console's slightly older answer doesn't make it jump back.
  const HOLD = 1500;
  const local = new Map();
  const setLocal = (key, value, until = now() + HOLD) => local.set(key, { value, until });
  const shown = (key, fromConsole) => {
    const held = local.get(key);
    return held && held.until > now() ? held.value : fromConsole;
  };

  // ------------------------------------------------------------ sending changes

  // Changes go out one at a time, at most about 12 a second for each control,
  // and the last value always gets through.
  let queue = Promise.resolve();
  const writers = new Map();

  function write(key, action, body, immediate = false) {
    const w = writers.get(key) || { timer: null, last: 0, action: null, body: null };
    writers.set(key, w);
    w.action = action;
    w.body = body;
    clearTimeout(w.timer);
    w.timer = setTimeout(() => flush(key), immediate ? 0 : Math.max(0, 80 - (now() - w.last)));
  }
  function flush(key) {
    const w = writers.get(key);
    if (!w || !w.body) return;
    const { action, body } = w;
    w.body = null;
    w.last = now();
    send(action, body);
  }
  function send(action, body, after) {
    queue = queue.then(async () => {
      const result = await api(action, body);
      if (!result.ok) {
        if (!result.cancelled) toast(result.message || "That did not work.");
        local.clear();   // show what the console really has
      }
      if (after) after(result);
      loadChannels();
    });
    return queue;
  }
  const writeParam = (n, param, value, immediate) => {
    setLocal(`${n}:${param}`, value);
    write(`${n}:${param}`, "channel", { n, param, value }, immediate);
  };
  const writeMix = (key, param, value, immediate) => {
    setLocal(`${key}:${param}`, value);
    write(`${key}:${param}`, "mix", { key, param, value }, immediate);
  };

  // ------------------------------------------------------------ the fader

  function makeFader(label, onChange, onRelease) {
    const track = el("div", { class: "track" }, el("div", { class: "rail" }), el("div", { class: "zero" }), el("div", { class: "thumb" }));
    const root = el("div", { class: "fader", role: "slider", tabindex: "0", "aria-label": label, "aria-orientation": "vertical" }, track);
    const thumb = track.querySelector(".thumb");
    const zero = track.querySelector(".zero");
    const self = { root, db: 0, dragging: false };
    const top = () => dbToFader(ceilingDb);
    const place = (db) => {
      self.db = db;
      thumb.style.top = (1 - clamp(dbToFader(db) / top(), 0, 1)) * 100 + "%";
      zero.style.top = (1 - dbToFader(0) / top()) * 100 + "%";
      root.setAttribute("aria-valuemin", "-90");
      root.setAttribute("aria-valuemax", String(ceilingDb));
      root.setAttribute("aria-valuenow", String(db));
      root.setAttribute("aria-valuetext", fmt(db, 1, " dB"));
    };
    self.set = (db) => { if (!self.dragging && db != null) place(db); };

    const change = (db) => { place(db); onChange(db); };
    const snapDb = (db) => (Math.abs(db) < 0.7 ? 0 : db <= -89 ? -90 : Math.round(db * 10) / 10);
    let grab = 0, lastDown = 0, lastY = 0;

    root.addEventListener("pointerdown", (event) => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      const t = thumb.getBoundingClientRect();
      const centre = t.top + t.height / 2;
      if (Math.abs(event.clientY - centre) > t.height / 2 + 14) return;   // only the cap moves it, so a stray touch can't
      event.preventDefault();
      const double = now() - lastDown < 380 && Math.abs(event.clientY - lastY) < 20;
      lastDown = now();
      lastY = event.clientY;
      if (double) { lastDown = 0; change(0); onRelease(0); return; }
      root.setPointerCapture(event.pointerId);
      self.dragging = true;
      root.classList.add("dragging");
      grab = event.clientY - centre;
    });
    root.addEventListener("pointermove", (event) => {
      if (!self.dragging) return;
      const r = track.getBoundingClientRect();
      const p = clamp(1 - (event.clientY - grab - r.top) / r.height, 0, 1);
      change(snapDb(faderToDb(p * top())));
    });
    const stop = () => {
      if (!self.dragging) return;
      self.dragging = false;
      root.classList.remove("dragging");
      onRelease(self.db);
    };
    root.addEventListener("pointerup", stop);
    root.addEventListener("pointercancel", stop);
    root.addEventListener("keydown", (event) => {
      const step = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 5, PageDown: -5 }[event.key];
      if (step === undefined) return;
      event.preventDefault();
      const next = clamp(Math.round((self.db + step) * 10) / 10, -90, ceilingDb);
      change(next);
      onRelease(next);
    });
    place(0);
    return self;
  }

  // ------------------------------------------------------------ strips

  const strips = [];     // channel strips
  const masters = {};    // main and stream
  const meterLevel = new WeakMap();

  const dbToPct = (db) => (db == null ? 0 : clamp((db + 60) / 60, 0, 1));
  function setMeter(node, db) {
    if (!node) return;
    const target = dbToPct(db);
    const before = meterLevel.get(node) || 0;
    const next = target >= before ? target : before - (before - target) * 0.35;   // quick up, easy down
    meterLevel.set(node, next);
    node.firstChild.style.clipPath = `inset(${(1 - next) * 100}% 0 0 0)`;
  }
  const makeMeter = () => el("div", { class: "meter", "aria-hidden": "true" }, el("i"));

  function buildStrip(n) {
    const chip = el("i", { class: "chip", "data-c": "0" });
    const nm = el("span", { class: "nm" });
    const head = el("button", { type: "button", class: "strip-head", onclick: () => select(n, true) },
      el("span", { class: "num" }, chip, pad2(n)), nm);
    const gr = el("div", { class: "gr", "aria-hidden": "true" });
    const meter = makeMeter();
    const fader = makeFader(`Channel ${n} volume`,
      (db) => writeParam(n, "fader", db),
      (db) => writeParam(n, "fader", db, true));
    const readout = el("div", { class: "readout-db" }, "\u2013");
    const mute = el("button", { type: "button", class: "mute", "aria-pressed": "false", onclick: () => {
      const next = mute.getAttribute("aria-pressed") !== "true";
      mute.setAttribute("aria-pressed", String(next));
      writeParam(n, "mute", next, true);
    } }, "Mute");
    const root = el("div", { class: "strip", "data-n": String(n), "data-muted": "false" },
      head, gr, el("div", { class: "fm" }, fader.root, meter), readout, mute);
    return { n, root, chip, nm, head, gr, meter, fader, readout, mute };
  }

  function buildMaster(key, label, meterCount) {
    const meters = Array.from({ length: meterCount }, makeMeter);
    const fader = makeFader(`${label} volume`,
      (db) => writeMix(key, "fader", db),
      (db) => writeMix(key, "fader", db, true));
    const readout = el("div", { class: "readout-db" }, "\u2013");
    const mute = el("button", { type: "button", class: "mute", "aria-pressed": "false", onclick: () => {
      const next = mute.getAttribute("aria-pressed") !== "true";
      mute.setAttribute("aria-pressed", String(next));
      writeMix(key, "mute", next, true);
    } }, "Mute");
    const root = el("div", { class: "strip wide", "data-muted": "false" },
      el("div", { class: "strip-head static" }, label), el("div", { class: "gr" }),
      el("div", { class: "fm" }, fader.root, el("div", { class: "meters2" }, ...meters)), readout, mute);
    return { key, root, fader, readout, mute, meters, label };
  }

  function buildBoard() {
    for (let n = 1; n <= 32; n++) strips.push(buildStrip(n));
    $("#strips").replaceChildren(...strips.map((s) => s.root));
    masters.main = buildMaster("main", "Main", 2);
    masters.stream = buildMaster("stream", "Stream", 1);
    $("#masters").replaceChildren(masters.main.root, masters.stream.root);
  }

  function updateStrips() {
    if (!snap) return;
    for (const c of snap.channels) {
      const s = strips[c.n - 1];
      const name = c.name.trim();
      s.nm.textContent = name || "Ch " + pad2(c.n);
      s.nm.classList.toggle("named", Boolean(name));
      s.chip.dataset.c = String((c.color || 0) % 8);
      const db = shown(`${c.n}:fader`, c.fader_db);
      s.fader.set(db);
      s.readout.textContent = fmt(s.fader.dragging ? s.fader.db : db, 1);
      const muted = Boolean(shown(`${c.n}:mute`, c.muted));
      s.mute.setAttribute("aria-pressed", String(muted));
      s.mute.textContent = muted ? "Muted" : "Mute";
      s.root.dataset.muted = String(muted);
      s.root.classList.toggle("selected", c.n === selected);
      s.head.setAttribute("aria-current", c.n === selected ? "true" : "false");
      s.head.setAttribute("aria-label", `Channel ${c.n}${name ? ", " + name : ""}. Show its settings.`);
    }
    for (const m of snap.mixes) {
      const s = masters[m.key];
      if (!s) continue;
      s.fader.set(shown(`${m.key}:fader`, m.fader_db));
      s.readout.textContent = fmt(s.fader.dragging ? s.fader.db : shown(`${m.key}:fader`, m.fader_db), 1);
      const muted = Boolean(shown(`${m.key}:mute`, m.muted));
      s.mute.setAttribute("aria-pressed", String(muted));
      s.mute.textContent = muted ? "Muted" : "Mute";
      s.root.dataset.muted = String(muted);
    }
    masters.stream.root.querySelector(".strip-head").textContent = "Stream";
  }

  function updateMeters() {
    if (!live) return;
    for (const s of strips) {
      setMeter(s.meter, live.inputs[s.n - 1]);
      const gr = live.reduction[s.n - 1];
      s.gr.textContent = gr != null && gr >= 0.5 ? "GR " + Math.round(gr) : "";
    }
    setMeter(masters.main.meters[0], live.main[0]);
    setMeter(masters.main.meters[1], live.main[1]);
    setMeter(masters.stream.meters[0], live.stream);
    updateGrBar();
  }

  // ------------------------------------------------------------ choosing a channel

  function select(n, scrollTo) {
    if (n === selected && detail.n === n) return;
    selected = n;
    try { sessionStorage.setItem("mixer-channel", String(n)); } catch (e) { /* ignore */ }
    local.clear();
    updateStrips();
    buildDetail();
    loadChannels();
  }

  // ------------------------------------------------------------ the detail panel

  const detail = { n: null, params: [], eqBand: 1 };
  const ctl = {};        // controls on the detail panel, by name

  const EQ_RANGE_DB = 18;
  const RATIOS = ["1.1", "1.3", "1.5", "2", "2.5", "3", "4", "5", "7", "10", "20", "100"];
  const nameOf = (n) => {
    const c = snap && snap.channels[n - 1];
    return c && c.name.trim() ? c.name.trim() : "";
  };

  // A slider whose position is 0..1000 and whose value is linear or logarithmic.
  function makeSlider(label, { param, lo, hi, log = false, round = (v) => v, text }) {
    const toValue = (p) => round(log ? lo * Math.pow(hi / lo, p / 1000) : lo + ((hi - lo) * p) / 1000);
    const toPos = (v) => Math.round(1000 * (log ? Math.log(v / lo) / Math.log(hi / lo) : (v - lo) / (hi - lo)));
    const name = typeof param === "function" ? param : () => param;
    const out = el("output", { text: "\u2013" });
    const input = el("input", { type: "range", min: "0", max: "1000", step: "10", "aria-label": label });
    let busy = false;
    const self = { input, out, name, toValue, toPos, text, row: null };
    input.addEventListener("input", () => {
      const v = toValue(Number(input.value));
      out.textContent = text(v);
      writeParam(detail.n, name(), v);
      if (self.onInput) self.onInput(v);
    });
    input.addEventListener("pointerdown", () => { busy = true; });
    const release = () => {
      if (!busy) return;
      busy = false;
      writeParam(detail.n, name(), toValue(Number(input.value)), true);
    };
    input.addEventListener("pointerup", release);
    input.addEventListener("pointercancel", release);
    input.addEventListener("change", () => { if (!busy) writeParam(detail.n, name(), toValue(Number(input.value)), true); });
    self.set = (value) => {
      if (value == null || busy) return;
      const v = shown(`${detail.n}:${name()}`, value);
      input.value = String(clamp(toPos(v), 0, 1000));
      out.textContent = text(v);
    };
    self.row = el("div", { class: "row" }, el("label", { text: label }), input, out);
    return self;
  }

  function switchButton(label, onToggle) {
    const button = el("button", { type: "button", class: "switch", "aria-pressed": "false", onclick: () => {
      const next = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", String(next));
      button.textContent = next ? "On" : "Off";
      onToggle(next);
    }, "aria-label": label }, "Off");
    button.setState = (on) => {
      button.setAttribute("aria-pressed", String(Boolean(on)));
      button.textContent = on ? "On" : "Off";
    };
    return button;
  }

  function buildDetail() {
    const n = selected;
    detail.n = n;
    detail.eqBand = 1;
    const host = $("#detail");
    for (const key of Object.keys(ctl)) delete ctl[key];

    // title
    const title = el("div", { class: "detail-title" },
      el("h2", { id: "d-title" }), el("span", { id: "d-sub" }),
      el("button", { type: "button", text: "Show in spectrum", onclick: () => setSpectrum("ch:" + n) }));

    // preamp gain
    ctl.gainNow = el("b", { text: "\u2013" });
    ctl.gainWhere = el("span");
    ctl.gainSteps = el("div", { class: "gain-steps" }, ...[[-3, "\u22123"], [-1, "\u22121"], [1, "+1"], [3, "+3"]].map(([d, t]) =>
      el("button", { type: "button", text: t, "aria-label": `${d < 0 ? "Lower" : "Raise"} the gain by ${Math.abs(d)} dB`,
        onclick: () => send("gain", { n, delta_db: d }) })));
    ctl.gainLock = el("button", { type: "button", onclick: () => {
      const on = !(snap && snap.gain_unlocked);
      send("gain_unlock", { on });
    } });
    ctl.gainHint = el("p", { class: "hint" });
    const gain = el("section", { class: "card", "aria-labelledby": "h-gain" },
      el("header", {}, el("h3", { id: "h-gain", text: "Gain" })),
      el("div", { class: "gain-now" }, ctl.gainNow, ctl.gainWhere), ctl.gainSteps, ctl.gainLock, ctl.gainHint);

    // equaliser
    ctl.eqOn = switchButton("Equalizer", (on) => writeParam(n, "eq_on", on, true));
    ctl.eqGraph = el("canvas", { id: "eq-graph", role: "img", "aria-label": "Equalizer curve. Drag a numbered point to change its frequency and gain." });
    ctl.bandButtons = [1, 2, 3, 4].map((b) => el("button", { type: "button", "aria-pressed": b === 1 ? "true" : "false", onclick: () => pickBand(b) }, "Band " + b));
    ctl.eqF = makeSlider("Frequency", { param: () => `eq${detail.eqBand}_f`, lo: 20, hi: 20000, log: true,
      round: (v) => (v < 100 ? Math.round(v * 2) / 2 : v < 1000 ? Math.round(v) : Math.round(v / 10) * 10), text: hz });
    ctl.eqG = makeSlider("Gain", { param: () => `eq${detail.eqBand}_g`, lo: -15, hi: 15, round: (v) => Math.round(v * 4) / 4, text: (v) => signed(v, 1, " dB") });
    ctl.eqQ = makeSlider("Width (Q)", { param: () => `eq${detail.eqBand}_q`, lo: 0.3, hi: 10, log: true, round: (v) => Math.round(v * 100) / 100, text: (v) => v.toFixed(2) });
    for (const s of [ctl.eqF, ctl.eqG, ctl.eqQ]) s.onInput = drawEq;
    ctl.bandType = el("p", { class: "hint" });
    const eq = el("section", { class: "card eq", "aria-labelledby": "h-eq" },
      el("header", {}, el("h3", { id: "h-eq", text: "Equalizer" }), ctl.eqOn),
      ctl.eqGraph, el("div", { class: "bands" }, ...ctl.bandButtons), ctl.bandType, ctl.eqF.row, ctl.eqG.row, ctl.eqQ.row);

    // compressor
    ctl.dynOn = switchButton("Compressor", (on) => writeParam(n, "dyn_on", on, true));
    ctl.thr = makeSlider("Threshold", { param: "dyn_thr", lo: -60, hi: 0, round: (v) => Math.round(v * 2) / 2, text: (v) => fmt(v, 1, " dB") });
    ctl.ratio = el("select", { "aria-label": "Ratio", onchange: (e) => { setLocal(`${n}:dyn_ratio`, Number(e.target.value)); writeParam(n, "dyn_ratio", Number(e.target.value), true); } },
      ...RATIOS.map((r, i) => el("option", { value: String(i), text: r + " to 1" })));
    ctl.attack = makeSlider("Attack", { param: "dyn_attack", lo: 0, hi: 120, round: Math.round, text: (v) => Math.round(v) + " ms" });
    ctl.release = makeSlider("Release", { param: "dyn_release", lo: 5, hi: 4000, log: true, round: Math.round, text: (v) => Math.round(v) + " ms" });
    ctl.knee = makeSlider("Knee", { param: "dyn_knee", lo: 0, hi: 5, round: Math.round, text: (v) => String(Math.round(v)) });
    ctl.makeup = makeSlider("Makeup gain", { param: "dyn_mgain", lo: 0, hi: 24, round: (v) => Math.round(v * 2) / 2, text: (v) => signed(v, 1, " dB") });
    ctl.grFill = el("i");
    ctl.grText = el("span", { text: "0 dB" });
    const dyn = el("section", { class: "card", "aria-labelledby": "h-dyn" },
      el("header", {}, el("h3", { id: "h-dyn", text: "Compressor" }), ctl.dynOn),
      el("div", {}, el("div", { class: "grlabel" }, el("span", { text: "Turning the level down" }), ctl.grText),
        el("div", { class: "grbar", "aria-hidden": "true" }, ctl.grFill)),
      ctl.thr.row, el("div", { class: "row" }, el("label", { text: "Ratio" }), ctl.ratio),
      ctl.attack.row, ctl.release.row, ctl.knee.row, ctl.makeup.row);

    host.replaceChildren(title, gain, eq, dyn);
    setupEqGraph();
    updateDetail();
  }

  function pickBand(b) {
    detail.eqBand = b;
    ctl.bandButtons.forEach((button, i) => button.setAttribute("aria-pressed", String(i + 1 === b)));
    updateDetail();
  }

  const band = (b) => {
    const d = snap && snap.detail && snap.detail.n === detail.n ? snap.detail.eq.bands[b - 1] : null;
    if (!d) return null;
    return {
      type: d.type, typeName: d.type_name,
      f: shown(`${detail.n}:eq${b}_f`, d.f),
      g: shown(`${detail.n}:eq${b}_g`, d.g),
      q: shown(`${detail.n}:eq${b}_q`, d.q),
    };
  };
  const hasGain = (type) => type !== 0 && type !== 5;   // low cut and high cut have no gain
  const hasQ = (type) => type === 2 || type === 3;

  function updateDetail() {
    if (!snap || detail.n == null) return;
    const n = detail.n;
    $("#d-title").textContent = `Channel ${n}${nameOf(n) ? ", " + nameOf(n) : ""}`;
    const d = snap.detail && snap.detail.n === n ? snap.detail : null;
    $("#d-sub").textContent = d && d.preamp.label ? "Input: " + d.preamp.label : "";
    if (!d) {
      ctl.eqOn.setState(false);
      return;
    }

    // preamp gain
    const p = d.preamp;
    const unlocked = Boolean(snap.gain_unlocked) && p.available;
    ctl.gainNow.textContent = p.gain_db == null ? "\u2013" : signed(p.gain_db, p.gain_db % 1 ? 1 : 0, " dB");
    ctl.gainWhere.textContent = p.available ? p.label : "";
    ctl.gainSteps.hidden = !unlocked;
    ctl.gainLock.hidden = !p.available;
    ctl.gainLock.textContent = unlocked ? "Lock gain" : "Unlock gain to change it";
    ctl.gainHint.textContent = !p.available ? p.reason
      : unlocked ? "Gain changes the sound for everyone, including the stream. Use small steps. It locks again after 5 minutes."
      : "Gain is locked so it can't be changed by accident.";

    // EQ
    ctl.eqOn.setState(shown(`${n}:eq_on`, d.eq.on));
    d.eq.bands.forEach((raw, i) => {
      const b = band(i + 1);
      ctl.bandButtons[i].replaceChildren(el("span", { text: "Band " + (i + 1) }), el("br"),
        el("small", { text: b && b.f != null ? (b.typeName || "") + " " + hz(b.f) : "" }));
    });
    const cur = band(detail.eqBand);
    if (cur) {
      ctl.eqF.set(cur.f);
      ctl.eqG.set(cur.g);
      ctl.eqQ.set(cur.q);
      ctl.eqG.input.disabled = !hasGain(cur.type);
      ctl.eqQ.input.disabled = !hasQ(cur.type);
      ctl.bandType.textContent = cur.typeName ? `Band ${detail.eqBand} is a ${cur.typeName.toLowerCase()} filter. Change the filter type on the console.` : "";
    }
    drawEq();

    // compressor
    const y = d.dyn;
    ctl.dynOn.setState(shown(`${n}:dyn_on`, y.on));
    ctl.thr.set(y.thr);
    if (y.ratio_index != null && document.activeElement !== ctl.ratio) ctl.ratio.value = String(shown(`${n}:dyn_ratio`, y.ratio_index));
    ctl.attack.set(y.attack);
    ctl.release.set(y.release);
    ctl.knee.set(y.knee);
    ctl.makeup.set(y.mgain);
  }

  function updateGrBar() {
    if (!ctl.grFill || detail.n == null || !live) return;
    const gr = live.reduction[detail.n - 1] || 0;
    ctl.grFill.style.width = clamp(gr / 20, 0, 1) * 100 + "%";
    ctl.grText.textContent = Math.round(gr) + " dB";
  }

  // ------------------------------------------------------------ EQ curve

  function biquad(type, f, g, q) {
    const fs = 48000;
    const w0 = (2 * Math.PI * clamp(f, 20, 20000)) / fs;
    const cos = Math.cos(w0), sin = Math.sin(w0);
    const A = Math.pow(10, g / 40);
    if (type === 0 || type === 5) {                        // low cut, high cut
      const alpha = sin / (2 * 0.7071);
      const k = type === 0 ? 1 + cos : 1 - cos;
      const b1 = type === 0 ? -k : k;
      return [k / 2, b1, k / 2, 1 + alpha, -2 * cos, 1 - alpha];
    }
    if (type === 1 || type === 4) {                        // shelves
      const alpha = (sin / 2) * Math.SQRT2, s = 2 * Math.sqrt(A) * alpha;
      if (type === 1) return [A * ((A + 1) - (A - 1) * cos + s), 2 * A * ((A - 1) - (A + 1) * cos), A * ((A + 1) - (A - 1) * cos - s),
        (A + 1) + (A - 1) * cos + s, -2 * ((A - 1) + (A + 1) * cos), (A + 1) + (A - 1) * cos - s];
      return [A * ((A + 1) + (A - 1) * cos + s), -2 * A * ((A - 1) + (A + 1) * cos), A * ((A + 1) + (A - 1) * cos - s),
        (A + 1) - (A - 1) * cos + s, 2 * ((A - 1) - (A + 1) * cos), (A + 1) - (A - 1) * cos - s];
    }
    const alpha = sin / (2 * Math.max(q || 1, 0.1));       // parametric
    return [1 + alpha * A, -2 * cos, 1 - alpha * A, 1 + alpha / A, -2 * cos, 1 - alpha / A];
  }
  function magnitudeDb(c, w) {
    const [b0, b1, b2, a0, a1, a2] = c;
    const c1 = Math.cos(w), s1 = Math.sin(w), c2 = Math.cos(2 * w), s2 = Math.sin(2 * w);
    const nr = b0 + b1 * c1 + b2 * c2, ni = -(b1 * s1 + b2 * s2);
    const dr = a0 + a1 * c1 + a2 * c2, di = -(a1 * s1 + a2 * s2);
    return 10 * Math.log10((nr * nr + ni * ni) / (dr * dr + di * di));
  }

  const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  function sizeCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }

  const FMIN = 20, FMAX = 20000;
  const fx = (f, w) => (Math.log(f / FMIN) / Math.log(FMAX / FMIN)) * w;
  const xf = (x, w) => FMIN * Math.pow(FMAX / FMIN, clamp(x / w, 0, 1));
  const gy = (g, h) => h / 2 - (g / EQ_RANGE_DB) * (h / 2 - 12);

  function drawEq() {
    const canvas = ctl.eqGraph;
    if (!canvas || !canvas.isConnected || !canvas.clientWidth) return;
    const { ctx, w, h } = sizeCanvas(canvas);
    ctx.clearRect(0, 0, w, h);
    ctx.font = "12px system-ui, sans-serif";
    ctx.lineWidth = 1;
    ctx.strokeStyle = colour("--grid");
    ctx.fillStyle = colour("--dim");
    for (const g of [-12, -6, 0, 6, 12]) {
      const y = Math.round(gy(g, h)) + 0.5;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
      ctx.fillText(g > 0 ? "+" + g : g < 0 ? MINUS + Math.abs(g) : "0", 4, y - 3);
    }
    for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
      const x = Math.round(fx(f, w)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
      ctx.fillText(f >= 1000 ? f / 1000 + "k" : String(f), x + 3, h - 5);
    }
    const bands = [1, 2, 3, 4].map(band);
    if (bands.some((b) => !b || b.f == null)) return;
    const on = ctl.eqOn.getAttribute("aria-pressed") === "true";
    const coefs = bands.map((b) => biquad(b.type, b.f, hasGain(b.type) ? b.g || 0 : 0, b.q));
    ctx.beginPath();
    for (let x = 0; x <= w; x += 2) {
      const f = xf(x, w);
      let total = 0;
      if (on) for (const c of coefs) total += magnitudeDb(c, (2 * Math.PI * f) / 48000);
      const y = gy(clamp(total, -EQ_RANGE_DB, EQ_RANGE_DB), h);
      if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = on ? colour("--trace") : colour("--dim");
    ctx.lineWidth = 3;
    ctx.stroke();
    bands.forEach((b, i) => {
      const x = fx(b.f, w), y = gy(hasGain(b.type) ? b.g || 0 : 0, h);
      const active = i + 1 === detail.eqBand;
      ctx.beginPath();
      ctx.arc(x, y, active ? 14 : 11, 0, Math.PI * 2);
      ctx.fillStyle = active ? colour("--text") : colour("--panel");
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = colour("--text");
      ctx.stroke();
      ctx.fillStyle = active ? colour("--bg") : colour("--text");
      ctx.textAlign = "center";
      ctx.font = "bold 13px system-ui, sans-serif";
      ctx.fillText(String(i + 1), x, y + 4.5);
      ctx.textAlign = "start";
    });
  }

  function setupEqGraph() {
    const canvas = ctl.eqGraph;
    let drag = null;
    const pointer = (event) => {
      const r = canvas.getBoundingClientRect();
      return { x: event.clientX - r.left, y: event.clientY - r.top, w: r.width, h: r.height };
    };
    canvas.addEventListener("pointerdown", (event) => {
      const p = pointer(event);
      let best = null, bestDistance = 28;
      for (let b = 1; b <= 4; b++) {
        const v = band(b);
        if (!v || v.f == null) continue;
        const d = Math.hypot(fx(v.f, p.w) - p.x, gy(hasGain(v.type) ? v.g || 0 : 0, p.h) - p.y);
        if (d < bestDistance) { best = b; bestDistance = d; }
      }
      if (!best) return;
      event.preventDefault();
      canvas.setPointerCapture(event.pointerId);
      if (best !== detail.eqBand) pickBand(best);
      drag = best;
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const p = pointer(event), v = band(drag), n = detail.n;
      const f = Math.round(clamp(xf(p.x, p.w), 20, 20000));
      writeParam(n, `eq${drag}_f`, f);
      setLocal(`${n}:eq${drag}_f`, f);
      if (hasGain(v.type)) {
        const g = Math.round(clamp(((p.h / 2 - p.y) / (p.h / 2 - 12)) * EQ_RANGE_DB, -15, 15) * 4) / 4;
        writeParam(n, `eq${drag}_g`, g);
      }
      updateDetail();
    });
    const stop = () => {
      if (!drag) return;
      const n = detail.n, b = drag;
      drag = null;
      for (const kind of ["f", "g"]) {
        const held = local.get(`${n}:eq${b}_${kind}`);
        if (held) writeParam(n, `eq${b}_${kind}`, held.value, true);
      }
    };
    canvas.addEventListener("pointerup", stop);
    canvas.addEventListener("pointercancel", stop);
  }

  // ------------------------------------------------------------ the spectrum

  const BINS = 100;
  const smooth = new Array(BINS).fill(-128);
  const peaks = new Array(BINS).fill(-128);
  let receivedAt = 0;
  const DB_TOP = 0, DB_BOTTOM = -90;
  const SPEC_FREQS = [50, 100, 200, 500, 1000, 2000, 5000, 10000];

  function drawSpectrum() {
    const canvas = $("#spectrum");
    if (!canvas.clientWidth) return;
    const { ctx, w, h } = sizeCanvas(canvas);
    ctx.clearRect(0, 0, w, h);
    const left = 40, bottom = 24, top = 8, right = 8;
    const pw = w - left - right, ph = h - top - bottom;
    const y = (db) => top + (1 - clamp((db - DB_BOTTOM) / (DB_TOP - DB_BOTTOM), 0, 1)) * ph;
    const f2x = (f) => left + (Math.log(f / 20) / Math.log(18660 / 20)) * pw;
    ctx.font = "12px system-ui, sans-serif";
    ctx.lineWidth = 1;
    ctx.strokeStyle = colour("--grid");
    ctx.fillStyle = colour("--dim");
    for (let db = 0; db >= DB_BOTTOM; db -= 20) {
      const gyv = Math.round(y(db)) + 0.5;
      ctx.beginPath(); ctx.moveTo(left, gyv); ctx.lineTo(w - right, gyv); ctx.stroke();
      ctx.textAlign = "right";
      ctx.fillText(db === 0 ? "0" : MINUS + Math.abs(db), left - 6, gyv + 4);
    }
    ctx.textAlign = "center";
    for (const f of SPEC_FREQS) {
      const x = Math.round(f2x(f)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, top + ph); ctx.stroke();
      ctx.fillText(f >= 1000 ? f / 1000 + "k" : String(f), x, h - 7);
    }
    ctx.textAlign = "start";

    const data = live && live.rta;
    $("#spec-wait").hidden = Boolean(data);
    if (!data) return;
    const barW = pw / BINS;
    for (let i = 0; i < BINS; i++) {
      const v = clamp(data[i] == null ? DB_BOTTOM : data[i], -128, 0);
      smooth[i] = v > smooth[i] ? smooth[i] + (v - smooth[i]) * 0.6 : smooth[i] + (v - smooth[i]) * 0.25;
      peaks[i] = Math.max(smooth[i], peaks[i] - 0.4);
    }
    ctx.fillStyle = colour("--trace");
    for (let i = 0; i < BINS; i++) {
      const yy = y(smooth[i]);
      ctx.fillRect(left + i * barW + 0.5, yy, Math.max(1, barW - 1.5), top + ph - yy);
    }
    ctx.fillStyle = colour("--text");
    for (let i = 0; i < BINS; i++) {
      ctx.fillRect(left + i * barW + 0.5, y(peaks[i]) - 2, Math.max(1, barW - 1.5), 2);
    }
  }

  const SOURCE_NUMBER = (spec) => {
    const fixed = { monitor: 1, main: 72, mono: 73 };
    if (spec in fixed) return fixed[spec];
    const [kind, num] = spec.split(":");
    return { ch: 1, bus: 49, mtx: 65 }[kind] + Number(num);
  };
  const sourceSpec = (number) => {
    if (number === 1) return "monitor";
    if (number === 72) return "main";
    if (number === 73) return "mono";
    if (number >= 2 && number <= 33) return "ch:" + (number - 1);
    if (number >= 50 && number <= 65) return "bus:" + (number - 49);
    if (number >= 66 && number <= 71) return "mtx:" + (number - 65);
    return null;
  };

  function buildSourceSelect() {
    const select = $("#rta-source");
    const group = (label, options) => el("optgroup", { label }, ...options.map(([value, text]) => el("option", { value, text })));
    select.replaceChildren(
      group("Mixes", [["main", "Main L/R"], ["mono", "Mono"], ["monitor", "Monitor"]]),
      group("Channels", Array.from({ length: 32 }, (_, i) => [`ch:${i + 1}`, `Channel ${i + 1}`])),
      group("Buses", Array.from({ length: 16 }, (_, i) => [`bus:${i + 1}`, `Bus ${i + 1}`])),
      group("Matrices", Array.from({ length: 6 }, (_, i) => [`mtx:${i + 1}`, `Matrix ${i + 1}`])));
    select.addEventListener("change", () => setSpectrum(select.value));
    $("#rta-pos").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-post]");
      if (!button) return;
      const post = button.dataset.post === "true";
      setLocal("rta:pos", post);
      updateSpectrumControls();
      send("rta_pos", { post });
    });
  }
  function setSpectrum(spec) {
    setLocal("rta:source", SOURCE_NUMBER(spec));
    updateSpectrumControls();
    send("rta_source", { source: spec });
  }
  function updateSpectrumControls() {
    if (!snap) return;
    const select = $("#rta-source");
    const number = shown("rta:source", snap.rta.source);
    const spec = number == null ? null : sourceSpec(number);
    if (spec && document.activeElement !== select) select.value = spec;
    const names = snap.channels.map((c) => c.name.trim());
    if (document.activeElement !== select) {
      select.querySelectorAll('option[value^="ch:"]').forEach((option, i) => {
        option.textContent = `Channel ${i + 1}` + (names[i] ? `, ${names[i]}` : "");
      });
    }
    const post = shown("rta:pos", snap.rta.post_eq);
    $("#rta-pos").querySelectorAll("button").forEach((button) =>
      button.setAttribute("aria-checked", String(post != null && (button.dataset.post === "true") === Boolean(post))));
  }

  // ------------------------------------------------------------ messages

  function updateNotice() {
    const note = $("#mx-notice");
    const root = $("#view-mixer");
    root.dataset.locked = String(Boolean(snap && snap.hands_off));
    let text = "";
    let bad = false;
    if (!snap) text = "Loading the console's channels.";
    else if (!snap.online) { text = "Not connected to the console. These are the last values seen, and nothing can be changed."; bad = true; }
    else if (snap.hands_off) text = "Hands off is on. These controls will not change anything.";
    else if (live && !live.receiving && snap.channels.every((c) => c.fader_db == null)) text = "Reading the channels from the console.";
    else if (snap.listening && ["spectrum", "unreadable"].includes(snap.listening.paused)) text = pausedText(snap.listening);
    else if (snap.listening && snap.listening.channel != null) text = `The app is using the spectrum to listen to channel ${snap.listening.channel}.`;
    note.hidden = !text;
    if (note.textContent !== text) note.textContent = text;   // so it is read out only once
    note.classList.toggle("bad", bad);
    const waiting = $("#spec-wait");
    if (!(live && live.rta)) {
      const long = now() - viewStarted > 10000;
      waiting.textContent = long ? "Still waiting for the spectrum. If it does not appear, the console may need its RTA screen turned on."
        : "Waiting for the spectrum from the console.";
    }
  }

  // ------------------------------------------------------------ loading

  let epoch = 0;
  let viewStarted = 0;
  let loading = false;
  // ------------------------------------------------------------ changes the board didn't take

  let seenRefused = null;   // null until the first answer, so old ones aren't announced

  // The key this page holds its own value under, for a console address.
  function holdKey(address) {
    const match = address.match(/^\/(ch\/(\d\d)|main\/st|mtx\/\d\d)\/(.+)$/);
    if (!match) return null;
    const who = match[2] ? String(Number(match[2])) : match[1] === "main/st" ? "main" : "stream";
    const tail = match[3];
    const param = tail === "mix/fader" ? "fader" : tail === "mix/on" ? "mute" : tail === "mix/pan" ? "pan"
      : tail.replace(/^eq\/(\d)\//, "eq$1_").replace("/", "_");
    return who + ":" + param;
  }

  function showRefused() {
    const entries = snap.refused || [];
    const id = (r) => r.address + "@" + r.time;
    const fresh = seenRefused ? entries.filter((r) => !seenRefused.has(id(r))) : [];
    seenRefused = new Set([...(seenRefused || []), ...entries.map(id)]);
    if (!fresh.length) return;
    for (const r of fresh) local.delete(holdKey(r.address));
    toast("The board didn\u2019t take that change. " + fresh.map((r) =>
      `${r.label}: asked ${r.asked}, the board has ${r.board}.`).join(" "));
  }

  async function loadChannels() {
    if (loading || document.hidden) return;
    loading = true;
    try {
      const response = await fetch("/api/channels?n=" + selected, { cache: "no-store" });
      snap = await response.json();
      ceilingDb = snap.fader_ceiling_db || 5;
      showRefused();   // before the updates, so they show the board's real value
      updateStrips();
      updateDetail();
      updateSpectrumControls();
      updateNotice();
    } catch (e) { /* app.js shows the lost-contact banner */ }
    loading = false;
  }
  async function loadLive() {
    try {
      const response = await fetch("/api/live", { cache: "no-store" });
      live = await response.json();
      updateMeters();
      updateNotice();
    } catch (e) { /* ignore */ }
  }

  function startPolling() {
    const mine = ++epoch;
    viewStarted = now();
    (async () => { while (epoch === mine) { await loadChannels(); await sleep(500); } })();
    (async () => { while (epoch === mine) { if (!document.hidden) await loadLive(); await sleep(100); } })();
    const frame = () => {
      if (epoch !== mine) return;
      if (!document.hidden) drawSpectrum();
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }
  const stopPolling = () => { epoch++; };

  // ------------------------------------------------------------ switching pages

  function show(view) {
    const mixer = view === "mixer";
    $("#view-dash").hidden = mixer;
    $("#view-mixer").hidden = !mixer;
    $("#tab-dash").setAttribute("aria-selected", String(!mixer));
    $("#tab-mixer").setAttribute("aria-selected", String(mixer));
    try { history.replaceState(null, "", mixer ? "#mixer" : location.pathname); } catch (e) { /* ignore */ }
    if (mixer) startPolling(); else stopPolling();
  }
  for (const tab of document.querySelectorAll(".tabs button")) tab.addEventListener("click", () => show(tab.dataset.view));
  window.addEventListener("hashchange", () => show(location.hash === "#mixer" ? "mixer" : "dash"));
  window.addEventListener("resize", () => { drawEq(); });
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", drawEq);

  buildBoard();
  buildSourceSelect();
  buildDetail();
  if (location.hash === "#mixer") show("mixer");
})();
