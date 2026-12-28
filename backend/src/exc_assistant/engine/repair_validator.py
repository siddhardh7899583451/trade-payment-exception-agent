"""Deterministic repair validator: evidence binding, format rules, XSD, and engine re-run."""

from decimal import Decimal, InvalidOperation
from pathlib import Path

from exc_assistant.config.priority import DEFAULT_PRIORITY_CONFIG
from exc_assistant.config.tolerances import DEFAULT_TOLERANCE_CONFIG
from exc_assistant.engine.payment_rules import evaluate_payment_case
from exc_assistant.engine.repair_catalog import get_template_spec
from exc_assistant.engine.validators import is_valid_bic, is_valid_iban
from exc_assistant.evidence.ref_resolver import validate_bound_inputs
from exc_assistant.ingest.iso20022_parser import parse_iso20022_message
from exc_assistant.ingest.xml_generators import (
    generate_camt056_cancel,
    generate_corrected_pacs008,
)
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.enums import ExceptionCode
from exc_assistant.models.labels import CaseBundle
from exc_assistant.models.reference import ReferenceData
from exc_assistant.models.workflow import (
    EvidencePack,
    RepairProposal,
    RootCauseOutput,
    ValidationResult,
)


def _to_decimal(value: str) -> Decimal | None:
    """Parse a value that may carry a currency code/symbol or thousands separators."""
    text = str(value).strip()
    for token in ("EUR", "USD", "GBP", "JPY", "CAD", "AUD", "CHF", "INR", "€", "$", "£"):
        text = text.replace(token, "")
    text = text.replace(",", "").replace(" ", "")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _numerically_equal(left: str, right: str) -> bool:
    """True when two evidence renderings are the same number (e.g. '490' vs '490.00').

    Non-numeric values (IDs, IBANs, BICs, refs) always require an exact string match,
    so this cannot accept an invented or altered identifier/account number.
    """
    left_dec, right_dec = _to_decimal(left), _to_decimal(right)
    return left_dec is not None and right_dec is not None and left_dec == right_dec


def _check_values_match_evidence(proposal: RepairProposal, pack: EvidencePack) -> list[str]:
    """Ensure non-constant values match an actual value stored under their cited source_ref."""
    errors: list[str] = []
    values_by_ref: dict[str, set[str]] = {}
    for item in pack.items:
        values_by_ref.setdefault(item.ref, set()).add(item.raw_value)
    for rb in pack.runbook_refs:
        values_by_ref.setdefault(rb, set())

    for name, bound in proposal.inputs.items():
        if bound.source_ref.startswith("CONST:") or name == "case_id":
            continue
        allowed_vals = values_by_ref.get(bound.source_ref)
        if allowed_vals is None:
            errors.append(f"Unknown source_ref '{bound.source_ref}' for input '{name}'")
        elif allowed_vals and bound.value not in allowed_vals and not any(
            _numerically_equal(bound.value, allowed) for allowed in allowed_vals
        ):
            allowed_preview = ", ".join(repr(a) for a in sorted(allowed_vals)[:6])
            if len(allowed_vals) > 6:
                allowed_preview += ", ..."
            errors.append(
                f"Invented/modified value '{bound.value}' for '{name}' does not match evidence at "
                f"{bound.source_ref} (allowed values at that ref: {allowed_preview}); copy a value that "
                f"actually appears on the cited ref."
            )
    return errors


