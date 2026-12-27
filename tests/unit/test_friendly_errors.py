"""Unit tests for unified human-readable error classification."""

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from acadmess.api.errors import (
    classify_http_status,
    humanize_ingestion_error,
    register_exception_handlers,
)


def test_humanize_ingestion_error_patterns() -> None:
    assert "password-protected" in humanize_ingestion_error(RuntimeError("PDF is encrypted"))
    assert "Deep extraction" in humanize_ingestion_error(
        ModuleNotFoundError("No module named 'docling'")
    )
    assert "Slide & Document Images" in humanize_ingestion_error(
        RuntimeError("soffice binary not found")
    )
    assert "memory" in humanize_ingestion_error(MemoryError("cannot allocate memory"))
    assert "disk space" in humanize_ingestion_error(OSError("No space left on device"))
    assert "damaged" in humanize_ingestion_error(ValueError("File is not a zip file"))
    assert "Check Logs" in humanize_ingestion_error(RuntimeError("mystery failure xyz"))


def test_classify_http_status_friendly() -> None:
    assert classify_http_status(401)["code"] == "UNAUTHORIZED"
    assert classify_http_status(404)["code"] == "NOT_FOUND"
    assert classify_http_status(413)["code"] == "FILE_TOO_LARGE"
    assert classify_http_status(429)["code"] == "RATE_LIMITED"
    assert classify_http_status(503)["code"] == "SERVICE_UNAVAILABLE"
    assert classify_http_status(500)["title"] == "Something went wrong"


def test_register_exception_handlers_json_and_html() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/api/boom")
    def boom() -> dict[str, str]:
        raise RuntimeError("secret stack trace")

    @app.get("/ui/missing")
    def missing() -> dict[str, str]:
        raise HTTPException(status_code=404, detail="Document not found.")

    client = TestClient(app, raise_server_exceptions=False)

    api_res = client.get("/api/boom")
    assert api_res.status_code == 500
    payload = api_res.json()
    assert "secret stack trace" not in api_res.text
    assert payload["error"]["code"] == "SERVER_ERROR"
    assert payload["detail"] == payload["error"]["message"]

    html_res = client.get("/ui/missing", headers={"Accept": "text/html"})
    assert html_res.status_code == 404
    assert "Back to Library" in html_res.text
    assert "Document not found." in html_res.text
