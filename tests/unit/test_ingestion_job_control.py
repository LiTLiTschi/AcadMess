"""Offline tests for ingestion progress, cancellation, and recovery of lost jobs."""

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest
from fastapi.testclient import TestClient

from acadmess.api import deletion
from acadmess.api.app import create_app
from acadmess.api.deps import ApiContainer
from acadmess.config import Settings
from acadmess.db.models import Chunk, Document, IngestionJob, Page, Subject, Workspace
from acadmess.ingestion.docx_parser import DocxParser
from acadmess.ingestion.job_control import (
    MAX_INGESTION_ATTEMPTS,
    IngestionCancelled,
    IngestionSuperseded,
    JobTracker,
    describe_activity,
    is_worker_lost,
    start_attempt,
)
from acadmess.ingestion.pdf_parser import PdfParser
from acadmess.ingestion.pipeline import IngestionService
from acadmess.ingestion.worker import IngestionWorker, QueuedIngestionTask
from acadmess.retrieval import indexer as indexer_module
from acadmess.retrieval.indexer import EmbeddingIndexer
from acadmess.storage.local import LocalFilesystemStorage


class _Rows(list):
    def all(self):
        return list(self)


class _Session:
    """Answers the few statements that the worker, tracker, and job routes issue."""

    def __init__(self, env: "_Env") -> None:
        self.env = env

    def _matches(self, stmt):
        sql = str(stmt)
        values = [
            v
            for value in stmt.compile().params.values()
            for v in (value if isinstance(value, list) else [value])
        ]
        if sql.startswith("SELECT documents") or "FROM documents" in sql:
            lock = stmt._for_update_arg
            if self.env.locked and lock is not None and lock.skip_locked:
                return []
            return [
                d
                for d in self.env.docs
                if {d.id, d.subject_id, d.ingestion_status} & set(values)
            ]
        if "FROM ingestion_jobs" in sql:
            statuses = {v for v in values if isinstance(v, str)}
            ids = {v for v in values if isinstance(v, uuid.UUID)}
            return [
                j
                for j in self.env.jobs
                if (not statuses or j.status in statuses)
                and (not ids or j.id in ids or j.document_id in ids)
            ]
        if "FROM subjects" in sql:
            return [self.env.subject]
        if "FROM workspaces" in sql:
            return [self.env.workspace]
        if "FROM chunks" in sql:
            return [c for c in self.env.added if isinstance(c, Chunk)]
        return []

    def scalar(self, stmt):
        rows = self._matches(stmt)
        if not rows:
            return None
        wants_id = len(stmt.selected_columns) == 1
        return rows[0].id if wants_id else rows[0]

    def scalars(self, stmt):
        rows = self._matches(stmt)
        return _Rows([r.id for r in rows] if len(stmt.selected_columns) == 1 else rows)

    def execute(self, _stmt):
        return SimpleNamespace(one=lambda: (0, 0, 0))

    def add(self, obj):
        obj.id = getattr(obj, "id", None) or uuid.uuid4()
        self.env.added.append(obj)

    def delete(self, obj):
        assert not self.env.locked, "deleting rows while a run holds the document deadlocks"
        gone = [d for d in self.env.docs if obj in (d, d.subject)]
        self.env.docs = [d for d in self.env.docs if d not in gone]
        self.env.jobs = [j for j in self.env.jobs if j.document_id not in {d.id for d in gone}]

    def flush(self):
        pass

    def rollback(self):
        self.env.rollbacks += 1


