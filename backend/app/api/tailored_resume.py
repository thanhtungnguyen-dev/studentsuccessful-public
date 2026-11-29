"""Authenticated, owner-scoped job-specific tailored resume API."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError

from backend.app.api.deps import get_current_user, get_uow, require_csrf
from backend.app.core.unit_of_work import UnitOfWork
from backend.app.models.user import User
from backend.app.schemas.common import ProblemDetail
from backend.app.schemas.tailored_resume import (
    TailoredResumeCreate,
    TailoredResumeRunRead,
    TailoredResumeRunSummaryRead,
)
from backend.app.services.tailored_resume import TailoredResumeService

_ALLOWED_QUERY = {
    "/jobs/{id}/tailor-runs": frozenset({"resume_version_id"}),
    "/tailored-resume-revisions/{id}/file": frozenset({"format"}),
}


def reject_unexpected_query(request: Request) -> None:
    route_path = getattr(request.scope.get("route"), "path", "")
    allowed = _ALLOWED_QUERY.get(route_path, frozenset())
    invalid = sorted(
        name
        for name in set(request.query_params)
        if name not in allowed or len(request.query_params.getlist(name)) != 1
    )
    if invalid:
        raise RequestValidationError(
            [{"type": "extra_forbidden", "loc": ("query", name), "msg": "Extra inputs are not permitted"} for name in invalid]
        )


router = APIRouter(
    tags=["tailored-resumes"],
    dependencies=[Depends(reject_unexpected_query)],
    responses={
        401: {"model": ProblemDetail},
        403: {"model": ProblemDetail},
        404: {"model": ProblemDetail},
        409: {"model": ProblemDetail},
    },
)


@router.post("/jobs/{id}/tailor", response_model=TailoredResumeRunRead, status_code=201)
def create_tailored_resume(
    id: UUID,
    payload: TailoredResumeCreate,
    response: Response,
    authenticated=Depends(require_csrf),
    uow: UnitOfWork = Depends(get_uow),
):
    """Generate (or return the identical existing) evidence-grounded tailored resume.

    The source resume version and candidate records are never modified. Scores are
    local proxy checks, not an employer ATS result.
    """

    run, created = TailoredResumeService.create(authenticated[0].id, id, payload.resume_version_id, uow)
    if not created:
        response.status_code = 200
    return run


@router.get("/jobs/{id}/tailor-runs", response_model=list[TailoredResumeRunSummaryRead])
def list_tailored_resumes(
    id: UUID,
    resume_version_id: UUID | None = Query(None),
    user: User = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
):
    return TailoredResumeService.list_for_job(user.id, id, resume_version_id, uow)


@router.get("/tailored-resumes/{id}", response_model=TailoredResumeRunRead)
def get_tailored_resume(
    id: UUID,
    user: User = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
):
    return TailoredResumeService.get(user.id, id, uow)


@router.get("/tailored-resume-revisions/{id}/file")
def download_tailored_resume_revision(
    id: UUID,
    format: Literal["pdf", "docx"] = Query("pdf"),
    user: User = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
):
    content, filename = TailoredResumeService.read_file(user.id, id, format, uow)
    media_type = (
        "application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
