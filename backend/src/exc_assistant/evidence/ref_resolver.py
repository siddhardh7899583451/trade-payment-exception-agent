"""Strict evidence-reference resolver rejecting any hallucinated or unknown ref."""

from exc_assistant.models.workflow import EvidenceBoundValue, EvidencePack


def validate_evidence_refs(
    cited_refs: tuple[str, ...] | list[str],
    pack: EvidencePack,
    *,
    require_non_empty: bool = True,
) -> tuple[bool, tuple[str, ...]]:
    """Return (valid, errors). Every cited ref must exist in pack.valid_refs."""
    if require_non_empty and not cited_refs:
        return False, ("No evidence references cited",)
    valid_set = pack.valid_refs
    invalid = [r for r in cited_refs if r not in valid_set]
    if invalid:
        return False, tuple(f"Unresolvable evidence ref: {r}" for r in invalid)
    return True, ()


def validate_bound_inputs(
    inputs: dict[str, EvidenceBoundValue],
    pack: EvidencePack,
) -> tuple[bool, tuple[str, ...]]:
    """Verify every repair input references an existing evidence item (or CONST: marker)."""
    valid_set = pack.valid_refs
    errors: list[str] = []
    for field_name, bound in inputs.items():
        if bound.source_ref.startswith("CONST:"):
            continue
        if bound.source_ref not in valid_set:
            errors.append(
                f"Repair input '{field_name}' cites unresolvable source_ref '{bound.source_ref}'"
            )
    return len(errors) == 0, tuple(errors)
