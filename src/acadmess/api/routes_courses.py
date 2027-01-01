"""Workspace-scoped REST endpoints for subjects, curriculum, units, and outlines."""

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from acadmess.api.deletion import cancel_active_jobs, lock_documents_for_delete
from acadmess.api.deps import PortalApiDep
from acadmess.api.schemas import (
    SubjectCreate,
    SubjectOut,
    UnitCreate,
    UnitOut,
)
from acadmess.auth.scope import AccessScope
from acadmess.db.models import Document, Page, Subject
from acadmess.retrieval.models import CourseOutline

router = APIRouter(prefix="/api", tags=["courses"])


def _subject_to_out(s) -> SubjectOut:
    return SubjectOut(
        id=s.id,
        university=s.university or "Default",
        code=s.code,
        name=s.name,
        term=s.term,
        description=s.description,
        aliases=s.aliases,
    )


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(
    ctx: PortalApiDep,
    term: str | None = None,
    university: str | None = None,
) -> list[SubjectOut]:
    with ctx.container.session_provider() as session:
        subjects = ctx.container.course_service.list_subjects(
            session,
            term=term,
            university=None if ctx.is_workspace_scoped else university,
            workspace_id=ctx.active_workspace_id,
        )
        if ctx.allowed_subject_ids is not None:
            subjects = [s for s in subjects if s.id in ctx.allowed_subject_ids]
        return [_subject_to_out(s) for s in subjects]


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    ctx: PortalApiDep,
) -> SubjectOut:
    if not ctx.can_create_subject:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace owners, admins, or teachers can create subjects.",
        )
    target_ws_id = ctx.active_workspace_id
    target_uni = (
        ctx.active_workspace.name if ctx.active_workspace is not None else payload.university
    )
    with ctx.container.session_provider() as session:
        try:
            subj = ctx.container.course_service.create_subject(
                session,
                code=payload.code,
                name=payload.name,
                university=target_uni,
                workspace_id=target_ws_id,
                term=payload.term,
                description=payload.description,
                aliases=payload.aliases,
            )
            if ctx.role == "teacher" and ctx.user is not None:
                ctx.container.workspace_service.assign_subject_instructor(
                    session, subject_id=subj.id, user_id=ctx.user.id
                )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return _subject_to_out(subj)


@router.post(
    "/subjects/{code}/units",
    response_model=UnitOut,
    status_code=status.HTTP_201_CREATED,
)
def create_unit(
    code: str,
    payload: UnitCreate,
    ctx: PortalApiDep,
    university: str | None = None,
) -> UnitOut:
    if not ctx.can_edit_courses:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Instructor, owner, or admin privileges required.",
        )
    with ctx.container.session_provider() as session:
        subj = ctx.container.course_service.get_subject_by_code(
            session,
            code,
            university=None if ctx.is_workspace_scoped else university,
            workspace_id=ctx.active_workspace_id,
        )
        ctx.assert_subject_access(subj, write=True)
        try:
            unit = ctx.container.course_service.create_unit(
                session,
                subject_code=code,
                unit_order=payload.unit_order,
                title=payload.title,
                summary=payload.summary,
                university=None if ctx.is_workspace_scoped else university,
                workspace_id=ctx.active_workspace_id,
            )
        except ValueError as exc:
            msg = str(exc)
            code_status = (
                status.HTTP_404_NOT_FOUND
                if "not found" in msg.lower()
                else status.HTTP_409_CONFLICT
            )
            raise HTTPException(status_code=code_status, detail=msg) from exc
        return UnitOut(
            id=unit.id,
            subject_id=unit.subject_id,
            unit_order=unit.unit_order,
            title=unit.title,
            summary=unit.summary,
        )


@router.get("/subjects/{code}/outline", response_model=CourseOutline)
def get_course_outline(
    code: str,
    ctx: PortalApiDep,
) -> CourseOutline:
    with ctx.container.session_provider() as session:
        subj = ctx.container.course_service.get_subject_by_code(
            session,
            code,
            workspace_id=ctx.active_workspace_id,
        )
        ctx.assert_subject_access(subj, write=False)
        scope = AccessScope(
            is_admin=(ctx.role in {"owner", "admin", "teacher"}),
            user_id=ctx.user.id if ctx.user else None,
            workspace_ids={ctx.active_workspace_id} if ctx.active_workspace_id else None,
            allowed_subject_ids=ctx.allowed_subject_ids,
            include_unpublished=ctx.include_unpublished,
        )
        try:
            return ctx.container.context_service.get_course_outline(
                session,
                subject_id=subj.id,
                scope=scope,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/subjects/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: uuid.UUID,
    ctx: PortalApiDep,
) -> Response:
    if not ctx.can_edit_courses:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Instructor, owner, or admin privileges required to delete subjects.",
        )
    storage = ctx.container.get_storage()
    keys_to_delete: list[str] = []
    with ctx.container.session_provider() as session:
        subj = session.scalar(select(Subject).where(Subject.id == subject_id))
        if subj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Subject {subject_id} not found.",
            )
        ctx.assert_subject_access(subj, write=True)
        document_ids = session.scalars(
            select(Document.id).where(Document.subject_id == subject_id)
        ).all()
    cancel_active_jobs(ctx.container, document_ids)

    with ctx.container.session_provider() as session:
        lock_documents_for_delete(session, Document.subject_id == subject_id)
        subj = session.scalar(
            select(Subject)
            .options(
                selectinload(Subject.documents)
                .selectinload(Document.pages)
                .selectinload(Page.visual_assets)
            )
            .where(Subject.id == subject_id)
        )
        if subj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Subject {subject_id} not found.",
            )
        ctx.assert_subject_access(subj, write=True)
        for doc in subj.documents:
            if doc.source_storage_key:
                keys_to_delete.append(doc.source_storage_key)
            for page in doc.pages:
                if page.rendered_image_key:
                    keys_to_delete.append(page.rendered_image_key)
                for asset in page.visual_assets:
                    if asset.image_storage_key:
                        keys_to_delete.append(asset.image_storage_key)
        session.delete(subj)
        session.flush()

    for key in keys_to_delete:
        try:
            storage.delete(key)
        except ValueError:
            pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)
