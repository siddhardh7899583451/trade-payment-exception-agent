/* Fake Data Studio — custom synthetic Trade & Payment exception cases */

import { state } from "./state.js";
import { api, esc, fmtLabel } from "./api.js";
import * as ui from "./ui.js";

const toast = (...args) => ui.toast(...args);

const caseTypeSelect = document.getElementById("studioCaseType");
const scenarioSelect = document.getElementById("studioScenario");
const scenarioNote = document.getElementById("studioScenarioNote");
const studioForm = document.getElementById("studioFormEl");
const studioDetail = document.getElementById("studioDetail");
const studioFormPanel = document.getElementById("studioForm");
const createdPanel = document.getElementById("studioCreated");
const createdMeta = document.getElementById("studioCreatedMeta");
const createdMsgs = document.getElementById("studioCreatedMsgs");

const tradeFields = document.getElementById("studioTradeFields");
const payFields = document.getElementById("studioPayFields");

let presets = [];

export async function initStudio() {
  loadCustomList();
  loadPresets();

  caseTypeSelect.onchange = () => {
    loadPresets();
    toggleFieldGroups();
  };
  scenarioSelect.onchange = () => renderScenarioNote();
  toggleFieldGroups();

  document.getElementById("genCorpusBtn").onclick = async () => {
    if (state.role !== "maker") { toast("Switch to Maker role to regenerate the seeded corpus.", "error"); return; }
    const seed = parseInt(document.getElementById("studioSeed").value || "42", 10);
    if (!confirm(`Regenerate the seeded 126-case benchmark corpus with seed ${seed}? This overwrites data/generated (cases/labels/manifest) and reloads in-memory registries. Benchmark counts (126/96/30) are preserved.`)) return;
    try {
      const btn = document.getElementById("genCorpusBtn");
      btn.disabled = true;
      btn.textContent = "Generating…";
      await api("/v1/dataset/generate", { method: "POST", body: JSON.stringify({ seed }) });
      await loadInitialFromStudio();
      toast("Seeded corpus regenerated (deterministic, seed " + seed + ")", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate Seeded Corpus";
    }
  };

  document.getElementById("refreshCustomBtn").onclick = loadCustomList;
  document.getElementById("studioCancelBtn").onclick = cancelEdit;
  document.getElementById("studioCreateBtn").onclick = createCustomCase;
  document.getElementById("studioUpdateBtn").onclick = updateCustomCase;
  document.getElementById("studioDeleteBtn").onclick = deleteCustomCase;
  document.getElementById("studioEditBtn").onclick = () => editCreatedCase();
  document.getElementById("studioInvestigateBtn").onclick = investigateCreatedCase;
}

async function loadPresets() {
  try {
    const { data } = await api("/v1/reference-data");
    presets = data.presets;
    const ct = caseTypeSelect.value;
    const filtered = presets.filter((p) => p.case_type === ct);
    scenarioSelect.innerHTML = filtered.map((p) => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join("");
    scenarioSelect.value = filtered.length ? filtered[0].id : "";
    renderScenarioNote();
  } catch (err) {
    toast("Failed to load scenario presets: " + err.message, "error");
  }
}

function renderScenarioNote() {
  const p = presets.find((x) => x.id === scenarioSelect.value);
  if (!p) { scenarioNote.textContent = ""; return; }
  const bits = [];
  if (p.code) bits.push(`code: ${esc(p.code)}`);
  if (p.root_cause) bits.push(`root cause: ${esc(p.root_cause)}`);
  if (p.repairs && p.repairs.length) bits.push(`repair: ${esc(p.repairs.join(", "))}`);
  scenarioNote.textContent = bits.join(" · ") + (p.is_clean ? " · clean control (investigate → 409)" : "");
}

function toggleFieldGroups() {
  const ct = caseTypeSelect.value;
  tradeFields.style.display = ct === "trade" ? "grid" : "none";
  payFields.style.display = ct === "payment" ? "grid" : "none";
}

async function loadCustomList() {
  try {
    const { data } = await api("/v1/custom-cases");
    state.customCases = data;
    const list = document.getElementById("customList");
    if (!data.length) {
      list.innerHTML = `<div class="muted" style="padding:14px 4px;text-align:center">No custom cases yet. Create one below.</div>`;
      return;
    }
    list.innerHTML = data.map((c) => `
      <div class="exc-item" data-case-id="${esc(c.case_id)}">
        <div class="exc-top">
          <span class="exc-id">${esc(c.case_id)}</span>
          <span class="xs mono">${esc(c.spec?.case_type || "—")}</span>
        </div>
        <div class="exc-meta">
          <span class="mono">${esc(c.spec?.scenario || "—")}</span>
          <span class="pill ${esc(c.label?.expected_exception_codes?.[0] || "—")}">${esc(fmtLabel(c.label?.expected_exception_codes?.[0] || "—"))}</span>
          <span class="pill custom">CUSTOM</span>
        </div>
      </div>
    `).join("");
    list.querySelectorAll(".exc-item").forEach((el) => {
      el.onclick = () => loadCustomForEdit(el.dataset.caseId);
    });
  } catch (err) {
    toast("Failed to load custom cases: " + err.message, "error");
  }
}

async function loadCustomForEdit(caseId) {
  try {
    const { data } = await api(`/v1/custom-cases/${encodeURIComponent(caseId)}`);
    state.editingCaseId = caseId;
    const spec = data.spec || {};
    document.getElementById("studioCaseId").value = data.case_id;
    caseTypeSelect.value = spec.case_type || "trade";
    toggleFieldGroups();
    await loadPresets();
    scenarioSelect.value = spec.scenario || "clean-trade";
    renderScenarioNote();
    document.getElementById("studioLabel").value = spec.label || "";

    // Trade fields
    document.getElementById("studioTradeId").value = spec.trade_id || "T-CUSTOM-001";
    document.getElementById("studioUti").value = spec.uti || "UTI-CUSTOM-001";
    document.getElementById("studioInstrument").value = spec.instrument || "DE0007164600";
    document.getElementById("studioSide").value = spec.side || "BUY";
    document.getElementById("studioQuantity").value = spec.quantity || "1000";
    document.getElementById("studioPrice").value = spec.price || "42.50";
    document.getElementById("studioCcy").value = spec.currency || "EUR";
    document.getElementById("studioTradeDate").value = spec.trade_date || "2026-10-05";
    document.getElementById("studioSettleDate").value = spec.settlement_date || "2026-10-07";
    document.getElementById("studioCounterparty").value = spec.counterparty_id || "CP-ALPHA";
    document.getElementById("studioConfPrice").value = spec.confirmation_price || "";
    document.getElementById("studioConfQty").value = spec.confirmation_quantity || "";
    document.getElementById("studioConfSettle").value = spec.confirmation_settlement_date || "";

    // Payment fields
    document.getElementById("studioInstId").value = spec.instruction_id || "PI-CUSTOM-001";
    document.getElementById("studioAmount").value = spec.amount || "12500.00";
    document.getElementById("studioPayCcy").value = spec.pay_currency || "EUR";
    document.getElementById("studioCreditorName").value = spec.creditor_name || "Alpha Capital Markets GmbH";
    document.getElementById("studioCreditorIban").value = spec.creditor_iban || "DE89500105175407324931";
    document.getElementById("studioCreditorBic").value = spec.creditor_bic || "ALPHDEFFXXX";
    document.getElementById("studioChargeBearer").value = spec.charge_bearer || "SHAR";
    document.getElementById("studioValueDate").value = spec.value_date || "2026-10-07";
    document.getElementById("studioScreening").value = spec.screening_status || "CLEAR";
    document.getElementById("studioPurpose").value = spec.purpose_code || "TRAD";

    studioDetail.style.display = "none";
    studioFormPanel.style.display = "block";
    createdPanel.style.display = "none";
    document.getElementById("studioFormTitle").textContent = "Edit Custom Case";
    document.getElementById("studioCreateBtn").style.display = "none";
    document.getElementById("studioUpdateBtn").style.display = "inline-flex";
    document.getElementById("studioDeleteBtn").style.display = "inline-flex";
    document.getElementById("studioCancelBtn").style.display = "inline-flex";
    window.scrollTo({ top: studioFormPanel.offsetTop, behavior: "smooth" });
  } catch (err) {
    toast("Failed to load custom case: " + err.message, "error");
  }
}

function cancelEdit() {
  state.editingCaseId = null;
  studioForm.reset();
  studioDetail.style.display = "block";
  studioFormPanel.style.display = "none";
  createdPanel.style.display = "none";
  document.getElementById("studioFormTitle").textContent = "Create Custom Case";
  document.getElementById("studioCreateBtn").style.display = "inline-flex";
  document.getElementById("studioUpdateBtn").style.display = "none";
  document.getElementById("studioDeleteBtn").style.display = "none";
  document.getElementById("studioCancelBtn").style.display = "none";
}

function getFormSpec() {
  const ct = caseTypeSelect.value;
  const base = {
    case_type: ct,
    scenario: scenarioSelect.value,
    label: document.getElementById("studioLabel").value,
  };
  if (ct === "trade") {
    return {
      ...base,
      trade_id: document.getElementById("studioTradeId").value,
      uti: document.getElementById("studioUti").value,
      instrument: document.getElementById("studioInstrument").value,
      side: document.getElementById("studioSide").value,
      quantity: document.getElementById("studioQuantity").value,
      price: document.getElementById("studioPrice").value,
      currency: document.getElementById("studioCcy").value,
      trade_date: document.getElementById("studioTradeDate").value,
      settlement_date: document.getElementById("studioSettleDate").value,
      counterparty_id: document.getElementById("studioCounterparty").value,
      confirmation_price: document.getElementById("studioConfPrice").value || undefined,
      confirmation_quantity: document.getElementById("studioConfQty").value || undefined,
      confirmation_settlement_date: document.getElementById("studioConfSettle").value || undefined,
    };
  }
  return {
    ...base,
    instruction_id: document.getElementById("studioInstId").value,
    amount: document.getElementById("studioAmount").value,
    pay_currency: document.getElementById("studioPayCcy").value,
    creditor_name: document.getElementById("studioCreditorName").value,
    creditor_iban: document.getElementById("studioCreditorIban").value,
    creditor_bic: document.getElementById("studioCreditorBic").value,
    charge_bearer: document.getElementById("studioChargeBearer").value,
    value_date: document.getElementById("studioValueDate").value,
    screening_status: document.getElementById("studioScreening").value,
    purpose_code: document.getElementById("studioPurpose").value,
  };
}

async function createCustomCase() {
  if (state.role !== "maker") { toast("Switch to Maker role to create custom cases.", "error"); return; }
  const spec = getFormSpec();
  try {
    const btn = document.getElementById("studioCreateBtn");
    btn.disabled = true;
    btn.textContent = "Creating…";
    const { data } = await api("/v1/custom-cases", { method: "POST", body: JSON.stringify({ spec }) });
    state.createdCase = data;
    showCreated(data);
    await loadCustomList();
    toast(`Custom case ${data.case_id} created (${fmtLabel(data.label?.expected_exception_codes?.[0] || "clean")})`, "success");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    document.getElementById("studioCreateBtn").disabled = false;
    document.getElementById("studioCreateBtn").textContent = "Create Custom Case";
  }
}

async function updateCustomCase() {
  if (state.role !== "maker") { toast("Switch to Maker role to edit custom cases.", "error"); return; }
  const caseId = document.getElementById("studioCaseId").value;
  const spec = getFormSpec();
  try {
    const btn = document.getElementById("studioUpdateBtn");
    btn.disabled = true;
    btn.textContent = "Updating…";
    const { data } = await api(`/v1/custom-cases/${encodeURIComponent(caseId)}`, {
      method: "PUT",
      body: JSON.stringify({ spec }),
    });
    state.createdCase = data;
    showCreated(data);
    await loadCustomList();
    toast(`Custom case ${data.case_id} updated`, "success");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    document.getElementById("studioUpdateBtn").disabled = false;
    document.getElementById("studioUpdateBtn").textContent = "Update Custom Case";
  }
}

async function deleteCustomCase() {
  if (state.role !== "maker") { toast("Switch to Maker role to delete custom cases.", "error"); return; }
  const caseId = document.getElementById("studioCaseId").value;
  if (!confirm(`Delete custom case ${caseId}? This cannot be undone.`)) return;
  try {
    await api(`/v1/custom-cases/${encodeURIComponent(caseId)}`, { method: "DELETE" });
    cancelEdit();
    await loadCustomList();
    toast("Custom case deleted", "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

function showCreated(data) {
  const spec = data.spec || {};
  const label = data.label || {};
  const bundle = data.bundle || {};
  const codes = (label.expected_exception_codes || []).join(", ") || "clean control";
  createdMeta.innerHTML = `
    <strong>${esc(data.case_id)}</strong> — ${esc(fmtLabel(spec.case_type))} · ${esc(fmtLabel(codes))}
    <span class="xs mono">• ${esc(data.created_at || "")}</span>
    <div class="xs" style="margin-top:4px">${esc(label.notes || "")}</div>
  `;
  const msgs = bundle.raw_messages || [];
  createdMsgs.innerHTML = `
    <h3 style="margin:8px 0 4px">Generated wire messages (${msgs.length})</h3>
    <div class="doc-grid">
      ${msgs.map((m) => `
        <div class="studio-msg">
          <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <div><strong class="mono">${esc(m.filename)}</strong><div class="xs mono">${esc(fmtLabel(m.msg_type))}</div></div>
            <span class="pill mono">${esc((m.content || "").slice(0, 24))}${m.content ? "…" : "—"}</span>
          </div>
        </div>
      `).join("")}
    </div>
  `;
  createdPanel.style.display = "block";
  window.scrollTo({ top: createdPanel.offsetTop, behavior: "smooth" });
}

function editCreatedCase() {
  if (!state.createdCase) return;
  loadCustomForEdit(state.createdCase.case_id);
}

async function investigateCreatedCase() {
  if (!state.createdCase) return;
  try {
    const res = await api(`/v1/cases/${encodeURIComponent(state.createdCase.case_id)}/investigate`, { method: "POST" });
    state.selectedCase = res.data;
    state.etag = res.etag;
    const evRes = await api(`/v1/cases/${encodeURIComponent(state.createdCase.case_id)}/events`);
    state.events = evRes.data;
    createdPanel.style.display = "none";
    studioDetail.style.display = "block";
    studioFormPanel.style.display = "none";
    await import("./ui.js").then((m) => { m.renderDetail(); m.renderQueue(); });
    toast(`Investigated ${state.createdCase.case_id} → ${res.data.state}`, "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

export async function loadInitialFromStudio() {
  const { data } = await api("/v1/exceptions");
  state.exceptions = data;
  ui.renderKPIs();
  ui.renderQueue();
}
