/* UI rendering — workspace (queue, case detail) */

import { state, setRole } from "./state.js";
import {
  api, esc, fmtLabel, fmtEur, describeError,
  fetchRepairDiff, fetchAuditVerify, fetchAnalytics, fetchFindings,
} from "./api.js";
import * as ux from "./ux.js";

function fmtTime(value) {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

let toastTimer = null;
export function toast(message, type = "info", action = null) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.innerHTML = "";
  const text = document.createElement("span");
  text.className = "toast-msg";
  text.textContent = message;
  el.appendChild(text);
  if (action && typeof action.onClick === "function") {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "toast-action";
    btn.textContent = action.label || "Action";
    btn.addEventListener("click", () => { action.onClick(); el.className = ""; });
    el.appendChild(btn);
  }
  el.className = `show ${type}${action ? " has-action" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = ""; }, action ? 7000 : 3600);
}

/* ------------------------------------------------------------------ */
/* Non-blocking notices + delegated error actions                      */
/* ------------------------------------------------------------------ */

const retryHandlers = {};
function setNotice(key, err, retryFn) {
  state.notices[key] = describeError(err);
  if (typeof retryFn === "function") retryHandlers[key] = retryFn;
}
function clearNotice(key) {
  delete state.notices[key];
  delete retryHandlers[key];
}

async function reloadCurrentCase() {
  if (state.selectedCase?.case_id) await investigate(state.selectedCase.case_id);
}

document.addEventListener("click", async (e) => {
  const switchBtn = e.target.closest?.("[data-err-switch]");
  if (switchBtn) { setRole(switchBtn.dataset.errSwitch); renderDetail(); return; }

  const reloadBtn = e.target.closest?.("[data-err-reload]");
  if (reloadBtn) { reloadBtn.disabled = true; await reloadCurrentCase(); return; }

  const invBtn = e.target.closest?.("[data-retry-investigate]");
  if (invBtn) { invBtn.disabled = true; await investigate(invBtn.dataset.retryInvestigate); return; }

  const globalRetry = e.target.closest?.("[data-global-retry]");
  if (globalRetry) { globalRetry.disabled = true; await loadQueue(); return; }

  const retryBtn = e.target.closest?.("[data-notice-retry]");
  if (retryBtn) {
    const key = retryBtn.dataset.noticeRetry;
    const fn = retryHandlers[key];
    if (!fn) return;
    retryBtn.disabled = true;
    try { await fn(); clearNotice(key); }
    catch (err) { setNotice(key, err, fn); }
    renderDetail();
  }
});

export function renderGlobalNotice() {
  const mount = document.getElementById("globalNotice");
  if (!mount) return;
  if (!state.initError) { mount.hidden = true; mount.innerHTML = ""; return; }
  const d = describeError(state.initError);
  mount.hidden = false;
  mount.innerHTML = `
    <div class="global-error" role="alert">
      <span class="ge-icon" aria-hidden="true">${d.kind === "offline" ? "🔌" : "⚠️"}</span>
      <div class="ge-body">
        <strong>${esc(d.title)}</strong>
        <div>${esc(d.message)}</div>
        ${d.action ? `<div class="xs" style="margin-top:2px">${esc(d.action)}</div>` : ""}
      </div>
      <button type="button" class="btn" data-global-retry>Retry connection</button>
    </div>`;
}

/* ------------------------------------------------------------------ */
/* KPIs                                                                */
/* ------------------------------------------------------------------ */

export function renderKPIs(total, clean, exc, runtime, backend) {
  if (total !== undefined) state.batchSummary = { total, clean, exc, runtime, backend };
  const grid = document.getElementById("kpiGrid");
  if (grid) grid.setAttribute("aria-busy", "false");
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  const setIdle = (id) => { const el = document.getElementById(id); if (el) el.innerHTML = `<span class="kpi-empty">Not run yet</span>`; };

  const s = state.batchSummary;
  if (!s) {
    setText("kpiTotal", "126");
    setIdle("kpiClean");
    const excEl = document.getElementById("kpiExc");
    if (excEl) excEl.innerHTML = state.exceptions.length
      ? String(state.exceptions.length)
      : `<span class="kpi-empty">Not run yet</span>`;
    setIdle("kpiTime");
    setText("kpiBackend", "Engine ready — run Reconcile");
    return;
  }
  setText("kpiTotal", s.total);
  setText("kpiClean", s.clean);
  setText("kpiExc", s.exc);
  setText("kpiTime", s.runtime === undefined || s.runtime === null ? "—" : `${s.runtime}s`);
  setText("kpiBackend", s.backend ?? backend ?? "ready");
}

/* ------------------------------------------------------------------ */
/* Queue                                                               */
/* ------------------------------------------------------------------ */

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
  list.setAttribute("aria-busy", "false");
  if (!filtered.length) {
    list.innerHTML = `<div class="queue-empty">
      <div class="muted">${state.exceptions.length ? "No exceptions match your search or filters." : "No exceptions loaded yet. Run Reconcile to analyze the 126-case batch."}</div>
      ${!state.exceptions.length ? `<button type="button" class="btn approve sm" id="queueEmptyReconcile">⚡ Reconcile 126 Cases</button>` : ""}
    </div>`;
    const b = document.getElementById("queueEmptyReconcile");
    if (b) b.onclick = () => document.getElementById("ingestBtn")?.click();
    return;
  }
  list.innerHTML = filtered.map((e) => `
    <button type="button" class="exc-item ${state.selectedCase?.case_id === e.case_id ? "active" : ""}" data-case-id="${esc(e.case_id)}"
      aria-current="${state.selectedCase?.case_id === e.case_id ? "true" : "false"}"
      aria-label="Investigate ${esc(e.case_id)}, ${esc(e.severity)} severity, ${esc(e.code)}">
      <span class="exc-top">
        <span class="exc-id">${esc(e.case_id)}</span>
        <span class="pill ${esc(e.severity)}">${esc(e.severity)} · ${esc(e.priority_score)}</span>
      </span>
      <span class="exc-meta">
        <span class="mono">${esc(e.code)}</span>
        <strong>${esc(fmtEur(e.eur_equivalent))}</strong>
        ${e.is_custom ? `<span class="pill custom">CUSTOM</span>` : ""}
      </span>
    </button>
  `).join("");
  list.querySelectorAll(".exc-item").forEach((el) => {
    el.onclick = () => investigate(el.dataset.caseId);
  });
}

export async function loadQueue() {
  state.initError = null;
  renderGlobalNotice();
  try {
    const qs = [];
    if (state.sevFilter) qs.push(`severity=${encodeURIComponent(state.sevFilter)}`);
    if (state.catFilter) qs.push(`category=${encodeURIComponent(state.catFilter)}`);
    const qsStr = qs.length ? `?${qs.join("&")}` : "";
    const { data } = await api(`/v1/exceptions${qsStr}`);
    state.exceptions = data;
    if (data.length) ux.completeOnboarding("reconcile");
    renderQueue();
  } catch (err) {
    state.initError = err;
    renderGlobalNotice();
    const list = document.getElementById("queueList");
    if (list) {
      list.setAttribute("aria-busy", "false");
      list.innerHTML = ux.errorNoticeHtml(err, { retryKey: "queue" });
      const rb = list.querySelector("[data-notice-retry]");
      if (rb) rb.addEventListener("click", () => loadQueue());
    }
  }
}

/* ------------------------------------------------------------------ */
/* Investigate + decide                                                */
/* ------------------------------------------------------------------ */

async function loadInvestigationExtras(caseId) {
  try {
    const rd = await fetchRepairDiff(caseId);
    state.repairDiff = rd.data;
    clearNotice("repair");
  } catch (err) {
    state.repairDiff = null;
    setNotice("repair", err, () => fetchRepairDiff(caseId).then((r) => { state.repairDiff = r.data; }));
  }
  try {
    const av = await fetchAuditVerify(caseId);
    state.auditVerify = av.data;
    clearNotice("audit");
  } catch (err) {
    state.auditVerify = null;
    setNotice("audit", err, () => fetchAuditVerify(caseId).then((r) => { state.auditVerify = r.data; }));
  }
  try {
    const an = await fetchAnalytics();
    state.analytics = an.data;
    clearNotice("analytics");
  } catch (err) {
    state.analytics = null;
    setNotice("analytics", err, () => fetchAnalytics().then((r) => { state.analytics = r.data; }));
  }
  try {
    const fn = await fetchFindings({ ...state.findingsFilters, case_id: caseId });
    state.findings = fn.data?.findings || [];
    clearNotice("findings");
  } catch (err) {
    state.findings = [];
    setNotice("findings", err, async () => {
      const fn = await fetchFindings({ ...state.findingsFilters, case_id: caseId });
      state.findings = fn.data?.findings || [];
    });
  }
}

function renderInvestigateError(caseId, err) {
  const card = document.getElementById("detailCard");
  if (!card) return;
  const d = describeError(err);
  card.innerHTML = `
    <div class="empty">
      <div class="empty-icon" aria-hidden="true">🔌</div>
      <h3>${esc(d.title)}</h3>
      <p class="muted" style="max-width:460px;margin:0 auto">${esc(d.message)}</p>
      <div class="empty-cta">
        <button class="btn" data-retry-investigate="${esc(caseId)}">Retry investigation</button>
      </div>
      ${d.action ? `<p class="xs" style="margin-top:10px">${esc(d.action)}</p>` : ""}
    </div>`;
}

async function investigate(caseId) {
  try {
    const res = await api(`/v1/cases/${encodeURIComponent(caseId)}/investigate`, { method: "POST" });
    state.selectedCase = res.data;
    state.etag = res.etag;
    state.detailError = null;
    state.notices = {};
    const evRes = await api(`/v1/cases/${encodeURIComponent(caseId)}/events`);
    state.events = evRes.data;
    state.repairDiff = null;
    state.auditVerify = null;
    await loadInvestigationExtras(caseId);
    ux.completeOnboarding("investigate");
    renderQueue();
    renderDetail();
    toast(`Investigated ${caseId} (${fmtLabel(res.data.state)})`, "success");
  } catch (err) {
    state.detailError = describeError(err);
    state.pendingCaseId = caseId;
    if (state.selectedCase?.case_id === caseId) renderDetail();
    else renderInvestigateError(caseId, err);
    toast(describeError(err).message, "error");
  }
}

export async function decide(outcome) {
  if (!state.selectedCase) return;
  if (state.role !== "checker") {
    setRole("checker");
    renderDetail();
    toast("Switched to Checker — press the decision button again.", "info");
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
    state.detailError = null;
    const evRes = await api(`/v1/cases/${encodeURIComponent(state.selectedCase.case_id)}/events`);
    state.events = evRes.data;
    ux.completeOnboarding("decide");
    renderDetail();
    toast(`Decision saved: ${fmtLabel(res.data.state)} (version ${res.data.version})`, "success");
  } catch (err) {
    state.detailError = describeError(err);
    renderDetail();
    const d = describeError(err);
    toast(d.message, "error", d.canSwitchRole && d.switchRole ? {
      label: `Switch to ${d.switchRole === "checker" ? "Checker" : "Maker"}`,
      onClick: () => { setRole(d.switchRole); renderDetail(); },
    } : d.reload ? { label: "Reload case", onClick: reloadCurrentCase } : null);
  }
}

/* ------------------------------------------------------------------ */
/* Small render helpers                                                */
/* ------------------------------------------------------------------ */

export function renderKV(obj) {
  if (!obj || typeof obj !== "object") return `<div class="muted">—</div>`;
  const entries = Object.entries(obj).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return `<div class="muted">—</div>`;
  return `<div class="kv">${entries.map(([k, v]) => {
    const complex = typeof v === "object";
    return `
    <div class="kv-row${complex ? " kv-complex" : ""}">
      <span class="kv-k">${esc(k.replace(/_/g, " "))}</span>
      ${complex
        ? `<pre class="kv-json">${esc(JSON.stringify(v, null, 2))}</pre>`
        : `<span class="kv-v">${esc(v)}</span>`}
    </div>`;
  }).join("")}</div>`;
}

function tradeTrackerSteps(c) {
  const s = c.state;
  const investigated = ["AWAITING_HUMAN", "APPROVED", "EXECUTED", "REJECTED", "ESCALATED", "CLOSED"].includes(s);
  const inProgress = s === "INVESTIGATING";
  const awaiting = s === "AWAITING_HUMAN";
  const terminal = ["APPROVED", "EXECUTED", "REJECTED", "ESCALATED", "CLOSED"].includes(s);
  return [
    { label: "Reconciled", sub: "Exact-number batch check", state: "done" },
    {
      label: "Investigated",
      sub: investigated ? "Root cause & fix ready" : inProgress ? "Running…" : "Not started",
      state: investigated ? "done" : inProgress ? "active" : "todo",
    },
    {
      label: "Checker review",
      sub: awaiting ? "Waiting for Checker" : terminal ? "Review complete" : "Pending",
      state: awaiting ? "active" : terminal ? "done" : "todo",
    },
    {
      label: "Decision & mock run",
      sub: s === "EXECUTED" ? "Approved & simulated" : s === "APPROVED" ? "Approved" : s === "REJECTED" ? "Rejected" : s === "ESCALATED" ? "Escalated" : "Awaiting decision",
      state: terminal ? "done" : "todo",
    },
  ];
}

function detailErrorHtml(d) {
  if (!d) return "";
  const actions = [];
  if (d.canSwitchRole && d.switchRole) {
    actions.push(`<button type="button" class="btn approve sm" data-err-switch="${d.switchRole}">Switch to ${d.switchRole === "checker" ? "Checker" : "Maker"} to continue</button>`);
  }
  if (d.reload || ["conflict", "offline", "server", "notfound"].includes(d.kind)) {
    actions.push(`<button type="button" class="btn secondary sm" data-err-reload>Reload latest case</button>`);
  }
  return `
  <div class="inline-error detail-error" role="alert">
    <span class="ie-icon" aria-hidden="true">${d.kind === "offline" ? "🔌" : d.kind === "conflict" ? "🔄" : "⚠️"}</span>
    <div class="ie-body">
      <strong>${esc(d.title)}</strong>
      <div>${esc(d.message)}</div>
      ${d.action ? `<div class="ie-action">${esc(d.action)}</div>` : ""}
      ${actions.length ? `<div class="ie-actions">${actions.join("")}</div>` : ""}
    </div>
  </div>`;
}

function noticesHtml() {
  return Object.keys(state.notices || {}).map((key) =>
    ux.errorNoticeHtml(state.notices[key], { retryKey: key, compact: true })).join("");
}

/* ------------------------------------------------------------------ */
/* Tabs                                                                */
/* ------------------------------------------------------------------ */

export function renderInvestigationTab(c) {
  return `
    <div class="info-grid">
      <div class="info-card">
        <h3>What went wrong (root cause)</h3>
        ${renderKV(c.root_cause)}
      </div>
      <div class="info-card">
        <h3>Proposed fix</h3>
        ${renderKV(c.repair)}
      </div>
      <div class="info-card">
        <h3>Validation result</h3>
        ${renderKV(c.validation ? { valid: c.validation.valid, schema_ok: c.validation.schema_ok, errors: (c.validation.errors || []).join("; ") || "None" } : null)}
      </div>
      <div class="info-card">
        <h3>Mock execution receipt</h3>
        ${renderKV(c.execution)}
        ${renderExecutionLabel(c.execution)}
      </div>
    </div>
    <div style="margin-top:14px">
      <button class="btn secondary sm" id="toggleRawBtn" type="button">${state.showRaw ? "Hide raw data" : "Show raw data"}</button>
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
      <h3 style="margin:0">Draft message</h3>
      <button class="btn secondary sm" id="copyDraftBtn" type="button">Copy draft</button>
    </div>
    <div class="info-card">
      <div class="xs">Subject</div>
      <div style="font-weight:700;margin:2px 0 10px;color:var(--text)">${esc(c.draft.subject)}</div>
      <div class="xs">Body</div>
      <pre style="margin-top:4px">${esc(c.draft.body)}</pre>
    </div>
    ${c.state === "AWAITING_HUMAN" ? `
      <div class="decision-box">
        <label class="field-label" for="editedDraft">Optional edited draft (for “Edit &amp; Approve”)</label>
        <textarea id="editedDraft" style="min-height:110px">${esc(fullText)}</textarea>
        <div class="decision-actions">
          <button class="btn approve" id="btnEditApprove" ${state.role !== "checker" ? "disabled" : ""} type="button">Edit &amp; Approve</button>
        </div>
      </div>` : ""}
  `;
}

export function renderXmlTab(c) {
  const xml = c.validation?.artifact_xml;
  if (!xml) return `<div class="empty" style="padding:28px"><div class="muted">No validated message artifact for this case.</div></div>`;
  return `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap">
      <h3 style="margin:0">Generated corrected message</h3>
      <div style="display:flex;gap:8px">
        <button class="btn secondary sm" id="copyXmlBtn" type="button">Copy XML</button>
        <button class="btn secondary sm" id="dlXmlBtn" type="button">Download XML</button>
      </div>
    </div>
    <p class="muted" style="margin-top:0">The proposed replacement message, validated against the bundled banking-message schema before it is shown.</p>
    <pre>${esc(xml)}</pre>
    ${ux.techDetails("Technical details — schema validation", `
      <div class="tech-row"><span>Schema</span><code>subset-XSD (ISO 20022 pacs subset)</code></div>
      <div class="tech-row"><span>Artifact bytes</span><code>${xml.length} chars</code></div>
    `)}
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
  if (!diff) return `<div class="muted" style="margin-top:14px">No proposed fix is bound to this case yet.</div>`;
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
      <strong>Proposed fix — before / after</strong>
      <table class="diff-table">
        <thead><tr><th>Field</th><th>Original</th><th>Proposed</th><th>Evidence</th><th>Reason</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      ${ux.techDetails("Technical details — fix binding & version stamp", `
        <div class="tech-row"><span>Proposal hash</span><code title="${esc(diff.proposal_hash ?? "")}">${esc(diff.proposal_hash ?? "—")}</code></div>
        <div class="tech-row"><span>Template</span><code>${esc(diff.template_id ?? "—")}</code></div>
        <div class="tech-row"><span>Version</span><code>${esc(diff.version ?? "—")}</code></div>
      `)}
    </div>`;
}

export function renderAuditStatus(verify) {
  const verified = verify && verify.valid === true;
  return `
    <span class="pill ${verified ? "ok" : "warn"}${verify ? "" : " muted"}">${verified ? "🛡 Audit history verified" : verify ? "Audit chain broken" : "Audit verification unavailable"}</span>
    ${verify ? ` <span class="xs mono">${esc(verify.checked)} event(s) checked</span>` : ""}`;
}

export function renderAuditTab() {
  const events = state.events || [];
  return `
    <h3 style="margin-bottom:6px">Tamper-proof case history (${events.length} events)</h3>
    <p class="muted" style="margin-top:0">Every step is appended to a hash-chained log. Each entry seals the one before it, so later edits cannot be hidden.</p>
    <div class="timeline">
      ${events.map((ev) => `
        <div class="event">
          <div class="event-head">
            <span>${esc((ev.event_type || "event").replace(/_/g, " "))}</span>
            <span class="xs" title="Raw timestamp: ${esc(ev.created_at || ev.timestamp || "")}">${esc(fmtTime(ev.created_at || ev.timestamp))}</span>
          </div>
          <div class="xs" style="margin-top:3px">Actor: <strong>${esc(ev.actor || ev.actor_id || "system")}</strong> ${ev.model_version ? `· Model: <span class="mono">${esc(ev.model_version)}</span>` : ""}</div>
          ${ev.payload ? `<div class="xs mono" style="margin-top:5px;color:var(--muted)">${esc(typeof ev.payload === "string" ? ev.payload : JSON.stringify(ev.payload))}</div>` : ""}
        </div>`).join("")}
    </div>
    ${ux.techDetails("Hash-chain details", `
      <div class="tech-row"><span>Algorithm</span><code>SHA-256</code></div>
      <div class="tech-row"><span>Verification</span><code>${esc(JSON.stringify(state.auditVerify || { valid: null }))}</code></div>
    `)}
  `;
}

export function renderAnalyticsFindingsTab(c) {
  const a = state.analytics;
  const buckets = a?.sla_buckets || {};
  const rows = state.findings || [];
  const f = state.findingsFilters || {};
  return `
    <h3 style="margin-bottom:8px">Deadlines &amp; exposure snapshot</h3>
    ${a ? `
      <div class="sla-grid">
        <div class="sla-card"><div class="sla-label">Open exceptions</div><div class="sla-val">${esc(a.open_exceptions)}</div></div>
        <div class="sla-card"><div class="sla-label">EUR exposure</div><div class="sla-val">${esc(fmtEur(a.total_eur_equivalent))}</div></div>
        <div class="sla-card"><div class="sla-label">Critical (&le; 2h)</div><div class="sla-val">${esc(buckets.critical_lte_2h ?? 0)}</div></div>
        <div class="sla-card"><div class="sla-label">Urgent (2–8h)</div><div class="sla-val">${esc(buckets.urgent_2h_to_8h ?? 0)}</div></div>
      </div>
      <div class="xs" style="margin-bottom:12px">
        Standard (8–24h): <strong>${esc(buckets.standard_8h_to_24h ?? 0)}</strong> ·
        Extended (&gt;24h): <strong>${esc(buckets.extended_gt_24h ?? 0)}</strong> ·
        Investigated: <strong>${esc(a.investigated_cases)}</strong> ·
        Audit events: <strong>${esc(a.audit_events)}</strong>
        (${a.audit_chain_valid ? "chain verified" : "chain broken"})
      </div>
    ` : `<div class="muted" style="margin-bottom:12px">Analytics are unavailable for the current storage backend.</div>`}
    <h3 style="margin:10px 0 4px">Searchable findings history</h3>
    <div class="filter-bar">
      <label class="sr-only" for="findingsStatus">Filter by status</label>
      <select id="findingsStatus">
        <option value="" ${!f.status ? "selected" : ""}>All statuses</option>
        <option value="FAIL" ${f.status === "FAIL" ? "selected" : ""}>FAIL</option>
        <option value="PASS" ${f.status === "PASS" ? "selected" : ""}>PASS</option>
        <option value="UNKNOWN" ${f.status === "UNKNOWN" ? "selected" : ""}>UNKNOWN</option>
      </select>
      <label class="sr-only" for="findingsRule">Rule ID</label>
      <input type="text" id="findingsRule" placeholder="Rule ID (e.g. PAY-AMT-01)" value="${esc(f.rule_id || "")}">
      <label class="sr-only" for="findingsCategory">Category</label>
      <select id="findingsCategory">
        <option value="" ${!f.category ? "selected" : ""}>All categories</option>
        <option value="payment" ${f.category === "payment" ? "selected" : ""}>payment</option>
        <option value="trade" ${f.category === "trade" ? "selected" : ""}>trade</option>
      </select>
      <button class="btn secondary sm" id="applyFindingsFilter" type="button">Filter</button>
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

/* ------------------------------------------------------------------ */
/* Detail shell                                                        */
/* ------------------------------------------------------------------ */

export function renderDetail() {
  const c = state.selectedCase;
  if (!c) return;
  let tabHtml = "";
  if (state.activeTab === "investigation") tabHtml = renderInvestigationTab(c);
  else if (state.activeTab === "draft") tabHtml = renderDraftTab(c);
  else if (state.activeTab === "xml") tabHtml = renderXmlTab(c);
  else if (state.activeTab === "findings") tabHtml = renderAnalyticsFindingsTab(c);
  else tabHtml = renderAuditTab();

  const tracker = ux.trackerHtml(tradeTrackerSteps(c));
  const noticeStack = noticesHtml();

  document.getElementById("detailCard").innerHTML = `
    <div class="print-only print-head">
      <h1>Payment Exception Case Summary — ${esc(c.case_id)}</h1>
      <div>State: ${esc(fmtLabel(c.state))} · Generated ${new Date().toLocaleString()}</div>
    </div>
    ${tracker}
    <div class="detail-head">
      <div>
        <h2 class="detail-title">${esc(c.case_id)}</h2>
        <div class="meta-row">
          <span class="pill ${esc(c.state)}">${esc(fmtLabel(c.state))}</span>
          ${c.escalation_reason ? `<span class="pill HIGH">Escalation: ${esc(c.escalation_reason)}</span>` : ""}
          ${c.is_custom ? `<span class="pill custom">CUSTOM</span>` : ""}
          ${renderAuditStatus(state.auditVerify)}
        </div>
      </div>
      <div class="xs role-indicator">Active role: <strong>${state.role === "maker" ? "Maker (prepares)" : "Checker (approves)"}</strong></div>
    </div>

    ${ux.techDetails("Technical details — version stamp, AI usage & identifiers", `
      <div class="tech-row"><span>ETag / version</span><code>${esc(state.etag || c.version || "—")}</code></div>
      <div class="tech-row"><span>LLM calls used</span><code>${esc(c.llm_calls_used ?? 0)} (clean controls use 0)</code></div>
      <div class="tech-row"><span>Case version</span><code>v${esc(c.version ?? "—")}</code></div>
    `)}

    ${state.detailError ? detailErrorHtml(state.detailError) : ""}
    ${noticeStack}

    ${c.decision ? `
      <div class="notice ok">
        <strong>Human decision:</strong> ${esc(c.decision.outcome)} by <span class="mono">${esc(c.decision.actor)}</span>
        ${c.decision.note ? ` — “${esc(c.decision.note)}”` : ""}
      </div>` : ""}

    ${c.state === "AWAITING_HUMAN" ? `
      <div class="decision-box" aria-label="Checker decision controls">
        ${state.role !== "checker" ? `
          <div class="role-handoff">
            <div class="rh-text">
              <strong>You are in Maker mode.</strong>
              <span>The Maker investigates and proposes a fix. Only a Checker can approve, escalate, or reject — and approval is bound to the exact proposed fix.</span>
            </div>
            <button class="btn approve" id="switchCheckerBtn" type="button">🔑 Switch to Checker to Decide</button>
          </div>` : `
          <div class="role-ready"><strong>Checker mode active</strong> — approval is hash-bound to the proposed fix and recorded in the audit log.</div>
        `}
        <label class="field-label" for="decisionNote">Decision note <span class="muted">(IBANs, emails, and phone numbers are automatically redacted)</span></label>
        <textarea id="decisionNote" placeholder="Optional rationale for the immutable audit log…"></textarea>
        <div class="decision-actions">
          <button class="btn approve" id="btnApprove" ${state.role !== "checker" ? "disabled" : ""} type="button">Approve &amp; Execute (Mock)</button>
          <button class="btn warn" id="btnEscalate" ${state.role !== "checker" ? "disabled" : ""} type="button">Escalate</button>
          <button class="btn reject" id="btnReject" ${state.role !== "checker" ? "disabled" : ""} type="button">Reject</button>
        </div>
        ${state.role !== "checker" ? `<p class="xs" style="margin:8px 0 0">Decision buttons stay disabled until you switch to Checker — the two-person safety rule.</p>` : ""}
      </div>` : ""}

    <div class="tabs" role="tablist" aria-label="Case detail sections">
      <button class="tab-btn ${state.activeTab === "investigation" ? "active" : ""}" data-tab="investigation" role="tab" aria-selected="${state.activeTab === "investigation"}" type="button">Investigation &amp; Fix</button>
      <button class="tab-btn ${state.activeTab === "draft" ? "active" : ""}" data-tab="draft" role="tab" aria-selected="${state.activeTab === "draft"}" type="button">Draft${c.draft ? " ●" : ""}</button>
      <button class="tab-btn ${state.activeTab === "xml" ? "active" : ""}" data-tab="xml" role="tab" aria-selected="${state.activeTab === "xml"}" type="button">Message${c.validation?.artifact_xml ? " ●" : ""}</button>
      <button class="tab-btn ${state.activeTab === "findings" ? "active" : ""}" data-tab="findings" role="tab" aria-selected="${state.activeTab === "findings"}" type="button">SLA &amp; Findings</button>
      <button class="tab-btn ${state.activeTab === "audit" ? "active" : ""}" data-tab="audit" role="tab" aria-selected="${state.activeTab === "audit"}" type="button">History (${state.events.length})</button>
    </div>

    <div role="tabpanel">${tabHtml}</div>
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
      toast(describeError(err).message, "error");
    }
  };
}

// Expose investigate for main.js wiring
export { investigate };
