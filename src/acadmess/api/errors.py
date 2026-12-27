"""Human-readable error classification for the FastAPI API, Web UI, and ingestion workers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.exc import OperationalError

logger = logging.getLogger(__name__)


def humanize_ingestion_error(exc: Exception) -> str:
    """Convert raw extraction/ingestion exceptions into clear plain-language messages."""
    raw = f"{type(exc).__name__}: {exc}"
    lower = raw.lower()

    if "password" in lower or "encrypted" in lower or "decryption" in lower:
        return "This PDF is password-protected. Unlock it and upload again."
    if "unsupported" in lower and (
        "extension" in lower or "file type" in lower or "format" in lower
    ):
        return (
            "This file type isn't supported. Upload a PDF, PowerPoint, Word document, "
            "notebook (.ipynb), or image."
        )
    if "docling" in lower or "deep_extraction" in lower or "no module named 'docling" in lower:
        return (
            "Deep extraction isn't downloaded yet. Turn it on in Settings "
            "(gear icon at top right) first."
        )
    if "libreoffice" in lower or "soffice" in lower:
        return (
            "Slide & Document Images isn't enabled yet. Turn it on in Settings "
            "to render PowerPoint or Word pages as images."
        )
    if "out of memory" in lower or "memoryerror" in lower or "cannot allocate memory" in lower:
        return (
            "This file needed more memory than Docker currently has. "
            "Try Text only mode or give Docker 4 GB+ RAM."
        )
    if "no space left on device" in lower or "disk full" in lower:
        return "Not enough free disk space left on your computer to finish processing."
    if (
        "connection error" in lower
        or "temporary failure in name resolution" in lower
        or "could not resolve" in lower
        or "timed out" in lower
        or "huggingface" in lower
    ):
        return (
            "Couldn't download the search model. Check your internet connection and try again."
        )
    if (
        "cannot open" in lower
        or "corrupt" in lower
        or "fzerror" in lower
        or "badzipfile" in lower
        or "not a zip file" in lower
        or "invalid pdf" in lower
        or "empty file" in lower
    ):
        return "This file looks damaged or unreadable. Try exporting it again and re-uploading."
    if "permission denied" in lower:
        return "AcadMess didn't have permission to save this file. Check your folder permissions."
    return "Couldn't finish processing this file. Check Logs for details."


def classify_http_status(status_code: int, detail: str | None = None) -> dict[str, str]:
    """Return a clean user-facing error dictionary for an HTTP status code."""
    clean_detail = (detail or "").strip()
    if status_code == 400:
        return {
            "code": "BAD_REQUEST",
            "title": "Couldn't complete that request",
            "message": clean_detail or "Please double-check your input and try again.",
            "hint": "",
        }
    if status_code == 401:
        return {
            "code": "UNAUTHORIZED",
            "title": "Sign-in required",
            "message": "Your session expired or isn't authorized for this action.",
            "hint": "Refresh the page and try again.",
        }
    if status_code == 403:
        return {
            "code": "FORBIDDEN",
            "title": "Access not allowed",
            "message": clean_detail or "You don't have permission to perform this action.",
            "hint": "",
        }
    if status_code == 404:
        return {
            "code": "NOT_FOUND",
            "title": "Not found",
            "message": clean_detail or "This item couldn't be found. It may have been deleted.",
            "hint": "",
        }
    if status_code == 409:
        return {
            "code": "CONFLICT",
            "title": "Couldn't complete that action",
            "message": clean_detail or "This conflicts with an existing item.",
            "hint": "",
        }
    if status_code == 413:
        return {
            "code": "FILE_TOO_LARGE",
            "title": "File is too large",
            "message": clean_detail or "This file is larger than the allowed upload limit.",
            "hint": "Try a smaller file or compress images inside the document.",
        }
    if status_code == 415:
        return {
            "code": "UNSUPPORTED_FILE",
            "title": "Unsupported or damaged file",
            "message": clean_detail or "This file type isn't supported or the file is unreadable.",
            "hint": "Upload a valid PDF, PowerPoint, Word document, notebook (.ipynb), or image.",
        }
    if status_code == 429:
        return {
            "code": "RATE_LIMITED",
            "title": "Too many requests",
            "message": "You're sending requests a bit too quickly.",
            "hint": "Wait a few seconds and try again.",
        }
    if status_code == 503:
        return {
            "code": "SERVICE_UNAVAILABLE",
            "title": "AcadMess is still starting up",
            "message": "The local database isn't ready yet.",
            "hint": "Wait a few seconds and refresh the page.",
        }
    return {
        "code": "SERVER_ERROR",
        "title": "Something went wrong",
        "message": "AcadMess ran into an unexpected problem.",
        "hint": "Try again in a moment, or check Logs if it keeps happening.",
    }


def _wants_html(request: Request) -> bool:
    path = request.url.path or ""
    if path.startswith("/api/") or path.startswith("/mcp") or path.startswith("/.well-known"):
        return False
    accept = (request.headers.get("accept") or "").lower()
    return "text/html" in accept or path.startswith("/ui/") or path == "/app"


def _render_html_error(info: dict[str, str], status_code: int) -> HTMLResponse:
    hint_html = f'<p class="hint">{info["hint"]}</p>' if info.get("hint") else ""
    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{info["title"]} — AcadMess</title>
  <style>
    body {{
      margin: 0; min-height: 100vh; display: grid; place-items: center;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: radial-gradient(circle at 80% 10%, rgba(124,58,237,.08), transparent 45%),
        #fafbfe;
      color: #0f172a; padding: 24px;
    }}
    .card {{
      max-width: 460px; width: 100%; background: #fff; border: 1px solid #e2e8f0;
      border-radius: 18px; padding: 28px; box-shadow: 0 10px 32px rgba(15,23,42,.06);
      text-align: center;
    }}
    h1 {{ margin: 0 0 8px; font-size: 1.35rem; letter-spacing: -.02em; }}
    p {{ margin: 0 0 10px; color: #475569; font-size: .92rem; line-height: 1.5; }}
    .hint {{ font-size: .84rem; color: #64748b; }}
    .actions {{ margin-top: 20px; display: flex; gap: 10px; justify-content: center; }}
    a {{
      display: inline-flex; align-items: center; padding: 9px 16px; border-radius: 10px;
      text-decoration: none; font-weight: 600; font-size: .88rem;
      background: #0f172a; color: #fff;
    }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{info["title"]}</h1>
    <p>{info["message"]}</p>
    {hint_html}
    <div class="actions">
      <a href="/app">Back to Library</a>
    </div>
  </div>
</body>
</html>"""
    return HTMLResponse(content=body, status_code=status_code)


