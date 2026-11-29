"""Owner-scoped, read-only application analytics."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.exceptions import RequestValidationError

from backend.app.api.deps import get_current_user, get_uow
from backend.app.core.config import settings
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.core.unit_of_work import UnitOfWork
from backend.app.models.base import utc_now
from backend.app.models.user import User
from backend.app.schemas.common import ProblemDetail, StrictBaseModel
from backend.app.services import analytics
from backend.app.services.platform import PlatformService

_ALLOWED = frozenset({"start", "end", "no_response_days", "dimension"})


def reject_query(request: Request) -> None:
    invalid = sorted(
        name for name in set(request.query_params)
        if name not in _ALLOWED or len(request.query_params.getlist(name)) != 1
    )
    if invalid:
        raise RequestValidationError(
            [{"type": "extra_forbidden", "loc": ("query", name), "msg": "Extra inputs are not permitted"} for name in invalid]
        )


class Kpis(StrictBaseModel):
    applied: int
    awaiting_response: int
    no_response: int
    assessments: int
    recruiter_screens: int
    r1_invited: int
    r1_completed: int
    r2_invited: int
    r2_completed: int
    interview_round_unknown: int
    offers: int
    direct_offers: int
    rejections: int
    withdrawn: int
    needs_review: int


class Conversion(StrictBaseModel):
    label: str
    numerator: int
    denominator: int
    rate: float | None
    small_sample: bool


class Segment(StrictBaseModel):
    key: str
    label: str
    count: int
    application_ids: list[UUID]


class OverviewRead(StrictBaseModel):
    kpis: Kpis
    conversions: list[Conversion]
    rejection_stages: list[Segment]
    small_sample_threshold: int
    no_response_days: int
    generated_at: datetime


class FunnelStep(StrictBaseModel):
    stage: str
    label: str
    count: int
    share_of_applied: float | None
    application_ids: list[UUID]


class WeekPoint(StrictBaseModel):
    week_start: date
    applied: int
    reached_r1: int
    offers: int
    rejected: int
    application_ids: list[UUID]


class BreakdownGroup(StrictBaseModel):
    key: str
    label: str | None = None
    applied: int
    reached_r1: int
    reached_r2: int
    offers: int
    rejected: int
    small_sample: bool
    application_ids: list[UUID]


class BreakdownRead(StrictBaseModel):
    dimension: str
    label: str
    note: str
    groups: list[BreakdownGroup]


class AnalyticsApplication(StrictBaseModel):
    id: UUID
    job_title: str
    company_name: str
    applied_at: datetime
    status: str
    outcome: Literal["ACTIVE", "REJECTED", "OFFERED", "WITHDRAWN", "NO_RESPONSE"]
    highest_stage: str
    rejection_category: str | None


router = APIRouter(
    prefix="/analytics", tags=["analytics"], dependencies=[Depends(reject_query)],
    responses={401: {"model": ProblemDetail}, 404: {"model": ProblemDetail}},
)


def cohort(
    start: date | None = Query(None, description="First applied date (configured platform timezone), inclusive."),
    end: date | None = Query(None, description="Last applied date (configured platform timezone), inclusive."),
    no_response_days: int = Query(30, description="Quiet days before an application is labelled no response: 30, 45 or 60."),
    user: User = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
):
    if not settings.FEATURE_ANALYTICS:
        raise StudentSuccessfulException(404, "FEATURE_DISABLED", "Analytics is not enabled")
    if no_response_days not in (30, 45, 60):
        raise RequestValidationError([{"type": "value_error", "loc": ("query", "no_response_days"), "msg": "Use 30, 45 or 60"}])
    if start and end and start > end:
        raise RequestValidationError([{"type": "value_error", "loc": ("query", "start"), "msg": "start must not be after end"}])
    now = utc_now()
    return analytics.load(uow.session, user.id, start, end, no_response_days, now), no_response_days, now, user, uow


@router.get("/overview", response_model=OverviewRead)
def get_overview(data=Depends(cohort)):
    items, days, now, user, uow = data
    return {**analytics.overview(items, analytics.pending_reviews(uow.session, user.id)), "no_response_days": days, "generated_at": now}


@router.get("/funnel", response_model=list[FunnelStep])
def get_funnel(data=Depends(cohort)):
    return analytics.funnel(data[0])


@router.get("/timeseries", response_model=list[WeekPoint])
def get_timeseries(data=Depends(cohort)):
    return analytics.timeseries(data[0], PlatformService.read(data[3].id, data[4].session).timezone)


@router.get("/breakdown", response_model=BreakdownRead)
def get_breakdown(dimension: Literal["source", "role", "portal", "resume"] = Query("source"), data=Depends(cohort)):
    return analytics.breakdown(data[0], dimension)


@router.get("/applications", response_model=list[AnalyticsApplication])
def get_applications(data=Depends(cohort)):
    """The cohort behind every chart, so each segment can list its real applications."""

    return analytics.applications(data[0])


class AnalyticsDashboardRead(StrictBaseModel):
    overview: OverviewRead
    funnel: list[FunnelStep]
    weeks: list[WeekPoint]
    breakdown: BreakdownRead
    applications: list[AnalyticsApplication]
    timezone: str


@router.get("/dashboard", response_model=AnalyticsDashboardRead)
def get_dashboard(dimension: Literal["source", "role", "portal", "resume"] = Query("source"), data=Depends(cohort)):
    """One consistent cohort/load for all charts; avoids five repeated DB reads."""
    items, days, now, user, uow = data
    return {
        "overview": {**analytics.overview(items, analytics.pending_reviews(uow.session, user.id)), "no_response_days": days, "generated_at": now},
        "funnel": analytics.funnel(items), "weeks": analytics.timeseries(items, PlatformService.read(user.id, uow.session).timezone),
        "breakdown": analytics.breakdown(items, dimension), "applications": analytics.applications(items),
        "timezone": PlatformService.read(user.id, uow.session).timezone,
    }
