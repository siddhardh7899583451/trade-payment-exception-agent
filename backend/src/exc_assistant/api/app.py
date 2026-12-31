"""FastAPI service: ingest, prioritized queue, investigate, HITL decision (If-Match), audit, artifact."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from exc_assistant.api.auth import Actor, get_actor, validate_runtime_auth_config
from exc_assistant.api.errors import guidance_for, problem_response
from exc_assistant.db.custom_case_repo import CustomCaseRepository

APP_VERSION = "2.0.0"
from exc_assistant.db.postgres_repo import (
    PostgresCheckpointer,
    PostgresCustomCaseRepository,
    PostgresRepository,
    is_postgres_url,
)
from exc_assistant.db.sqlite_repo import SQLiteRepository, VersionConflictError, compute_proposal_hash
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.engine.repair_validator import build_repair_diff
from exc_assistant.fixtures.custom_cases import (
    PRESETS,
    ExcCustomCaseInput,
    build_custom_exc_case,
    validate_custom_case,
)
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.llm.litellm_adapter import LiteLLMClient
from exc_assistant.llm.scripted import ScriptedLLMClient
from exc_assistant.models.enums import CaseState, DecisionOutcome
from exc_assistant.models.labels import CaseBundle, CaseLabel
from exc_assistant.models.workflow import HumanDecision
from exc_assistant.paths import DATA_DIR, FRONTEND_DIR, PROJECT_ROOT, XSD_DIR
from exc_assistant.tools.executor import UnauthorizedExecutionError, get_execution_adapter
from exc_assistant.workflow.checkpointer import SQLiteCheckpointer
from exc_assistant.workflow.graph import ExceptionWorkflow

MAX_PAYLOAD_BYTES = 1_048_576  # 1 MiB safety limit


def _redact(text: str) -> str:
    text = re.sub(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", "[REDACTED_IBAN]", text, flags=re.I)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]", text)
    text = re.sub(r"\b(?:\+?\d[\d -]{8,}\d)\b", "[REDACTED_PHONE]", text)
    return text[:500]


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: DecisionOutcome
    note: str = ""
    edited_draft: str | None = None


class CustomCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec: ExcCustomCaseInput
    case_id: str | None = None


class CustomCaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec: ExcCustomCaseInput


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int = 42


_CUSTOM_ID_RE = re.compile(r"^custom-exc-[a-z0-9-]{3,32}$")

_HTTP_TITLES = {
    400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
    409: "Conflict", 412: "Precondition Failed", 413: "Payload Too Large", 422: "Unprocessable Entity",
}
_HTTP_CODES = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
    409: "conflict", 412: "precondition_failed", 413: "payload_too_large", 422: "validation_error",
}


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _generate_case_id(existing: set[str], desired: str | None) -> str:
    if desired:
        if not _CUSTOM_ID_RE.fullmatch(desired):
            raise ValueError("Custom exception case IDs must match '^custom-exc-[a-z0-9-]{3,32}$'")
        if desired in existing:
            raise ValueError(f"Custom case '{desired}' already exists")
        return desired
    import hashlib

    suffix = hashlib.sha256(_iso_now().encode("utf-8")).hexdigest()[:8]
    candidate = f"custom-exc-{suffix}"
    while candidate in existing:
        suffix = hashlib.sha256((_iso_now() + suffix).encode("utf-8")).hexdigest()[:8]
        candidate = f"custom-exc-{suffix}"
    return candidate


def _resolve_storage(db_path: Path | str | None, db_url: str | None) -> tuple[str, str | Path]:
    """Return ('postgres', url) or ('sqlite', path).

    Explicit ``db_path`` always selects SQLite (used by tests). Otherwise ``db_url`` /
    ``EXC_DB_URL`` decides; SQLite remains the zero-Docker default.
    """
    if db_path is not None:
        return "sqlite", Path(db_path)
    url = db_url if db_url is not None else os.getenv("EXC_DB_URL", "")
    if is_postgres_url(url):
        return "postgres", url.strip()
    if url.startswith("sqlite:///"):
        return "sqlite", Path(url[len("sqlite:///"):])
    return "sqlite", DATA_DIR / "exc_assistant.db"


def create_app(
    *,
    db_path: Path | str | None = None,
    db_url: str | None = None,
    data_dir: Path | str | None = None,
    xsd_dir: Path | str | None = None,
    frontend_dir: Path | str | None = None,
) -> FastAPI:
    validate_runtime_auth_config()
    if data_dir is None:
        data_dir = DATA_DIR / "generated"
    if xsd_dir is None:
        xsd_dir = XSD_DIR
    if frontend_dir is None:
        frontend_dir = FRONTEND_DIR

    storage, target = _resolve_storage(db_path, db_url)
    repo: SQLiteRepository | PostgresRepository
    checkpointer: SQLiteCheckpointer | PostgresCheckpointer
    custom_repo: CustomCaseRepository | PostgresCustomCaseRepository
    if storage == "postgres":
        assert isinstance(target, str)
        pg_url = target
        repo = PostgresRepository(pg_url)
        checkpointer = PostgresCheckpointer(pg_url)
        custom_repo = PostgresCustomCaseRepository(pg_url)
    else:
        assert not isinstance(target, str)
        sqlite_path = target
        repo = SQLiteRepository(sqlite_path)
        checkpointer = SQLiteCheckpointer(sqlite_path)
        custom_repo = CustomCaseRepository(sqlite_path)

    app = FastAPI(title="Trade & Payment Exception Assistant", version=APP_VERSION)

    # The static Demo Hub is opened from file:// and polls /health cross-origin.
    # The service binds to 127.0.0.1 and uses local dev bearer tokens; production
    # deployments must restrict origins via a reverse proxy / environment policy.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    import json
    import logging
    import time
    from collections import defaultdict, deque

    _logger = logging.getLogger("exc_assistant.api")
    _rate_limit = int(os.getenv("EXC_RATE_LIMIT_PER_MIN", "0") or "0")
    _hits: dict[str, deque[float]] = defaultdict(deque)
    _last_prune = [0.0]

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        import uuid

        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        start = time.perf_counter()
        if _rate_limit > 0 and request.url.path.startswith("/v1/"):
            now = time.monotonic()
            if now - _last_prune[0] > 60.0 or len(_hits) > 1024:
                stale = [ip for ip, q in _hits.items() if not q or now - q[-1] > 60.0]
                for ip in stale:
                    _hits.pop(ip, None)
                _last_prune[0] = now
            client_ip = request.client.host if request.client else "unknown"
            bucket = _hits[client_ip]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= _rate_limit:
                resp = problem_response(429, "rate_limit_exceeded", "Too Many Requests", "Rate limit exceeded")
                resp.headers["Retry-After"] = "60"
                resp.headers["X-Request-ID"] = request_id
                return resp
            bucket.append(now)

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers.setdefault("X-Request-ID", request_id)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")
            _logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "duration_ms": duration_ms,
                    }
                )
            )
        return response
    engine = ReconciliationEngine(xsd_dir=xsd_dir)

    # Dynamic, mutable registries (base seeded dataset + custom additions).
    bundles, labels, ref_data, runbooks = load_dataset(data_dir)
    bundles_by_id = {b.case_id: b for b in bundles}
    labels_by_id = {l.case_id: l for l in labels}
    llm_mode = os.getenv("EXC_LLM_MODE", "scripted").strip().lower()
    llm: LiteLLMClient | ScriptedLLMClient
    if llm_mode == "live":
        llm = LiteLLMClient(model_id=os.getenv("EXC_LLM_MODEL", ""))
    else:
        llm = ScriptedLLMClient(labels_by_id=labels_by_id)
    workflow = ExceptionWorkflow(
        llm=llm,
        ref_data=ref_data,
        runbooks=runbooks,
        checkpointer=checkpointer,
    )

    @app.exception_handler(StarletteHTTPException)
    async def http_problem_handler(_, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return problem_response(
            exc.status_code,
            _HTTP_CODES.get(exc.status_code, "request_failed"),
            _HTTP_TITLES.get(exc.status_code, "Request failed"),
            detail,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_problem_handler(_, exc: RequestValidationError):
        field_errors: list[dict[str, str]] = []
        for err in exc.errors():
            loc = err.get("loc") or ()
            field = ".".join(str(part) for part in loc if part not in ("body", "query", "path")) or "form"
            field_errors.append({"field": field, "message": str(err.get("msg", "Invalid value"))})
        if field_errors:
            user_message = "Please correct: " + "; ".join(
                f"{fe['field']} ({fe['message']})" for fe in field_errors[:3]
            )
        else:
            user_message, _ = guidance_for(422, "validation_error")
        return problem_response(
            422,
            "validation_error",
            "Unprocessable Entity",
            str(exc.errors()),
            user_message=user_message,
            extra={"field_errors": field_errors},
        )

    @app.middleware("http")
    async def limit_payload_size(request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and int(cl) > MAX_PAYLOAD_BYTES:
            return problem_response(413, "payload_too_large", "Payload Too Large", f"Max {MAX_PAYLOAD_BYTES} bytes")
        return await call_next(request)

    # --- static serving ---
    frontend_dir = Path(frontend_dir)
    index_path = frontend_dir / "index.html"
    if index_path.exists():
        @app.get("/", response_class=HTMLResponse)
        def console_ui() -> HTMLResponse:
            return HTMLResponse(content=index_path.read_text(encoding="utf-8"))

        if frontend_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(frontend_dir)), name="assets")
    else:
        @app.get("/", response_class=HTMLResponse)
        def console_ui() -> HTMLResponse:
            return HTMLResponse(
                "<html><body><h2>Frontend not found</h2>"
                "<p>Build or extract the <code>frontend/</code> directory at the project root.</p>"
                "<a href='/docs'>API Docs</a></body></html>"
            )

    # --- Shared Demo Hub (read-only) + workflow doc ---------------------
    demo_dir = PROJECT_ROOT.parent / "demo"
    if demo_dir.is_dir():
        app.mount("/hub", StaticFiles(directory=str(demo_dir), html=True), name="demo-hub")

    @app.get("/workflows", response_class=HTMLResponse, include_in_schema=False)
    def workflows_doc() -> HTMLResponse:
        import html as _html

        md_path = PROJECT_ROOT.parent / "PROJECT_WORKFLOWS.md"
        try:
            body = md_path.read_text(encoding="utf-8")
        except OSError:
            body = "Workflow document not found."
        return HTMLResponse(
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>Workflow diagrams · Payment Console</title>"
            "<style>body{font:15px/1.6 Segoe UI,system-ui,sans-serif;max-width:920px;margin:0 auto;"
            "padding:32px 20px;background:#0b1220;color:#e6eef8}pre{white-space:pre-wrap;word-break:break-word;"
            "background:#131c2e;border:1px solid #28354f;border-radius:12px;padding:18px;color:#dbe7f5}"
            "a{color:#38bdf8;font-weight:700}.bar{margin-bottom:16px}</style></head><body>"
            "<div class='bar'><a href='/hub/'>← Back to Demo Hub</a> · <a href='/'>Payment Console</a></div>"
            f"<pre>{_html.escape(body)}</pre></body></html>"
        )

    @app.get("/health")
    def health() -> dict:
        db_status = "ok"
        try:
            repo.list_exceptions()
        except Exception:
            db_status = "error"
        custom_count = 0
        try:
            custom_count = len(custom_repo.list_cases())
        except Exception:
            custom_count = 0
        return {
            "status": "ok",
            "service": "trade-payment-exception-agent",
            "app_version": APP_VERSION,
            "backend": workflow.backend,
            "storage": storage,
            "seeded_count": len(bundles_by_id),
            "benchmark_count": 126,
            "custom_count": custom_count,
            "db_status": db_status,
        }

    @app.get("/ready")
    def ready() -> Response:
        try:
            repo.list_exceptions()
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=200,
                content={
                    "status": "ready",
                    "service": "trade-payment-exception-agent",
                    "storage": storage,
                    "cases_loaded": len(bundles_by_id),
                },
            )
        except Exception as exc:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=503,
                content={
                    "status": "not_ready",
                    "service": "trade-payment-exception-agent",
                    "detail": type(exc).__name__,
                },
            )

    # --- reference data (dropdowns / validation hints) ---
    @app.get("/v1/reference-data")
    def reference_data(_: Actor = Depends(get_actor)) -> dict:
        return {
            "counterparties": {k: v.model_dump(mode="json") for k, v in ref_data.counterparties.items()},
            "ssis": [s.model_dump(mode="json") for s in ref_data.ssis],
            "currencies": sorted({s.currency for s in ref_data.ssis}),
            "cutoff_rules": {k: v.model_dump(mode="json") for k, v in ref_data.cutoff_rules.items()},
            "presets": [
                {"id": k, "label": v["label"], "case_type": v["case_type"], "is_clean": v["is_clean"],
                 "route_note": v.get("route_note", ""),
                 **({k2: v2 for k2, v2 in v.items() if k2 in {"code", "root_cause", "repairs"}})}
                for k, v in PRESETS.items()
            ],
        }

    # --- ingest ---
    @app.post("/v1/ingest/batch")
    def ingest_batch(actor: Actor = Depends(get_actor)) -> dict:
        summary = engine.reconcile_batch(bundles, ref_data)
        all_excs = [e for r in summary.results for e in r.exceptions]
        repo.upsert_exceptions(all_excs)
        return {
            "actor": actor.actor_id,
            "total_cases": summary.total_cases,
            "clean_cases": summary.clean_cases,
            "exception_cases": summary.exception_cases,
            "counts_by_code": summary.counts_by_code,
            "runtime_seconds": summary.runtime_seconds,
        }

    # --- exceptions ---
    @app.get("/v1/exceptions")
    def list_exceptions(severity: str | None = None, category: str | None = None, _: Actor = Depends(get_actor)) -> list[dict]:
        return [e.model_dump(mode="json") for e in repo.list_exceptions(severity=severity, category=category)]

    # --- custom cases ---
    @app.get("/v1/custom-cases")
    def list_custom_cases(_: Actor = Depends(get_actor)) -> list[dict]:
        return custom_repo.list_cases()

    @app.post("/v1/custom-cases")
    def create_custom_case(body: CustomCaseCreate, actor: Actor = Depends(get_actor)):
        if actor.role != "maker":
            raise HTTPException(status_code=403, detail="Only a maker can create custom cases")
        spec = body.spec
        case_id = body.case_id or spec.case_id
        existing = {c["case_id"] for c in custom_repo.list_cases()}
        try:
            case_id = _generate_case_id(existing, case_id)
        except ValueError as exc:
            raise HTTPException(status_code=409 if "already exists" in str(exc) else 422, detail=str(exc)) from exc
        spec.case_id = case_id

        result = build_custom_exc_case(spec, case_id=case_id, ref_data=ref_data)
        bundle = result["bundle"]
        label = result["label"]

        xsd_errors = validate_custom_case(result, xsd_dir)
        if xsd_errors:
            raise HTTPException(status_code=422, detail={"title": "XSD validation failed", "errors": xsd_errors})

        now = _iso_now()
        payload = {
            "case_id": case_id,
            "spec": spec.model_dump(mode="json"),
            "bundle": bundle.model_dump(mode="json"),
            "label": label.model_dump(mode="json"),
            "created_at": now,
            "updated_at": now,
            "is_custom": True,
            "investigated": False,
        }
        custom_repo.save_case(payload)

        # Register in live lookup dicts so investigate works for custom IDs.
        bundles_by_id[case_id] = bundle
        labels_by_id[case_id] = label

        return payload

    @app.get("/v1/custom-cases/{case_id}")
    def get_custom_case(case_id: str, _: Actor = Depends(get_actor)):
        case = custom_repo.get_case(case_id)
        if case is None:
            return problem_response(404, "case_not_found", "Not Found", f"Unknown custom case {case_id}")
        return case

    @app.put("/v1/custom-cases/{case_id}")
    def update_custom_case(case_id: str, body: CustomCaseUpdate, actor: Actor = Depends(get_actor)):
        if actor.role != "maker":
            raise HTTPException(status_code=403, detail="Only a maker can edit custom cases")
        existing = custom_repo.get_case(case_id)
        if existing is None:
            return problem_response(404, "case_not_found", "Not Found", f"Unknown custom case {case_id}")
        if existing.get("investigated"):
            return problem_response(409, "case_investigated", "Conflict", "Cannot edit a case that has been investigated")

        spec = body.spec
        spec.case_id = case_id
        result = build_custom_exc_case(spec, case_id=case_id, ref_data=ref_data)
        bundle = result["bundle"]
        label = result["label"]

        xsd_errors = validate_custom_case(result, xsd_dir)
        if xsd_errors:
            raise HTTPException(status_code=422, detail={"title": "XSD validation failed", "errors": xsd_errors})

        now = _iso_now()
        payload = {
            "case_id": case_id,
            "spec": spec.model_dump(mode="json"),
            "bundle": bundle.model_dump(mode="json"),
            "label": label.model_dump(mode="json"),
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "is_custom": True,
            "investigated": existing.get("investigated", False),
        }
        custom_repo.save_case(payload)
        bundles_by_id[case_id] = bundle
        labels_by_id[case_id] = label
        return payload

    @app.delete("/v1/custom-cases/{case_id}")
    def delete_custom_case(case_id: str, actor: Actor = Depends(get_actor)):
        if actor.role != "maker":
            raise HTTPException(status_code=403, detail="Only a maker can delete custom cases")
        existing = custom_repo.get_case(case_id)
        if existing is None:
            return problem_response(404, "case_not_found", "Not Found", f"Unknown custom case {case_id}")
        if existing.get("investigated"):
            return problem_response(409, "case_investigated", "Conflict", "Cannot delete a case that has been investigated")
        removed = custom_repo.delete_case(case_id)
        bundles_by_id.pop(case_id, None)
        labels_by_id.pop(case_id, None)
        return {"deleted": removed}

    @app.post("/v1/dataset/generate")
    def generate_dataset_endpoint(body: GenerateRequest | None = None, actor: Actor = Depends(get_actor)):
        """Regenerate the seeded 126-case corpus deterministically and reload registries."""
        if actor.role != "maker":
            raise HTTPException(status_code=403, detail="Only a maker can regenerate the seeded corpus")
        seed = body.seed if body is not None else 42
        generate_dataset(seed=seed, out_dir=data_dir)
        bundles2, labels2, ref_data2, runbooks2 = load_dataset(data_dir)
        nonlocal_bundles = {b.case_id: b for b in bundles2}
        nonlocal_labels = {l.case_id: l for l in labels2}
        bundles_by_id.clear()
        bundles_by_id.update(nonlocal_bundles)
        labels_by_id.clear()
        labels_by_id.update(nonlocal_labels)
        # Re-register persisted custom cases so they remain investigable after regeneration.
        for custom in custom_repo.list_cases():
            custom_id = custom.get("case_id")
            if not custom_id or custom_id in bundles_by_id:
                continue
            try:
                bundles_by_id[custom_id] = CaseBundle.model_validate(custom["bundle"])
                labels_by_id[custom_id] = CaseLabel.model_validate(custom["label"])
            except (KeyError, ValueError):
                continue
        if isinstance(workflow._llm, ScriptedLLMClient):
            workflow._llm._labels = labels_by_id
        return {
            "seed": seed,
            "total_cases": len(labels2),
            "clean_cases": sum(1 for l in labels2 if l.is_clean_control),
            "exception_cases": sum(1 for l in labels2 if not l.is_clean_control),
        }

    # --- investigate ---
    @app.post("/v1/cases/{case_id}/investigate")
    def investigate_case(case_id: str, actor: Actor = Depends(get_actor)):
        bundle = bundles_by_id.get(case_id)
        if bundle is None:
            return problem_response(404, "case_not_found", "Not Found", f"Unknown case {case_id}")
        match = engine.reconcile_case(bundle, ref_data)
        if match.matched:
            return problem_response(409, "clean_case_no_workflow", "Clean Case", "Clean controls never enter LLM workflow")
        run = workflow.run_case(bundle, match)
        state = run.final_state
        repo.save_case(state)
        custom = custom_repo.get_case(case_id)
        if custom is not None:
            custom_repo.save_case({**custom, "investigated": True, "updated_at": _iso_now()})
        findings_summary = [
            {
                "rule_id": f.rule_id,
                "category": f.category.value,
                "status": f.status.value,
                "reason_code": f.reason_code.value,
                "summary": f.summary,
                "confidence": str(f.confidence),
                "evidence_refs": [r.ref for r in f.evidence_refs],
            }
            for f in match.findings
        ]
        repo.append_event(
            case_id, "workflow_completed", actor.actor_id,
            {"state": state.state.value, "llm_calls": state.llm_calls_used, "backend": run.backend, "findings_summary": findings_summary},
            model_version="scripted-deterministic-v1",
        )
        return Response(
            content=state.model_dump_json(),
            media_type="application/json",
            headers={"ETag": f'"{state.version}"'},
        )

    @app.get("/v1/cases/{case_id}")
    def get_case(case_id: str, _: Actor = Depends(get_actor)):
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not investigated yet")
        return Response(
            content=state.model_dump_json(),
            media_type="application/json",
            headers={"ETag": f'"{state.version}"'},
        )

    @app.post("/v1/cases/{case_id}/decision")
    def decide_case(
        case_id: str,
        body: DecisionRequest,
        if_match: str | None = Header(default=None),
        actor: Actor = Depends(get_actor),
    ):
        if actor.role != "checker":
            return problem_response(403, "checker_required", "Forbidden", "Only a checker can record a decision")
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not found")
        if not if_match:
            return problem_response(412, "precondition_required", "If-Match Required", "Send ETag version in If-Match")
        try:
            expected_ver = int(if_match.strip().strip('"'))
        except ValueError:
            return problem_response(400, "invalid_etag", "Bad Request", f"Invalid If-Match header: {if_match}")
        if expected_ver != state.version:
            return problem_response(
                412, "version_mismatch", "Precondition Failed",
                f"Expected version {expected_ver}, current version is {state.version}",
            )
        if state.state != CaseState.AWAITING_HUMAN:
            return problem_response(
                409, "case_not_awaiting_human", "Conflict",
                f"Case {case_id} is in state {state.state.value}",
            )

        prop_hash = compute_proposal_hash(state)
        decision = HumanDecision(
            actor=actor.actor_id,
            role=actor.role,
            outcome=body.outcome,
            case_version=state.version,
            proposal_hash=prop_hash,
            edited_draft=body.edited_draft,
            note=_redact(body.note),
            decided_at=datetime.now(UTC),
        )
        updated = state.model_copy(update={"decision": decision, "version": state.version + 1})

        if body.outcome in {DecisionOutcome.APPROVE, DecisionOutcome.EDIT}:
            try:
                exec_rec, replayed = get_execution_adapter().execute(updated, repo)
            except UnauthorizedExecutionError as exc:
                return problem_response(403, "unauthorized_execution", "Forbidden", str(exc))
            updated = updated.model_copy(update={"state": CaseState.EXECUTED, "execution": exec_rec})
            repo.append_event(
                case_id, "decision_recorded", actor.actor_id,
                {"outcome": body.outcome.value, "proposal_hash": prop_hash, "replayed": replayed},
            )
        elif body.outcome == DecisionOutcome.REJECT:
            updated = updated.model_copy(update={"state": CaseState.REJECTED})
            repo.append_event(case_id, "decision_recorded", actor.actor_id, {"outcome": "reject"})
        else:
            updated = updated.model_copy(update={"state": CaseState.ESCALATED, "escalation_reason": _redact(body.note or "Human escalation")})
            repo.append_event(case_id, "decision_recorded", actor.actor_id, {"outcome": "escalate"})

        try:
            repo.save_case(updated, expected_version=expected_ver)
        except VersionConflictError as exc:
            return problem_response(412, "version_mismatch", "Precondition Failed", str(exc))

        return Response(
            content=updated.model_dump_json(),
            media_type="application/json",
            headers={"ETag": f'"{updated.version}"'},
        )

    @app.get("/v1/cases/{case_id}/events")
    def get_events(case_id: str, _: Actor = Depends(get_actor)) -> list[dict]:
        return [e.model_dump(mode="json") for e in repo.list_events(case_id)]

    @app.get("/v1/cases/{case_id}/repair-diff")
    def get_repair_diff(case_id: str, _: Actor = Depends(get_actor)):
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not found")
        if state.repair is None or state.evidence_pack is None:
            return problem_response(404, "no_repair_proposal", "Not Found", f"No repair proposal for case {case_id}")
        bundle = bundles_by_id.get(case_id)
        rows = build_repair_diff(state.repair, state.evidence_pack, bundle)
        return {
            "case_id": case_id,
            "version": state.version,
            "proposal_hash": compute_proposal_hash(state),
            "template_id": state.repair.template_id.value,
            "changes": rows,
        }

    @app.get("/v1/cases/{case_id}/audit-verify")
    def get_audit_verify(case_id: str, actor: Actor = Depends(get_actor)):
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not found")
        if not isinstance(repo, SQLiteRepository):
            return problem_response(500, "audit_verify_unavailable", "Internal Error", "audit-verify requires SQLite storage")
        report = repo.verify_event_chain(case_id)
        return {"case_id": case_id, **report}

    @app.get("/v1/analytics")
    def get_analytics(_: Actor = Depends(get_actor)):
        if not isinstance(repo, SQLiteRepository):
            return problem_response(500, "analytics_unavailable", "Internal Error", "analytics requires SQLite storage")
        return repo.get_analytics()

    @app.get("/v1/findings")
    def list_findings(
        status: str | None = None,
        rule_id: str | None = None,
        category: str | None = None,
        case_id: str | None = None,
        limit: int = 200,
        _: Actor = Depends(get_actor),
    ):
        if not isinstance(repo, SQLiteRepository):
            return problem_response(500, "findings_unavailable", "Internal Error", "findings requires SQLite storage")
        items = repo.list_findings(
            status=status,
            rule_id=rule_id,
            category=category,
            case_id=case_id,
            limit=limit,
        )
        return {"count": len(items), "findings": items}

    @app.get("/v1/export/findings.csv")
    def export_findings_csv(
        status: str | None = None,
        rule_id: str | None = None,
        category: str | None = None,
        case_id: str | None = None,
        limit: int = 500,
        _: Actor = Depends(get_actor),
    ):
        import csv
        import io

        if not isinstance(repo, SQLiteRepository):
            return problem_response(500, "export_unavailable", "Internal Error", "CSV export requires SQLite storage")
        items = repo.list_findings(status=status, rule_id=rule_id, category=category, case_id=case_id, limit=limit)

        def _csv_safe(val: object) -> str:
            text = "" if val is None else str(val)
            return f"'{text}" if text and text[0] in ("=", "+", "-", "@", "\t", "\r") else text

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["case_id", "state", "recorded_at", "rule_id", "category", "status", "reason_code", "summary", "confidence", "evidence_refs"])
        for row in items:
            refs = "; ".join(str(r) for r in (row.get("evidence_refs") or []))
            writer.writerow([
                _csv_safe(row.get("case_id")),
                _csv_safe(row.get("state")),
                _csv_safe(row.get("recorded_at")),
                _csv_safe(row.get("rule_id")),
                _csv_safe(row.get("category")),
                _csv_safe(row.get("status")),
                _csv_safe(row.get("reason_code")),
                _csv_safe(row.get("summary")),
                _csv_safe(row.get("confidence")),
                _csv_safe(refs),
            ])
        return PlainTextResponse(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="findings.csv"'},
        )

    @app.get("/v1/cases/{case_id}/export")
    def export_case_bundle(case_id: str, _: Actor = Depends(get_actor)):
        """Export a single tamper-evident JSON audit bundle for a case."""
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not found")
        events = [e.model_dump(mode="json") for e in repo.list_events(case_id)]
        audit_check = repo.verify_event_chain(case_id) if isinstance(repo, SQLiteRepository) else None
        findings = repo.list_findings(case_id=case_id, limit=500) if isinstance(repo, SQLiteRepository) else []
        bundle = bundles_by_id.get(case_id)
        repair_diff = (
            {
                "proposal_hash": compute_proposal_hash(state),
                "template_id": state.repair.template_id.value,
                "changes": build_repair_diff(state.repair, state.evidence_pack, bundle),
            }
            if state.repair is not None and state.evidence_pack is not None
            else None
        )
        return {
            "case_id": case_id,
            "exported_at": _iso_now(),
            "case_state": state.model_dump(mode="json"),
            "proposal_hash": compute_proposal_hash(state),
            "repair_diff": repair_diff,
            "findings": findings,
            "events": events,
            "audit_verify": audit_check,
        }

    @app.get("/v1/cases/{case_id}/artifact")
    def get_artifact(case_id: str, _: Actor = Depends(get_actor)):
        state = repo.get_case(case_id)
        if state is None:
            return problem_response(404, "case_not_found", "Not Found", f"Case {case_id} not found")
        if state.validation and state.validation.artifact_xml:
            return PlainTextResponse(content=state.validation.artifact_xml, media_type="application/xml")
        if state.draft:
            return PlainTextResponse(content=f"Subject: {state.draft.subject}\n\n{state.draft.body}")
        return problem_response(404, "no_artifact", "Not Found", f"No artifact for case {case_id}")

    return app
