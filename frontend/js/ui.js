/* UI rendering — workspace (queue, case detail) */

import { state, setRole } from "./state.js";
import { api, esc, fmtLabel, fmtEur, shortHash, fetchRepairDiff, fetchAuditVerify, fetchAnalytics, fetchFindings } from "./api.js";

let toastTimer = null;
export function toast(msg, type = "info") {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.className = `show ${type}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = ""; }, 3600);
}

export function renderKPIs(total, clean, exc, runtime, backend) {
  const el = document.getElementById("kpiTotal"); if (el) el.textContent = total === undefined ? "—" : total;
  const el2 = document.getElementById("kpiClean"); if (el2) el2.textContent = clean === undefined ? "—" : clean;
  const el3 = document.getElementById("kpiExc"); if (el3) el3.textContent = exc === undefined ? "—" : exc;
  const el4 = document.getElementById("kpiTime"); if (el4) el4.textContent = runtime === undefined ? "—" : `${runtime}s`;
  const el5 = document.getElementById("kpiBackend"); if (el5) el5.textContent = backend ?? "ready";
}

export function renderQueue() {
  const list = document.getElementById("queueList");
  if (!list) return;
  const q = state.search.trim().toLowerCase();
  const filtered = state.exceptions.filter((e) => {
    if (state.sevFilter && e.severity !== state.sevFilter) return false;
    if (state.catFilter && e.category !== state.catFilter) return false;
    if (q && !`${e.case_id} ${e.code} ${e.category || ""}`.toLowerCase().includes(q)) return false;
    return true;
  });
  if (!filtered.length) {
    list.innerHTML = `<div class="muted" style="padding:14px 4px;text-align:center">${state.exceptions.length ? "No exceptions match your search." : "No exceptions loaded yet. Click <strong>Reconcile Batch</strong>."}</div>`;
    return;
  }
  list.innerHTML = filtered.map((e) => `
    <div class="exc-item ${state.selectedCase?.case_id === e.case_id ? "active" : ""}" data-case-id="${esc(e.case_id)}">
      <div class="exc-top">
        <span class="exc-id">${esc(e.case_id)}</span>
        <span class="pill ${esc(e.severity)}">${esc(e.severity)} · ${esc(e.priority_score)}</span>
      </div>
      <div class="exc-meta">
        <span class="mono">${esc(e.code)}</span>
        <strong>${esc(fmtEur(e.eur_equivalent))}</strong>
        ${e.is_custom ? `<span class="pill custom">CUSTOM</span>` : ""}
      </div>
    </div>
  `).join("");
  list.querySelectorAll(".exc-item").forEach((el) => {
    el.onclick = () => investigate(el.dataset.caseId);
  });
}

export async function loadQueue() {
  try {
    const qs = [];
    if (state.sevFilter) qs.push(`severity=${encodeURIComponent(state.sevFilter)}`);
    if (state.catFilter) qs.push(`category=${encodeURIComponent(state.catFilter)}`);
    const qsStr = qs.length ? `?${qs.join("&")}` : "";
    const { data } = await api(`/v1/exceptions${qsStr}`);
    state.exceptions = data;
    renderQueue();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function investigate(caseId) {
  try {
    const res = await api(`/v1/cases/${encodeURIComponent(caseId)}/investigate`, { method: "POST" });
    state.selectedCase = res.data;
    state.etag = res.etag;
    const evRes = await api(`/v1/cases/${encodeURIComponent(caseId)}/events`);
    state.events = evRes.data;
    state.repairDiff = null;
    state.auditVerify = null;
    try {
      const rd = await fetchRepairDiff(caseId);
      state.repairDiff = rd.data;
    } catch (_) {
      state.repairDiff = null;
    }
    try {
      const av = await fetchAuditVerify(caseId);
      state.auditVerify = av.data;
    } catch (_) {
      state.auditVerify = null;
    }
    try {
      const an = await fetchAnalytics();
      state.analytics = an.data;
    } catch (_) {
      state.analytics = null;
    }
    try {
      const fn = await fetchFindings({ ...state.findingsFilters, case_id: caseId });
      state.findings = fn.data?.findings || [];
    } catch (_) {
      state.findings = [];
    }
    renderQueue();
    renderDetail();
    toast(`Investigated ${caseId} (${res.data.state})`, "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

export async function decide(outcome) {
  if (!state.selectedCase) return;
  if (state.role !== "checker") {
    toast("Switch to Checker role to record a decision.", "error");
    return;
  }
  const note = (document.getElementById("decisionNote")?.value || "").trim() || `Console ${outcome} action`;
  const editedDraft = outcome === "edit" ? (document.getElementById("editedDraft")?.value || null) : null;
  try {
    const res = await api(`/v1/cases/${encodeURIComponent(state.selectedCase.case_id)}/decision`, {
      method: "POST",
      headers: { "If-Match": state.etag },
      body: JSON.stringify({ outcome, note, edited_draft: editedDraft }),
    });
    state.selectedCase = res.data;
    state.etag = res.etag;
    const evRes = await api(`/v1/cases/${encodeURIComponent(state.selectedCase.case_id)}/events`);
    state.events = evRes.data;
    renderDetail();
    toast(`Decision saved: ${res.data.state} (ETag ${state.etag})`, "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

export function renderKV(obj) {
  if (!obj || typeof obj !== "object") return `<div class="muted">—</div>`;
  const entries = Object.entries(obj).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return `<div class="muted">—</div>`;
  return `<div class="kv">${entries.map(([k, v]) => `
    <div class="kv-row">
      <span class="kv-k">${esc(k.replace(/_/g, " "))}</span>
      <span class="kv-v">${esc(typeof v === "object" ? JSON.stringify(v) : v)}</span>
    </div>`).join("")}</div>`;
}

export function renderInvestigationTab(c) {
  return `
    <div class="info-grid">
      <div class="info-card">
        <h3>Root Cause Analysis</h3>
        ${renderKV(c.root_cause)}
      </div>
      <div class="info-card">
        <h3>Proposed Repair</h3>
        ${renderKV(c.repair)}
      </div>
      <div class="info-card">
        <h3>Validation Result</h3>
        ${renderKV(c.validation ? { valid: c.validation.valid, schema_ok: c.validation.schema_ok, errors: (c.validation.errors || []).join("; ") || "None" } : null)}
      </div>
      <div class="info-card">
        <h3>Mock Execution Receipt</h3>
        ${renderKV(c.execution)}
        ${renderExecutionLabel(c.execution)}
      </div>
    </div>
    <div style="margin-top:14px">
      <button class="btn secondary sm" id="toggleRawBtn">${state.showRaw ? "Hide raw JSON" : "Show raw JSON"}</button>
      ${state.showRaw ? `<pre>${esc(JSON.stringify({ root_cause: c.root_cause, repair: c.repair, validation: c.validation, execution: c.execution }, null, 2))}</pre>` : ""}
    </div>
    ${renderRepairDiff(state.repairDiff)}
    <div style="margin-top:10px">${renderAuditStatus(state.auditVerify)}</div>
  `;
}

export function renderDraftTab(c) {
  if (!c.draft) return `<div class="empty" style="padding:28px"><div class="muted">No draft message was generated for this case.</div></div>`;
  const fullText = `Subject: ${c.draft.subject}\n\n${c.draft.body}`;
  return `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px">
      <h3 style="margin:0">Draft Message</h3>
      <button class="btn secondary sm" id="copyDraftBtn">Copy draft</button>
    </div>
    <div class="info-card">
      <div class="xs">Subject</div>
      <div style="font-weight:700;margin:2px 0 10px;color:#fff">${esc(c.draft.subject)}</div>
      <div class="xs">Body</div>
      <pre style="margin-top:4px">${esc(c.draft.body)}</pre>
    </div>
    ${c.state === "AWAITING_HUMAN" ? `
      <div class="decision-box">
        <label class="field-label" for="editedDraft">Optional edited draft (for “Edit &amp; Approve”)</label>
        <textarea id="editedDraft" style="min-height:110px">${esc(fullText)}</textarea>
        <div class="decision-actions">
          <button class="btn approve" id="btnEditApprove" ${state.role !== "checker" ? "disabled" : ""}>Edit &amp; Approve</button>
        </div>
      </div>` : ""}
  `;
}

export function renderXmlTab(c) {
  const xml = c.validation?.artifact_xml;
  if (!xml) return `<div class="empty" style="padding:28px"><div class="muted">No XSD-validated XML artifact for this case.</div></div>`;
  return `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap">
      <h3 style="margin:0">Generated XSD-Validated XML Artifact</h3>
      <div style="display:flex;gap:8px">
        <button class="btn secondary sm" id="copyXmlBtn">Copy XML</button>
        <button class="btn secondary sm" id="dlXmlBtn">Download XML</button>
      </div>
    </div>
    <pre>${esc(xml)}</pre>
  `;
}

export function renderExecutionLabel(exec) {
  if (!exec) return ``;
  const simulated = exec.status === "APPLIED_MOCK" || exec.status === "SANDBOX_SIMULATED";
  return `
    <div style="margin-top:6px">
      <span class="pill mono">${esc(exec.status)}</span>
      ${simulated ? `<span class="pill sim">SIMULATED — mock/sandbox only, no live rail</span>` : ""}
    </div>`;
}

export function renderRepairDiff(diff) {
  if (!diff) return `<div class="muted" style="margin-top:14px">No repair proposal bound to this case.</div>`;
  const rows = (diff.changes || []).map((r) => `
    <tr>
      <td>${esc(r.field)}</td>
      <td>${esc(r.original ?? "—")}</td>
      <td>${esc(r.proposed ?? "—")}</td>
      <td class="mono">${esc(r.source_ref ?? "—")}</td>
      <td>${esc(r.reason ?? "—")}</td>
    </tr>`).join("");
  return `
    <div style="margin-top:14px">
      <strong>Before / After Repair Diff</strong>
      <span class="pill mono hash-badge" title="${esc(diff.proposal_hash ?? "")}">proposal_hash ${shortHash(diff.proposal_hash)}</span>
      <span class="xs mono">template: ${esc(diff.template_id ?? "")} · version: ${esc(diff.version ?? "")}</span>
      <table class="diff-table">
        <thead><tr><th>Field</th><th>Original</th><th>Proposed</th><th>Evidence Ref</th><th>Reason</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

export function renderAuditStatus(verify) {
  const verified = verify && verify.valid === true;
  return `
    <span class="pill ${verified ? "ok" : "warn"}${verify ? "" : " muted"}">${verified ? "Audit Chain: Verified" : verify ? "Audit Chain: Broken" : "Audit Chain: Unavailable"}</span>
    ${verify ? ` <span class="xs mono">${esc(verify.checked)} event(s) checked</span>` : ""}`;
}

export function renderAuditTab() {
  const events = state.events || [];
  return `
    <h3 style="margin-bottom:12px">Append-Only Case Events (${events.length})</h3>
    <div class="timeline">
      ${events.map((ev) => `
        <div class="event">
          <div class="event-head">
            <span>${esc((ev.event_type || "event").replace(/_/g, " "))}</span>
            <span class="xs mono">${esc(ev.created_at || ev.timestamp || "")}</span>
          </div>
          <div class="xs" style="margin-top:3px">Actor: <strong>${esc(ev.actor || ev.actor_id || "system")}</strong> ${ev.model_version ? `· Model: <span class="mono">${esc(ev.model_version)}</span>` : ""}</div>
          ${ev.payload ? `<div class="xs mono" style="margin-top:5px;color:#cbd5e1">${esc(typeof ev.payload === "string" ? ev.payload : JSON.stringify(ev.payload))}</div>` : ""}
        </div>`).join("")}
    </div>
  `;
}

export function renderAnalyticsFindingsTab(c) {
  const a = state.analytics;
  const buckets = a?.sla_buckets || {};
  const rows = state.findings || [];
  const f = state.findingsFilters || {};
  return `
    <h3 style="margin-bottom:8px">SLA &amp; Exposure Snapshot</h3>
    ${a ? `
      <div class="sla-grid">
        <div class="sla-card"><div class="sla-label">Open Exceptions</div><div class="sla-val">${esc(a.open_exceptions)}</div></div>
        <div class="sla-card"><div class="sla-label">EUR Exposure</div><div class="sla-val">${esc(fmtEur(a.total_eur_equivalent))}</div></div>
        <div class="sla-card"><div class="sla-label">Critical (&le; 2h)</div><div class="sla-val">${esc(buckets.critical_lte_2h ?? 0)}</div></div>
        <div class="sla-card"><div class="sla-label">Urgent (2–8h)</div><div class="sla-val">${esc(buckets.urgent_2h_to_8h ?? 0)}</div></div>
      </div>
      <div class="xs" style="margin-bottom:12px">
        Standard (8–24h): <strong>${esc(buckets.standard_8h_to_24h ?? 0)}</strong> ·
        Extended (&gt;24h): <strong>${esc(buckets.extended_gt_24h ?? 0)}</strong> ·
        Investigated: <strong>${esc(a.investigated_cases)}</strong> ·
        Audit Events: <strong>${esc(a.audit_events)}</strong>
        (${a.audit_chain_valid ? "chain verified" : "chain broken"})
      </div>
    ` : `<div class="muted" style="margin-bottom:12px">Analytics unavailable.</div>`}
    <h3 style="margin:10px 0 4px">Queryable Findings History</h3>
    <div class="filter-bar">
      <select id="findingsStatus">
        <option value="" ${!f.status ? "selected" : ""}>All statuses</option>
        <option value="FAIL" ${f.status === "FAIL" ? "selected" : ""}>FAIL</option>
        <option value="PASS" ${f.status === "PASS" ? "selected" : ""}>PASS</option>
        <option value="UNKNOWN" ${f.status === "UNKNOWN" ? "selected" : ""}>UNKNOWN</option>
      </select>
      <input type="text" id="findingsRule" placeholder="Rule ID (e.g. PAY-AMT-01)" value="${esc(f.rule_id || "")}">
      <select id="findingsCategory">
        <option value="" ${!f.category ? "selected" : ""}>All categories</option>
        <option value="payment" ${f.category === "payment" ? "selected" : ""}>payment</option>
        <option value="trade" ${f.category === "trade" ? "selected" : ""}>trade</option>
      </select>
      <button class="btn secondary sm" id="applyFindingsFilter">Filter</button>
    </div>
    <table class="diff-table">
      <thead><tr><th>Case</th><th>Rule</th><th>Category</th><th>Status</th><th>Reason</th><th>Summary</th></tr></thead>
      <tbody>
        ${rows.length ? rows.map((r) => `
          <tr>
            <td class="mono">${esc(r.case_id)}</td>
            <td class="mono">${esc(r.rule_id)}</td>
            <td>${esc(r.category)}</td>
            <td><span class="pill ${esc(r.status)}">${esc(r.status)}</span></td>
            <td class="xs mono">${esc(r.reason_code || "—")}</td>
            <td>${esc(r.summary || "—")}</td>
          </tr>`).join("") : `<tr><td colspan="6" class="muted">No findings match the current filter for ${esc(c.case_id)}.</td></tr>`}
      </tbody>
    </table>
  `;
}

export function renderDetail() {
  const c = state.selectedCase;
  if (!c) return;
  let tabHtml = "";
  if (state.activeTab === "investigation") tabHtml = renderInvestigationTab(c);
  else if (state.activeTab === "draft") tabHtml = renderDraftTab(c);
  else if (state.activeTab === "xml") tabHtml = renderXmlTab(c);
  else if (state.activeTab === "findings") tabHtml = renderAnalyticsFindingsTab(c);
  else tabHtml = renderAuditTab();

  document.getElementById("detailCard").innerHTML = `
    <div class="detail-head">
      <div>
        <h2 class="detail-title">${esc(c.case_id)}</h2>
        <div class="meta-row">
          <span class="pill ${esc(c.state)}">${esc(c.state)}</span>
          <span class="pill mono">ETag: ${esc(state.etag || c.version)}</span>
          <span class="pill">LLM Calls: ${esc(c.llm_calls_used ?? 0)}</span>
          ${c.escalation_reason ? `<span class="pill warn">Escalation: ${esc(c.escalation_reason)}</span>` : ""}
          ${c.is_custom ? `<span class="pill custom">CUSTOM</span>` : ""}
          ${renderAuditStatus(state.auditVerify)}
        </div>
      </div>
      <div class="xs">Active role: <strong>${state.role === "maker" ? "Maker" : "Checker"}</strong></div>
    </div>

    ${c.decision ? `
      <div class="notice ok">
        <strong>Human Decision:</strong> ${esc(c.decision.outcome)} by <span class="mono">${esc(c.decision.actor)}</span>
        ${c.decision.note ? ` — “${esc(c.decision.note)}”` : ""}
      </div>` : ""}

    ${c.state === "AWAITING_HUMAN" ? `
      <div class="decision-box">
        <strong>Human-in-the-Loop Decision Gate (If-Match Protected)</strong>
        <label class="field-label" for="decisionNote">Decision note</label>
        <textarea id="decisionNote" placeholder="Optional rationale for the immutable audit log…"></textarea>
        <div class="xs" style="margin-bottom:8px">${state.role === "checker" ? "Ready to record decision with If-Match ETag." : "Switch to Checker role in the top bar to decide."}</div>
        <div class="decision-actions">
          <button class="btn approve" id="btnApprove" ${state.role !== "checker" ? "disabled" : ""}>Approve &amp; Execute (Mock)</button>
          <button class="btn warn" id="btnEscalate" ${state.role !== "checker" ? "disabled" : ""}>Escalate</button>
          <button class="btn reject" id="btnReject" ${state.role !== "checker" ? "disabled" : ""}>Reject</button>
          ${state.role !== "checker" ? `<button class="btn secondary sm" id="switchCheckerBtn">Switch to Checker</button>` : ""}
        </div>
      </div>` : ""}

    <div class="tabs">
      <button class="tab-btn ${state.activeTab === "investigation" ? "active" : ""}" data-tab="investigation">Investigation &amp; Repair</button>
      <button class="tab-btn ${state.activeTab === "draft" ? "active" : ""}" data-tab="draft">Draft Message${c.draft ? " ●" : ""}</button>
      <button class="tab-btn ${state.activeTab === "xml" ? "active" : ""}" data-tab="xml">XML Artifact${c.validation?.artifact_xml ? " ●" : ""}</button>
      <button class="tab-btn ${state.activeTab === "findings" ? "active" : ""}" data-tab="findings">SLA &amp; Findings</button>
      <button class="tab-btn ${state.activeTab === "audit" ? "active" : ""}" data-tab="audit">Audit Trail (${state.events.length})</button>
    </div>

    <div>${tabHtml}</div>
  `;

  document.getElementById("detailCard").querySelectorAll(".tab-btn").forEach((btn) => {
    btn.onclick = () => { state.activeTab = btn.dataset.tab; renderDetail(); };
  });
  const btnApprove = document.getElementById("btnApprove"); if (btnApprove) btnApprove.onclick = () => decide("approve");
  const btnEscalate = document.getElementById("btnEscalate"); if (btnEscalate) btnEscalate.onclick = () => decide("escalate");
  const btnReject = document.getElementById("btnReject"); if (btnReject) btnReject.onclick = () => decide("reject");
  const btnEditApprove = document.getElementById("btnEditApprove"); if (btnEditApprove) btnEditApprove.onclick = () => decide("edit");
  const switchCheckerBtn = document.getElementById("switchCheckerBtn"); if (switchCheckerBtn) switchCheckerBtn.onclick = () => { setRole("checker"); renderDetail(); };
  const toggleRawBtn = document.getElementById("toggleRawBtn"); if (toggleRawBtn) toggleRawBtn.onclick = () => { state.showRaw = !state.showRaw; renderDetail(); };
  const copyDraftBtn = document.getElementById("copyDraftBtn"); if (copyDraftBtn) copyDraftBtn.onclick = () => {
    navigator.clipboard.writeText(`Subject: ${c.draft.subject}\n\n${c.draft.body}`).then(() => toast("Draft copied", "success"));
  };
  const copyXmlBtn = document.getElementById("copyXmlBtn"); if (copyXmlBtn) copyXmlBtn.onclick = () => {
    navigator.clipboard.writeText(c.validation.artifact_xml).then(() => toast("XML copied", "success"));
  };
  const dlXmlBtn = document.getElementById("dlXmlBtn"); if (dlXmlBtn) dlXmlBtn.onclick = () => {
    const blob = new Blob([c.validation.artifact_xml], { type: "application/xml" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${c.case_id}.xml`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const applyFindingsFilter = document.getElementById("applyFindingsFilter"); if (applyFindingsFilter) applyFindingsFilter.onclick = async () => {
    state.findingsFilters = {
      status: document.getElementById("findingsStatus")?.value || "",
      rule_id: (document.getElementById("findingsRule")?.value || "").trim(),
      category: document.getElementById("findingsCategory")?.value || "",
    };
    try {
      const fn = await fetchFindings({ ...state.findingsFilters, case_id: c.case_id });
      state.findings = fn.data?.findings || [];
      renderDetail();
    } catch (err) {
      toast(err.message, "error");
    }
  };
}

// Expose investigate for main.js wiring
export { investigate };
