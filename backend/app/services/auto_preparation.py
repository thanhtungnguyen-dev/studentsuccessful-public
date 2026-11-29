"""Daily automatic application preparation, ending at the owner's single approval.

1. ``pending_requests``: for each published (freshly verified) job the owner has not applied
   to and has no draft or queue entry for, build an ``ss-application-request-v1`` from the
   owner's primary resume version (never contact details or saved/sensitive answers).
2. An outside AI (Claude) returns an ``ss-application-package-v1`` with optional ``resume``
   bullets (TailorProposal shape), a cover letter and answers.
3. ``import_prepared_package``: the resume is built by the site's own tailoring engine from
   that proposal (TruthGuard drops anything unsupported), the cover letter and answers become
   a draft, and a DRY_RUN is queued so the local worker fills the official form. Nothing is
   submitted until the owner approves the exact filled plan.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select, union

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.ingestion.publication import verification_window
from backend.app.models.agent_access import ApplicationDraft
from backend.app.models.application import Application
from backend.app.models.automation import ApplicationAutomationJob
from backend.app.models.job import JobLifecycle, NormalizedJob
from backend.app.models.resume import Resume, ResumeVersion
from backend.app.services.application_drafts import EXPORTABLE_SECTIONS, ApplicationDraftService
from backend.app.services.tailoring.documents import TailorProposal

MAX_REQUESTS_PER_DAY = 10


class FixedProposalProvider:
    """A TailorProvider that returns a proposal written elsewhere; TruthGuard still checks it."""

    model = None

    def __init__(self, proposal: TailorProposal, name: str):
        self.proposal = proposal
        self.name = name[:40]

    def propose(self, factbook, job) -> TailorProposal:
        return self.proposal


def primary_resume_version(owner: UUID, session) -> UUID | None:
    rows = session.execute(
        select(ResumeVersion.id, ResumeVersion.is_primary_active)
        .join(Resume, Resume.id == ResumeVersion.resume_id)
        .where(Resume.user_id == owner)
        .order_by(ResumeVersion.is_primary_active.desc(), ResumeVersion.created_at.desc())
        .limit(1)
    ).first()
    return rows[0] if rows else None


def pending_requests(owner: UUID, uow, limit: int = MAX_REQUESTS_PER_DAY) -> list[dict[str, Any]]:
    session = uow.session
    version = primary_resume_version(owner, session)
    if version is None:
        return []
    now = datetime.now(timezone.utc)
    published = and_(
        NormalizedJob.scope_eligible.is_(True), NormalizedJob.is_active.is_(True),
        NormalizedJob.lifecycle != JobLifecycle.CLOSED, NormalizedJob.scope_verified_at > now - verification_window(),
        or_(NormalizedJob.scope_application_deadline_at.is_(None), NormalizedJob.scope_application_deadline_at > now),
    )
    handled = union(
        select(Application.job_id).where(Application.user_id == owner),
        select(ApplicationAutomationJob.job_id).where(ApplicationAutomationJob.user_id == owner),
    )
    job_ids = session.scalars(
        select(NormalizedJob.id).where(published, NormalizedJob.id.not_in(handled))
        .order_by(NormalizedJob.scope_verified_at.desc())
    ).all()
    # A job with a draft is asked again only when its newest draft went stale: the owner's
    # facts or the posting changed since (e.g. new skills that a blocked letter lacked).
    drafted: dict[UUID, ApplicationDraft] = {}
    for row in session.scalars(select(ApplicationDraft).where(ApplicationDraft.user_id == owner)
                               .order_by(ApplicationDraft.created_at)):
        drafted[row.job_id] = row
    requests = []
    for job_id in job_ids:
        if len(requests) >= limit:
            break
        draft = drafted.get(job_id)
        if draft is not None and ApplicationDraftService.is_current(draft, uow):
            continue
        try:
            requests.append(ApplicationDraftService.preparation_request(owner, job_id, version, list(EXPORTABLE_SECTIONS), uow))
        except StudentSuccessfulException:
            continue  # the job stopped being visible between the query and the export
    return requests


MAX_CITED_FACTS = 12


def _cap_citations(package: dict[str, Any]) -> dict[str, Any]:
    """Agents sometimes cite every fact they used. Keep the first 12 distinct ids per text:
    TruthGuard then checks the text against exactly those, so trimming can only make the
    text fall back to the system wording, never let an unsupported claim through."""

    def cap(item):
        if isinstance(item, dict) and isinstance(item.get("fact_ids"), list):
            return {**item, "fact_ids": list(dict.fromkeys(item["fact_ids"]))[:MAX_CITED_FACTS]}
        return item

    out = dict(package)
    if isinstance(out.get("cover_letter"), list):
        out["cover_letter"] = [cap(item) for item in out["cover_letter"]]
    if isinstance(out.get("answers"), dict):
        out["answers"] = {key: cap(value) for key, value in out["answers"].items()}
    return out


def import_prepared_package(owner: UUID, package: dict[str, Any], uow) -> dict[str, Any]:
    """Draft + engine-built resume + queued dry run. Each step reports instead of aborting the rest."""

    from backend.app.schemas.agent_access import ApplicationPackageImport
    from backend.app.services.application_automation import ApplicationAutomationService
    from backend.app.services.tailored_resume import TailoredResumeService

    resume = package.get("resume")
    checked = ApplicationPackageImport.model_validate(_cap_citations({k: v for k, v in package.items() if k != "resume"}))
    job_id, version = checked.job_id, checked.resume_version_id
    result: dict[str, Any] = {"job_id": str(job_id), "draft": None, "resume": None, "queued": None}

    draft, _ = ApplicationDraftService.import_package(owner, job_id, checked.model_dump(mode="json"), uow)
    uow.commit()
    result["draft"] = draft.readiness

    revision_id = None
    try:
        provider = None
        if resume:
            provider = FixedProposalProvider(TailorProposal.model_validate(resume), f"package:{checked.source_agent.lower()}")
        run, _ = TailoredResumeService.create(owner, job_id, version, uow, provider=provider)
        result["resume"] = run.status
        if run.status == "READY" and run.revisions:
            revision_id = run.revisions[-1].id
    except StudentSuccessfulException as exc:
        uow.rollback()
        result["resume"] = exc.code

    try:
        queued = ApplicationAutomationService.queue(owner, job_id, "DRY_RUN", revision_id, uow, application_draft_id=draft.id)
        result["queued"] = queued.status
    except StudentSuccessfulException as exc:
        uow.rollback()
        result["queued"] = exc.code
    return result