class _Env:
    """One queued single-document job with an in-memory database."""

    def __init__(self, tmp_path: Path, *, on_embed=None, pages: int = 3) -> None:
        self.locked = False
        self.rollbacks = 0
        self.added: list = []
        self.storage = LocalFilesystemStorage(tmp_path / "storage")
        self.workspace = Workspace(
            id=uuid.uuid4(), slug="ws", name="WS", max_pages=0, reserved_storage_bytes=500,
            reserved_document_count=1,
        )
        self.subject = Subject(
            id=uuid.uuid4(), workspace_id=self.workspace.id, university="WS", code="BIO",
            name="Biology",
        )
        with fitz.open() as pdf:
            for number in range(pages):
                pdf.new_page(width=300, height=200).insert_text((20, 40), f"Animal text {number}")
            self.storage.save_bytes("src/book.pdf", pdf.tobytes())
        self.doc = Document(
            id=uuid.uuid4(), workspace_id=self.workspace.id, subject_id=self.subject.id,
            title="Physiology", source_filename="book.pdf", source_storage_key="src/book.pdf",
            file_size_bytes=500, total_pages=0, ingestion_status="queued", is_published=True,
            doc_order=1, doc_type="slides", version_number=1, pages=[],
        )
        self.doc.subject = self.subject
        self.docs = [self.doc]
        self.job = IngestionJob(
            id=uuid.uuid4(), document_id=self.doc.id, status="queued", stage="queued",
            created_at=datetime.now(UTC),
        )
        self.task = QueuedIngestionTask(
            job_id=self.job.id, document_id=self.doc.id, subject_code="BIO", university="WS",
            unit_order=None, doc_type="slides", doc_order=1, title="Physiology",
            is_published=True, parent_document_id=None, source_storage_key="src/book.pdf",
            source_filename="book.pdf", workspace_id=self.workspace.id, quota_reserved=True,
        )
        self.job.stats_json = {"queued_task": self.task.as_payload()}
        self.jobs = [self.job]

        class _Embedder:
            model_name = "stub"
            dimension = 768

            def embed_documents(self, texts):
                if on_embed is not None:
                    on_embed()
                return [[0.1] * 768 for _ in texts]

        pdf_parser = PdfParser(use_docling=False)
        self.service = IngestionService(
            self.storage,
            pptx_parser=object(),
            pdf_parser=pdf_parser,
            docx_parser=DocxParser(pdf_parser=pdf_parser),
            embedding_indexer=EmbeddingIndexer(_Embedder()),
        )
        self.worker = IngestionWorker(
            session_provider=self.session,
            storage=self.storage,
            ingestion_service_factory=lambda _embed: self.service,
            settings=Settings(),
        )

    @contextmanager
    def session(self):
        yield _Session(self)

    def tracker(self) -> JobTracker:
        return JobTracker(self.session, self.job.id, start_attempt(self.job))

    def lose_worker(self) -> None:
        old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        self.job.stats_json = {**self.job.stats_json, "worker_heartbeat_at": old}

    def stored_page_images(self) -> list[Path]:
        return [p for p in self.storage.root_dir.rglob("*.webp")]


def test_progress_reports_counts_percentage_and_time_left(tmp_path) -> None:
    env = _Env(tmp_path)
    tracker = env.tracker()

    tracker.report("embedding", "embedding", 0, 200)
    assert env.job.progress_pct == 30
    tracker.report("embedding", "embedding", 200, 200)
    assert env.job.progress_pct == 99

    now = datetime.now(UTC)
    env.job.stats_json = {
        **env.job.stats_json,
        "progress": {
            "phase": "embedding",
            "done": 50,
            "total": 200,
            "phase_started_at": (now - timedelta(seconds=110)).isoformat(),
            "updated_at": (now - timedelta(seconds=10)).isoformat(),
        },
    }
    activity = describe_activity(env.job, now)
    assert (activity["progress_done"], activity["progress_total"]) == (50, 200)
    assert activity["idle_seconds"] == 10
    assert activity["eta_seconds"] == 290  # 2 s per passage, 150 left, 10 s already gone
    assert activity["worker_lost"] is False


def test_progress_writes_are_throttled_within_a_phase(tmp_path) -> None:
    env = _Env(tmp_path)
    tracker = env.tracker()
    tracker.report("parsing", "reading", 1, 100)
    tracker.report("parsing", "reading", 2, 100)
    assert env.job.stats_json["progress"]["done"] == 1
    tracker.report("parsing", "reading", 100, 100)
    assert env.job.stats_json["progress"]["done"] == 100


def test_tracker_stops_a_cancelled_deleted_or_superseded_run(tmp_path) -> None:
    env = _Env(tmp_path)
    tracker = env.tracker()
    start_attempt(env.job)
    with pytest.raises(IngestionSuperseded):
        tracker.report("parsing", "reading")

    tracker = env.tracker()
    env.worker.cancel(env.job.id)
    with pytest.raises(IngestionCancelled):
        tracker.report("parsing", "reading")
    with pytest.raises(IngestionCancelled):
        tracker.checkpoint()

    env.job.status = "queued"
    tracker = env.tracker()
    env.jobs.clear()
    with pytest.raises(IngestionCancelled):
        tracker.report("parsing", "reading")


