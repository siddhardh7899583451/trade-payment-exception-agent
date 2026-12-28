"""LLM client protocol, LiteLLM adapter (lazy import), and deterministic scripted client."""

from exc_assistant.llm.client import LLMCallRecord, LLMClient, LLMOutputError
from exc_assistant.llm.litellm_adapter import LiteLLMClient
from exc_assistant.llm.scripted import FaultMode, ScriptedLLMClient

__all__ = [
    "FaultMode",
    "LLMCallRecord",
    "LLMClient",
    "LLMOutputError",
    "LiteLLMClient",
    "ScriptedLLMClient",
]
