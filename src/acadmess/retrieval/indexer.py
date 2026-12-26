"""Embedding indexer for chunks, structured tables, and visual asset descriptions."""

import time
import uuid
from collections.abc import Callable

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from acadmess.db.models import Chunk, StructuredTable, Subject, VisualAsset
from acadmess.providers.embeddings import EmbeddingProvider

# Batches adapt to the machine so that progress stays visible and cancelling stays quick:
# one passage can take milliseconds on a GPU and many seconds on a busy laptop CPU.
_FIRST_BATCH_SIZE = 8
_MAX_BATCH_SIZE = 128
_FAST_BATCH_SECONDS = 3.0
_SLOW_BATCH_SECONDS = 10.0


class IndexStats(BaseModel):
    """Counts of embedded rows updated during indexing or backfill."""

    chunks_embedded: int = 0
    tables_embedded: int = 0
    assets_embedded: int = 0


def _table_embedding_text(table: StructuredTable) -> str:
    parts = [p.strip() for p in (table.caption or "", table.summary_text) if p and p.strip()]
    return "\n".join(parts)


def _asset_embedding_text(asset: VisualAsset) -> str:
    parts = [
        p.strip()
        for p in (asset.title or "", asset.description, asset.extracted_latex or "")
        if p and p.strip()
    ]
    return "\n".join(parts)


class EmbeddingIndexer:
    """Computes and stores dense vector embeddings for academic content."""

    def __init__(self, embedding_provider: EmbeddingProvider) -> None:
        self.embedding_provider = embedding_provider

    def index_document(
        self,
        session: Session,
        document_id: uuid.UUID,
        *,
        force: bool = False,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> IndexStats:
        """Compute embeddings for all un-embedded rows of a single document."""
        return self._embed_scope(
            session, document_id=document_id, force=force, on_progress=on_progress
        )

    def backfill(
        self,
        session: Session,
        *,
        subject_code: str | None = None,
        force: bool = False,
    ) -> IndexStats:
        """Compute embeddings for all matching rows across the library."""
        subject_id: uuid.UUID | None = None
        if subject_code:
            subj = session.scalar(
                select(Subject).where(Subject.code == subject_code.strip().upper())
            )
            if subj is None:
                raise ValueError(f"Subject {subject_code!r} not found.")
            subject_id = subj.id
        return self._embed_scope(session, subject_id=subject_id, force=force)

    def _embed_scope(
        self,
        session: Session,
        *,
        subject_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        force: bool = False,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> IndexStats:
        chunk_stmt = select(Chunk)
        table_stmt = select(StructuredTable)
        asset_stmt = select(VisualAsset)

        if subject_id is not None:
            chunk_stmt = chunk_stmt.where(Chunk.subject_id == subject_id)
            table_stmt = table_stmt.where(StructuredTable.subject_id == subject_id)
            asset_stmt = asset_stmt.where(VisualAsset.subject_id == subject_id)

        if document_id is not None:
            chunk_stmt = chunk_stmt.where(Chunk.document_id == document_id)
            table_stmt = table_stmt.where(StructuredTable.document_id == document_id)
            asset_stmt = asset_stmt.where(VisualAsset.document_id == document_id)

        if not force:
            chunk_stmt = chunk_stmt.where(Chunk.embedding.is_(None))
            table_stmt = table_stmt.where(StructuredTable.embedding.is_(None))
            asset_stmt = asset_stmt.where(VisualAsset.embedding.is_(None))

        chunks = list(session.scalars(chunk_stmt).all())
        tables = list(session.scalars(table_stmt).all())
        assets = [a for a in session.scalars(asset_stmt).all() if _asset_embedding_text(a)]

        work: list[tuple[Chunk | StructuredTable | VisualAsset, str]] = [
            *((c, c.contextual_text) for c in chunks),
            *((t, _table_embedding_text(t) or t.markdown_table) for t in tables),
            *((a, _asset_embedding_text(a)) for a in assets),
        ]
        self._embed_rows(work, on_progress)

        session.flush()
        return IndexStats(
            chunks_embedded=len(chunks),
            tables_embedded=len(tables),
            assets_embedded=len(assets),
        )

    def _embed_rows(
        self,
        work: list[tuple[Chunk | StructuredTable | VisualAsset, str]],
        on_progress: Callable[[int, int], None] | None,
    ) -> None:
        batch_size = _FIRST_BATCH_SIZE
        done = 0
        while done < len(work):
            batch = work[done : done + batch_size]
            started = time.monotonic()
            vectors = self.embedding_provider.embed_documents([text for _row, text in batch])
            seconds = time.monotonic() - started
            for (row, _text), vector in zip(batch, vectors, strict=True):
                row.embedding = vector
            done += len(batch)
            if on_progress is not None:
                on_progress(done, len(work))
            if seconds < _FAST_BATCH_SECONDS:
                batch_size = min(batch_size * 2, _MAX_BATCH_SIZE)
            elif seconds > _SLOW_BATCH_SECONDS:
                batch_size = max(batch_size // 2, 1)
