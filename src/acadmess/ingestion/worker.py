"""Bounded background worker executing queued document IngestionJob tasks."""

import logging
import tempfile
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from acadmess.config import Settings
from acadmess.db.models import Document, IngestionJob
from acadmess.ingestion.job_control import (
    MAX_INGESTION_ATTEMPTS,
    IngestionCancelled,
    IngestionSuperseded,
    JobTracker,
    is_worker_lost,
    job_attempt,
    request_cancel,
    settle_document,
    start_attempt,
)
from acadmess.ingestion.pipeline import IngestionService
from acadmess.services.workspaces import WorkspaceService
from acadmess.storage.base import StorageBackend

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueuedIngestionTask:
    """Parameters needed by a worker thread to execute an already-queued IngestionJob."""

    job_id: uuid.UUID
    document_id: uuid.UUID
    subject_code: str
    university: str | None
    unit_order: int | None
    doc_type: str
    doc_order: int
    title: str | None
    is_published: bool
    parent_document_id: uuid.UUID | None
    source_storage_key: str
    source_filename: str
    workspace_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID | None = None
    render_pages: bool = True
    parse_images: bool = True
    deep_extraction: bool = False
    include_outputs: bool = True
    embed: bool = True
    force: bool = True
    quota_reserved: bool = False

    def as_payload(self) -> dict[str, object]:
        """Serialize task parameters for an external worker process."""
        return {
            "job_id": str(self.job_id),
            "document_id": str(self.document_id),
            "subject_code": self.subject_code,
            "university": self.university,
            "unit_order": self.unit_order,
            "doc_type": self.doc_type,
            "doc_order": self.doc_order,
            "title": self.title,
            "is_published": self.is_published,
            "parent_document_id": str(self.parent_document_id) if self.parent_document_id else None,
            "source_storage_key": self.source_storage_key,
            "source_filename": self.source_filename,
            "workspace_id": str(self.workspace_id) if self.workspace_id else None,
            "uploaded_by_user_id": (
                str(self.uploaded_by_user_id) if self.uploaded_by_user_id else None
            ),
            "render_pages": self.render_pages,
            "parse_images": self.parse_images,
            "deep_extraction": self.deep_extraction,
            "include_outputs": self.include_outputs,
            "embed": self.embed,
            "force": self.force,
            "quota_reserved": self.quota_reserved,
        }

    @classmethod
    def from_payload(cls, value: dict[str, object]) -> "QueuedIngestionTask":
        return cls(
            job_id=uuid.UUID(str(value["job_id"])),
            document_id=uuid.UUID(str(value["document_id"])),
            subject_code=str(value["subject_code"]),
            university=str(value["university"]) if value.get("university") is not None else None,
            unit_order=int(value["unit_order"]) if value.get("unit_order") is not None else None,
            doc_type=str(value["doc_type"]),
            doc_order=int(value["doc_order"]),
            title=str(value["title"]) if value.get("title") is not None else None,
            is_published=bool(value["is_published"]),
            parent_document_id=(
                uuid.UUID(str(value["parent_document_id"]))
                if value.get("parent_document_id")
                else None
            ),
            source_storage_key=str(value["source_storage_key"]),
            source_filename=str(value["source_filename"]),
            workspace_id=(
                uuid.UUID(str(value["workspace_id"])) if value.get("workspace_id") else None
            ),
            uploaded_by_user_id=(
                uuid.UUID(str(value["uploaded_by_user_id"]))
                if value.get("uploaded_by_user_id")
                else None
            ),
            render_pages=bool(value.get("render_pages", True)),
            parse_images=bool(value.get("parse_images", True)),
            deep_extraction=bool(value.get("deep_extraction", False)),
            include_outputs=bool(value.get("include_outputs", True)),
            embed=bool(value.get("embed", True)),
            force=bool(value.get("force", True)),
            quota_reserved=bool(value.get("quota_reserved", False)),
        )


