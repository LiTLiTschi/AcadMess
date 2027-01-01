"""Progress reporting, liveness, and cancellation for background ingestion jobs.

Locking rule: the ingestion transaction holds its ``documents`` row until it commits, which
can take hours. A transaction that has locked an ``ingestion_jobs`` row must therefore never
wait for a ``documents`` row. Otherwise the run waits for its job row, the other side waits
for the document, and PostgreSQL cannot see the deadlock because the run uses two connections.
Every function here writes either the job or the document, never both.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from acadmess.db.models import Document, IngestionJob

logger = logging.getLogger(__name__)

ACTIVE_JOB_STATUSES = ("queued", "running")
MAX_INGESTION_ATTEMPTS = 3
HEARTBEAT_INTERVAL_SECONDS = 10.0
# Generous compared to the heartbeat: a single slow native call can delay a few of them.
WORKER_LOST_AFTER = timedelta(minutes=2)
_MIN_REPORT_INTERVAL_SECONDS = 1.0

SessionProvider = Callable[[], AbstractContextManager[Session]]


class IngestionInterrupted(Exception):
    """This run must stop and discard its work; it is not a processing failure."""


class IngestionCancelled(IngestionInterrupted):
    """The user cancelled the job or deleted its document."""


class IngestionSuperseded(IngestionInterrupted):
    """The job was handed to another run because this one looked dead."""


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def job_attempt(job: IngestionJob) -> int:
    """Return how many times this job has been started."""
    return int((job.stats_json or {}).get("attempt") or 0)


def is_worker_lost(job: IngestionJob, now: datetime) -> bool:
    """Return True when a running job has shown no sign of life for too long."""
    if job.status != "running":
        return False
    # Jobs started by a version without heartbeats only have ``started_at``.
    last_seen = (
        _parse_time((job.stats_json or {}).get("worker_heartbeat_at")) or job.started_at
    )
    return last_seen is None or now - last_seen > WORKER_LOST_AFTER


def start_attempt(job: IngestionJob) -> int:
    """Mark a locked, queued job as running and return the new attempt number."""
    now = datetime.now(UTC)
    attempt = job_attempt(job) + 1
    stats = dict(job.stats_json or {})
    stats.pop("progress", None)
    stats["attempt"] = attempt
    stats["worker_heartbeat_at"] = now.isoformat()
    job.stats_json = stats
    job.status = "running"
    job.stage = "queued"
    job.started_at = now
    job.finished_at = None
    job.error_message = None
    return attempt


def request_cancel(session: Session, job_id: uuid.UUID) -> tuple[IngestionJob | None, bool]:
    """Cancel an active job.

    Returns the job and whether this call cancelled it. The row lock makes that true for
    exactly one caller, who must then release the upload reservation of the job.
    """
    job = session.scalar(
        select(IngestionJob).where(IngestionJob.id == job_id).with_for_update()
    )
    if job is None or job.status not in ACTIVE_JOB_STATUSES:
        return job, False
    job.status = "cancelled"
    job.stage = "cancelled"
    job.error_message = None
    job.finished_at = datetime.now(UTC)
    session.flush()
    return job, True


def settle_document(
    session: Session,
    document_id: uuid.UUID,
    outcome: str,
    *,
    wait_for_lock: bool = True,
) -> None:
    """Set the document status after a run ended as ``failed`` or ``cancelled``.

    With ``wait_for_lock=False`` a document that is still held by its run is left alone; the
    run settles it as soon as it notices the cancellation.
    """
    doc = session.scalar(
        select(Document)
        .where(Document.id == document_id)
        .with_for_update(skip_locked=not wait_for_lock)
    )
    if doc is None:
        return
    has_other_active_job = session.scalar(
        select(IngestionJob.id)
        .where(
            IngestionJob.document_id == document_id,
            IngestionJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .limit(1)
    )
    if has_other_active_job is not None:
        return
    if outcome == "failed":
        doc.ingestion_status = "failed"
        doc.is_published = False
    else:
        # Cancelling a reprocess rolls back to the pages extracted earlier.
        doc.ingestion_status = "ready" if (doc.total_pages or 0) > 0 else "cancelled"
    session.flush()


class JobTracker:
    """Publishes progress for one run of a job and stops the run when it must not go on.

    Use as a context manager: a background thread keeps sending heartbeats while the run is
    inside a long call. ``report`` and ``checkpoint`` raise ``IngestionInterrupted`` once the
    job was cancelled, deleted, or handed to another run.
    """

    def __init__(
        self,
        session_provider: SessionProvider,
        job_id: uuid.UUID,
        attempt: int,
        *,
        heartbeat_interval: float = HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        self.job_id = job_id
        self.attempt = attempt
        self._session_provider = session_provider
        self._heartbeat_interval = heartbeat_interval
        self._interrupt: IngestionInterrupted | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._phase: tuple[str, str] | None = None
        self._phase_started_at = datetime.now(UTC)
        self._last_report = 0.0

    def __enter__(self) -> "JobTracker":
        self._thread = threading.Thread(
            target=self._heartbeat_loop, name=f"acadmess-heartbeat-{self.job_id}", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def checkpoint(self) -> None:
        """Raise if the run was already found to be cancelled or superseded."""
        if self._interrupt is not None:
            raise self._interrupt

    def report(self, stage: str, phase: str, done: int = 0, total: int = 0) -> None:
        """Publish progress. Cheap enough to call for every page or batch."""
        self.checkpoint()
        now = time.monotonic()
        new_phase = (stage, phase) != self._phase
        is_last = total > 0 and done >= total
        if (
            not new_phase
            and not is_last
            and now - self._last_report < _MIN_REPORT_INTERVAL_SECONDS
        ):
            return
        timestamp = datetime.now(UTC)
        if new_phase:
            self._phase = (stage, phase)
            self._phase_started_at = timestamp
        self._last_report = now
        self._update_job(
            stage=stage,
            progress={
                "phase": phase,
                "done": done,
                "total": total,
                "phase_started_at": self._phase_started_at.isoformat(),
                "updated_at": timestamp.isoformat(),
            },
        )

    def complete(self, session: Session, stats: dict[str, Any]) -> None:
        """Mark the job completed inside the ingestion transaction.

        Locking the row here makes the outcome unambiguous: either the results commit, or an
        earlier cancellation wins and everything is rolled back.
        """
        self.checkpoint()
        job = self._lock_own_job(session)
        job.status = "completed"
        job.stage = "done"
        job.finished_at = datetime.now(UTC)
        job.stats_json = {**stats, "attempt": self.attempt}
        session.flush()

    def fail(self, message: str) -> None:
        """Record a processing failure unless the job no longer belongs to this run."""
        with self._session_provider() as session:
            job = self._lock_own_job(session)
            job.status = "failed"
            job.stage = "failed"
            job.error_message = message
            job.finished_at = datetime.now(UTC)
            session.flush()

    def _lock_own_job(self, session: Session) -> IngestionJob:
        job = session.scalar(
            select(IngestionJob)
            .where(IngestionJob.id == self.job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if job is None or job.status == "cancelled":
            self._interrupt = IngestionCancelled("Processing was cancelled.")
            raise self._interrupt
        if job.status != "running" or job_attempt(job) != self.attempt:
            self._interrupt = IngestionSuperseded("Another run took over this job.")
            raise self._interrupt
        return job

    def _update_job(
        self, *, stage: str | None = None, progress: dict[str, Any] | None = None
    ) -> None:
        with self._session_provider() as session:
            job = self._lock_own_job(session)
            stats = dict(job.stats_json or {})
            stats["worker_heartbeat_at"] = datetime.now(UTC).isoformat()
            if progress is not None:
                stats["progress"] = progress
            job.stats_json = stats
            if stage is not None:
                job.stage = stage
            session.flush()

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(self._heartbeat_interval):
            try:
                self._update_job()
            except IngestionInterrupted:
                return
            except Exception:
                logger.warning("Heartbeat failed for job %s; retrying.", self.job_id, exc_info=True)


def describe_activity(job: IngestionJob, now: datetime) -> dict[str, Any]:
    """Summarize how a job is doing, using only the server clock."""
    stats = job.stats_json or {}
    progress = stats.get("progress") if isinstance(stats.get("progress"), dict) else {}
    done = int(progress.get("done") or 0)
    total = int(progress.get("total") or 0)
    updated_at = _parse_time(progress.get("updated_at"))
    phase_started_at = _parse_time(progress.get("phase_started_at"))

    def seconds_since(moment: datetime | None) -> int | None:
        return max(0, int((now - moment).total_seconds())) if moment is not None else None

    is_active = job.status in ACTIVE_JOB_STATUSES
    if job.status == "queued":
        since, last_activity = job.created_at, job.created_at
    else:
        since, last_activity = job.started_at, updated_at or job.started_at

    eta_seconds: int | None = None
    if job.status == "running" and 0 < done < total and updated_at and phase_started_at:
        spent = (updated_at - phase_started_at).total_seconds()
        # The first few seconds say little about the real speed.
        if spent >= 10:
            remaining = spent / done * (total - done) - (now - updated_at).total_seconds()
            eta_seconds = max(0, int(remaining))

    return {
        "phase": progress.get("phase") if is_active else None,
        "progress_done": done,
        "progress_total": total,
        "attempt": job_attempt(job),
        "max_attempts": MAX_INGESTION_ATTEMPTS,
        "elapsed_seconds": seconds_since(since) if is_active else None,
        "idle_seconds": seconds_since(last_activity) if is_active else None,
        "eta_seconds": eta_seconds,
        "worker_lost": is_worker_lost(job, now),
    }
