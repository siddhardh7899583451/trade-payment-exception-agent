"""RFC 7807 / application/problem+json error helpers."""

from fastapi.responses import JSONResponse


def problem_response(status: int, code: str, title: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        content={"type": f"urn:exc-assistant:error:{code}", "title": title, "status": status, "detail": detail, "code": code},
    )
