"use strict";

// Sound booth dashboard. Plain JavaScript, no libraries, no internet needed.
// All text from the server is added with textContent, never as HTML.

const $ = (selector) => document.querySelector(selector);

function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  for (const kid of kids.flat()) {
    if (kid != null) node.append(kid);
  }
  return node;
}

const MODE_HELP = {
  monitor: "Listens and shows what it hears. Changes nothing.",
  suggest: "Shows what to change. You tap to apply each change.",
  auto: "Makes small changes by itself, inside safe limits. Move any control yourself to take over.",
};

let state = null;
let pin = "";
try { pin = sessionStorage.getItem("pin") || ""; } catch (e) { /* private mode */ }

// ---------------------------------------------------------------- talking to the app

async function api(action, body = {}) {
  const headers = { "Content-Type": "application/json" };
  if (pin) headers["X-Pin"] = pin;
  let response;
  try {
    response = await fetch("/api/" + action, { method: "POST", headers, body: JSON.stringify(body) });
  } catch (e) {
    toast("Could not reach the app.");
    return { ok: false };
  }
  const result = await response.json().catch(() => ({ ok: false, message: "Unexpected reply." }));
  if (response.status === 401) {
    const entered = await askPin(pin ? result.message : "");
    if (entered === null) return { ok: false, cancelled: true };
    pin = entered;
    try { sessionStorage.setItem("pin", pin); } catch (e) { /* ignore */ }
    return api(action, body);
  }
  return result;
}

function askPin(message) {
  return new Promise((resolve) => {
    const dialog = $("#dlg-pin");
    const input = $("#pin-input");
    const error = $("#pin-error");
    input.value = "";
    error.hidden = !message;
    error.textContent = message || "";
    const done = (value) => {
      $("#form-pin").onsubmit = null;
      $("#pin-cancel").onclick = null;
      dialog.close();
      resolve(value);
    };
    $("#form-pin").onsubmit = (event) => { event.preventDefault(); done(input.value); };
    $("#pin-cancel").onclick = () => done(null);
    dialog.showModal();
    input.focus();
  });
}

async function act(action, body, successMessage) {
  const result = await api(action, body);
  if (!result.ok && !result.cancelled) toast(result.message || "That did not work.");
  else if (result.ok && successMessage) toast(successMessage);
  await refresh();
  return result;
}

let toastTimer = null;
function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 4500);
}

// ---------------------------------------------------------------- rendering

// A section is only rebuilt when its own data changes. Rebuilding buttons while
// a finger is on them would lose the tap.
const memo = {};
function section(key, data, build) {
  const signature = JSON.stringify(data);
  if (memo[key] === signature) return;
  memo[key] = signature;
  build();
}

function setPill(node, level, text) {
  node.replaceChildren(el("i", { class: "dot " + level }), text);
}

function render(s) {
  document.body.dataset.mode = s.mode;
  $("#handsoff-banner").hidden = !s.hands_off;
  const hands = $("#btn-handsoff");
  hands.setAttribute("aria-pressed", String(s.hands_off));
  hands.textContent = s.hands_off ? "Hands off is on. Tap to resume" : "Hands off";

  // connection pills
  const c = s.console;
  if (!c.configured) setPill($("#pill-console"), "warn", "X32 not set up. Open Settings.");
  else if (c.online) setPill($("#pill-console"), "good", "X32 connected" + (c.model ? " (" + c.model + ")" : ""));
  else setPill($("#pill-console"), "bad", "X32 not responding at " + c.host);
  const mic = { ok: ["good", "Microphone working"], clipping: ["bad", "Microphone overloaded"],
                silent: ["warn", "Microphone hears nothing"], none: ["warn", "Waiting for microphone"] }[s.audio.signal];
  setPill($("#pill-mic"), mic[0], mic[1]);
  $("#pill-sim").hidden = !s.simulated;

  // headline and level
  const status = $("#status-text");
  status.textContent = s.headline.text;
  status.className = "status " + s.headline.level;
  $("#level-num").textContent = s.audio.level_db == null ? "\u2013" :
    String(Math.round(s.audio.level_db)).replace("-", "\u2212");
  $("#level-unit").textContent = s.audio.level_db == null ? "" :
    s.audio.unit + (s.audio.level_limit_db ? ", limit " + s.audio.level_limit_db : ", loudness limit is off");

  section("ladder", s.audio.bands.map((b) => [b.hz, Math.round(b.dev_db / 2), b.state]).concat(s.audio.tolerance_db),
    () => renderLadder(s.audio));
  section("modes", s.mode, () => {
    document.querySelectorAll("#modes button").forEach((b) =>
      b.setAttribute("aria-checked", String(b.dataset.mode === s.mode)));
    $("#mode-help").textContent = MODE_HELP[s.mode];
  });
  section("suggestions", [s.suggestions, s.mode], () => renderSuggestions(s));
  section("mixes", s.mixes.map((m) => [m.key, m.label, m.fader_db, m.on]), () => renderMixes(s.mixes));
  section("undo", s.mixes.map((m) => m.app_changes), () => renderUndo(s.mixes));
  section("events", s.events.map((e) => [e.time, e.text]), () => renderEvents(s.events));
  section("sim", [s.simulated, s.scenario], () => renderSim(s));
  section("where", s.network_addresses, () => {
    const first = s.network_addresses[0];
    $("#where").textContent = first ? "On the iPad, open http://" + first + ":" + (location.port || "80") : "";
  });
}

