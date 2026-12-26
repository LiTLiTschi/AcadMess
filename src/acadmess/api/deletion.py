"""Safe deletion of documents that a background run may still be working on."""

import time
import uuid
from collections.abc import Sequence

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from acadmess.api.deps import ApiContainer
from acadmess.db.models import Document, IngestionJob
from acadmess.ingestion.job_control import ACTIVE_JOB_STATUSES

# How long a delete request waits for cancelled runs to let go of their documents.
DELETE_WAIT_SECONDS = 15.0


def cancel_active_jobs(container: ApiContainer, document_ids: Sequence[uuid.UUID]) -> None:
    """Cancel every queued or running job of the given documents."""
    if not document_ids:
        return
    with container.session_provider() as session:
        job_ids = session.scalars(
            select(IngestionJob.id).where(
                IngestionJob.document_id.in_(document_ids),
                IngestionJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        ).all()
    for job_id in job_ids:
        container.get_ingestion_worker().cancel(job_id)


def lock_documents_for_delete(session: Session, condition: ColumnElement[bool]) -> None:
    """Lock all matching documents, waiting briefly for cancelled runs to release them.

    Call this before deleting anything. Deleting the job rows first would block the run that
    holds the document, and neither side could ever continue.
    """
    deadline = time.monotonic() + DELETE_WAIT_SECONDS
    stmt = select(Document.id).where(condition)
    while True:
        locked = set(session.scalars(stmt.with_for_update(skip_locked=True)).all())
        if locked.issuperset(session.scalars(stmt).all()):
            return
        if time.monotonic() >= deadline:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Processing was cancelled but is still stopping. "
                    "Try deleting again in a moment."
                ),
            )
        time.sleep(0.5)
