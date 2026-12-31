/* ux.js — v2 "user-friendly everywhere" shared experience layer.
 *
 * Framework-free helpers used by main.js / ui.js / studio.js:
 *  - persistent light/dark + high-contrast theme
 *  - dismissible, auto-checking onboarding checklist
 *  - URL-hash tab router (#workspace / #studio)
 *  - accessible modal focus traps + promise-based confirm dialog
 *  - case progress tracker, "technical details" disclosure, skeletons
 *  - inline error / retry panels
 *
 * This module intentionally has NO imports, so it can never create an import
 * cycle with ui.js / studio.js.
 */

export const APP = (document.body && document.body.dataset && document.body.dataset.app) || "kyc";

export function storeKey(key) {
  return `v2:${APP}:${key}`;
}

/* ------------------------------------------------------------------ */
/* Small DOM helpers                                                   */
/* ------------------------------------------------------------------ */

export function $(sel, root = document) {
  return root.querySelector(sel);
}

export function debounce(fn, wait = 250) {
  let t;
  return function debounced(...args) {
    clearTimeout(t);
    t = setTimeout(() => fn.apply(this, args), wait);
  };
}

/* ------------------------------------------------------------------ */
/* Theme + contrast                                                    */
/* ------------------------------------------------------------------ */

export function initTheme() {
  const root = document.documentElement;
  const defaultTheme = APP === "trade" ? "dark" : "light";
  const theme = localStorage.getItem(storeKey("theme")) || defaultTheme;
  const contrast = localStorage.getItem(storeKey("contrast")) || "normal";
  applyTheme(theme, contrast);

  const themeBtn = document.getElementById("themeToggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      localStorage.setItem(storeKey("theme"), next);
      applyTheme(next, root.getAttribute("data-contrast") || "normal");
    });
  }
  const contrastBtn = document.getElementById("contrastToggle");
  if (contrastBtn) {
    contrastBtn.addEventListener("click", () => {
      const next = root.getAttribute("data-contrast") === "high" ? "normal" : "high";
      localStorage.setItem(storeKey("contrast"), next);
      applyTheme(root.getAttribute("data-theme") || defaultTheme, next);
    });
  }
}

export function applyTheme(theme, contrast) {
  const root = document.documentElement;
  root.setAttribute("data-theme", theme);
  root.setAttribute("data-contrast", contrast);
  const themeBtn = document.getElementById("themeToggle");
  if (themeBtn) {
    const dark = theme === "dark";
    themeBtn.setAttribute("aria-pressed", String(dark));
    const icon = document.getElementById("themeIcon");
    const label = document.getElementById("themeLabel");
    if (icon) icon.textContent = dark ? "☀️" : "🌙";
    if (label) label.textContent = dark ? "Light" : "Dark";
    themeBtn.title = dark ? "Switch to light theme" : "Switch to dark theme";
  }
  const contrastBtn = document.getElementById("contrastToggle");
  if (contrastBtn) contrastBtn.setAttribute("aria-pressed", String(contrast === "high"));
}

/* ------------------------------------------------------------------ */
/* Onboarding checklist                                                */
/* ------------------------------------------------------------------ */

let onboardingSteps = [];