function renderLadder(audio) {
  const SEGMENTS = 5, STEP_DB = 2, tol = audio.tolerance_db;
  const colour = (n) => (n * STEP_DB <= tol ? "good" : n * STEP_DB <= tol + 3 ? "warn" : "bad");
  const ladder = $("#ladder");
  ladder.replaceChildren();
  if (!audio.bands.length) {
    ladder.append(el("p", { class: "empty", text: "Waiting for sound." }));
    ladder.style.display = "block";
    return;
  }
  ladder.style.display = "";
  for (const band of audio.bands) {
    const lit = Math.min(SEGMENTS, Math.floor((Math.abs(band.dev_db) + 1) / STEP_DB));
    const up = band.dev_db > 0;
    const segment = (n, isUp) => el("div", { class: "seg" + (isUp ? "" : " down") +
      (n <= lit && up === isUp ? " " + colour(n) : "") });
    const ups = [];
    for (let n = SEGMENTS; n >= 1; n--) ups.push(segment(n, true));
    const downs = [];
    for (let n = 1; n <= SEGMENTS; n++) downs.push(segment(n, false));
    const sentence = band.state === "ok"
      ? band.label + " is about right"
      : band.label + " has too " + (band.state === "high" ? "much" : "little") + " (" + band.word.toLowerCase() + ")";
    ladder.append(el("div", { class: "col", role: "img", "aria-label": sentence },
      ups, el("div", { class: "mid" }), downs,
      el("div", { class: "name", text: band.label }),
      el("div", { class: "word", text: band.word })));
  }
}

function renderSuggestions(s) {
  const list = $("#suggestions");
  list.replaceChildren();
  if (s.mode === "monitor") {
    list.append(el("li", { class: "empty", text: "Watch only listens. Switch to Suggest to see what to change." }));
    list.firstChild.style.cssText = "background:none;border:0;padding:0";
    return;
  }
  if (!s.suggestions.length) {
    const li = el("li", { class: "empty", text: "Nothing to change right now." });
    li.style.cssText = "background:none;border:0;padding:0";
    list.append(li);
    return;
  }
  for (const item of s.suggestions) {
    const actions = [];
    if (item.can_apply) {
      actions.push(el("button", { type: "button", class: "primary", text: item.button,
        onclick: () => act("apply", { id: item.id }, "Done.") }));
    }
    if (item.kind === "eq" || item.kind === "level") {
      actions.push(el("button", { type: "button", text: "Not now",
        onclick: () => act("dismiss", { id: item.id }) }));
    }
    list.append(el("li", { class: item.severity },
      el("h3", { text: item.title }),
      el("p", { text: item.detail }),
      item.note ? el("p", { class: "note", text: item.note }) : null,
      actions.length ? el("div", { class: "actions" }, actions) : null));
  }
}

function renderMixes(mixes) {
  const box = $("#mixes");
  box.replaceChildren();
  for (const m of mixes) {
    const value = m.fader_db == null ? "\u2013" : (m.fader_db > 0 ? "+" : m.fader_db < 0 ? "\u2212" : "") + Math.abs(m.fader_db).toFixed(1) + " dB";
    const name = m.key === "main" ? "Main mix" : m.label.replace("Stream mix", "Stream");
    const sub = m.key === "main" ? "The speakers in the room" : "What goes to OBS";
    const short = m.key === "main" ? "main mix" : "stream mix";
    box.append(el("div", { class: "mix" },
      el("div", {}, el("div", { class: "name", text: name }), el("div", { class: "sub", text: sub })),
      el("div", { class: "val", text: value }),
      el("div", { class: "btns" },
        el("button", { type: "button", "aria-label": "Turn the " + short + " down 1 dB", text: "Down 1 dB",
          disabled: m.fader_db == null, onclick: () => act("nudge", { target: m.key, delta_db: -1 }) }),
        el("button", { type: "button", "aria-label": "Turn the " + short + " up 1 dB", text: "Up 1 dB",
          disabled: m.fader_db == null, onclick: () => act("nudge", { target: m.key, delta_db: 1 }) }))));
  }
}

