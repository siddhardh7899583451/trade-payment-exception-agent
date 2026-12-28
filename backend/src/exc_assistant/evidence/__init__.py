"""Read-only evidence pack builder and strict evidence-reference resolver."""

from exc_assistant.evidence.pack_builder import build_evidence_pack
from exc_assistant.evidence.ref_resolver import validate_evidence_refs

__all__ = ["build_evidence_pack", "validate_evidence_refs"]
