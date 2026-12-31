/* Fake Data Studio — custom synthetic Trade & Payment exception cases */

import { state } from "./state.js";
import { api, esc, fmtLabel, describeError } from "./api.js";
import * as ui from "./ui.js";
import * as ux from "./ux.js";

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

/* ------------------------------------------------------------------ */
/* Validation                                                          */
/* ------------------------------------------------------------------ */

const TRADE_FIELDS = ["studioTradeId", "studioUti", "studioInstrument", "studioQuantity", "studioPrice",
  "studioCcy", "studioTradeDate", "studioSettleDate", "studioCounterparty",
  "studioConfPrice", "studioConfQty", "studioConfSettle"];
const PAY_FIELDS = ["studioInstId", "studioAmount", "studioPayCcy", "studioCreditorName",
  "studioCreditorIban", "studioCreditorBic", "studioChargeBearer", "studioValueDate",
  "studioScreening", "studioPurpose"];

function setHint(fieldId, kind, message) {
  const map = {
    studioQuantity: "studioQuantityHint",
    studioPrice: "studioPriceHint",
    studioSettleDate: "studioSettleHint",
    studioAmount: "studioAmountHint",
    studioCreditorIban: "studioIbanHint",
    studioCreditorBic: "studioBicHint",
  };
  const el = document.getElementById(map[fieldId] || `${fieldId}Hint`);
  const input = document.getElementById(fieldId);
  if (el) {
    el.className = `field-hint ${kind || ""}`.trim();
    el.textContent = message || "";
  }
  if (input && input.tagName === "INPUT") {
    input.classList.toggle("invalid", kind === "error");
    input.classList.toggle("valid", kind === "ok");
  }
}

function ibanCheck(raw) {
  const iban = String(raw || "").replace(/\s+/g, "").toUpperCase();
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/.test(iban)) return false;
  const rearranged = iban.slice(4) + iban.slice(0, 4);
  const numeric = rearranged.replace(/[A-Z]/g, (ch) => String(ch.charCodeAt(0) - 55));
  let remainder = "";
  for (let i = 0; i < numeric.length; i += 7) {
    remainder = String((Number(remainder + numeric.slice(i, i + 7)) % 97));
  }
  return Number(remainder) === 1;
}

function bicCheck(raw) {
  return /^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$/.test(String(raw || "").replace(/\s+/g, "").toUpperCase());
}

function isDecimal(v) {
  return /^-?\d+(\.\d+)?$/.test(String(v || "").trim());
}