function renderUndo(mixes) {
  const changes = mixes.flatMap((m) => m.app_changes);
  $("#undo").hidden = changes.length === 0;
  $("#undo-list").replaceChildren(...changes.map((c) =>
    el("li", { text: c.what.charAt(0).toUpperCase() + c.what.slice(1) + ": " +
      (c.delta_db > 0 ? "up " : "down ") + Math.abs(c.delta_db).toFixed(1) + " dB" })));
}

function renderEvents(events) {
  const list = $("#events");
  if (!events.length) {
    list.replaceChildren(el("li", { text: "Nothing yet." }));
    return;
  }
  list.replaceChildren(...events.map((e) => {
    const when = new Date(e.time * 1000);
    return el("li", { class: e.kind },
      el("time", { datetime: when.toISOString(), text: when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" }) }),
      el("span", { text: e.text }));
  }));
}

const SCENARIOS = [["balanced", "Balanced"], ["muddy", "Muddy"], ["harsh", "Harsh"], ["boomy", "Boomy"],
                   ["loud", "Too loud"], ["clipping", "Overloaded mic"], ["silent", "No sound"]];
function renderSim(s) {
  $("#sim").hidden = !s.simulated;
  $("#sim-buttons").replaceChildren(...SCENARIOS.map(([name, label]) =>
    el("button", { type: "button", text: label, "aria-pressed": String(s.scenario === name),
      onclick: () => act("scenario", { name }) })));
}

// ---------------------------------------------------------------- polling

let failures = 0;
async function refresh() {
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    state = await response.json();
    failures = 0;
    $("#lost").hidden = true;
    render(state);
  } catch (e) {
    if (++failures >= 3) $("#lost").hidden = false;
  }
}
async function loop() {
  if (!document.hidden) await refresh();
  setTimeout(loop, 700);
}

// ---------------------------------------------------------------- controls

$("#modes").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-mode]");
  if (!button || state == null || button.dataset.mode === state.mode) return;
  if (button.dataset.mode === "auto") $("#dlg-auto").showModal();
  else act("mode", { mode: button.dataset.mode });
});
$("#auto-cancel").onclick = () => $("#dlg-auto").close();
$("#auto-ok").onclick = async () => { $("#dlg-auto").close(); await act("mode", { mode: "auto" }); };

$("#btn-handsoff").onclick = () => act("hands_off", { on: !state.hands_off });
$("#btn-revert").onclick = () => act("revert", {}, "Put back the way it was.");

// ---------------------------------------------------------------- settings

const NUMBER_FIELDS = ["level_limit_db", "tolerance_db", "persist_seconds", "auto_step_db",
  "min_interval_s", "eq_max_cut_db", "eq_max_boost_db", "fader_max_down_db", "fader_max_up_db"];

$("#btn-settings").onclick = async () => {
  const form = $("#form-settings");
  const s = state.settings;
  form.x32_host.value = s.x32_host;
  form.stream_matrix.value = String(s.stream_matrix);
  form.spl_offset_db.value = s.spl_offset_db == null ? "" : s.spl_offset_db;
  for (const name of NUMBER_FIELDS) form[name].value = s[name];
  form.auto_boost.checked = s.auto_boost;
  form.access_pin.value = "";
  form.clear_pin.checked = false;
  $("#pin-note").textContent = s.access_pin ? "A PIN is set." : "No PIN is set. Anyone on the network can make changes.";
  $("#settings-error").hidden = true;

  const select = $("#mic-select");
  select.replaceChildren(el("option", { value: "", text: "System default" }));
  try {
    const devices = await (await fetch("/api/devices")).json();
    for (const d of devices) select.append(el("option", { value: String(d.index), text: d.name }));
  } catch (e) { /* the list is optional */ }
  select.value = s.mic_device == null ? "" : String(s.mic_device);
  $("#dlg-settings").showModal();
};
$("#settings-cancel").onclick = () => $("#dlg-settings").close();

$("#form-settings").addEventListener("submit", async (event) => {
  event.preventDefault();
  const f = event.target;
  const body = {
    x32_host: f.x32_host.value, stream_matrix: f.stream_matrix.value, mic_device: f.mic_device.value,
    spl_offset_db: f.spl_offset_db.value, auto_boost: f.auto_boost.checked,
  };
  for (const name of NUMBER_FIELDS) body[name] = f[name].value;
  if (f.clear_pin.checked) body.access_pin = "";
  else if (f.access_pin.value) body.access_pin = f.access_pin.value;

  const result = await api("settings", body);
  if (result.cancelled) return;
  if (!result.ok) {
    const error = $("#settings-error");
    error.textContent = result.message || "Could not save.";
    error.hidden = false;
    return;
  }
  if (body.access_pin !== undefined) {
    pin = body.access_pin;
    try { sessionStorage.setItem("pin", pin); } catch (e) { /* ignore */ }
  }
  $("#dlg-settings").close();
  toast(result.message || "Saved.");
  await refresh();
});

loop();
