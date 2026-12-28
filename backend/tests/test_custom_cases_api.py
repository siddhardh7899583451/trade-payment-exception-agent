"""Tests for P2 custom synthetic Trade & Payment exception case API + dynamic registry."""

from exc_assistant.api.app import create_app
from exc_assistant.fixtures.custom_cases import PRESETS, ExcCustomCaseInput, build_custom_exc_case
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.paths import XSD_DIR
from fastapi.testclient import TestClient


def _make_client(tmp_path, role="maker"):
    data_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=data_dir)
    client = TestClient(create_app(db_path=tmp_path / "api.db", data_dir=data_dir, xsd_dir=XSD_DIR))
    token = "dev-maker-token" if role == "maker" else "dev-checker-token"
    client.headers = {**client.headers, "Authorization": f"Bearer {token}"}
    return client


def _spec(**overrides):
    base = ExcCustomCaseInput()
    data = base.model_dump(mode="json")
    data.update(overrides)
    return ExcCustomCaseInput(**data)


def test_benchmark_counts_preserved(tmp_path):
    data_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=data_dir)
    client = TestClient(create_app(db_path=tmp_path / "api.db", data_dir=data_dir, xsd_dir=XSD_DIR))
    client.headers = {**client.headers, "Authorization": "Bearer dev-maker-token"}
    r = client.post("/v1/ingest/batch")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_cases"] == 126, body
    assert body["clean_cases"] == 30, body
    assert body["exception_cases"] == 96, body


def test_all_presets_build_valid_bundle_label(tmp_path):
    data_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=data_dir)
    _bundles, _labels, ref_data, _runbooks = load_dataset(data_dir)
    from exc_assistant.ingest.xsd_validator import XsdValidator
    validator = XsdValidator(XSD_DIR)
    for scenario, meta in PRESETS.items():
        spec = _spec(scenario=scenario, case_type=meta["case_type"], case_id=f"custom-exc-{scenario}")
        result = build_custom_exc_case(spec, case_id=spec.case_id, ref_data=ref_data)
        bundle = result["bundle"]
        label = result["label"]
        assert bundle.case_id == spec.case_id
        assert bundle.category.value == meta["case_type"]
        assert label.case_id == spec.case_id
        assert label.is_clean_control == meta["is_clean"]
        if not meta["is_clean"]:
            assert label.expected_exception_codes[0].value == meta["code"]
            assert label.expected_root_cause.value == meta["root_cause"]
        errors = []
        for att in result.get("raw_messages", ()):
            if att.format == "xml" and att.msg_type in {"pacs.008", "pacs.002"}:
                res = validator.validate(att.content, att.msg_type)
                if not res.valid:
                    errors.extend(res.errors)
        assert not errors, f"{scenario}: {errors}"


def test_clean_preset_investigate_returns_409(tmp_path):
    client = _make_client(tmp_path, "maker")
    spec = _spec(scenario="clean-trade", case_type="trade", case_id="custom-exc-clean-trade")
    r = client.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200, r.text
    case_id = r.json()["case_id"]
    r = client.post(f"/v1/cases/{case_id}/investigate")
    assert r.status_code == 409, r.text
    assert r.json()["title"] == "Clean Case"


def test_api_create_list_get_update_delete_custom_case(tmp_path):
    client = _make_client(tmp_path, "maker")
    spec = _spec(
        scenario="trd-price-mismatch", case_type="trade", case_id="custom-exc-trd-test",
        trade_id="T-X-001", confirmation_price="50.00",
    )
    r = client.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200, r.text
    body = r.json()
    case_id = body["case_id"]
    assert case_id.startswith("custom-exc-")
    assert body["is_custom"] is True
    assert body["spec"]["scenario"] == "trd-price-mismatch"
    assert "created_at" in body and "updated_at" in body

    r = client.get("/v1/custom-cases")
    assert r.status_code == 200
    assert any(c["case_id"] == case_id for c in r.json())

    r = client.get(f"/v1/custom-cases/{case_id}")
    assert r.status_code == 200
    assert r.json()["case_id"] == case_id

    spec2 = _spec(scenario="trd-qty-mismatch", case_type="trade", case_id=case_id, trade_id="T-X-002")
    r = client.put(f"/v1/custom-cases/{case_id}", json={"spec": spec2.model_dump(mode="json")})
    assert r.status_code == 200, r.text
    assert r.json()["spec"]["scenario"] == "trd-qty-mismatch"

    r = client.delete(f"/v1/custom-cases/{case_id}")
    assert r.status_code == 200
    r = client.get(f"/v1/custom-cases/{case_id}")
    assert r.status_code == 404