function validateForm() {
  const errors = [];
  const warnings = [];
  const val = (id) => (document.getElementById(id)?.value || "").trim();
  const ct = caseTypeSelect.value;

  if (ct === "trade") {
    if (val("studioTradeId").length < 2) errors.push({ id: "studioTradeId", msg: "Trade ID is required (min 2 characters)." });
    if (val("studioUti").length < 2) errors.push({ id: "studioUti", msg: "UTI is required (min 2 characters)." });
    const qty = val("studioQuantity");
    if (!qty || !isDecimal(qty)) errors.push({ id: "studioQuantity", msg: "Quantity must be a number (e.g. 1000)." });
    else setHint("studioQuantity", "ok", "Valid number.");
    const price = val("studioPrice");
    if (!price || !isDecimal(price)) errors.push({ id: "studioPrice", msg: "Price must be a decimal number (e.g. 42.50)." });
    else setHint("studioPrice", "ok", "Valid decimal.");
    const td = val("studioTradeDate"), sd = val("studioSettleDate");
    if (!td) errors.push({ id: "studioTradeDate", msg: "Trade date is required." });
    if (!sd) errors.push({ id: "studioSettleDate", msg: "Settlement date is required." });
    if (td && sd && sd < td) warnings.push({ id: "studioSettleDate", msg: "Settlement is before trade date — the date-mismatch rule will flag it (useful for an exception test)." });
    else if (sd && td) setHint("studioSettleDate", "ok", "Settlement date is on/after trade date.");
    const cp = val("studioConfPrice"), cq = val("studioConfQty");
    if (cp && !isDecimal(cp)) errors.push({ id: "studioConfPrice", msg: "Confirmation price must be a decimal number." });
    if (cq && !isDecimal(cq)) errors.push({ id: "studioConfQty", msg: "Confirmation quantity must be a number." });
  } else {
    if (val("studioInstId").length < 2) errors.push({ id: "studioInstId", msg: "Instruction ID is required (min 2 characters)." });
    const amount = val("studioAmount");
    if (!amount || !isDecimal(amount)) errors.push({ id: "studioAmount", msg: "Amount must be an exact decimal (e.g. 12500.00)." });
    else setHint("studioAmount", "ok", "Valid decimal amount.");
    if (!val("studioCreditorName")) errors.push({ id: "studioCreditorName", msg: "Creditor name is required." });
    const iban = val("studioCreditorIban");
    if (iban.length < 8) errors.push({ id: "studioCreditorIban", msg: "Creditor IBAN is required." });
    else if (!ibanCheck(iban)) warnings.push({ id: "studioCreditorIban", msg: "IBAN checksum looks invalid — the account/IBAN rule may flag it (useful for a reject test)." });
    else setHint("studioCreditorIban", "ok", "IBAN checksum valid.");
    const bic = val("studioCreditorBic");
    if (bic && !bicCheck(bic)) warnings.push({ id: "studioCreditorBic", msg: "BIC format looks unusual (expected e.g. ALPHDEFFXXX)." });
    else if (bic) setHint("studioCreditorBic", "ok", "BIC format valid.");
    if (!val("studioValueDate")) errors.push({ id: "studioValueDate", msg: "Value date is required." });
  }

  warnings.forEach((w) => setHint(w.id, "warn", w.msg));
  errors.forEach((e) => setHint(e.id, "error", e.msg));
  renderSummary(errors, warnings);
  return { errors, warnings };
}

function renderSummary(errors, warnings) {
  const box = document.getElementById("studioFormErrors");
  if (!box) return;
  if (!errors.length && !warnings.length) { box.hidden = true; box.innerHTML = ""; return; }
  box.hidden = false;
  box.innerHTML = `
    ${errors.length ? `<div class="fes-errors"><strong>Please fix:</strong><ul>${errors.map((e) => `<li>${esc(e.msg)}</li>`).join("")}</ul></div>` : ""}
    ${warnings.length ? `<div class="fes-warn"><strong>Heads up (still allowed):</strong><ul>${warnings.map((w) => `<li>${esc(w.msg)}</li>`).join("")}</ul></div>` : ""}`;
}

function clearSummary() {
  const box = document.getElementById("studioFormErrors");
  if (box) { box.hidden = true; box.innerHTML = ""; }
}

/* ------------------------------------------------------------------ */
/* Init                                                                */
/* ------------------------------------------------------------------ */

export async function initStudio() {
  loadCustomList();
  loadPresets();

  caseTypeSelect.onchange = () => { loadPresets(); toggleFieldGroups(); };
  scenarioSelect.onchange = () => renderScenarioNote();
  toggleFieldGroups();

  [...TRADE_FIELDS, ...PAY_FIELDS].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener("input", () => validateForm());
    el.addEventListener("change", () => validateForm());
    el.addEventListener("blur", () => validateForm());
  });

  const search = document.getElementById("customSearch");
  if (search) search.addEventListener("input", (e) => { state.customSearch = e.target.value; renderCustomList(); });
  document.getElementById("customFilters")?.querySelectorAll(".chip").forEach((btn) => {
    btn.onclick = () => {
      state.customTypeFilter = btn.dataset.cfilter;
      document.getElementById("customFilters").querySelectorAll(".chip").forEach((b) => b.classList.toggle("active", b === btn));
      renderCustomList();
    };
  });

  document.getElementById("genCorpusBtn").onclick = generateCorpus;
  document.getElementById("refreshCustomBtn").onclick = loadCustomList;
  document.querySelectorAll(".js-new-case").forEach((b) => { b.onclick = openCreateForm; });
  document.getElementById("studioCancelBtn").onclick = cancelEdit;
  document.getElementById("studioCreateBtn").onclick = createCustomCase;
  document.getElementById("studioUpdateBtn").onclick = updateCustomCase;
  document.getElementById("studioDeleteBtn").onclick = deleteCustomCase;
  document.getElementById("studioEditBtn").onclick = () => editCreatedCase();
  document.getElementById("studioInvestigateBtn").onclick = investigateCreatedCase;
}

