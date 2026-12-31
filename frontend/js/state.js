/* Application state */

export const state = {
  role: "maker",
  exceptions: [],
  sevFilter: "",
  catFilter: "",
  search: "",
  selectedCase: null,
  etag: null,
  events: [],
  activeTab: "investigation",
  showRaw: false,
  backend: "ready",
  repairDiff: null,
  auditVerify: null,
  analytics: null,
  findings: [],
  findingsFilters: { status: "", rule_id: "", category: "" },

  // studio
  customCases: [],
  studioFilter: "ALL",
  customSearch: "",
  customTypeFilter: "ALL",
  studioCreating: false,
  editingCaseId: null,
  createdCase: null,

  // v2 resilient state
  initError: null,
  detailError: null,
  notices: {},
  batchLoaded: false,
};

export function setRole(role) {
  state.role = role;
  const maker = document.getElementById("roleMaker");
  const checker = document.getElementById("roleChecker");
  if (maker) {
    maker.classList.toggle("active", role === "maker");
    maker.setAttribute("aria-pressed", String(role === "maker"));
  }
  if (checker) {
    checker.classList.toggle("active", role === "checker");
    checker.setAttribute("aria-pressed", String(role === "checker"));
  }
}
