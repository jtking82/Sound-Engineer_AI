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

  section("ladder", s.audio.bands.map((b) => [b.hz, Math.round(b.dev_db / 2), b.state]).concat(s.audio.tolerance_db, s.audio.settled),
    () => renderLadder(s.audio));
  section("modes", s.mode, () => {
    document.querySelectorAll("#modes button").forEach((b) =>
      b.setAttribute("aria-checked", String(b.dataset.mode === s.mode)));
    $("#mode-help").textContent = MODE_HELP[s.mode];
  });
  section("suggestions", [s.suggestions, s.mode], () => renderSuggestions(s));
  section("mixes", s.mixes.map((m) => [m.key, m.label, m.fader_db, m.on]), () => renderMixes(s.mixes));
  const channels = s.channel_help ? s.channel_help.channels : [];  // missing on an older app
  section("undo", [s.can_undo, s.mixes.map((m) => m.app_changes),
                   channels.map((c) => [c.n, c.kind_label, c.changes])],
    () => renderUndo(s.can_undo, s.mixes, channels));
  section("channels", [s.channel_help || null, showAllChannels], () => renderChannels(s.channel_help));
  offerSetup(s.channel_help);
  section("events", s.events.map((e) => [e.time, e.text]), () => renderEvents(s.events));
  section("sim", [s.simulated, s.scenario], () => renderSim(s));
  section("where", s.network_addresses, () => {
    const first = s.network_addresses[0];
    $("#where").textContent = first ? "On the iPad, open http://" + first + ":" + (location.port || "80") : "";
  });
}

function renderLadder(audio) {
  const SEGMENTS = 5, STEP_DB = 2, tol = audio.tolerance_db;
  // Too little is allowed 2 dB more than too much, as the advisor counts it.
  const colour = (n, limit) => (n * STEP_DB <= limit ? "good" : n * STEP_DB <= limit + 3 ? "warn" : "bad");
  const judged = audio.settled !== false;   // until a full window is heard: no colours, no words
  const ladder = $("#ladder");
  ladder.replaceChildren();
  if (!audio.bands.length) {
    ladder.append(el("p", { class: "empty", text: "Waiting for sound." }));
    ladder.style.display = "block";
    return;
  }
  ladder.style.display = "";
  for (const band of audio.bands) {
    const lit = judged ? Math.min(SEGMENTS, Math.floor((Math.abs(band.dev_db) + 1) / STEP_DB)) : 0;
    const up = band.dev_db > 0;
    const segment = (n, isUp) => el("div", { class: "seg" + (isUp ? "" : " down") +
      (n <= lit && up === isUp ? " " + colour(n, isUp ? tol : tol + 2) : "") });
    const ups = [];
    for (let n = SEGMENTS; n >= 1; n--) ups.push(segment(n, true));
    const downs = [];
    for (let n = 1; n <= SEGMENTS; n++) downs.push(segment(n, false));
    const word = judged ? band.word : "";
    const sentence = !judged ? band.label + ": listening" : band.state === "ok"
      ? band.label + " is about right"
      : band.label + " has too " + (band.state === "high" ? "much" : "little") + " (" + band.word.toLowerCase() + ")";
    ladder.append(el("div", { class: "col", role: "img", "aria-label": sentence },
      ups, el("div", { class: "mid" }), downs,
      el("div", { class: "name", text: band.label }),
      el("div", { class: "word", text: word })));
  }
  if (!judged) ladder.append(el("p", { class: "ladder-wait", text: "Listening\u2026" }));   // over the columns, so nothing moves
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
      item.changes && item.changes.length ? changeTable(item.changes) : null,
      el("p", { text: item.detail }),
      item.note ? el("p", { class: "note", text: item.note }) : null,
      actions.length ? el("div", { class: "actions" }, actions) : null));
  }
}

