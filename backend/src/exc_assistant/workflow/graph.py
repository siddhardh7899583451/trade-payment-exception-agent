"""Bounded workflow orchestrator with checkpoint/resume and optional LangGraph detection."""

import importlib.util

from pydantic import BaseModel, ConfigDict

from exc_assistant.llm.client import LLMCallRecord, LLMClient
from exc_assistant.models.enums import CaseState
from exc_assistant.models.exception import MatchResult
from exc_assistant.models.labels import CaseBundle, RunbookSection
from exc_assistant.models.reference import ReferenceData
from exc_assistant.models.workflow import WorkflowState
from exc_assistant.tools.registry import ReadOnlyToolRegistry
from exc_assistant.workflow.checkpointer import InMemoryCheckpointer, WorkflowCheckpointer
from exc_assistant.workflow.nodes import (
    classify_root_cause_node,
    draft_message_node,
    load_exception_node,
    select_and_validate_repair_node,
)


class WorkflowRunResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    final_state: WorkflowState
    backend: str
    llm_calls: tuple[LLMCallRecord, ...] = ()
    invoked: bool = True


class ExceptionWorkflow:
    """Runs flagged exceptions through bounded nodes and pauses at AWAITING_HUMAN or ESCALATED.

    Clean controls (match.matched == True) are NEVER routed into LLM nodes.
    """

    def __init__(
        self,
        llm: LLMClient,
        ref_data: ReferenceData,
        *,
        runbooks: list[RunbookSection] | None = None,
        checkpointer: WorkflowCheckpointer | None = None,
        max_calls_per_case: int = 4,
        max_retries_per_node: int = 1,
    ) -> None:
        self._llm = llm
        self._ref_data = ref_data
        self._runbooks = runbooks or []
        self._cp: WorkflowCheckpointer = checkpointer or InMemoryCheckpointer()
        self._max_calls = max_calls_per_case
        self._max_retries = max_retries_per_node
        self.tools = ReadOnlyToolRegistry(ref_data, runbooks=self._runbooks)
        self.backend = (
            "langgraph-available-local-runner"
            if importlib.util.find_spec("langgraph")
            else "local-checkpointed"
        )

    def run_case(self, bundle: CaseBundle, match: MatchResult) -> WorkflowRunResult:
        if match.matched or not match.exceptions:
            raise ValueError(
                f"Clean case '{bundle.case_id}' must never invoke the AI investigation workflow"
            )

        call_log: list[LLMCallRecord] = []
        state = WorkflowState(case_id=bundle.case_id)
        self._cp.save(state)

        state = load_exception_node(
            state, bundle, match.exceptions, self._ref_data, self._runbooks, self.tools
        )
        self._cp.save(state)

        state = classify_root_cause_node(
            state, self._llm, call_log, max_calls=self._max_calls, max_retries=self._max_retries
        )
        self._cp.save(state)
        if state.state == CaseState.ESCALATED:
            return WorkflowRunResult(final_state=state, backend=self.backend, llm_calls=tuple(call_log))

        state = select_and_validate_repair_node(
            state,
            bundle,
            self._ref_data,
            self._llm,
            call_log,
            max_calls=self._max_calls,
            max_retries=self._max_retries,
        )
        self._cp.save(state)
        if state.state == CaseState.ESCALATED:
            return WorkflowRunResult(final_state=state, backend=self.backend, llm_calls=tuple(call_log))

        state = draft_message_node(state, self._llm, call_log, max_calls=self._max_calls)
        self._cp.save(state)
        return WorkflowRunResult(final_state=state, backend=self.backend, llm_calls=tuple(call_log))

    def load_checkpoint(self, case_id: str) -> WorkflowState | None:
        return self._cp.load(case_id)
