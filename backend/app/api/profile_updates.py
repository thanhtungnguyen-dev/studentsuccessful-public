"""Owner review of AI-proposed profile updates: list, accept one, reject one, accept all."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from backend.app.api.deps import get_current_user, get_uow, require_csrf
from backend.app.core.unit_of_work import UnitOfWork
from backend.app.models.user import User
from backend.app.schemas.common import ProblemDetail, StrictBaseModel
from backend.app.services.profile_proposals import ProfileProposalService


class ProfileProposalRead(StrictBaseModel):
    id: UUID
    source_agent: str
    kind: str
    payload: Any
    status: str
    error: str | None
    created_at: datetime
    decided_at: datetime | None


class AcceptAllResult(StrictBaseModel):
    accepted: int
    failed: int


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/profile-updates", tags=["profile-updates"], dependencies=[Depends(_no_store)],
                   responses={401: {"model": ProblemDetail}, 404: {"model": ProblemDetail}})


def _read(row) -> ProfileProposalRead:
    return ProfileProposalRead.model_validate(row, from_attributes=True)


@router.get("", response_model=list[ProfileProposalRead])
def pending(user: User = Depends(get_current_user), uow: UnitOfWork = Depends(get_uow)):
    return [_read(row) for row in ProfileProposalService.list(user.id, uow)]


@router.post("/accept-all", response_model=AcceptAllResult)
def accept_all(authenticated=Depends(require_csrf), uow: UnitOfWork = Depends(get_uow)):
    return ProfileProposalService.accept_all(authenticated[0].id, uow)


@router.post("/{proposal_id}/{action}", response_model=ProfileProposalRead)
def decide(proposal_id: UUID, action: Literal["accept", "reject"], authenticated=Depends(require_csrf),
           uow: UnitOfWork = Depends(get_uow)):
    return _read(ProfileProposalService.decide(authenticated[0].id, proposal_id, action == "accept", uow))