function changeTable(changes) {
  return el("table", { class: "change-table" },
    el("thead", {}, el("tr", {}, ["Setting", "Now", "After"].map((text) => el("th", { scope: "col", text })))),
    el("tbody", {}, changes.map((c) => el("tr", {},
      el("th", { scope: "row", text: c.what }), el("td", { text: c.before }), el("td", { text: c.after })))));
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

function renderUndo(canUndo, mixes, channels) {
  const changes = mixes.flatMap((m) => m.app_changes).concat(channels.flatMap((c) =>
    c.changes.map((change) => ({ what: channelTitle(c) + " at " + change.what, delta_db: change.delta_db }))));
  $("#undo").hidden = !canUndo;  // there may be no dB rows, e.g. only a low cut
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

// ---------------------------------------------------------------- channels

const CHANNEL_STATUS = {
  listening: ["Listening", ""], waiting: ["Not heard yet", ""], right: ["Sounds right", "good"], suggestion: ["Suggestion", "warn"],
  quiet: ["Quiet", ""], leave_alone: ["Leave alone", ""], playback: ["Playback", ""],
};
const channelNumber = (c) => "Ch " + c.n + (c.partner ? " and " + c.partner : "");
const channelTitle = (c) => "Ch " + c.n + " " + c.kind_label;
// Channels with no name that the app leaves alone are only clutter.
const spareChannel = (c) => !c.name && c.kind === "leave_alone" && !c.playback;
const dbChange = (c) => (c.delta_db > 0 ? "+" : "\u2212") + Math.abs(c.delta_db).toFixed(1) + " dB at " + c.what;

function pausedText(listening) {
  const wait = listening.resume_in_s;
  return {
    button: "Channel listening is paused.",
    spectrum: "Channel listening is paused while you use the spectrum." +
      (wait == null ? "" : " It starts again in " + Math.max(1, Math.ceil(wait / 60)) + " min."),
    offline: "Channel listening is paused because the console isn\u2019t responding.",
    hands_off: "Channel listening is paused while Hands off is on.",
    unreadable: "Can\u2019t read the console\u2019s analyser. Trying again shortly.",
  }[listening.paused] || "";
}

let showAllChannels = false;
const channelRows = new Map();   // kept between updates, so a tap is never lost
let channelOrder = "";

function channelRow(n) {
  const row = {
    number: el("span", { class: "chnum" }), name: el("span", { class: "nm" }),
    kind: el("span", { class: "kind" }), dot: el("i", { class: "dot" }), status: el("span"),
    change: el("span", { class: "change" }),
    fresh: el("button", { type: "button", text: "Start fresh", "aria-label": "Start fresh on channel " + n,
      onclick: () => startFresh(n) }),
  };
  row.root = el("li", { "data-n": String(n) },
    el("div", { class: "who" }, row.number, row.name),
    el("div", { class: "state" }, row.dot, row.status),
    el("div", { class: "what" }, row.kind, row.change),
    row.fresh);
  return row;
}

async function startFresh(n) {
  const watching = state && state.mode === "monitor";
  await act("channel_fresh", { n }, watching
    ? "Switch to Suggest to see the starting EQ." : "Check the starting EQ under What to change.");
}

function renderChannels(help) {
  $("#chan").hidden = !help;
  if (!help) return;
  const paused = pausedText(help.listening);
  $("#chan-listening").textContent = paused;
  $("#chan-listening").hidden = !paused;
  const byButton = help.listening.paused === "button";
  $("#chan-listen").textContent = (byButton ? "Resume" : "Pause") + " channel listening";

  const spare = help.channels.filter(spareChannel).length;
  $("#chan-more").hidden = spare === 0;
  $("#chan-more").textContent = showAllChannels ? "Show fewer channels" : "Show all channels";

  const visible = help.channels.filter((c) => showAllChannels || !spareChannel(c));
  for (const c of visible) {
    if (!channelRows.has(c.n)) channelRows.set(c.n, channelRow(c.n));
    const row = channelRows.get(c.n);
    const [word, level] = CHANNEL_STATUS[c.status] || [c.status, ""];
    row.number.textContent = channelNumber(c);
    row.name.textContent = c.name;
    row.kind.textContent = c.kind_label + (c.confirmed || c.playback || !c.name ? "" : ", not confirmed");
    row.status.textContent = word;
    row.dot.className = "dot " + level;
    row.change.textContent = c.changes.map(dbChange).join(", ");
    row.fresh.hidden = !(c.flat === false && c.confirmed && !c.playback && c.kind !== "leave_alone");
  }
  const order = visible.map((c) => c.n).join();
  if (order !== channelOrder) {
    channelOrder = order;
    $("#chan-list").replaceChildren(...visible.map((c) => channelRows.get(c.n).root));
  }
}

$("#chan-more").onclick = () => { showAllChannels = !showAllChannels; render(state); };
$("#chan-listen").onclick = () => act("channel_listen", { on: state.channel_help.listening.paused === "button" });

// The setup dialog is filled once when it opens, so polling never undoes a choice.
let setupOffered = false;
let setupShowAll = false;
let setupRows = [];

function offerSetup(help) {
  if (setupOffered || !help || !help.needs_setup) return;
  if ($("#view-dash").hidden || document.querySelector("dialog[open]")) return;  // try again later
  openSetup();
}

function openSetup() {
  const help = state && state.channel_help;
  if (!help) return;
  setupOffered = true;
  setupShowAll = false;
  setupRows = help.channels.map((c) => {
    const label = channelNumber(c) + (c.name ? " " + c.name : "");
    const select = el("select", { "aria-label": "What is on " + label, "data-n": String(c.n), disabled: c.playback },
      c.playback ? el("option", { value: "", text: "Playback (always left alone)" })
        : help.kinds.map(([value, text]) => el("option", { value, text })));
    if (!c.playback) select.value = c.kind;
    return { channel: c, select, root: el("div", { class: "setup-row" }, el("span", { text: label }), select) };
  });
  $("#setup-rows").replaceChildren(...setupRows.map((r) => r.root));
  $("#setup-error").hidden = true;
  showSetupRows();
  $("#dlg-channels").showModal();
  $("#dlg-channels").scrollTop = 0;
}

function showSetupRows() {
  for (const r of setupRows) r.root.hidden = !setupShowAll && spareChannel(r.channel);
  $("#setup-more").hidden = !setupRows.some((r) => spareChannel(r.channel));
  $("#setup-more").textContent = setupShowAll ? "Show fewer channels" : "Show all channels";
}

$("#chan-setup").onclick = openSetup;
$("#setup-more").onclick = () => { setupShowAll = !setupShowAll; showSetupRows(); };
$("#setup-cancel").onclick = () => $("#dlg-channels").close();
// The channels and names a list of rows shows, to tell whether it is still current.
const setupShape = (channels) => JSON.stringify(channels.map((c) => [c.n, c.name]));

$("#form-channels").addEventListener("submit", async (event) => {
  event.preventDefault();
  const kinds = {};
  const names = {};  // what was shown, so the app can refuse a list that changed meanwhile
  for (const r of setupRows) {
    names[r.channel.n] = r.channel.name;
    if (!r.channel.playback) kinds[r.channel.n] = r.select.value;
  }
  $("#setup-ok").disabled = true;
  const result = await api("channel_setup", { kinds, names });
  $("#setup-ok").disabled = false;
  if (result.cancelled) return;
  if (!result.ok) {  // shown inside the dialog, which covers the toast
    await refresh();
    const help = state && state.channel_help;
    if (help && setupShape(help.channels) !== setupShape(setupRows.map((r) => r.channel))) {
      $("#dlg-channels").close();
      openSetup();  // the rows as they are now
    }
    $("#setup-error").textContent = result.message || "Could not save.";
    $("#setup-error").hidden = false;
    return;
  }
  $("#dlg-channels").close();
  toast(result.message || "Channels confirmed.");
  await refresh();
});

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
