"""Verify every cited runbook section ID exists and its quote appears verbatim in the text."""

from exc_assistant.models.labels import RunbookSection


def validate_runbook_citation(
    section_id: str, quote: str, sections_by_id: dict[str, RunbookSection]
) -> tuple[bool, str]:
    sec = sections_by_id.get(section_id)
    if sec is None:
        return False, f"Unknown runbook section_id: {section_id}"
    norm_quote = " ".join(quote.split()).lower()
    norm_text = " ".join(sec.text.split()).lower()
    if not norm_quote or norm_quote not in norm_text:
        return False, f"Cited quote not found verbatim in {section_id}"
    return True, "ok"