class IngestionWorker:
    """Bounded ThreadPoolExecutor worker preventing concurrent Mac RAM spikes & tunnel timeouts."""

    def __init__(
        self,
        *,
        session_provider: Callable[[], AbstractContextManager[Session]],
        storage: StorageBackend,
        ingestion_service_factory: Callable[[bool], IngestionService],
        settings: Settings,
        workspace_service: WorkspaceService | None = None,
    ) -> None:
        self.session_provider = session_provider
        self.storage = storage
        self.ingestion_service_factory = ingestion_service_factory
        self.settings = settings
        self.workspace_service = workspace_service or WorkspaceService()
        self._max_workers = max(1, settings.ingestion_workers)
        self._executor: ThreadPoolExecutor | None = None

    def _get_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self._max_workers,
                thread_name_prefix="acadmess-ingest",
            )
        return self._executor

    def submit(self, task: QueuedIngestionTask) -> Future[None]:
        """Enqueue ``task`` onto the bounded background pool."""
        return self._get_executor().submit(self._run_submitted, task)

    def _run_submitted(self, task: QueuedIngestionTask) -> None:
        with self.session_provider() as session:
            job = session.scalar(
                select(IngestionJob).where(IngestionJob.id == task.job_id).with_for_update()
            )
            if job is None or job.status != "queued":
                return  # Cancelled or deleted while waiting for a free thread.
            attempt = start_attempt(job)
        self._run_task(task, attempt)

    def process_next_queued(self) -> bool:
        """Claim and process one persisted task; safe for multiple PostgreSQL workers."""
        self._recover_lost_jobs()
        task: QueuedIngestionTask | None = None
        attempt = 0
        with self.session_provider() as session:
            job = session.scalar(
                select(IngestionJob)
                .where(IngestionJob.status == "queued")
                .order_by(IngestionJob.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                return False
            document_id = job.document_id
            payload = (job.stats_json or {}).get("queued_task")
            error = "Queued ingestion task payload is missing."
            if isinstance(payload, dict):
                try:
                    task = QueuedIngestionTask.from_payload(payload)
                except (KeyError, TypeError, ValueError) as exc:
                    error = "Queued ingestion task payload is invalid."
                    logger.error(
                        "Invalid queued ingestion task: job=%s error=%s",
                        job.id,
                        type(exc).__name__,
                    )
            if task is None:
                self._mark_failed(job, error)
            else:
                attempt = start_attempt(job)
        if task is None:
            self._settle(document_id, "failed")
        else:
            self._run_task(task, attempt)
        return True

    @staticmethod
    def _mark_failed(job: IngestionJob, message: str) -> None:
        job.status = "failed"
        job.stage = "failed"
        job.error_message = message
        job.finished_at = datetime.now(UTC)

    def _recover_lost_jobs(self) -> None:
        """Requeue running jobs whose worker died, and give up after repeated losses."""
        given_up: list[IngestionJob] = []
        with self.session_provider() as session:
            running = session.scalars(
                select(IngestionJob)
                .where(IngestionJob.status == "running")
                .order_by(IngestionJob.started_at.asc())
                .with_for_update(skip_locked=True)
                .limit(100)
            ).all()
            now = datetime.now(UTC)
            for job in running:
                if not is_worker_lost(job, now):
                    continue
                attempt = job_attempt(job)
                if attempt >= MAX_INGESTION_ATTEMPTS:
                    self._mark_failed(
                        job,
                        f"Processing was interrupted {attempt} times before it could finish. "
                        "The worker most likely ran out of memory or was restarted. "
                        "Reprocess the document to try again, or split it into smaller files.",
                    )
                    given_up.append(job)
                    logger.error("Gave up on ingestion job after %d attempts: %s", attempt, job.id)
                    continue
                job.status = "queued"
                job.stage = "queued"
                job.started_at = None
                logger.warning(
                    "Requeued ingestion job after its worker stopped responding "
                    "(attempt %d of %d): %s",
                    attempt,
                    MAX_INGESTION_ATTEMPTS,
                    job.id,
                )
        for job in given_up:
            self._settle(job.document_id, "failed")
            self._release_quota_for(job)
        self._settle_cancelled_documents()

    def _settle_cancelled_documents(self) -> None:
        """Settle documents whose cancelled run died before it could."""
        with self.session_provider() as session:
            document_ids = session.scalars(
                select(Document.id)
                .where(
                    Document.ingestion_status.in_(("queued", "processing")),
                    Document.ingestion_jobs.any(IngestionJob.status == "cancelled"),
                )
                .limit(100)
            ).all()
        for document_id in document_ids:
            # Skips documents that a live run still holds or that have another active job.
            with self.session_provider() as session:
                settle_document(session, document_id, "cancelled", wait_for_lock=False)

    def cancel(self, job_id: uuid.UUID) -> IngestionJob | None:
        """Cancel a queued or running job and return it in its resulting state."""
        with self.session_provider() as session:
            job, cancelled_now = request_cancel(session, job_id)
        if job is None or not cancelled_now:
            return job
        # Release here and never in the cancelled run, so that it happens exactly once even if
        # that run dies. The stored document already counts towards the quota by itself.
        self._release_quota_for(job)
        with self.session_provider() as session:
            settle_document(session, job.document_id, "cancelled", wait_for_lock=False)
        return job

    def _settle(self, document_id: uuid.UUID, outcome: str) -> None:
        with self.session_provider() as session:
            settle_document(session, document_id, outcome)

    def _release_quota_for(self, job: IngestionJob) -> None:
        """Release the upload reservation of a job whose run will not do it."""
        payload = (job.stats_json or {}).get("queued_task")
        if not isinstance(payload, dict):
            return
        try:
            task = QueuedIngestionTask.from_payload(payload)
        except (KeyError, TypeError, ValueError):
            return
        with self.session_provider() as session:
            doc = session.scalar(select(Document).where(Document.id == job.document_id))
            size = int(doc.file_size_bytes or 0) if doc is not None else 0
        self._release_quota(task, size)

    def _release_quota(self, task: QueuedIngestionTask, reserved_bytes: int) -> None:
        if not task.quota_reserved or task.workspace_id is None:
            return
        try:
            with self.session_provider() as session:
                self.workspace_service.release_upload_reservation(
                    session, task.workspace_id, reserved_bytes=reserved_bytes
                )
        except Exception:
            logger.exception("Failed releasing upload quota reservation for job=%s", task.job_id)

    def run_forever(self, *, poll_interval_seconds: float = 2.0) -> None:
        """Poll PostgreSQL and process queued documents outside the public web process."""
        import threading

        interval = max(0.1, poll_interval_seconds)
        if self._max_workers <= 1:
            try:
                while True:
                    if not self.process_next_queued():
                        time.sleep(interval)
            except KeyboardInterrupt:
                logger.info("Ingestion worker stopping after interrupt.")
            return

        stop_event = threading.Event()

        def _worker_loop() -> None:
            while not stop_event.is_set():
                try:
                    if not self.process_next_queued():
                        stop_event.wait(interval)
                except Exception:
                    logger.exception("Ingestion worker loop error; retrying.")
                    stop_event.wait(interval)

        threads = [
            threading.Thread(
                target=_worker_loop,
                name=f"acadmess-ext-ingest-{idx}",
                daemon=True,
            )
            for idx in range(self._max_workers)
        ]
        for thread in threads:
            thread.start()
        try:
            while any(thread.is_alive() for thread in threads):
                time.sleep(0.5)
        except KeyboardInterrupt:
            logger.info("Ingestion worker stopping after interrupt.")
            stop_event.set()
            for thread in threads:
                thread.join(timeout=5.0)

    def _run_task(self, task: QueuedIngestionTask, attempt: int) -> None:
        tracker = JobTracker(self.session_provider, task.job_id, attempt)
        # Read up front: the document may be deleted before the reservation is released.
        reserved_bytes = 0
        try:
            with tracker:
                tracker.report("parsing", "starting")
                with self.session_provider() as session:
                    doc = session.scalar(select(Document).where(Document.id == task.document_id))
                    if doc is not None:
                        reserved_bytes = int(doc.file_size_bytes or 0)
                        doc.ingestion_status = "processing"
                        session.flush()
                self._ingest(task, tracker)
        except IngestionSuperseded:
            # The new run now owns the job, the document status, and the reservation.
            logger.warning("Ingestion run superseded: job=%s attempt=%d", task.job_id, attempt)
            return
        except IngestionCancelled:
            logger.info("Background ingestion cancelled: job=%s", task.job_id)
            self._settle_safely(task, "cancelled")
            return
        except Exception as exc:
            logger.exception("Background ingestion failed: job=%s", task.job_id)
            try:
                from acadmess.api.errors import humanize_ingestion_error

                tracker.fail(humanize_ingestion_error(exc))
            except IngestionSuperseded:
                return
            except IngestionCancelled:
                self._settle_safely(task, "cancelled")
                return
            except Exception:
                logger.exception("Failed recording job failure for job=%s", task.job_id)
            else:
                self._settle_safely(task, "failed")
        self._release_quota(task, reserved_bytes)

    def _settle_safely(self, task: QueuedIngestionTask, outcome: str) -> None:
        try:
            self._settle(task.document_id, outcome)
        except Exception:
            logger.exception("Failed updating document status for job=%s", task.job_id)

    def _ingest(self, task: QueuedIngestionTask, tracker: JobTracker) -> None:
        service = self.ingestion_service_factory(task.embed)
        with tempfile.TemporaryDirectory(prefix="acadmess_worker_") as tmp_dir:
            suffix = Path(task.source_filename).suffix.lower()
            staged = Path(tmp_dir) / f"source{suffix}"
            self.storage.copy_to_path(task.source_storage_key, staged)
            with self.session_provider() as session:
                result = service.ingest_file(
                    session,
                    staged,
                    subject_code=task.subject_code,
                    university=task.university,
                    workspace_id=task.workspace_id,
                    unit_order=task.unit_order,
                    doc_type=task.doc_type,
                    doc_order=task.doc_order,
                    title=task.title,
                    is_published=task.is_published,
                    uploaded_by_user_id=task.uploaded_by_user_id,
                    parent_document_id=task.parent_document_id,
                    existing_document_id=task.document_id,
                    tracker=tracker,
                    source_filename=task.source_filename,
                    render_pages=task.render_pages and task.parse_images,
                    parse_images=task.parse_images,
                    deep_extraction=task.deep_extraction,
                    include_outputs=task.include_outputs,
                    embed=task.embed,
                    force=task.force,
                )
                doc = session.scalar(select(Document).where(Document.id == task.document_id))
                if doc is not None and getattr(doc, "workspace_id", None) is not None:
                    self.workspace_service.check_page_quota(
                        session,
                        doc.workspace_id,
                        added_pages=0,
                    )
            logger.info(
                "Background ingestion completed: job=%s doc=%s pages=%d",
                task.job_id,
                result.document_id,
                result.total_pages,
            )

    def shutdown(self, wait: bool = True) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=wait, cancel_futures=False)
            self._executor = None
