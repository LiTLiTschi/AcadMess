# Contributing to AcadMess

Thank you for contributing to **AcadMess**! Following this guide keeps issues focused, code consistent, and pull requests fast to review and merge.

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## 1. Before You Start (Issues First)

- **Search first:** Check open issues and pull requests in [`VishalDhariwal/AcadMess`](https://github.com/VishalDhariwal/AcadMess/issues) to avoid duplicate work.
- **Open an issue first:** Briefly describe the bug or proposed change using our [Bug report](.github/ISSUE_TEMPLATE/bug_report.yml) or [Feature](.github/ISSUE_TEMPLATE/feature_request.yml) template — especially before large features, schema changes, or MCP changes.
- **Small fixes:** Clear typo fixes or tiny isolated bug fixes can link a quick issue and go straight to a PR.

---

## 2. Local Development Setup

### Prerequisites
- **Python 3.11+** (and [`uv`](https://docs.astral.sh/uv/) or `venv`)
- **Docker Desktop** (or Docker Engine + Compose v2 on Linux)
- **Node.js 22+ & Rust** *(only needed if modifying `desktop/`)*

```bash
git clone https://github.com/<your-username>/AcadMess.git
cd AcadMess
git remote add upstream https://github.com/VishalDhariwal/AcadMess.git

python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run the local Docker stack from source when testing end-to-end:
```bash
./start.sh up          # macOS / Linux
start.cmd up           # Windows
```

To build local Docker images with your changes:
```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml build
```

---

## 3. Branching & Commit Rules

1. **Always branch from latest `upstream/main`** — never commit directly to `main`.
2. **Branch naming:**
   - `feat/<short-description>` (new feature)
   - `fix/<short-description>` (bug fix)
   - `docs/<short-description>` (documentation)
   - `refactor/<short-description>` (cleanup without behavior change)
   - `test/<short-description>` (tests or benchmarks)
3. **Commit messages (Conventional Commits recommended):**
   - `feat(ingestion): extract embedded PDF bookmarks`
   - `fix(mcp): guard course-wide outline page dump`
   - `docs: clarify Windows setup steps`
4. **Target `VishalDhariwal/AcadMess:main`** — double-check the base repository on GitHub so the PR isn't accidentally opened against your own fork's `main`.
5. **Never commit secrets or personal data:** Never commit `.env.local`, ngrok tokens, `local-data/`, uploaded university files, or database dumps.

---

## 4. Code & Architecture Rules

1. **Keep MCP tools read-only:** Uploads, deletes, cancels, and reprocessing belong in FastAPI/CLI — not conversational MCP tools.
2. **Preserve provenance & context budgets:** Every chunk, table, and visual asset must trace back to its `Subject`, `Document`, and `Page/Slide`. Avoid unbounded tool payloads sent to LLMs.
3. **Use in-page dialogs in the Web UI (Desktop WKWebView compatibility):** Never use native browser `alert()`, `confirm()`, or `prompt()` — they silently fail inside the macOS Tauri WebView. Always use `acadmessConfirm()`, `acadmessAlert()`, and `friendlyHttpError()` from `src/acadmess/api/ui/components.py`.
4. **Keep errors human-readable:** Route backend/ingestion failures through `humanize_ingestion_error` (`src/acadmess/api/errors.py`) and desktop errors through `desktop/src-tauri/src/errors.rs`.
5. **Program to interfaces:** Keep embedding, reranker, vision, and storage backends behind the `Protocol` interfaces in `src/acadmess/providers/` and `src/acadmess/storage/`.
6. **Keep unit tests offline:** Tests in `tests/unit/` must pass without Postgres, HuggingFace downloads, network access, or paid API keys.
7. **Lint & typing:** All Python code must pass `ruff check` (max line length `100`) and follow Python 3.11+ type annotations.

---

## 5. Checks to Run Before Opening a PR

```bash
ruff check src/ tests/ scripts/
pytest tests/unit/ -q
```

If you changed `desktop/src-tauri/`:
```bash
cd desktop/src-tauri && cargo test
```

If you changed database models in `src/acadmess/db/models.py`:
- Include an Alembic migration and verify both `upgrade` and `downgrade`.

If you changed landing page files (`pages_landing.py`, `landing_styles.py`, `icons.py`, `export_landing_site.py`):
- Verify `python scripts/export_landing_site.py --out dist-site` runs cleanly.

---

## 6. Pull Request Format

GitHub automatically pre-fills every new PR from [`.github/PULL_REQUEST_TEMPLATE.md`](.github/PULL_REQUEST_TEMPLATE.md). Please fill out every section:

- **What changed?** — Concise bullet summary of the actual code changes.
- **Why?** — Root cause, user impact, or motivation.
- **Limitations and Notes** — Trade-offs, edge cases, migrations, or `None.`
- **Applicable Issues** — Link the issue opened in `VishalDhariwal/AcadMess` (e.g. `Closes #12`).
- **QA Log** — Exact commands run (`ruff check`, `pytest`, `cargo test`) and manual verification steps.
- **Screenshots** — **Before / After** screenshots for any UI or layout change (e.g. `pages_portal.py`, `pages_subject.py`, `pages_inspector.py`, `pages_quick.py`, `pages_landing.py`, `components.py`, `desktop/ui/`).

---

## 7. Review & Merge Process

- **Keep PRs focused:** One fix or feature per PR makes reviews fast.
- **Respond on the same branch:** Push follow-up commits instead of opening a duplicate PR.
- **Stay up to date:** Rebase onto `upstream/main` and resolve conflicts before final merge.
- Maintainers merge once checks pass, screenshots (if UI changed) are verified, and review feedback is resolved.

---

## Good Areas to Contribute

- **Ingestion reliability & progress UX** — safer background workers, cancellation, better PDF/DOCX/PPTX parsing
- **Topic Index & retrieval quality** — cleaner academic heading extraction and evaluation benchmarks in `evals/`
- **Desktop app polish** — macOS & Windows setup reliability and diagnostics
- **Docs & translations** — clearer troubleshooting guides and onboarding examples

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
