/* API client — same-origin, Bearer auth, problem+json handling */

const TOKENS = { maker: "dev-maker-token", checker: "dev-checker-token" };

export function tokenFor(role) {
  return TOKENS[role] || "";
}

export async function api(path, options = {}) {
  const role = window.appState && window.appState.role ? window.appState.role : "maker";
  const headers = { Authorization: `Bearer ${tokenFor(role)}`, ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(path, { ...options, headers });
  } catch (networkErr) {
    const err = new Error("Cannot reach the local server (network error).");
    err.status = 0;
    err.network = true;
    err.cause = networkErr;
    throw err;
  }

  let data;
  try {
    data = await res.json();
  } catch (_) {
    data = { detail: res.statusText };
  }
  if (!res.ok) {
    const err = new Error(data.user_message || data.detail || data.title || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    err.userMessage = data.user_message || "";
    err.suggestedAction = data.suggested_action || "";
    err.fieldErrors = Array.isArray(data.field_errors) ? data.field_errors : null;
    throw err;
  }
  return { data, etag: res.headers.get("ETag") };
}

/** Plain-English recovery descriptor for any thrown API/network error. */
export function describeError(err) {
  const status = err?.status;
  const data = err?.data || {};
  const offline = err?.network || status === 0 ||
    /failed to fetch|networkerror|load failed|cannot reach/i.test(err?.message || "");

  if (offline) {
    return {
      kind: "offline",
      title: "Local server is not running",
      message: "The console cannot reach its local API right now. Nothing has been changed.",
      action: "Start START_DEMO.bat from the project folder, then click Retry.",
      canSwitchRole: false, switchRole: null, reload: false, fieldErrors: null, status: 0,
    };
  }

  const detailText = `${data.detail || ""} ${data.user_message || ""} ${err?.message || ""}`;
  const wantsChecker = /checker/i.test(detailText);
  const wantsMaker = /maker/i.test(detailText);

  if (status === 401 || status === 403) {
    return {
      kind: "role",
      title: "This action needs a different role",
      message: data.user_message || "Your current role cannot perform this action.",
      action: data.suggested_action || (wantsChecker
        ? "Switch to Checker role in the top bar, then try again."
        : wantsMaker ? "Switch to Maker role in the top bar, then try again." : "Switch role and try again."),
      canSwitchRole: true,
      switchRole: wantsChecker ? "checker" : wantsMaker ? "maker" : null,
      reload: false, fieldErrors: null, status,
    };
  }

  if (status === 409 || status === 412) {
    return {
      kind: "conflict",
      title: "This case was updated",
      message: data.user_message || "Someone updated this case while you were viewing it.",
      action: data.suggested_action || "Click Reload to see the latest version, then try again.",
      canSwitchRole: false, switchRole: null, reload: true, fieldErrors: null, status,
    };
  }

  if (status === 422) {
    return {
      kind: "validation",
      title: "Some details need fixing",
      message: data.user_message || "Please correct the highlighted fields and try again.",
      action: data.suggested_action || "",
      canSwitchRole: false, switchRole: null,
      reload: false, fieldErrors: err?.fieldErrors || data.field_errors || null, status,
    };
  }

  if (status === 404) {
    return {
      kind: "notfound",
      title: "Item not found",
      message: data.user_message || "This case or record no longer exists.",
      action: data.suggested_action || "Refresh the queue and choose another item.",
      canSwitchRole: false, switchRole: null, reload: false, fieldErrors: null, status,
    };
  }

  if (typeof status === "number" && status >= 500) {
    return {
      kind: "server",
      title: "The local server reported a problem",
      message: data.user_message || err?.message || "An unexpected server error occurred.",
      action: data.suggested_action || "Check the minimized server window, then click Retry.",
      canSwitchRole: false, switchRole: null, reload: false, fieldErrors: null, status,
    };
  }

  return {
    kind: "error",
    title: data.title || "Something went wrong",
    message: data.user_message || err?.message || "Please try again.",
    action: data.suggested_action || "",
    canSwitchRole: status === 401 || status === 403,
    switchRole: wantsChecker ? "checker" : wantsMaker ? "maker" : null,
    reload: false, fieldErrors: null, status,
  };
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
