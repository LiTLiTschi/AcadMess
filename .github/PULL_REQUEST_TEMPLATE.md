## What changed?

<!-- Summarize the concrete changes made in this PR (bullet points work great). -->
- 

## Why?

<!-- Explain the problem being solved, the root cause, or why this change is needed. -->


## Limitations and Notes

<!-- Mention any trade-offs, edge cases, follow-up work, or migrations required. Write "None." if none. -->
None.

## Applicable Issues

<!-- Link the issue opened in VishalDhariwal/AcadMess (e.g. "Closes #12"). -->
Closes #

## QA Log

<!-- List the exact commands and manual checks you ran and their results. -->
- [ ] `ruff check src/ tests/ scripts/`
- [ ] `pytest tests/unit/ -q`
- [ ] `cargo test` *(only if you changed `desktop/src-tauri/`)*
- [ ] Verified in local app (`http://localhost:8000`) / desktop window / MCP client *(describe briefly below)*

## Screenshots

<!-- Attach before/after screenshots for any UI or layout changes. Write "N/A" for backend-only changes. -->
| Before | After |
| --- | --- |
|  |  |

## Pre-flight Checklist

- [ ] PR targets **`VishalDhariwal/AcadMess:main`** (not a fork's `main`) and is branched from latest `main`
- [ ] No secrets, `.env.local`, `local-data/`, or personal university files committed
- [ ] UI dialogs use `acadmessConfirm()` / `acadmessAlert()` / `friendlyHttpError()` (no native `alert()` / `confirm()` / `prompt()` — they break in macOS WKWebView)
- [ ] Errors stay human-readable (`humanize_ingestion_error` / `friendlyHttpError` / `errors.rs`)
- [ ] MCP tools remain read-only and preserve `Subject` / `Document` / `Page` provenance
- [ ] Unit tests in `tests/unit/` run offline (no Postgres, network, or paid API keys required)
- [ ] If DB models changed, Alembic migration is included and tested (`upgrade` / `downgrade`)