async function generateCorpus() {
  if (state.role !== "maker") { toast("Switch to Maker role to regenerate the seeded corpus.", "error"); return; }
  const seed = parseInt(document.getElementById("studioSeed").value || "42", 10);
  const ok = await ux.confirmDialog({
    title: "Regenerate the 126-case benchmark corpus?",
    message: `This deterministically rebuilds the frozen benchmark corpus with seed ${seed}.`,
    details: `<ul class="confirm-list">
      <li>Overwrites <code>data/generated/cases.json</code> plus labels and manifest, then reloads the engines.</li>
      <li>Benchmark counts stay fixed at <strong>126 total · 96 exceptions · 30 clean</strong> for seed 42.</li>
      <li>Your custom cases and investigation history in the local database are <strong>not deleted</strong>.</li>
    </ul>`,
    confirmText: "Overwrite & regenerate",
    danger: true,
  });
  if (!ok) return;
  try {
    const btn = document.getElementById("genCorpusBtn");
    btn.disabled = true;
    btn.textContent = "Generating…";
    await api("/v1/dataset/generate", { method: "POST", body: JSON.stringify({ seed }) });
    await loadInitialFromStudio();
    toast("Seeded corpus regenerated (deterministic, seed " + seed + ")", "success");
  } catch (err) {
    toast(describeError(err).message, "error");
  } finally {
    const btn = document.getElementById("genCorpusBtn");
    btn.disabled = false;
    btn.textContent = "Generate Seeded Corpus";
  }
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
    toast("Failed to load scenario presets: " + describeError(err).message, "error");
  }
}

function renderScenarioNote() {
  const p = presets.find((x) => x.id === scenarioSelect.value);
  if (!p) { scenarioNote.textContent = ""; return; }
  const bits = [];
  if (p.code) bits.push(`code: ${p.code}`);
  if (p.root_cause) bits.push(`root cause: ${p.root_cause}`);
  if (p.repairs && p.repairs.length) bits.push(`repair: ${p.repairs.join(", ")}`);
  scenarioNote.textContent = bits.join(" · ") + (p.is_clean ? " · clean control (investigate → conflict)" : "");
}

function toggleFieldGroups() {
  const ct = caseTypeSelect.value;
  tradeFields.style.display = ct === "trade" ? "grid" : "none";
  payFields.style.display = ct === "payment" ? "grid" : "none";
}

/* Ensure a select can show a value loaded from an older/custom record. */
function ensureOption(selectId, value) {
  const sel = document.getElementById(selectId);
  if (!sel || !value) return;
  if (!Array.from(sel.options).some((o) => o.value === value)) {
    const opt = document.createElement("option");
    opt.value = value; opt.textContent = value;
    sel.appendChild(opt);
  }
  sel.value = value;
}

/* ------------------------------------------------------------------ */
/* Custom list                                                         */
/* ------------------------------------------------------------------ */

