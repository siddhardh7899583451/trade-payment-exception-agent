"""Orchestrator connecting canonical ingestion to pure deterministic rule modules."""

import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

from exc_assistant.config.priority import DEFAULT_PRIORITY_CONFIG, PriorityConfig
from exc_assistant.config.tolerances import DEFAULT_TOLERANCE_CONFIG, ToleranceConfig
from exc_assistant.engine.findings import build_investigation_findings
from exc_assistant.engine.integrity import validate_case_integrity
from exc_assistant.engine.payment_rules import evaluate_payment_case
from exc_assistant.engine.trade_rules import evaluate_trade_case
from exc_assistant.ingest.canonicalizer import canonicalize_attachments
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.enums import ExceptionCode, Severity
from exc_assistant.models.exception import (
    EvidenceRefItem,
    ExceptionRecord,
    InvestigationFinding,
    MatchResult,
    ReconciliationSummary,
)
from exc_assistant.models.labels import CaseBundle
from exc_assistant.models.payment import PaymentMessage
from exc_assistant.models.reference import ReferenceData


class ReconciliationEngine:
    """Pure deterministic reconciliation engine. Clean controls NEVER call an LLM."""

    def __init__(
        self,
        xsd_dir: Path | str = Path("data/xsd"),
        tolerance_config: ToleranceConfig = DEFAULT_TOLERANCE_CONFIG,
        priority_config: PriorityConfig = DEFAULT_PRIORITY_CONFIG,
    ) -> None:
        self._validator = XsdValidator(xsd_dir)
        self._tol = tolerance_config
        self._pri = priority_config

    def reconcile_case(self, bundle: CaseBundle, ref_data: ReferenceData) -> MatchResult:
        exceptions: list[ExceptionRecord] = []
        messages: list[PaymentMessage] = []
        integrity_findings: tuple[InvestigationFinding, ...] = ()

        if bundle.trades:
            exceptions.extend(
                evaluate_trade_case(
                    bundle.case_id,
                    bundle.trades,
                    bundle.confirmations,
                    ref_data,
                    bundle.reference_now,
                    self._tol,
                    self._pri,
                )
            )

        if bundle.payment_instructions or bundle.raw_messages:
            messages, parse_errors = canonicalize_attachments(
                bundle.raw_messages, xsd_validator=self._validator
            )
            if parse_errors:
                for i, err in enumerate(parse_errors, start=1):
                    exceptions.append(
                        ExceptionRecord(
                            exception_id=f"{bundle.case_id}-MAN-{i:02d}",
                            case_id=bundle.case_id,
                            category=bundle.category,
                            code=ExceptionCode.NEEDS_MANUAL,
                            severity=Severity.HIGH,
                            priority_score=50,
                            eur_equivalent=Decimal("0.00"),
                            hours_to_cutoff=Decimal("0.00"),
                            summary=err,
                            evidence_refs=(
                                EvidenceRefItem(
                                    ref=f"case:{bundle.case_id}",
                                    field="parse_error",
                                    raw_value=err,
                                ),
                            ),
                            detected_at=bundle.reference_now,
                            rules_version=self._tol.rules_version,
                            taxonomy_version=self._pri.taxonomy_version,
                        )
                    )
            integrity_findings = validate_case_integrity(bundle, messages)
            for i, finding in enumerate(integrity_findings, start=1):
                exceptions.append(
                    ExceptionRecord(
                        exception_id=f"{bundle.case_id}-INT-{i:02d}",
                        case_id=bundle.case_id,
                        category=bundle.category,
                        code=ExceptionCode.NEEDS_MANUAL,
                        severity=Severity.HIGH,
                        priority_score=50,
                        eur_equivalent=Decimal("0.00"),
                        hours_to_cutoff=Decimal("0.00"),
                        summary=f"[{finding.reason_code.value}] {finding.summary}",
                        evidence_refs=finding.evidence_refs,
                        detected_at=bundle.reference_now,
                        rules_version=self._tol.rules_version,
                        taxonomy_version=self._pri.taxonomy_version,
                    )
                )
            if bundle.payment_instructions:
                exceptions.extend(
                    evaluate_payment_case(
                        bundle.case_id,
                        bundle.payment_instructions,
                        messages,
                        bundle.prior_processed_uetrs,
                        ref_data,
                        bundle.reference_now,
                        self._tol,
                        self._pri,
                    )
                )

        findings = build_investigation_findings(
            bundle,
            messages,
            ref_data,
            self._tol,
            integrity_findings=integrity_findings,
        )
        confidence = min((f.confidence for f in findings), default=Decimal("1.00"))
        matched = len(exceptions) == 0
        return MatchResult(
            case_id=bundle.case_id,
            category=bundle.category,
            matched=matched,
            exceptions=tuple(exceptions),
            llm_required=not matched,
            findings=findings,
            confidence=confidence,
        )

    def reconcile_batch(
        self, bundles: list[CaseBundle], ref_data: ReferenceData
    ) -> ReconciliationSummary:
        start = time.perf_counter()
        results = [self.reconcile_case(b, ref_data) for b in bundles]
        elapsed = time.perf_counter() - start
        counts: Counter[str] = Counter()
        for r in results:
            for code in r.exception_codes:
                counts[code.value] += 1
        clean_count = sum(1 for r in results if r.matched)
        return ReconciliationSummary(
            total_cases=len(results),
            clean_cases=clean_count,
            exception_cases=len(results) - clean_count,
            total_exception_records=sum(len(r.exceptions) for r in results),
            runtime_seconds=round(elapsed, 4),
            counts_by_code=dict(sorted(counts.items())),
            results=tuple(results),
        )