def test_custom_exception_investigate_then_decision_flow(tmp_path):
    client = _make_client(tmp_path, "maker")
    spec = _spec(
        scenario="trd-price-mismatch", case_type="trade", case_id="custom-exc-flow",
        trade_id="T-FLOW-001", confirmation_price="99.00",
    )
    r = client.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200
    case_id = r.json()["case_id"]

    r = client.post(f"/v1/cases/{case_id}/investigate")
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["state"] == "AWAITING_HUMAN"
    etag = r.headers["etag"]

    checker = _make_client(tmp_path, "checker")
    r = checker.post(
        f"/v1/cases/{case_id}/decision",
        headers={"If-Match": etag},
        json={"outcome": "approve", "note": "approve test@example.com"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "EXECUTED"
    assert r.json()["decision"]["note"] == "approve [REDACTED_EMAIL]"

    r = checker.get(f"/v1/cases/{case_id}/events")
    assert r.status_code == 200
    assert len(r.json()) >= 2

    r = checker.post(
        f"/v1/cases/{case_id}/decision",
        headers={"If-Match": '"0"'},
        json={"outcome": "reject"},
    )
    assert r.status_code == 412


def test_custom_decision_reject_and_escalate(tmp_path):
    maker = _make_client(tmp_path, "maker")
    checker = _make_client(tmp_path, "checker")

    spec = _spec(scenario="pay-cutoff-missed", case_type="payment", case_id="custom-exc-reject")
    r = maker.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200
    case_id = r.json()["case_id"]
    r = maker.post(f"/v1/cases/{case_id}/investigate")
    assert r.status_code == 200
    etag = r.headers["etag"]
    r = checker.post(
        f"/v1/cases/{case_id}/decision",
        headers={"If-Match": etag},
        json={"outcome": "reject", "note": "rejected"},
    )
    assert r.status_code == 200
    assert r.json()["state"] == "REJECTED"

    spec2 = _spec(scenario="pay-cutoff-missed", case_type="payment", case_id="custom-exc-esc")
    r = maker.post("/v1/custom-cases", json={"spec": spec2.model_dump(mode="json")})
    assert r.status_code == 200
    case_id2 = r.json()["case_id"]
    r = maker.post(f"/v1/cases/{case_id2}/investigate")
    assert r.status_code == 200
    etag2 = r.headers["etag"]
    r = checker.post(
        f"/v1/cases/{case_id2}/decision",
        headers={"If-Match": etag2},
        json={"outcome": "escalate", "note": "needs review"},
    )
    assert r.status_code == 200
    assert r.json()["state"] == "ESCALATED"


def test_api_validation_errors_and_conflicts(tmp_path):
    client = _make_client(tmp_path, "maker")
    good = _spec(scenario="clean-trade", case_type="trade")
    r = client.post(
        "/v1/custom-cases",
        json={"spec": {**good.model_dump(mode="json"), "case_id": "bad-id!"}},
    )
    assert r.status_code == 422, r.text
    r1 = client.post("/v1/custom-cases", json={"spec": {**good.model_dump(mode="json"), "case_id": "custom-exc-dup"}})
    assert r1.status_code == 200
    r2 = client.post("/v1/custom-cases", json={"spec": {**good.model_dump(mode="json"), "case_id": "custom-exc-dup"}})
    assert r2.status_code == 409, r2.text
    r = client.get("/v1/custom-cases/custom-kyc-nope")
    assert r.status_code == 404
    r = client.post(
        "/v1/custom-cases",
        json={"spec": {"scenario": "trd-price-mismatch", "case_type": "payment"}},
    )
    assert r.status_code == 422, r.text


def test_api_role_enforcement(tmp_path):
    maker = _make_client(tmp_path, "maker")
    checker = _make_client(tmp_path, "checker")
    good = _spec(scenario="clean-trade", case_type="trade")
    r = checker.post("/v1/custom-cases", json={"spec": good.model_dump(mode="json")})
    assert r.status_code == 403, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["title"] == "Forbidden"

    # Custom-case writes and seeded regeneration are maker-only.
    r = maker.post("/v1/custom-cases", json={"spec": {**good.model_dump(mode="json"), "case_id": "custom-exc-role-check"}})
    assert r.status_code == 200, r.text
    cid = r.json()["case_id"]
    r = checker.put(f"/v1/custom-cases/{cid}", json={"spec": good.model_dump(mode="json")})
    assert r.status_code == 403, r.text
    r = checker.delete(f"/v1/custom-cases/{cid}")
    assert r.status_code == 403, r.text
    r = checker.post("/v1/dataset/generate", json={"seed": 42})
    assert r.status_code == 403, r.text

    # Maker cannot decide an investigated case (checker-only gate).
    spec = _spec(
        scenario="trd-price-mismatch", case_type="trade", case_id="custom-exc-decision-role",
        trade_id="T-ROLE-001", confirmation_price="99.00",
    )
    r = maker.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200, r.text
    r = maker.post(f"/v1/cases/{r.json()['case_id']}/investigate")
    assert r.status_code == 200, r.text
    etag = r.headers["etag"]
    r = maker.post(
        "/v1/cases/custom-exc-decision-role/decision",
        headers={"If-Match": etag},
        json={"outcome": "approve"},
    )
    assert r.status_code == 403, r.text


def test_edit_after_investigate_blocked(tmp_path):
    client = _make_client(tmp_path, "maker")
    spec = _spec(scenario="trd-price-mismatch", case_type="trade", case_id="custom-exc-edit-block",
                 trade_id="T-EDIT-001", confirmation_price="99.00")
    r = client.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200
    case_id = r.json()["case_id"]
    r = client.post(f"/v1/cases/{case_id}/investigate")
    assert r.status_code == 200, r.text
    r = client.put(f"/v1/custom-cases/{case_id}", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 409, r.text


def _js_exports(text: str) -> set[str]:
    import re
    names: set[str] = set()
    for m in re.finditer(r"export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", text):
        names.add(m.group(1))
    for m in re.finditer(r"export\s*\{([^}]*)\}", text):
        for part in m.group(1).split(","):
            part = part.strip()
            if not part:
                continue
            names.add(part.split(" as ")[-1].strip())
    return names


def test_frontend_js_imports_resolve_and_old_static_removed():
    """Catch module export mismatches that would break the zero-build ES-module frontend."""
    import re

    from exc_assistant.paths import BACKEND_DIR, FRONTEND_DIR

    js_dir = FRONTEND_DIR / "js"
    files = {p.name: p.read_text(encoding="utf-8") for p in js_dir.glob("*.js")}
    assert files, "frontend/js modules missing"
    exports = {name: _js_exports(text) for name, text in files.items()}
    for name, text in files.items():
        for m in re.finditer(r'import\s*\{([^}]*)\}\s*from\s*["\']\./([\w.-]+\.js)["\']', text):
            target = m.group(2)
            assert target in exports, f"{name} imports missing module {target}"
            for part in m.group(1).split(","):
                part = part.strip()
                if not part:
                    continue
                imported = part.split(" as ")[0].strip()
                assert imported in exports[target], f"{name} imports '{imported}' which {target} does not export"
    assert not (BACKEND_DIR / "src" / "exc_assistant" / "api" / "static" / "index.html").exists()


def test_frontend_served_and_assets_load(tmp_path):
    client = TestClient(create_app(db_path=tmp_path / "api.db"))
    r = client.get("/")
    assert r.status_code == 200
    text = r.text
    assert "api/static" not in text
    r = client.get("/assets/css/styles.css")
    assert r.status_code == 200
    r = client.get("/assets/js/main.js")
    assert r.status_code == 200


def test_dataset_generate_reload_deterministic(tmp_path):
    data_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=data_dir)
    client = TestClient(create_app(db_path=tmp_path / "api.db", data_dir=data_dir, xsd_dir=XSD_DIR))
    client.headers = {**client.headers, "Authorization": "Bearer dev-maker-token"}
    r1 = client.post("/v1/dataset/generate", json={"seed": 42})
    assert r1.status_code == 200
    assert r1.json()["seed"] == 42
    assert r1.json()["total_cases"] == 126
    # Non-default seed in the JSON body is honoured (not silently replaced by 42).
    r_seed = client.post("/v1/dataset/generate", json={"seed": 7})
    assert r_seed.status_code == 200, r_seed.text
    assert r_seed.json()["seed"] == 7
    assert r_seed.json()["total_cases"] == 126
    # Restore deterministic default pack before the batch check.
    r1 = client.post("/v1/dataset/generate", json={"seed": 42})
    assert r1.status_code == 200
    r2 = client.post("/v1/ingest/batch")
    assert r2.status_code == 200
    assert r2.json()["total_cases"] == 126
    assert r2.json()["clean_cases"] == 30
    assert r2.json()["exception_cases"] == 96

    # Custom cases stay investigable after the seeded corpus is regenerated.
    spec = _spec(
        scenario="trd-price-mismatch", case_type="trade", case_id="custom-exc-survives-regen",
        trade_id="T-REGEN-001", confirmation_price="99.00",
    )
    r = client.post("/v1/custom-cases", json={"spec": spec.model_dump(mode="json")})
    assert r.status_code == 200, r.text
    r = client.post("/v1/dataset/generate", json={"seed": 42})
    assert r.status_code == 200, r.text
    r = client.post("/v1/cases/custom-exc-survives-regen/investigate")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "AWAITING_HUMAN"