def test_job_completes_with_results_and_releases_quota(tmp_path) -> None:
    env = _Env(tmp_path)
    assert env.worker.process_next_queued() is True
    assert (env.job.status, env.job.stage, env.job.progress_pct) == ("completed", "done", 100)
    assert env.job.stats_json["pages"] == 3
    assert env.doc.ingestion_status == "ready"
    assert len([o for o in env.added if isinstance(o, Page)]) == 3
    assert env.workspace.reserved_document_count == 0
    assert env.workspace.reserved_storage_bytes == 0


def test_failed_job_shows_a_readable_message(tmp_path) -> None:
    def run_out_of_memory() -> None:
        raise RuntimeError("Cannot allocate memory: /app/data/render_tmp")

    env = _Env(tmp_path, on_embed=run_out_of_memory)
    env.worker.process_next_queued()

    assert env.job.status == "failed"
    assert "needed more memory" in env.job.error_message
    assert "/app/data" not in env.job.error_message
    assert env.doc.ingestion_status == "failed"
    assert env.workspace.reserved_document_count == 0


def test_cancel_while_embedding_discards_work_and_keeps_the_file(tmp_path, monkeypatch) -> None:
    calls = []

    def cancel_during_first_batch() -> None:
        calls.append(1)
        env.worker.cancel(env.job.id)

    monkeypatch.setattr(indexer_module, "_FIRST_BATCH_SIZE", 1)
    env = _Env(tmp_path, on_embed=cancel_during_first_batch)
    env.worker.process_next_queued()

    assert calls == [1]
    assert env.job.status == "cancelled"
    assert env.job.error_message is None
    assert env.rollbacks == 1
    assert env.stored_page_images() == []
    assert env.storage.read_bytes("src/book.pdf")
    assert env.workspace.reserved_document_count == 0
    assert env.workspace.reserved_storage_bytes == 0


def test_cancelling_a_reprocess_keeps_the_previous_version_searchable(tmp_path) -> None:
    env = _Env(tmp_path)
    env.doc.total_pages = 12
    env.worker.cancel(env.job.id)
    assert env.job.status == "cancelled"
    assert env.doc.ingestion_status == "ready"
    assert env.doc.is_published is True


def test_cancelling_a_waiting_job_prevents_it_from_starting(tmp_path) -> None:
    env = _Env(tmp_path)
    env.worker.cancel(env.job.id)
    assert env.doc.ingestion_status == "cancelled"
    assert env.workspace.reserved_document_count == 0

    env.worker.submit(env.task).result(timeout=10)
    env.worker.shutdown()
    assert env.job.status == "cancelled"
    assert env.worker.process_next_queued() is False


def test_cancel_never_waits_for_a_document_held_by_its_run(tmp_path) -> None:
    env = _Env(tmp_path)
    env.tracker()
    env.locked = True
    env.worker.cancel(env.job.id)
    assert env.job.status == "cancelled"
    # The run settles the document when it notices the cancellation.
    assert env.doc.ingestion_status == "queued"
    assert env.workspace.reserved_document_count == 0


def test_document_is_settled_when_its_cancelled_run_died(tmp_path) -> None:
    env = _Env(tmp_path)
    env.tracker()
    env.doc.ingestion_status = "processing"
    env.locked = True
    env.worker.cancel(env.job.id)
    env.worker._recover_lost_jobs()
    assert env.doc.ingestion_status == "processing"  # A live run still holds it.

    env.locked = False
    env.worker._recover_lost_jobs()
    assert env.doc.ingestion_status == "cancelled"


@pytest.mark.parametrize("delete_document", [False, True])
def test_cancelling_releases_the_reservation_exactly_once(tmp_path, delete_document) -> None:
    env = _Env(tmp_path)
    env.workspace.reserved_document_count = 2  # This upload and another one.
    attempt = start_attempt(env.job)
    env.worker.cancel(env.job.id)
    env.worker.cancel(env.job.id)
    env.worker._recover_lost_jobs()
    assert env.workspace.reserved_document_count == 1

    if delete_document:
        env.docs.clear()
        env.jobs.clear()
    env.worker._run_task(env.task, attempt)  # The cancelled run wakes up late.
    assert env.workspace.reserved_document_count == 1