function filteredCustomCases() {
  const q = (state.customSearch || "").trim().toLowerCase();
  return (state.customCases || []).filter((c) => {
    const type = c.spec?.case_type || "trade";
    if (state.customTypeFilter && state.customTypeFilter !== "ALL" && type !== state.customTypeFilter) return false;
    if (q) {
      const code = c.label?.expected_exception_codes?.[0] || "";
      const hay = `${c.case_id} ${c.spec?.scenario || ""} ${type} ${code} ${c.spec?.label || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderCustomList() {
  const list = document.getElementById("customList");
  if (!list) return;
  const data = filteredCustomCases();
  list.setAttribute("aria-busy", "false");
  if (!state.customCases.length) {
    list.innerHTML = `<div class="muted" style="padding:14px 4px;text-align:center">No custom cases yet. Create one below.</div>`;
    return;
  }
  if (!data.length) {
    list.innerHTML = `<div class="muted" style="padding:14px 4px;text-align:center">No custom cases match your search or filter.</div>`;
    return;
  }
  list.innerHTML = data.map((c) => `
    <button type="button" class="exc-item" data-case-id="${esc(c.case_id)}" aria-label="Edit custom case ${esc(c.case_id)}">
      <span class="exc-top">
        <span class="exc-id">${esc(c.case_id)}</span>
        <span class="xs mono">${esc(c.spec?.case_type || "—")}</span>
      </span>
      <span class="exc-meta">
        <span class="mono">${esc(c.spec?.scenario || "—")}</span>
        <span class="pill ${esc(c.label?.expected_exception_codes?.[0] || "LOW")}">${esc(fmtLabel(c.label?.expected_exception_codes?.[0] || "clean"))}</span>
        <span class="pill custom">CUSTOM</span>
      </span>
    </button>
  `).join("");
  list.querySelectorAll(".exc-item").forEach((el) => {
    el.onclick = () => loadCustomForEdit(el.dataset.caseId);
  });
}

async function loadCustomList() {
  const list = document.getElementById("customList");
  if (list) list.setAttribute("aria-busy", "true");
  try {
    const { data } = await api("/v1/custom-cases");
    state.customCases = data;
    renderCustomList();
  } catch (err) {
    if (list) {
      list.setAttribute("aria-busy", "false");
      list.innerHTML = ux.errorNoticeHtml(err, { retryKey: "custom-list", compact: true });
      const rb = list.querySelector("[data-notice-retry]");
      if (rb) rb.addEventListener("click", () => loadCustomList());
    }
    toast("Failed to load custom cases: " + describeError(err).message, "error");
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
    ensureOption("studioCcy", spec.currency || "EUR");
    document.getElementById("studioTradeDate").value = spec.trade_date || "2026-10-05";
    document.getElementById("studioSettleDate").value = spec.settlement_date || "2026-10-07";
    document.getElementById("studioCounterparty").value = spec.counterparty_id || "CP-ALPHA";
    document.getElementById("studioConfPrice").value = spec.confirmation_price || "";
    document.getElementById("studioConfQty").value = spec.confirmation_quantity || "";
    document.getElementById("studioConfSettle").value = spec.confirmation_settlement_date || "";

    // Payment fields
    document.getElementById("studioInstId").value = spec.instruction_id || "PI-CUSTOM-001";
    document.getElementById("studioAmount").value = spec.amount || "12500.00";
    ensureOption("studioPayCcy", spec.pay_currency || "EUR");
    document.getElementById("studioCreditorName").value = spec.creditor_name || "Alpha Capital Markets GmbH";
    document.getElementById("studioCreditorIban").value = spec.creditor_iban || "DE89500105175407324931";
    document.getElementById("studioCreditorBic").value = spec.creditor_bic || "ALPHDEFFXXX";
    document.getElementById("studioChargeBearer").value = spec.charge_bearer || "SHAR";
    document.getElementById("studioValueDate").value = spec.value_date || "2026-10-07";
    document.getElementById("studioScreening").value = spec.screening_status || "CLEAR";
    ensureOption("studioPurpose", spec.purpose_code || "TRAD");
    clearSummary();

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
    toast("Failed to load custom case: " + describeError(err).message, "error");
  }
}

function openCreateForm() {
  state.editingCaseId = null;
  studioForm.reset();
  caseTypeSelect.value = "trade";
  toggleFieldGroups();
  clearSummary();
  loadPresets();
  studioDetail.style.display = "none";
  createdPanel.style.display = "none";
  studioFormPanel.style.display = "block";
  document.getElementById("studioFormTitle").textContent = "Create Custom Case";
  document.getElementById("studioCreateBtn").style.display = "inline-flex";
  document.getElementById("studioUpdateBtn").style.display = "none";
  document.getElementById("studioDeleteBtn").style.display = "none";
  document.getElementById("studioCancelBtn").style.display = "inline-flex";
  window.scrollTo({ top: studioFormPanel.offsetTop - 12, behavior: "smooth" });
}

function cancelEdit() {
  state.editingCaseId = null;
  studioForm.reset();
  clearSummary();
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
  const { errors } = validateForm();
  if (errors.length) {
    toast("Please fix the highlighted fields before creating the case.", "error");
    document.getElementById(errors[0].id)?.focus();
    return;
  }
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
    const d = describeError(err);
    toast(d.message, "error");
    if (d.fieldErrors?.length) {
      const map = {
        quantity: "studioQuantity", price: "studioPrice", amount: "studioAmount",
        trade_date: "studioTradeDate", settlement_date: "studioSettleDate", value_date: "studioValueDate",
        creditor_iban: "studioCreditorIban", creditor_bic: "studioCreditorBic",
        trade_id: "studioTradeId", uti: "studioUti", instruction_id: "studioInstId",
      };
      d.fieldErrors.forEach((fe) => { const id = map[fe.field]; if (id) setHint(id, "error", fe.message); });
    }
  } finally {
    document.getElementById("studioCreateBtn").disabled = false;
    document.getElementById("studioCreateBtn").textContent = "Create Custom Case";
  }
}

async function updateCustomCase() {
  if (state.role !== "maker") { toast("Switch to Maker role to edit custom cases.", "error"); return; }
  const { errors } = validateForm();
  if (errors.length) {
    toast("Please fix the highlighted fields before saving.", "error");
    document.getElementById(errors[0].id)?.focus();
    return;
  }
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
    toast(describeError(err).message, "error");
  } finally {
    document.getElementById("studioUpdateBtn").disabled = false;
    document.getElementById("studioUpdateBtn").textContent = "Update Custom Case";
  }
}

async function deleteCustomCase() {
  if (state.role !== "maker") { toast("Switch to Maker role to delete custom cases.", "error"); return; }
  const caseId = document.getElementById("studioCaseId").value;
  const ok = await ux.confirmDialog({
    title: `Delete ${caseId}?`,
    message: "This permanently removes this custom case and its generated wire messages from this laptop.",
    details: `<ul class="confirm-list">
      <li>The custom database record and generated artifacts are deleted.</li>
      <li>The frozen 126-case benchmark corpus is <strong>not</strong> affected.</li>
      <li>Cases already investigated may be blocked from deletion by the server.</li>
    </ul>`,
    confirmText: "Delete custom case",
    danger: true,
  });
  if (!ok) return;
  try {
    await api(`/v1/custom-cases/${encodeURIComponent(caseId)}`, { method: "DELETE" });
    cancelEdit();
    await loadCustomList();
    toast("Custom case deleted", "success");
  } catch (err) {
    toast(describeError(err).message, "error");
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
  const caseId = state.createdCase.case_id;
  try {
    const res = await api(`/v1/cases/${encodeURIComponent(caseId)}/investigate`, { method: "POST" });
    state.selectedCase = res.data;
    state.etag = res.etag;
    const evRes = await api(`/v1/cases/${encodeURIComponent(caseId)}/events`);
    state.events = evRes.data;
    createdPanel.style.display = "none";
    studioDetail.style.display = "block";
    studioFormPanel.style.display = "none";
    ux.goTab("workspace");
    await ui.loadQueue();
    ui.renderDetail();
    toast(`Investigated ${caseId} → ${fmtLabel(res.data.state)}`, "success");
  } catch (err) {
    toast(describeError(err).message, "error");
  }
}

export async function loadInitialFromStudio() {
  const { data } = await api("/v1/exceptions");
  state.exceptions = data;
  ui.renderKPIs();
  ui.renderQueue();
}