def _json_error(status_code: int, info: dict[str, str]) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": info["message"],
            "error": info,
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register unified friendly JSON/HTML exception handlers on the FastAPI app."""

    @app.exception_handler(OperationalError)
    async def _handle_db_offline(request: Request, exc: OperationalError) -> Any:
        logger.warning("Database connection error on %s: %s", request.url.path, exc)
        info = classify_http_status(503)
        if _wants_html(request):
            return _render_html_error(info, 503)
        return _json_error(503, info)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(request: Request, exc: RequestValidationError) -> Any:
        logger.info("Validation error on %s: %s", request.url.path, exc.errors())
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p not in {"body", "query"})
        msg = "Some required fields are missing or invalid."
        if loc:
            msg = f"Please check the '{loc}' field and try again."
        info = {
            "code": "VALIDATION_ERROR",
            "title": "Invalid input",
            "message": msg,
            "hint": "",
        }
        return _json_error(422, info)

    @app.exception_handler(HTTPException)
    async def _handle_http(request: Request, exc: HTTPException) -> Any:
        detail = exc.detail if isinstance(exc.detail, str) else None
        info = classify_http_status(exc.status_code, detail)
        if _wants_html(request):
            return _render_html_error(info, exc.status_code)
        return _json_error(exc.status_code, info)

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> Any:
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        info = classify_http_status(500)
        if _wants_html(request):
            return _render_html_error(info, 500)
        return _json_error(500, info)
