"""History-based application analytics (Slice D).

Metric rules:

* The cohort is the user's tracked applications applied in the window.  A
  tracked application exists only when the user recorded it or the worker saw
  a confirmation; unverified and prepare-only automation never counts.
* Stage counts are *ever reached*, from the append-only stage history.  A later
  rejection never removes a reached stage, and an application is counted once
  per stage.
* R1→R2 uses applications that reached R1 as its denominator; R2→Offer uses
  those that reached R2.  Offers without a recorded R1/R2 are shown as direct
  offers; rounds are never invented.
* Each rejected application is in exactly one rejection category.
* NO_RESPONSE is a timed label for quiet applications, not a rejection.
* Breakdowns are descriptive.  Groups under ``SMALL_SAMPLE`` are flagged.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from backend.app.core.config import settings
from backend.app.models.application import Application, ApplicationStatusHistory
from backend.app.models.automation import ApplicationAutomationJob
from backend.app.models.job import JobSourceRecord, NormalizedJob
from backend.app.models.mail import ApplicationStageEvent, MailEventProposal
from backend.app.models.taxonomy import Role
from backend.app.services.mail import classifier
from backend.app.services.platform import PlatformService

SMALL_SAMPLE = 20
FUNNEL = (("APPLIED", "Applied"), ("OA", "Assessment"), ("R1", "First round"), ("R2", "Second round"), ("OFFER", "Offer"))
REJECTION_CATEGORIES = (
    ("PRE_SCREEN", "Before any screen"), ("AFTER_OA", "After assessment"), ("AFTER_SCREEN", "After recruiter screen"),
    ("AFTER_R1", "After first round"), ("AFTER_R2", "After second round"), ("AFTER_R3_PLUS", "After later rounds"),
    ("UNKNOWN", "Stage not recorded"),
)
DIMENSIONS = {"source": "First recorded source", "role": "Role", "portal": "How you applied", "resume": "Resume used"}


@dataclass
class AppFacts:
    id: UUID
    job_title: str
    company_name: str
    applied_at: datetime
    status: str
    reached: set[str] = field(default_factory=lambda: {"APPLIED"})
    invited: set[str] = field(default_factory=set)
    completed: set[str] = field(default_factory=set)
    interview_round_unknown: bool = False
    outcome: str = "ACTIVE"
    rejection_category: str | None = None
    last_contact: datetime | None = None
    dims: dict[str, str] = field(default_factory=dict)
    dimension_keys: dict[str, str] = field(default_factory=dict)

    @property
    def highest_stage(self) -> str:
        return next(stage for stage in reversed(classifier.STAGE_ORDER) if stage in self.reached)


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def week_start(moment: datetime, timezone: str | None = None) -> date:
    day = moment.astimezone(ZoneInfo(timezone or settings.PLATFORM_TIMEZONE)).date()
    return day - timedelta(days=day.weekday())


def load(session, owner: UUID, start: date | None, end: date | None, no_response_days: int, now: datetime) -> list[AppFacts]:
    timezone = ZoneInfo(PlatformService.read(owner, session).timezone)
    applied = func.coalesce(Application.applied_at, Application.created_at)
    query = (
        select(Application, applied, Role.name, JobSourceRecord.source_adapter)
        .join(NormalizedJob, NormalizedJob.id == Application.job_id)
        .join(Role, Role.id == NormalizedJob.role_id)
        .join(JobSourceRecord, JobSourceRecord.id == NormalizedJob.job_source_record_id)
        .where(Application.user_id == owner)
    )
    if start is not None:
        query = query.where(applied >= datetime.combine(start, datetime.min.time(), timezone))
    if end is not None:
        query = query.where(applied < datetime.combine(end + timedelta(days=1), datetime.min.time(), timezone))
    rows = session.execute(query.order_by(applied, Application.id)).all()
    facts: dict[UUID, AppFacts] = {}
    for application, applied_at, role, source in rows:
        facts[application.id] = AppFacts(
            id=application.id, job_title=application.job_title_snapshot or "Untitled role",
            company_name=application.company_name_snapshot or "", applied_at=applied_at, status=application.current_status,
            last_contact=applied_at,
            dimension_keys={"resume": application.resume_hash_snapshot or application.resume_title_snapshot or "No resume recorded"},
            dims={
                "source": source or "Unknown", "role": role or "Unknown", "portal": "Recorded by you",
                "resume": (
                    (application.resume_title_snapshot or "Resume") + " · " + application.resume_hash_snapshot[:12]
                    if application.resume_hash_snapshot else application.resume_title_snapshot or "No resume recorded"
                ),
            },
        )
    if not facts:
        return []
    ids = list(facts)
    for application_id, portal in session.execute(
        select(ApplicationAutomationJob.application_id, ApplicationAutomationJob.portal)
        .where(ApplicationAutomationJob.application_id.in_(ids))
    ):
        facts[application_id].dims["portal"] = "Worker · " + ("other site" if portal == "GENERIC" else portal.title())

    rejection_from_event: dict[UUID, str] = {}
    for event in session.scalars(
        select(ApplicationStageEvent)
        .where(ApplicationStageEvent.application_id.in_(ids))
        .order_by(ApplicationStageEvent.occurred_at, ApplicationStageEvent.created_at)
    ):
        item = facts[event.application_id]
        if event.stage == "REJECTION":
            rejection_from_event.setdefault(event.application_id, event.rejection_stage)
        elif event.stage != "WITHDRAWAL" and event.phase not in {"CANCELLED", "RESCHEDULED"}:
            item.reached.add(event.stage)
            if event.phase == "INVITED":
                item.invited.add(event.stage)
            elif event.phase == "COMPLETED":
                item.completed.add(event.stage)
        if item.last_contact is None or event.occurred_at > item.last_contact:
            item.last_contact = event.occurred_at

    rejection_from_history: dict[UUID, str] = {}
    for history in session.scalars(
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id.in_(ids))
        .order_by(ApplicationStatusHistory.transitioned_at)
    ):
        item = facts[history.application_id]
        if history.new_status == "OFFER":
            item.reached.add("OFFER")
        if history.new_status == "INTERVIEW" and not item.reached & {"RECRUITER_SCREEN", "R1", "R2", "R3_PLUS"}:
            item.interview_round_unknown = True
        if history.new_status == "REJECTED" and history.rejection_stage:
            rejection_from_history.setdefault(history.application_id, history.rejection_stage)

    quiet_before = now - timedelta(days=no_response_days)
    known = {key for key, _ in REJECTION_CATEGORIES}
    for item in facts.values():
        if "INTERVIEW_UNKNOWN" in item.reached:
            item.interview_round_unknown = True
        elif item.reached & {"RECRUITER_SCREEN", "R1", "R2", "R3_PLUS"}:
            item.interview_round_unknown = False
        if item.status == "REJECTED":
            item.outcome = "REJECTED"
            category = rejection_from_event.get(item.id) or rejection_from_history.get(item.id)
            if category not in known:
                category = "UNKNOWN" if item.interview_round_unknown else classifier.rejection_stage(item.reached - {"OFFER"})
            item.rejection_category = category
        elif item.status == "OFFER":
            item.outcome = "OFFERED"
            item.reached.add("OFFER")
        elif item.status == "WITHDRAWN":
            item.outcome = "WITHDRAWN"
        elif item.status == "APPLIED" and item.reached == {"APPLIED"} and item.last_contact and item.last_contact < quiet_before:
            item.outcome = "NO_RESPONSE"
    return list(facts.values())


def _ids(items) -> list[UUID]:
    return [item.id for item in items]


def overview(items: list[AppFacts], pending_reviews: int) -> dict:
    def count(predicate):
        return sum(1 for item in items if predicate(item))

    reached_r1 = [i for i in items if "R1" in i.reached]
    reached_r2 = [i for i in items if "R2" in i.reached]
    offers = [i for i in items if "OFFER" in i.reached]
    conversions = [
        ("Applied → first round", len(reached_r1), len(items)),
        ("First round → second round", sum(1 for i in reached_r1 if "R2" in i.reached), len(reached_r1)),
        ("Second round → offer", sum(1 for i in reached_r2 if "OFFER" in i.reached), len(reached_r2)),
        ("Applied → offer", len(offers), len(items)),
    ]
    rejected = [i for i in items if i.outcome == "REJECTED"]
    return {
        "kpis": {
            "applied": len(items),
            "awaiting_response": count(lambda i: i.outcome == "ACTIVE"),
            "no_response": count(lambda i: i.outcome == "NO_RESPONSE"),
            "assessments": count(lambda i: "OA" in i.reached),
            "recruiter_screens": count(lambda i: "RECRUITER_SCREEN" in i.reached),
            "r1_invited": len(reached_r1),
            "r1_completed": count(lambda i: "R1" in i.completed),
            "r2_invited": len(reached_r2),
            "r2_completed": count(lambda i: "R2" in i.completed),
            "interview_round_unknown": count(lambda i: i.interview_round_unknown),
            "offers": len(offers),
            "direct_offers": sum(1 for i in offers if not i.reached & {"R1", "R2"}),
            "rejections": len(rejected),
            "withdrawn": count(lambda i: i.outcome == "WITHDRAWN"),
            "needs_review": pending_reviews,
        },
        "conversions": [
            {"label": label, "numerator": n, "denominator": d, "rate": _rate(n, d), "small_sample": d < SMALL_SAMPLE}
            for label, n, d in conversions
        ],
        "rejection_stages": [
            {"key": key, "label": label, "count": len(group), "application_ids": _ids(group)}
            for key, label in REJECTION_CATEGORIES
            for group in [[i for i in rejected if i.rejection_category == key]]
        ],
        "small_sample_threshold": SMALL_SAMPLE,
    }


def funnel(items: list[AppFacts]) -> list[dict]:
    return [
        {"stage": stage, "label": label, "count": len(group), "share_of_applied": _rate(len(group), len(items)), "application_ids": _ids(group)}
        for stage, label in FUNNEL
        for group in [[i for i in items if stage in i.reached]]
    ]


def timeseries(items: list[AppFacts], timezone: str | None = None) -> list[dict]:
    weeks: dict[date, list[AppFacts]] = defaultdict(list)
    for item in items:
        weeks[week_start(item.applied_at, timezone)].append(item)
    if not weeks:
        return []
    out = []
    cursor, last = min(weeks), max(weeks)
    while cursor <= last:
        group = weeks.get(cursor, [])
        out.append(
            {
                "week_start": cursor, "applied": len(group),
                "reached_r1": sum(1 for i in group if "R1" in i.reached),
                "offers": sum(1 for i in group if "OFFER" in i.reached),
                "rejected": sum(1 for i in group if i.outcome == "REJECTED"),
                "application_ids": _ids(group),
            }
        )
        cursor += timedelta(days=7)
    return out


def breakdown(items: list[AppFacts], dimension: str) -> dict:
    groups: dict[str, list[AppFacts]] = defaultdict(list)
    for item in items:
        groups[item.dimension_keys.get(dimension, item.dims[dimension])].append(item)
    return {
        "dimension": dimension,
        "label": DIMENSIONS[dimension],
        "note": "Descriptive only: these groups differ in many ways, so a difference here does not show what caused it.",
        "groups": [
            {
                "key": key, "label": group[0].dims[dimension], "applied": len(group),
                "reached_r1": sum(1 for i in group if "R1" in i.reached),
                "reached_r2": sum(1 for i in group if "R2" in i.reached),
                "offers": sum(1 for i in group if "OFFER" in i.reached),
                "rejected": sum(1 for i in group if i.outcome == "REJECTED"),
                "small_sample": len(group) < SMALL_SAMPLE,
                "application_ids": _ids(group),
            }
            for key, group in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))
        ],
    }


def applications(items: list[AppFacts]) -> list[dict]:
    return [
        {
            "id": i.id, "job_title": i.job_title, "company_name": i.company_name, "applied_at": i.applied_at,
            "status": i.status, "outcome": i.outcome, "highest_stage": i.highest_stage,
            "rejection_category": i.rejection_category,
        }
        for i in sorted(items, key=lambda i: i.applied_at, reverse=True)
    ]


def pending_reviews(session, owner: UUID) -> int:
    return session.scalar(
        select(func.count()).select_from(MailEventProposal).where(MailEventProposal.user_id == owner, MailEventProposal.status == "PENDING")
    ) or 0
