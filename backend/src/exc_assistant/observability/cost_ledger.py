"""Per-case token and cost ledger (configurable price table; $0.00 in scripted mode)."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from exc_assistant.llm.client import LLMCallRecord


class CostSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    total_calls: int
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal


class CostLedger:
    """Tracks token consumption and USD cost per case."""

    def __init__(
        self,
        price_in_per_1k: Decimal = Decimal("0.0000"),
        price_out_per_1k: Decimal = Decimal("0.0000"),
    ) -> None:
        self._p_in = price_in_per_1k
        self._p_out = price_out_per_1k
        self._records: list[LLMCallRecord] = []

    def record(self, rec: LLMCallRecord) -> None:
        self._records.append(rec)

    def summarize_case(self, case_id: str) -> CostSummary:
        rows = [r for r in self._records if r.case_id == case_id]
        tin = sum(r.tokens_in for r in rows)
        tout = sum(r.tokens_out for r in rows)
        if any(r.model_id.startswith("scripted") for r in rows):
            cost = Decimal("0.0000")
        else:
            cost = (
                (Decimal(tin) / Decimal("1000")) * self._p_in
                + (Decimal(tout) / Decimal("1000")) * self._p_out
            ).quantize(Decimal("0.0001"))
        return CostSummary(
            case_id=case_id,
            total_calls=len(rows),
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost,
        )
