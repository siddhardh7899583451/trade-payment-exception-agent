"""RFC 7807 / application/problem+json error helpers.

Every problem response keeps the technical ``detail`` for API consumers and
tests, and additionally carries ``user_message`` (plain English) and
``suggested_action`` (the next recovery step) for the web console.
"""

from fastapi.responses import JSONResponse

# Human-first recovery guidance keyed by HTTP status.
_GUIDANCE: dict[int, tuple[str, str]] = {
    400: ("The request could not be understood.", "Check the highlighted fields and try again."),
    401: ("Please sign in to continue.", "Use the role switch in the top bar, then retry."),
    403: ("Your current role cannot perform this action.", "Switch to the required role in the top bar, then retry."),
    404: ("That item could not be found.", "Refresh the queue and try again."),
    409: ("This case changed or is not in the right state for that action.", "Reload the case to see the latest version, then try again."),
    412: ("This case was updated by someone else while you had it open.", "Click Reload to load the latest version, then try again."),
    413: ("That payload is too large.", "Remove large content and try again."),
    422: ("Some details need attention before this can be saved.", "Fix the highlighted fields and try again."),
    429: ("Too many attempts in a short period.", "Wait a few seconds, then retry."),
    500: ("The local server hit an unexpected problem.", "Check the minimized server window for details, then retry."),
}

# Code-specific overrides for the most common workflow conflicts.
_CODE_GUIDANCE: dict[str, tuple[str, str]] = {
    "checker_required": (
        "Only a Checker can record the final decision.",
        "Switch to Checker role in the top bar, then click the decision button again.",
    ),
    "case_investigated": (
        "This case has already been investigated and can no longer be edited or deleted.",
        "Open it from the queue to inspect the investigation instead.",
    ),
    "clean_case_no_workflow": (
        "This is a clean control case, so it needs no investigation or repair.",
        "Pick a case flagged as an exception from the queue.",
    ),
    "version_mismatch": (
        "Someone updated this case while you were viewing it.",
        "Click Reload to see the latest version, then approve or reject again.",
    ),
    "precondition_required": (
        "The case version stamp is missing, so the decision was not saved.",
        "Reload the case and try the decision again.",
    ),
    "unauthorized_execution": (
        "The mock transfer was not executed because approval is missing or does not match the proposed fix.",
        "Have a Checker approve the current proposed fix, then retry.",
    ),
}


def guidance_for(status: int, code: str | None = None, detail: object = "") -> tuple[str, str]:
    if code and code in _CODE_GUIDANCE:
        return _CODE_GUIDANCE[code]
    user_message, action = _GUIDANCE.get(
        status, ("Something did not work as expected.", "Please try again.")
    )
    text = str(detail or "").lower()
    if status == 403 and "checker" in text:
        action = "Switch to Checker role in the top bar, then retry."
    if status in (409, 412) and any(w in text for w in ("version", "etag", "changed", "stale", "conflict")):
        action = "Click Reload to load the latest version, then try again."
    return user_message, action


def problem_response(
    status: int,
    code: str,
    title: str,
    detail: str,
    *,
    user_message: str | None = None,
    suggested_action: str | None = None,
    extra: dict | None = None,
) -> JSONResponse:
    if user_message is None or suggested_action is None:
        default_message, default_action = guidance_for(status, code, detail)
        user_message = user_message or default_message
        suggested_action = suggested_action or default_action
    content: dict = {
        "type": f"urn:exc-assistant:error:{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
        "user_message": user_message,
        "suggested_action": suggested_action,
    }
    if extra:
        content.update(extra)
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        content=content,
    )
