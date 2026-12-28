"""Read-only tool allowlist blocking write/execute actions during investigation."""

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from exc_assistant.models.labels import CaseBundle, RunbookSection
from exc_assistant.models.reference import ReferenceData

READ_ONLY_TOOLS: frozenset[str] = frozenset(
    {
        "get_trade",
        "get_confirmation",
        "get_payment_instruction",
        "get_ssi",
        "get_counterparty",
        "get_calendar",
        "search_runbook",
    }
)


class ToolAccessError(PermissionError):
    """Raised whenever an investigation node tries to invoke a disallowed or write tool."""


class ToolCallLog(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    node: str
    tool: str
    input_hash: str
    output_hash: str
    allowed: bool = True


def _digest(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


class ReadOnlyToolRegistry:
    """Allowlisted read-only tools with SHA-256 IO logging. Zero write tools exist here."""

    def __init__(self, ref_data: ReferenceData, runbooks: list[RunbookSection] | None = None) -> None:
        self._ref = ref_data
        self._runbooks = runbooks or []
        self.call_log: list[ToolCallLog] = []

    def invoke(self, case_id: str, node: str, tool_name: str, bundle: CaseBundle, **kwargs: Any) -> Any:
        if tool_name not in READ_ONLY_TOOLS:
            self.call_log.append(
                ToolCallLog(
                    case_id=case_id,
                    node=node,
                    tool=tool_name,
                    input_hash=_digest(kwargs),
                    output_hash="DENIED",
                    allowed=False,
                )
            )
            raise ToolAccessError(f"Tool '{tool_name}' is blocked during investigation (read-only allowlist)")

        out: Any
        if tool_name == "get_trade":
            tid = kwargs.get("trade_id")
            out = [t.model_dump(mode="json") for t in bundle.trades if tid is None or t.trade_id == tid]
        elif tool_name == "get_confirmation":
            tid = kwargs.get("trade_id")
            out = [c.model_dump(mode="json") for c in bundle.confirmations if tid is None or c.trade_id == tid]
        elif tool_name == "get_payment_instruction":
            iid = kwargs.get("instruction_id")
            out = [p.model_dump(mode="json") for p in bundle.payment_instructions if iid is None or p.instruction_id == iid]
        elif tool_name == "get_ssi":
            cp, ccy = kwargs.get("counterparty_id"), kwargs.get("currency")
            out = [
                s.model_dump(mode="json")
                for s in self._ref.ssis
                if (cp is None or s.counterparty_id == cp) and (ccy is None or s.currency == ccy)
            ]
        elif tool_name == "get_counterparty":
            cp = kwargs.get("counterparty_id")
            match = self._ref.counterparties.get(cp) if cp else None
            out = match.model_dump(mode="json") if match else None
        elif tool_name == "get_calendar":
            ccy = kwargs.get("currency", "EUR")
            rule = self._ref.cutoff_rules.get(ccy)
            out = rule.model_dump(mode="json") if rule else None
        elif tool_name == "search_runbook":
            code = kwargs.get("code", "")
            out = [
                r.model_dump(mode="json")
                for r in self._runbooks
                if not code or code in r.applicable_codes
            ]
        else:  # pragma: no cover
            raise ToolAccessError(f"Unhandled tool '{tool_name}'")

        self.call_log.append(
            ToolCallLog(
                case_id=case_id,
                node=node,
                tool=tool_name,
                input_hash=_digest(kwargs),
                output_hash=_digest(out),
                allowed=True,
            )
        )
        return out
