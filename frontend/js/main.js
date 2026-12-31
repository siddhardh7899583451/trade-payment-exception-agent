/* Main entry — wire modules and start the app */

import { state, setRole } from "./state.js";
import { api } from "./api.js";
import * as ui from "./ui.js";
import * as studio from "./studio.js";
import * as ux from "./ux.js";

window.appState = state;

const BATCH_LABEL = "⚡ Reconcile 126 Cases";
let guideController = null;

function wireGuideModal() {
  const guideModal = document.getElementById("guideModal");
  if (!guideModal) return;
  guideController = ux.wireModal({
    backdrop: guideModal,
    openButton: "guideBtn",
    closeButton: "guideCloseBtn",
  });
  const resetBtn = document.getElementById("resetOnboardingBtn");
  if (resetBtn) resetBtn.onclick = () => { ux.resetOnboarding(); ui.toast("Checklist reset", "success"); };
  const emptyGuide = document.getElementById("emptyGuideBtn");
  if (emptyGuide) emptyGuide.onclick = () => guideController?.open();
}

function applyTab(tab) {
  const studioPanel = document.getElementById("studioPanel");
  const primaryWorkspace = document.querySelector("main.shell > .workspace");
  const kpiGrid = document.getElementById("kpiGrid");
  if (!studioPanel) return;
  const inStudio = tab === "studio";
  studioPanel.style.display = inStudio ? "block" : "none";
  if (primaryWorkspace) primaryWorkspace.style.display = inStudio ? "none" : "";
  if (kpiGrid) kpiGrid.style.display = inStudio ? "none" : "";
  if (inStudio) window.scrollTo({ top: 0, behavior: "smooth" });
}

async function runBatch() {
  const btn = document.getElementById("ingestBtn");
  if (btn) { btn.disabled = true; btn.textContent = "Reconciling…"; }
  try {
    const { data } = await api("/v1/ingest/batch", { method: "POST" });
    ui.renderKPIs(data.total_cases, data.clean_cases, data.exception_cases, data.runtime_seconds, state.backend);
    await ui.loadQueue();
    state.batchLoaded = true;
    ux.completeOnboarding("reconcile");
    ui.toast(`Reconciled ${data.total_cases} cases: ${data.clean_cases} clean, ${data.exception_cases} exceptions`, "success");
    return data;
  } catch (err) {
    ui.toast(err.userMessage || err.message, "error");
    throw err;
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = BATCH_LABEL; }
  }
}

async function openTopCritical() {
  // Prefer a critical exception already in the queue; otherwise run the batch.
  let critical = state.exceptions.find((e) => e.severity === "CRITICAL");
  if (!critical) {
    await runBatch().catch(() => null);
    critical = state.exceptions.find((e) => e.severity === "CRITICAL")
      || state.exceptions.find((e) => e.severity === "HIGH");
  }
  if (critical) {
    ux.goTab("workspace");
    await ui.investigate(critical.case_id);
  } else {
    ui.toast("No critical or high-severity exception was found in this batch.", "info");
  }
}

async function handleDeepLink() {
  const scenario = new URLSearchParams(window.location.search).get("scenario");
  if (!scenario) return;
  // Let initial queue/studio loading settle.
  await new Promise((r) => setTimeout(r, 300));
  if (scenario === "reconcile") {
    ux.goTab("workspace");
    runBatch().catch(() => {});
  } else if (scenario === "high-severity" || scenario === "critical") {
    ux.goTab("workspace");
    openTopCritical().catch(() => {});
  }
}

async function init() {
  // --- v2 experience layer ---
  ux.initTheme();
  ux.initOnboarding({
    steps: [
      { id: "reconcile", label: "Reconcile the 126-case batch" },
      { id: "investigate", label: "Open an exception and inspect the proposed fix" },
      { id: "decide", label: "Switch to Checker and approve / reject" },
    ],
  });
  ux.initTabs({ defaultTab: "workspace", onChange: applyTab });
  ux.initArrowNavigation();
  wireGuideModal();

  // Health + existing queue (health is non-critical; stay quiet if unavailable)
  try {
    const { data } = await api("/health");
    state.backend = data.backend || "ready";
  } catch (_) { /* the queue call surfaces the connection error */ }
  await ui.loadQueue();
  ui.renderKPIs();
  await studio.initStudio();

  // Role switch
  document.getElementById("roleMaker").onclick = () => { setRole("maker"); ui.renderDetail(); };
  document.getElementById("roleChecker").onclick = () => { setRole("checker"); ui.renderDetail(); };

  // Ingest batch (top bar + empty-state CTA share one action)
  document.getElementById("ingestBtn").onclick = () => runBatch().catch(() => {});
  const emptyReconcile = document.getElementById("emptyReconcileBtn");
  if (emptyReconcile) emptyReconcile.onclick = () => runBatch().catch(() => {});

  // Workspace listeners
  document.getElementById("refreshBtn").onclick = () =>
    ui.loadQueue().then(() => ui.toast("Queue refreshed")).catch(() => {});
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

  // Expose investigate globally for any inline handlers / debugging.
  window.__investigate = ui.investigate;

  handleDeepLink();
}

init().catch((err) => {
  ui.toast("Failed to initialize app: " + err.message, "error");
  console.error(err);
});
