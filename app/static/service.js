"use strict";

// Order of service on the Dashboard: three rows (previous, current, next) that can be
// scrolled to look ahead. Three seconds after the last touch it glides back to the
// current item. Uses el() and toast() from app.js.

(() => {
  const POLL_MS = 1000;
  const SNAP_BACK_MS = 3000;
  const SETTLE_MS = 150;

  const list = document.getElementById("svc-list");
  const metaEl = document.getElementById("svc-meta");
  const statusEl = document.getElementById("svc-status");
  const statusText = document.getElementById("svc-status-text");
  const prev = document.getElementById("svc-prev");
  const next = document.getElementById("svc-next");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  let lastJson = null;
  let currentId = null;
  let idleTimer = null;       // set while a person is scrolling or touching
  let programmatic = false;   // true while the page is scrolling the list itself
  let settleTimer = null;

  const node = (tag, className, text) => {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text != null) n.textContent = text;
    return n;
  };

  function markProgrammatic() {
    programmatic = true;
    clearTimeout(settleTimer);
    settleTimer = setTimeout(() => { programmatic = false; }, SETTLE_MS);
  }
  function centerCurrent(smooth) {
    const row = list.querySelector(".svc-row.current");
    if (!row) return;
    markProgrammatic();
    list.scrollTo({
      top: row.offsetTop - (list.clientHeight - row.offsetHeight) / 2,
      behavior: smooth && !reduced.matches ? "smooth" : "auto",
    });
  }
  function onActivity(event) {
    if (event.type === "scroll" && programmatic) { markProgrammatic(); return; }
    if (event.type !== "scroll") programmatic = false;
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => { idleTimer = null; centerCurrent(true); }, SNAP_BACK_MS);
  }
  for (const type of ["touchstart", "touchmove", "wheel", "pointerdown", "scroll"]) {
    list.addEventListener(type, onActivity, { passive: true });
  }
  list.addEventListener("keydown", onActivity);

  function startText(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })
      + ", " + d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  }

  function renderRow(row, index, current) {
    const n = node("div", "svc-row");
    n.setAttribute("role", "listitem");
    if (current !== null) {
      if (index < current) n.classList.add("past");
      if (index === current) { n.classList.add("current"); n.setAttribute("aria-current", "true"); }
    }
    n.append(node("div", "section", row.section || ""), node("div", "title", row.title));
    const side = node("div", "side");
    if (current !== null && index === current + 1) side.append(node("span", "next-tag", "Next"));
    if (row.key) side.append(node("span", "key", row.key));
    if (side.childNodes.length) n.append(side);
    return n;
  }

  function render(data) {
    const json = JSON.stringify(data);
    if (json === lastJson) return;
    lastJson = json;
    const scrollTop = list.scrollTop;
    const newId = data.current_index === null ? null : data.rows[data.current_index].id;
    const changed = newId !== currentId;
    const first = currentId === null;
    currentId = newId;

    metaEl.textContent = data.plan
      ? [data.plan.title, data.plan.series_title, startText(data.plan.starts_at)].filter(Boolean).join(", ")
      : "";
    markProgrammatic();
    list.replaceChildren();
    if (!data.rows.length) {
      list.append(node("div", "svc-empty", data.status.text));
    } else {
      list.append(node("div", "svc-spacer"));
      data.rows.forEach((row, i) => list.append(renderRow(row, i, data.current_index)));
      list.append(node("div", "svc-spacer"));
    }
    statusEl.dataset.level = data.status.level;
    statusText.textContent = data.status.text;
    const manual = data.mode === "manual" && data.rows.length > 0;
    const index = data.current_index ?? 0;
    prev.disabled = !manual || index <= 0;
    next.disabled = !manual || index >= data.rows.length - 1;

    if (idleTimer !== null) list.scrollTop = scrollTop;   // leave them where they are
    else centerCurrent(changed && !first);
  }

  async function refresh() {
    try {
      const response = await fetch("/api/service", { cache: "no-store" });
      if (!response.ok) throw new Error(String(response.status));
      render(await response.json());
    } catch (e) {
      lastJson = null;
      statusEl.dataset.level = "error";
      statusText.textContent = "Can't reach the booth computer. Check the Wi-Fi.";
      prev.disabled = next.disabled = true;
    }
  }

  async function step(direction) {
    const result = await api("service_step", { step: direction });
    if (!result.ok && !result.cancelled && result.message) toast(result.message);
    clearTimeout(idleTimer);
    idleTimer = null;
    lastJson = null;
    refresh();
  }
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));

  window.addEventListener("resize", () => { if (idleTimer === null) centerCurrent(false); });
  const dashboardVisible = () => !document.hidden && !document.getElementById("view-dash").hidden;
  setInterval(() => { if (dashboardVisible()) refresh(); }, POLL_MS);
  document.addEventListener("visibilitychange", () => { if (dashboardVisible()) refresh(); });
  refresh();
})();