export function initOnboarding({ steps, mountId = "onboardingMount" } = {}) {
  onboardingSteps = Array.isArray(steps) ? steps : [];
  const mount = document.getElementById(mountId);
  if (!mount) return;

  const dismissed = localStorage.getItem(storeKey("onboarding-dismissed")) === "1";
  if (dismissed) {
    mount.innerHTML = "";
  } else {
    renderOnboarding();
  }

  const tipsBtn = document.getElementById("tipsBtn");
  if (tipsBtn) {
    tipsBtn.addEventListener("click", () => {
      localStorage.removeItem(storeKey("onboarding-dismissed"));
      mount.style.display = "";
      renderOnboarding();
      mount.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }
}

function readDone() {
  try {
    return JSON.parse(localStorage.getItem(storeKey("onboarding-done")) || "{}");
  } catch {
    return {};
  }
}

function writeDone(done) {
  localStorage.setItem(storeKey("onboarding-done"), JSON.stringify(done));
}

export function completeOnboarding(id) {
  if (!id) return;
  const done = readDone();
  if (done[id]) return;
  done[id] = true;
  writeDone(done);
  renderOnboarding();
}

export function resetOnboarding() {
  writeDone({});
  localStorage.removeItem(storeKey("onboarding-dismissed"));
  const mount = document.getElementById("onboardingMount");
  if (mount) {
    mount.style.display = "";
    renderOnboarding();
  }
}

function renderOnboarding() {
  const mount = document.getElementById("onboardingMount");
  if (!mount || !onboardingSteps.length) return;
  const done = readDone();
  const completed = onboardingSteps.filter((s) => done[s.id]).length;
  const allDone = completed === onboardingSteps.length;

  mount.innerHTML = `
    <div class="onboard-strip ${allDone ? "is-complete" : ""}" role="region" aria-label="Quick start checklist">
      <div class="onboard-head">
        <span class="onboard-title">${allDone ? "🎉 You have completed the quick tour" : "👋 Quick tour — ticked off as you explore"}</span>
        <span class="onboard-count" aria-live="polite">${completed}/${onboardingSteps.length}</span>
        <button type="button" class="onboard-dismiss" id="onboardDismiss" aria-label="Dismiss checklist">Dismiss ✕</button>
      </div>
      <ol class="onboard-steps">
        ${onboardingSteps.map((s) => {
          const isDone = !!done[s.id];
          return `
          <li class="onboard-step ${isDone ? "done" : ""}" data-step="${s.id}">
            <span class="onboard-check" aria-hidden="true">${isDone ? "✓" : ""}</span>
            <span class="onboard-label">${s.label}</span>
          </li>`;
        }).join("")}
      </ol>
    </div>`;

  const dismiss = document.getElementById("onboardDismiss");
  if (dismiss) {
    dismiss.addEventListener("click", () => {
      localStorage.setItem(storeKey("onboarding-dismissed"), "1");
      mount.innerHTML = "";
    });
  }
}

/* ------------------------------------------------------------------ */
/* Hash tab router (#workspace / #studio)                              */
/* ------------------------------------------------------------------ */

let tabChangeHandler = null;
const VALID_TABS = ["workspace", "studio"];

export function initTabs({ onChange, defaultTab = "workspace" } = {}) {
  tabChangeHandler = typeof onChange === "function" ? onChange : null;

  const apply = () => {
    const tab = currentTab(defaultTab);
    if (tabChangeHandler) tabChangeHandler(tab);
    updateTabAria(tab);
  };

  window.addEventListener("hashchange", apply);
  // Ensure a clean default hash without adding a history entry.
  if (!location.hash || !VALID_TABS.includes(location.hash.replace("#", ""))) {
    history.replaceState(null, "", `#${defaultTab}`);
  }
  apply();
  return { show: goTab, current: () => currentTab(defaultTab) };
}

export function currentTab(defaultTab = "workspace") {
  const raw = (location.hash || "").replace("#", "").split("?")[0];
  return VALID_TABS.includes(raw) ? raw : defaultTab;
}

export function goTab(tab) {
  if (!VALID_TABS.includes(tab)) return;
  if (currentTab() === tab) {
    if (tabChangeHandler) tabChangeHandler(tab);
    updateTabAria(tab);
  } else {
    location.hash = tab; // triggers hashchange
  }
}

function updateTabAria(tab) {
  document.querySelectorAll("[data-tab]").forEach((link) => {
    const active = link.dataset.tab === tab;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

/* ------------------------------------------------------------------ */
/* Focus trap + modal wiring                                           */
/* ------------------------------------------------------------------ */

const FOCUSABLE = [
  "a[href]", "button:not([disabled])", "input:not([disabled])",
  "select:not([disabled])", "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

export function trapFocus(container, { onEscape } = {}) {
  if (!container) return () => {};
  const previouslyFocused = document.activeElement;

  function onKeydown(e) {
    if (e.key === "Escape") {
      e.stopPropagation();
      if (typeof onEscape === "function") onEscape();
      return;
    }
    if (e.key !== "Tab") return;
    const nodes = Array.from(container.querySelectorAll(FOCUSABLE))
      .filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (!nodes.length) {
      e.preventDefault();
      container.focus?.();
      return;
    }
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  container.addEventListener("keydown", onKeydown, true);
  // Move focus inside on next frame (element may just have un-hidden).
  requestAnimationFrame(() => {
    const target = container.querySelector("[data-autofocus]") ||
      container.querySelector(FOCUSABLE) || container;
    if (target && typeof target.focus === "function") target.focus();
  });

  return function release() {
    container.removeEventListener("keydown", onKeydown, true);
    if (previouslyFocused && typeof previouslyFocused.focus === "function") {
      try { previouslyFocused.focus(); } catch { /* noop */ }
    }
  };
}

/**
 * Wire an existing backdrop modal (hidden attribute toggled).
 * Returns { open, close, toggle }.
 */
export function wireModal({ backdrop, openButton, closeButton, onOpen, onClose } = {}) {
  const backdropEl = typeof backdrop === "string" ? document.getElementById(backdrop) : backdrop;
  const openBtn = typeof openButton === "string" ? document.getElementById(openButton) : openButton;
  const closeBtn = typeof closeButton === "string" ? document.getElementById(closeButton) : closeButton;
  if (!backdropEl) return { open() {}, close() {}, toggle() {} };

  let releaseTrap = null;

  function open() {
    backdropEl.hidden = false;
    if (typeof onOpen === "function") onOpen();
    releaseTrap = trapFocus(backdropEl, { onEscape: close });
  }
  function close() {
    if (backdropEl.hidden) return;
    backdropEl.hidden = true;
    if (releaseTrap) { releaseTrap(); releaseTrap = null; }
    if (typeof onClose === "function") onClose();
  }

  if (openBtn) openBtn.addEventListener("click", open);
  if (closeBtn) closeBtn.addEventListener("click", close);
  backdropEl.addEventListener("mousedown", (e) => { if (e.target === backdropEl) close(); });

  return { open, close, toggle: () => (backdropEl.hidden ? open() : close()) };
}

/* ------------------------------------------------------------------ */
/* Promise-based confirm dialog                                        */
/* ------------------------------------------------------------------ */

export function confirmDialog({
  title = "Are you sure?",
  message = "",
  details = "",
  confirmText = "Confirm",
  cancelText = "Cancel",
  danger = false,
} = {}) {
  return new Promise((resolve) => {
    let root = document.getElementById("uxModalRoot");
    if (!root) {
      root = document.createElement("div");
      root.id = "uxModalRoot";
      document.body.appendChild(root);
    }
    const modal = document.createElement("div");
    modal.className = "ux-backdrop";
    modal.innerHTML = `
      <div class="ux-dialog ${danger ? "danger" : ""}" role="alertdialog" aria-modal="true" aria-labelledby="uxConfirmTitle" aria-describedby="uxConfirmDesc" tabindex="-1">
        <div class="ux-dialog-head">
          <h2 id="uxConfirmTitle">${escapeHtml(title)}</h2>
        </div>
        <div class="ux-dialog-body">
          <p id="uxConfirmDesc" class="ux-confirm-msg">${escapeHtml(message)}</p>
          ${details ? `<div class="ux-confirm-details">${details}</div>` : ""}
        </div>
        <div class="ux-dialog-actions">
          <button type="button" class="btn secondary" data-ux-cancel>${escapeHtml(cancelText)}</button>
          <button type="button" class="btn ${danger ? "reject" : "approve"}" data-ux-confirm data-autofocus>${escapeHtml(confirmText)}</button>
        </div>
      </div>`;
    root.appendChild(modal);

    let settled = false;
    let release = trapFocus(modal.querySelector(".ux-dialog"), { onEscape: () => finish(false) });

    function finish(result) {
      if (settled) return;
      settled = true;
      if (release) release();
      modal.classList.add("closing");
      setTimeout(() => modal.remove(), 120);
      document.removeEventListener("keydown", onKey, true);
      resolve(result);
    }
    function onKey(e) { if (e.key === "Enter" && e.target.tagName !== "BUTTON") { e.preventDefault(); finish(true); } }

    modal.querySelector("[data-ux-confirm]").addEventListener("click", () => finish(true));
    modal.querySelector("[data-ux-cancel]").addEventListener("click", () => finish(false));
    modal.addEventListener("mousedown", (e) => { if (e.target === modal) finish(false); });
    document.addEventListener("keydown", onKey, true);
  });
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ------------------------------------------------------------------ */
/* Progress tracker                                                    */
/* ------------------------------------------------------------------ */

/**
 * steps: [{ label, sub?, state: 'done'|'active'|'todo'|'skip' }]
 */
export function trackerHtml(steps) {
  if (!Array.isArray(steps) || !steps.length) return "";
  return `
  <nav class="case-tracker-wrap" aria-label="Case progress">
    <ol class="case-tracker">
      ${steps.map((s, i) => {
        const icon = s.state === "done" ? "✓" : s.state === "skip" ? "–" : String(i + 1);
        const current = s.state === "active" ? ' aria-current="step"' : "";
        return `
        <li class="ct-step ct-${s.state || "todo"}"${current}>
          <span class="ct-dot" aria-hidden="true">${icon}</span>
          <span class="ct-text">
            <span class="ct-label">${escapeHtml(s.label)}</span>
            ${s.sub ? `<span class="ct-sub">${escapeHtml(s.sub)}</span>` : ""}
          </span>
        </li>`;
      }).join("")}
    </ol>
  </nav>`;
}

/* ------------------------------------------------------------------ */
/* Technical-details disclosure                                        */
/* ------------------------------------------------------------------ */

export function techDetails(summary, innerHtml, { open = false, className = "" } = {}) {
  return `
  <details class="tech-details ${className}"${open ? " open" : ""}>
    <summary><span class="tech-gear" aria-hidden="true">⚙</span>${escapeHtml(summary)}</summary>
    <div class="tech-body">${innerHtml}</div>
  </details>`;
}

export function techRow(label, value) {
  return `<div class="tech-row"><span>${escapeHtml(label)}</span><code>${escapeHtml(value)}</code></div>`;
}

/* ------------------------------------------------------------------ */
/* Skeleton loaders                                                    */
/* ------------------------------------------------------------------ */

export function skeletonRows(count = 4) {
  return Array.from({ length: count }, () => `
    <div class="skel-item" aria-hidden="true">
      <div class="skel-line w60"></div>
      <div class="skel-line w90"></div>
    </div>`).join("");
}

export function skeletonBlock(lines = 3) {
  return `<div class="skel-block" aria-hidden="true">${
    Array.from({ length: lines }, (_, i) => `<div class="skel-line w${[90, 70, 80][i % 3]}"></div>`).join("")
  }</div>`;
}

/* ------------------------------------------------------------------ */
/* Inline error / retry panels                                         */
/* ------------------------------------------------------------------ */

/**
 * Render a compact inline error notice. `err` may be a described error
 * (see describeError in api.js) or a raw Error.
 */
export function errorNoticeHtml(err, { retryKey = "", compact = false } = {}) {
  const d = err && err.kind ? err : describeLike(err);
  const actions = [];
  if (d.canSwitchRole && d.switchRole) {
    actions.push(`<button type="button" class="btn sm approve" data-err-switch="${d.switchRole}">Switch to ${d.switchRole === "checker" ? "Checker" : "Maker"}</button>`);
  }
  if (d.reload) actions.push(`<button type="button" class="btn secondary sm" data-err-reload>Reload case</button>`);
  if (retryKey) actions.push(`<button type="button" class="btn secondary sm" data-notice-retry="${escapeHtml(retryKey)}">Retry</button>`);
  return `
  <div class="inline-error ${compact ? "compact" : ""}" role="alert">
    <span class="ie-icon" aria-hidden="true">${d.kind === "offline" ? "🔌" : "⚠️"}</span>
    <div class="ie-body">
      <strong>${escapeHtml(d.title || "Something went wrong")}</strong>
      <div>${escapeHtml(d.message || "Please try again.")}</div>
      ${d.action ? `<div class="ie-action">${escapeHtml(d.action)}</div>` : ""}
      ${actions.length ? `<div class="ie-actions">${actions.join("")}</div>` : ""}
    </div>
  </div>`;
}

// Minimal local descriptor so ux.js works even without api.describeError.
function describeLike(err) {
  const status = err?.status;
  const data = err?.data || {};
  const offline = status === 0 || /failed to fetch|networkerror|load failed/i.test(err?.message || "");
  if (offline) {
    return { kind: "offline", title: "Local server not running", message: "Cannot reach the local server.", action: "Start START_DEMO.bat, then click Retry." };
  }
  return {
    kind: "error",
    title: data.title || "Request failed",
    message: data.user_message || err?.userMessage || err?.message || "Unexpected error.",
    action: data.suggested_action || err?.suggestedAction || "",
    canSwitchRole: status === 401 || status === 403,
    switchRole: /checker/i.test(`${data.detail || ""} ${data.user_message || ""}`) ? "checker"
      : /maker/i.test(`${data.detail || ""} ${data.user_message || ""}`) ? "maker" : null,
    reload: status === 409 || status === 412,
  };
}

/* ------------------------------------------------------------------ */
/* Queue keyboard arrow navigation (event delegation)                  */
/* ------------------------------------------------------------------ */

export function initArrowNavigation() {
  document.addEventListener("keydown", (e) => {
    const item = e.target.closest?.(".queue-list .case-item, .queue-list .exc-item");
    if (!item) return;
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const list = item.closest(".queue-list");
    if (!list) return;
    const items = Array.from(list.querySelectorAll(".case-item, .exc-item"))
      .filter((el) => el.offsetParent !== null && !el.disabled);
    const idx = items.indexOf(item);
    if (idx === -1) return;
    e.preventDefault();
    const next = e.key === "ArrowDown" ? items[Math.min(idx + 1, items.length - 1)] : items[Math.max(idx - 1, 0)];
    if (next) { next.focus(); next.click?.(); }
  });
}