def validate_repair_proposal(
    proposal: RepairProposal,
    root_cause: RootCauseOutput,
    pack: EvidencePack,
    bundle: CaseBundle,
    ref_data: ReferenceData,
    *,
    xsd_dir: Path | str = Path("data/xsd"),
) -> ValidationResult:
    """Validate proposal allowlist, evidence-bound values, IBAN/BIC, XSD, and simulated re-run."""
    errors: list[str] = []
    spec = get_template_spec(proposal.template_id)

    # 1. Template allowed for root cause
    if root_cause.code not in spec.allowed_root_causes:
        errors.append(
            f"Template {proposal.template_id.value} not allowed for root cause {root_cause.code.value}"
        )

    # 2. All evidence refs exist and values agree verbatim with evidence
    refs_ok, ref_errs = validate_bound_inputs(proposal.inputs, pack)
    if not refs_ok:
        errors.extend(ref_errs)
    errors.extend(_check_values_match_evidence(proposal, pack))

    if errors:
        return ValidationResult(passed=False, errors=tuple(errors))

    artifact_xml: str | None = None
    xsd_valid: bool | None = None

    # 3. Payment repair artifact generation + XSD + simulated deterministic re-check
    if bundle.payment_instructions and spec.artifact_type in {"pacs.008", "camt.056"}:
        inst = bundle.payment_instructions[0]
        if spec.requires_valid_iban and not is_valid_iban(inst.creditor_iban):
            errors.append(f"Repaired instruction IBAN invalid: {inst.creditor_iban}")
        if spec.requires_valid_bic and not is_valid_bic(inst.creditor_bic):
            errors.append(f"Repaired instruction BIC invalid: {inst.creditor_bic}")

        validator = XsdValidator(xsd_dir)
        if spec.artifact_type == "pacs.008":
            artifact_xml = generate_corrected_pacs008(inst)
            xsd_res = validator.validate(artifact_xml, "pacs.008")
            xsd_valid = xsd_res.valid
            if not xsd_res.valid:
                errors.extend(f"XSD pacs.008 error: {e}" for e in xsd_res.errors)
            else:
                # Re-run deterministic payment rules on the simulated repaired message
                repaired_msg = parse_iso20022_message(artifact_xml, "pacs.008", source_id="simulated_repair")
                sim_excs = evaluate_payment_case(
                    bundle.case_id,
                    (inst,),
                    [repaired_msg],
                    (),
                    ref_data,
                    bundle.reference_now,
                    DEFAULT_TOLERANCE_CONFIG,
                    DEFAULT_PRIORITY_CONFIG,
                )
                # Cut-off misses are handled by USE_NEXT_CUTOFF, not pacs.008 content fixes
                blocking = [
                    e.code.value for e in sim_excs if e.code != ExceptionCode.PAY_CUTOFF_MISSED
                ]
                if blocking:
                    errors.append(f"Simulated post-repair engine still flagged: {blocking}")

        elif spec.artifact_type == "camt.056":
            orgnl_msg_id = f"PACS008-{bundle.case_id}"
            for item in pack.items:
                if item.ref.startswith("msg:PACS008"):
                    orgnl_msg_id = item.ref.split(":", 1)[1]
                    break
            artifact_xml = generate_camt056_cancel(inst, orgnl_msg_id=orgnl_msg_id)
            xsd_res = validator.validate(artifact_xml, "camt.056")
            xsd_valid = xsd_res.valid
            if not xsd_res.valid:
                errors.extend(f"XSD camt.056 error: {e}" for e in xsd_res.errors)

    return ValidationResult(
        passed=(len(errors) == 0),
        errors=tuple(errors),
        artifact_xml=artifact_xml,
        xsd_valid=xsd_valid,
    )


def build_repair_diff(
    proposal: RepairProposal,
    pack: EvidencePack,
    bundle: CaseBundle | None = None,
) -> list[dict[str, str | None]]:
    """Build deterministic before/after repair comparison rows grounded in canonical evidence."""
    canonical: dict[str, str] = {}
    if bundle and bundle.payment_instructions:
        inst = bundle.payment_instructions[0]
        canonical = {
            "instruction_id": inst.instruction_id,
            "uetr": inst.uetr,
            "amount": f"{inst.amount}",
            "currency": inst.currency,
            "debtor_name": inst.debtor_name,
            "creditor_name": inst.creditor_name,
            "creditor_iban": inst.creditor_iban,
            "creditor_bic": inst.creditor_bic,
            "charge_bearer": inst.charge_bearer,
            "value_date": inst.value_date.isoformat(),
        }

    evidence_by_ref = {item.ref: item.raw_value for item in pack.items}
    rows: list[dict[str, str | None]] = []
    for field_name in sorted(proposal.inputs):
        bound = proposal.inputs[field_name]
        original = canonical.get(field_name)
        if original is None and bound.source_ref in evidence_by_ref:
            original = evidence_by_ref[bound.source_ref]
        rows.append(
            {
                "field": field_name,
                "original": original,
                "proposed": bound.value,
                "source_ref": bound.source_ref,
                "reason": (
                    "unchanged"
                    if original is not None and original == bound.value
                    else f"proposed by {proposal.template_id.value}"
                ),
            }
        )
    return rows
