/* API client — same-origin, Bearer auth, problem+json handling */

const TOKENS = { maker: "dev-maker-token", checker: "dev-checker-token" };

export function tokenFor(role) {
  return TOKENS[role] || "";
}

export async function api(path, options = {}) {
  const role = window.appState && window.appState.role ? window.appState.role : "maker";
  const headers = { Authorization: `Bearer ${tokenFor(role)}`, ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { ...options, headers });
  let data;
  try {
    data = await res.json();
  } catch (_) {
    data = { detail: res.statusText };
  }
  if (!res.ok) {
    const err = new Error(data.detail || data.title || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return { data, etag: res.headers.get("ETag") };
}

export function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
export function fmtLabel(s) {
  return String(s || "").replace(/_/g, " ");
}
export function fmtEur(n) {
  const num = Number(n);
  if (Number.isNaN(num)) return String(n ?? "—");
  return new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(num);
}
export function shortHash(h) {
  return h ? `${String(h).slice(0, 12)}…` : "—";
}
export async function fetchRepairDiff(caseId) {
  return api(`/v1/cases/${encodeURIComponent(caseId)}/repair-diff`);
}
export async function fetchAuditVerify(caseId) {
  return api(`/v1/cases/${encodeURIComponent(caseId)}/audit-verify`);
}
export async function fetchAnalytics() {
  return api("/v1/analytics");
}
export async function fetchFindings(filters = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      params.set(k, String(v).trim());
    }
  }
  const qs = params.toString();
  return api(qs ? `/v1/findings?${qs}` : "/v1/findings");
}
