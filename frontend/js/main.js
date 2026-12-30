/* Main entry — wire modules and start the app */

import { state, setRole } from "./state.js";
import { api } from "./api.js";
import * as ui from "./ui.js";
import * as studio from "./studio.js";

window.appState = state;

function wireGuideModal() {
  const guideBtn = document.getElementById("guideBtn");
  const guideModal = document.getElementById("guideModal");
  const guideCloseBtn = document.getElementById("guideCloseBtn");
  if (!guideBtn || !guideModal || !guideCloseBtn) return;
  const closeGuide = () => {
    guideModal.hidden = true;
    guideBtn.focus();
  };
  guideBtn.onclick = () => {
    guideModal.hidden = false;
    guideCloseBtn.focus();
  };
  guideCloseBtn.onclick = closeGuide;
  guideModal.onclick = (e) => {
    if (e.target === guideModal) closeGuide();
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !guideModal.hidden) closeGuide();
  });
}

async function init() {
  wireGuideModal();
  // Health + existing queue
  try {
    const { data } = await api("/health");
    state.backend = data.backend || "ready";
  } catch (_) {}
  await ui.loadQueue();
  ui.renderKPIs();
  await studio.initStudio();

  // Top nav tabs (workspace / studio)
  const navLinks = document.querySelectorAll(".top-links a[data-tab]");
  const studioPanel = document.getElementById("studioPanel");
  navLinks.forEach((link) => {
    link.onclick = (e) => {
      const tab = link.dataset.tab;
      e.preventDefault();
      if (tab === "studio") {
        studioPanel.style.display = "block";
        window.scrollTo({ top: 0, behavior: "smooth" });
      } else {
        studioPanel.style.display = "none";
      }
      navLinks.forEach((l) => l.classList.toggle("active", l === link));
    };
  });

  // Role switch
  document.getElementById("roleMaker").onclick = () => { setRole("maker"); ui.renderDetail(); };
  document.getElementById("roleChecker").onclick = () => { setRole("checker"); ui.renderDetail(); };

  // Ingest batch
  document.getElementById("ingestBtn").onclick = async () => {
    const btn = document.getElementById("ingestBtn");
    btn.disabled = true;
    btn.textContent = "Reconciling…";
    try {
      const { data } = await api("/v1/ingest/batch", { method: "POST" });
      ui.renderKPIs(data.total_cases, data.clean_cases, data.exception_cases, data.runtime_seconds, state.backend);
      await ui.loadQueue();
      ui.toast(`Reconciled ${data.total_cases} cases: ${data.clean_cases} clean, ${data.exception_cases} exceptions`, "success");
    } catch (err) {
      ui.toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Reconcile Batch (126 Cases)";
    }
  };

  // Workspace listeners
  document.getElementById("refreshBtn").onclick = () => ui.loadQueue().then(() => ui.toast("Queue refreshed"));
  document.getElementById("queueSearch").oninput = (e) => { state.search = e.target.value; ui.renderQueue(); };

  document.getElementById("sevFilters").querySelectorAll(".chip").forEach((btn) => {
    btn.onclick = () => {
      const sev = btn.dataset.sev;
      const cat = btn.dataset.cat;
      if (sev !== undefined) { state.sevFilter = sev; state.catFilter = ""; }
      if (cat !== undefined) { state.catFilter = cat; state.sevFilter = ""; }
      document.getElementById("sevFilters").querySelectorAll(".chip").forEach((b) => b.classList.toggle("active", b === btn));
      ui.renderQueue();
    };
  });

  // Expose investigate globally for ui.js import
  window.__investigate = ui.investigate;
}

init().catch((err) => {
  ui.toast("Failed to initialize app: " + err.message, "error");
  console.error(err);
});