def test_long_running_job_with_heartbeat_is_not_restarted(tmp_path) -> None:
    env = _Env(tmp_path)
    env.tracker().report("embedding", "embedding", 1, 10)
    env.job.started_at = datetime.now(UTC) - timedelta(days=2)
    assert is_worker_lost(env.job, datetime.now(UTC)) is False
    assert env.worker.process_next_queued() is False
    assert env.job.status == "running"


def test_lost_job_is_restarted_then_fails_with_an_explanation(tmp_path) -> None:
    env = _Env(tmp_path)
    for attempt in range(1, MAX_INGESTION_ATTEMPTS + 1):
        env.worker._recover_lost_jobs()
        assert env.job.status == "queued"
        assert start_attempt(env.job) == attempt
        env.lose_worker()

    env.worker._recover_lost_jobs()
    assert env.job.status == "failed"
    assert "interrupted 3 times" in env.job.error_message
    assert env.doc.ingestion_status == "failed"
    assert env.workspace.reserved_document_count == 0


def test_running_job_from_an_older_version_counts_as_lost(tmp_path) -> None:
    env = _Env(tmp_path)
    env.job.status = "running"
    env.job.started_at = datetime.now(UTC) - timedelta(minutes=30)
    env.worker._recover_lost_jobs()
    assert env.job.status == "queued"


def test_embedding_batches_shrink_on_slow_machines(monkeypatch) -> None:
    clock = [0.0]
    sizes: list[int] = []

    class _SlowEmbedder:
        def embed_documents(self, texts):
            sizes.append(len(texts))
            clock[0] += 9.0 * len(texts)
            return [[0.0]] * len(texts)

    monkeypatch.setattr(indexer_module.time, "monotonic", lambda: clock[0])
    rows = [(SimpleNamespace(embedding=None), "text") for _ in range(20)]
    progress: list[tuple[int, int]] = []
    EmbeddingIndexer(_SlowEmbedder())._embed_rows(rows, lambda d, t: progress.append((d, t)))

    assert sizes[:4] == [8, 4, 2, 1]
    assert sum(sizes) == 20
    assert progress[-1] == (20, 20)
    assert all(row.embedding == [0.0] for row, _text in rows)


def _client(env: _Env) -> TestClient:
    container = ApiContainer(
        settings=Settings(
            org_mode=False, dev_owner_mode=True, public_base_url="http://127.0.0.1:8080"
        ),
        session_provider=env.session,
        storage=env.storage,
        ingestion_worker=env.worker,
    )
    env.job.document = env.doc
    return TestClient(create_app(container=container, mount_mcp=False))


def test_cancel_endpoint_reports_state_and_rejects_finished_jobs(tmp_path) -> None:
    env = _Env(tmp_path)
    with _client(env) as client:
        before = client.get(f"/api/jobs/{env.job.id}").json()
        assert before["can_cancel"] is True
        assert "queued_task" not in before["stats_json"]

        cancelled = client.post(f"/api/jobs/{env.job.id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["can_cancel"] is False

        env.job.status = "completed"
        assert client.post(f"/api/jobs/{env.job.id}/cancel").status_code == 409
        assert client.post(f"/api/jobs/{uuid.uuid4()}/cancel").status_code == 404


@pytest.mark.parametrize("target", ["documents", "subjects"])
def test_delete_cancels_the_job_and_never_blocks_on_a_busy_run(
    tmp_path, monkeypatch, target
) -> None:
    monkeypatch.setattr(deletion, "DELETE_WAIT_SECONDS", 0.0)
    env = _Env(tmp_path)
    env.tracker()
    env.locked = True
    url = f"/api/{target}/{env.doc.id if target == 'documents' else env.subject.id}"
    with _client(env) as client:
        busy = client.delete(url)
        assert busy.status_code == 409
        assert "still stopping" in busy.json()["detail"]
        assert env.job.status == "cancelled"

        env.locked = False
        assert client.delete(url).status_code == 204
        assert env.docs == []
