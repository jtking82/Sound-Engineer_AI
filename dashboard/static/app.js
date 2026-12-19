// Service order window: three rows (previous, current, next), scrollable,
// snapping back to the current item 3 seconds after the last touch.
"use strict";

const POLL_MS = 1000;
const SNAP_BACK_MS = 3000;
const PROGRAMMATIC_SETTLE_MS = 150;

const list = document.getElementById("service-list");
const titleEl = document.getElementById("plan-title");
const metaEl = document.getElementById("plan-meta");
const statusEl = document.getElementById("status");
const statusTextEl = document.getElementById("status-text");
const prevBtn = document.getElementById("prev");
const nextBtn = document.getElementById("next");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

let lastJson = null;
let currentId = null;
let idleTimer = null; // set while the person is scrolling / touching
let programmatic = false; // true while we are scrolling the list ourselves
let settleTimer = null;

// --- scrolling ------------------------------------------------------------

function markProgrammatic() {
  programmatic = true;
  clearTimeout(settleTimer);
  settleTimer = setTimeout(() => { programmatic = false; }, PROGRAMMATIC_SETTLE_MS);
}

function centerCurrent(smooth) {
  const row = list.querySelector(".row.current");
  if (!row) return;
  const top = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
  markProgrammatic();
  list.scrollTo({ top, behavior: smooth && !reducedMotion.matches ? "smooth" : "auto" });
}

function userIsActive() {
  return idleTimer !== null;
}

function onUserActivity(event) {
  if (event.type === "scroll" && programmatic) {
    markProgrammatic(); // our own smooth scroll is still moving
    return;
  }
  if (event.type !== "scroll") programmatic = false;
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    idleTimer = null;
    centerCurrent(true);
  }, SNAP_BACK_MS);
}

for (const type of ["touchstart", "touchmove", "wheel", "pointerdown", "scroll"]) {
  list.addEventListener(type, onUserActivity, { passive: true });
}
list.addEventListener("keydown", onUserActivity);

// --- rendering ------------------------------------------------------------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function formatStart(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  const day = date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  const time = date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return `${day}, ${time}`;
}

function renderHeader(plan) {
  if (!plan) {
    titleEl.textContent = "Service order";
    metaEl.textContent = "";
    return;
  }
  titleEl.textContent = plan.title || "Service order";
  metaEl.textContent = [plan.series_title, formatStart(plan.starts_at)].filter(Boolean).join(", ");
}

function renderRow(row, index, current) {
  const node = el("div", "row");
  node.setAttribute("role", "listitem");
  node.dataset.id = row.id;
  if (current !== null) {
    if (index < current) node.classList.add("past");
    if (index === current) {
      node.classList.add("current");
      node.setAttribute("aria-current", "true");
    }
  }
  node.append(el("div", "section", row.section || ""), el("div", "title", row.title));

  const side = el("div", "side");
  if (current !== null && index === current + 1) side.append(el("span", "next-tag", "Next"));
  if (row.key) {
    const key = el("span", "key");
    key.append(el("span", null, "Key"), document.createTextNode(row.key));
    side.append(key);
  }
  if (side.childNodes.length) node.append(side);
  return node;
}

function renderList(data) {
  markProgrammatic(); // rebuilding the list can nudge scrollTop
  list.replaceChildren();
  if (!data.rows.length) {
    list.append(el("div", "empty", data.status.text));
    return;
  }
  list.append(el("div", "spacer"));
  data.rows.forEach((row, index) => list.append(renderRow(row, index, data.current_index)));
  list.append(el("div", "spacer"));
}

function renderStatus(level, text) {
  statusEl.dataset.level = level;
  statusTextEl.textContent = text;
}

function renderButtons(data) {
  const manual = data.mode === "manual" && data.rows.length > 0;
  const index = data.current_index ?? 0;
  prevBtn.disabled = !manual || index <= 0;
  nextBtn.disabled = !manual || index >= data.rows.length - 1;
}

function render(data) {
  const json = JSON.stringify(data);
  if (json === lastJson) return;
  lastJson = json;

  const scrollTop = list.scrollTop;
  const newCurrentId =
    data.current_index === null ? null : data.rows[data.current_index].id;
  const currentChanged = newCurrentId !== currentId;
  const firstRender = currentId === null;
  currentId = newCurrentId;

  renderHeader(data.plan);
  renderList(data);
  renderStatus(data.status.level, data.status.text);
  renderButtons(data);

  if (userIsActive()) {
    list.scrollTop = scrollTop; // leave them where they are; snap back happens on the timer
  } else {
    centerCurrent(currentChanged && !firstRender);
  }
}

// --- talking to the booth computer ---------------------------------------

async function refresh() {
  try {
    const response = await fetch("/api/service-order", { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    render(await response.json());
  } catch {
    lastJson = null; // re-render once the connection is back
    renderStatus("error", "Can't reach the booth computer — check the Wi-Fi");
    prevBtn.disabled = true;
    nextBtn.disabled = true;
  }
}

async function move(action) {
  try {
    const response = await fetch("/api/position", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    if (response.ok) {
      idleTimer && clearTimeout(idleTimer);
      idleTimer = null;
      render(await response.json());
    }
  } catch {
    refresh();
  }
}

prevBtn.addEventListener("click", () => move("prev"));
nextBtn.addEventListener("click", () => move("next"));

window.addEventListener("resize", () => { if (!userIsActive()) centerCurrent(false); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

refresh();
setInterval(refresh, POLL_MS);
