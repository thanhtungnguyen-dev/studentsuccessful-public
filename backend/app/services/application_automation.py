"""Owner-scoped application automation: queue, answers, worker protocol, evidence.

Safety invariants enforced here (and partly by the database):

* Policy decisions (what to fill, when to pause, whether to submit) are made by
  the API from typed worker reports; the worker only executes them.
* A worker must obtain a submit permit before clicking Submit.  The permit is
  granted once per automation job (partial unique index) and only for approved
  answers on an allowlisted portal with auto-submit enabled and under the cap.
* ``SUBMITTED_CONFIRMED`` requires observed confirmation evidence; only then is
  an ``applications`` row created.  Anything ambiguous is ``SUBMISSION_UNVERIFIED``
  and is never retried automatically.
* Sensitive answers come only from the user.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.application import Application, ApplicationStatus, ApplicationStatusHistory
from backend.app.models.automation import (
    ApplicationAttempt,
    ApplicationAutomationEvent,
    ApplicationAutomationJob,
    ApplicationQuestionAnswer,
    AutomationWorkerToken,
)
from backend.app.models.base import utc_now
from backend.app.models.job import NormalizedJob
from backend.app.models.profile import ApplicationAnswer, ApplicationProfile, EducationRecord
from backend.app.models.tailored_resume import TailoredResumeRevision, TailoredResumeRun
from backend.app.models.taxonomy import Company
from backend.app.models.user import User
from backend.app.schemas.automation import (
    AnswerBankEntryCreate,
    AnswerBankEntryRead,
    AnswerBankEntryUpdate,
    AnswerSheetItem,
    AutomationAttemptRead,
    AutomationEventRead,
    AutomationJobRead,
    AutomationJobSummaryRead,
    AutomationQuestionRead,
    AutomationSettingsRead,
    QuestionAnswerUpdate,
    WorkerClaimRead,
    WorkerFieldsReport,
    WorkerFillInstruction,
    WorkerPlanRead,
    WorkerResultRead,
    WorkerResultReport,
    WorkerSubmitPermitRead,
    WorkerTokenCreated,
    WorkerTokenRead,
)
from backend.app.services import worker_idle
from backend.app.services.automation import answers as answer_engine
from backend.app.services.automation import confirmation as confirmation_engine
from backend.app.services.automation import portals, state
from backend.app.services.automation.questions import DetectedField
from backend.app.services.automation.questions import fingerprint as question_fingerprint
from backend.app.services.platform import PlatformService
from backend.app.services.resume import ResumeService

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_DEGREES = {"BS": "Bachelor of Science", "BA": "Bachelor of Arts", "MS": "Master of Science", "PHD": "Doctor of Philosophy", "ASSOCIATES": "Associate"}


def _not_found(detail="Automation job not found", code="AUTOMATION_JOB_NOT_FOUND"):
    return StudentSuccessfulException(404, code, detail)


def _conflict(code: str, detail: str):
    return StudentSuccessfulException(409, code, detail)


def _sha256(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


class ApplicationAutomationService:
    storage_factory = staticmethod(lambda: ResumeService.storage_factory())

    # ============================================================ helpers
    @staticmethod
    def _require_enabled():
        if not settings.FEATURE_APPLICATION_AUTOMATION:
            raise StudentSuccessfulException(404, "FEATURE_DISABLED", "Application automation is not enabled")

    @staticmethod
    def _event(session, job: ApplicationAutomationJob, event_type: str, actor: str, *, from_status=None, to_status=None, **detail):
        session.add(
            ApplicationAutomationEvent(
                automation_job_id=job.id, user_id=job.user_id, event_type=event_type, actor=actor,
                from_status=from_status, to_status=to_status, detail=detail,
            )
        )

    @classmethod
    def _transition(cls, session, job: ApplicationAutomationJob, target: str, reason: str, actor: str, **detail):
        if job.status == target:
            job.status_reason = reason[:500]
            return
        if not state.can_transition(job.status, target):
            raise _conflict("AUTOMATION_INVALID_TRANSITION", f"Cannot move from {job.status} to {target}")
        previous = job.status
        job.status = target
        job.status_reason = reason[:500]
        if target not in {"FILLING", "SUBMITTING"}:
            job.lease_token_id = None
            job.lease_expires_at = None
        cls._event(session, job, "STATUS_CHANGED", actor, from_status=previous, to_status=target, reason=reason, **detail)

    @staticmethod
    def _owned(session, owner: UUID, automation_id: UUID, *, lock=False) -> ApplicationAutomationJob:
        query = select(ApplicationAutomationJob).where(
            ApplicationAutomationJob.id == automation_id, ApplicationAutomationJob.user_id == owner
        )
        if lock:
            query = query.with_for_update()
        job = session.scalar(query)
        if job is None:
            raise _not_found()
        return job

    @staticmethod
    def _job_context(session, job_id: UUID):
        row = session.execute(
            select(NormalizedJob, Company.name)
            .join(Company, Company.id == NormalizedJob.company_id)
            .where(NormalizedJob.id == job_id)
        ).first()
        return row

    @staticmethod
    def _profile_facts(session, owner: UUID) -> dict[str, str | None]:
        user = session.get(User, owner)
        profile = session.scalar(select(ApplicationProfile).where(ApplicationProfile.user_id == owner))
        education = session.scalar(
            select(EducationRecord)
            .where(EducationRecord.user_id == owner)
            .order_by(EducationRecord.is_primary.desc(), EducationRecord.expected_grad_year.desc())
            .limit(1)
        )
        facts: dict[str, str | None] = {"email": user.email if user else None}
        if profile is not None:
            facts.update(
                first_name=profile.legal_first_name,
                last_name=profile.legal_last_name,
                preferred_name=profile.preferred_name,
                full_name=f"{profile.legal_first_name} {profile.legal_last_name}",
                phone=profile.phone_number,
                linkedin_url=profile.linkedin_url,
                github_url=profile.github_url,
                portfolio_url=profile.portfolio_url,
                location=", ".join(p for p in (profile.address_city, profile.address_state_province) if p) or None,
            )
        if education is not None:
            facts.update(
                school=education.institution_name,
                degree=_DEGREES.get(education.degree_level),
                discipline=education.major,
                graduation_date=f"{_MONTHS[education.expected_grad_month - 1]} {education.expected_grad_year}",
            )
        return facts

    @staticmethod
    def _bank(session, owner: UUID) -> dict[str, answer_engine.BankAnswer]:
        rows = session.scalars(select(ApplicationAnswer).where(ApplicationAnswer.user_id == owner))
        return {
            row.normalized_question_key: answer_engine.BankAnswer(
                str(row.id), row.normalized_question_key, row.answer_value, row.risk_level,
                row.user_approved_for_reuse, row.expires_at, row.country_scope, str(row.company_scope_id) if row.company_scope_id else None,
            )
            for row in rows
        }

    @staticmethod
    def _questions(session, job_id: UUID) -> list[ApplicationQuestionAnswer]:
        return list(
            session.scalars(
                select(ApplicationQuestionAnswer)
                .where(ApplicationQuestionAnswer.automation_job_id == job_id)
                .order_by(ApplicationQuestionAnswer.created_at, ApplicationQuestionAnswer.fingerprint)
            )
        )

    @staticmethod
    def _attempts(session, job_id: UUID) -> list[ApplicationAttempt]:
        return list(
            session.scalars(
                select(ApplicationAttempt)
                .where(ApplicationAttempt.automation_job_id == job_id)
                .order_by(ApplicationAttempt.attempt_number)
            )
        )

    @staticmethod
    def _submissions_today(session, owner: UUID) -> int:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        return session.scalar(
            select(func.count())
            .select_from(ApplicationAttempt)
            .join(ApplicationAutomationJob, ApplicationAutomationJob.id == ApplicationAttempt.automation_job_id)
            .where(ApplicationAutomationJob.user_id == owner, ApplicationAttempt.submit_permitted_at >= start)
        ) or 0

    # ============================================================ reads
    @classmethod
    def _summary(cls, session, job: ApplicationAutomationJob) -> dict:
        normalized, company = cls._job_context(session, job.job_id)
        latest = (cls._attempts(session, job.id) or [None])[-1]
        plan = {item["field_id"]: item for item in (latest.fill_plan if latest else [])}
        needs = sum(1 for item in plan.values() if item.get("resolution") == "NEEDS_USER")
        return {
            "id": job.id, "job_id": job.job_id, "job_title": normalized.title, "company_name": company,
            "application_url": job.application_url, "portal": job.portal, "site_policy": job.site_policy,
            "mode": job.mode, "status": job.status, "status_reason": job.status_reason,
            "approved": job.approved_plan_sha256 is not None, "application_id": job.application_id,
            "tailored_revision_id": job.tailored_revision_id, "application_draft_id": job.application_draft_id,
            "attempt_count": job.attempt_count,
            "needs_answer_count": needs, "created_at": job.created_at, "updated_at": job.updated_at,
        }

    @classmethod
    def _read(cls, session, job: ApplicationAutomationJob) -> AutomationJobRead:
        attempts = cls._attempts(session, job.id)
        latest_plan = {item["fingerprint"]: item for item in (attempts[-1].fill_plan if attempts else [])}
        questions = cls._questions(session, job.id)
        question_reads = []
        sheet = []
        for row in questions:
            planned = latest_plan.get(row.fingerprint, {})
            question_reads.append(
                AutomationQuestionRead(
                    id=row.id, fingerprint=row.fingerprint, question_text=row.question_text, field_type=row.field_type,
                    options=row.options, required=row.required, kind=row.kind, risk_level=row.risk_level,
                    answer_value=row.answer_value, planned_value=planned.get("value"),
                    planned_source=planned.get("source"), resolution=planned.get("resolution"),
                    reason=planned.get("reason"),
                )
            )
            value = row.answer_value or planned.get("value")
            if row.field_type == "file" and planned.get("source") == "RESUME_FILE":
                value = "Upload the tailored resume PDF (download link above)."
            elif row.field_type == "file" and planned.get("source") == "COVER_LETTER_FILE":
                value = "Upload the cover letter PDF from your prepared application."
            sheet.append(
                AnswerSheetItem(
                    question=row.question_text, answer=value, risk_level=row.risk_level,
                    note=None if value else (planned.get("reason") or "Needs your answer."),
                )
            )
        if not sheet:
            # The form was never opened (e.g. prepare-only): offer the standard profile answers.
            facts = cls._profile_facts(session, job.user_id)
            labels = (
                ("First name", "first_name"), ("Last name", "last_name"), ("Email", "email"), ("Phone", "phone"),
                ("Location", "location"), ("LinkedIn", "linkedin_url"), ("GitHub", "github_url"),
                ("Website", "portfolio_url"), ("School", "school"), ("Degree", "degree"),
                ("Field of study", "discipline"), ("Graduation date", "graduation_date"),
            )
            sheet = [
                AnswerSheetItem(question=label, answer=facts[key], risk_level="LOW", note=None)
                for label, key in labels
                if facts.get(key)
            ]
        events = session.scalars(
            select(ApplicationAutomationEvent)
            .where(ApplicationAutomationEvent.automation_job_id == job.id)
            .order_by(ApplicationAutomationEvent.created_at, ApplicationAutomationEvent.id)
        )
        return AutomationJobRead(
            **cls._summary(session, job),
            canonical_url=job.canonical_url,
            questions=question_reads,
            attempts=[
                AutomationAttemptRead(
                    id=a.id, attempt_number=a.attempt_number, status=a.status, plan_sha256=a.plan_sha256,
                    signals=a.signals, page_url=a.page_url, screenshot_count=len(a.screenshot_keys),
                    submit_permitted_at=a.submit_permitted_at, submit_clicked_at=a.submit_clicked_at,
                    confirmation=a.confirmation, error=a.error, created_at=a.created_at, finished_at=a.finished_at,
                )
                for a in attempts
            ],
            events=[
                AutomationEventRead(
                    id=e.id, event_type=e.event_type, from_status=e.from_status, to_status=e.to_status,
                    actor=e.actor, detail=e.detail, created_at=e.created_at,
                )
                for e in events
            ],
            answer_sheet=sheet,
            resume_download_url=(
                f"/api/v1/tailored-resume-revisions/{job.tailored_revision_id}/file?format=pdf"
                if job.tailored_revision_id else None
            ),
            cover_letter_download_url=(
                f"/api/v1/application-drafts/{job.application_draft_id}/cover-letter/pdf"
                if job.application_draft_id else None
            ),
        )

    @classmethod
    def list(cls, owner: UUID, uow) -> list[AutomationJobSummaryRead]:
        cls._require_enabled()
        jobs = uow.session.scalars(
            select(ApplicationAutomationJob)
            .where(ApplicationAutomationJob.user_id == owner)
            .order_by(ApplicationAutomationJob.updated_at.desc(), ApplicationAutomationJob.id)
        )
        return [AutomationJobSummaryRead(**cls._summary(uow.session, job)) for job in jobs]

    @classmethod
    def get(cls, owner: UUID, automation_id: UUID, uow) -> AutomationJobRead:
        cls._require_enabled()
        return cls._read(uow.session, cls._owned(uow.session, owner, automation_id))

    @classmethod
    def settings_read(cls, owner: UUID, uow) -> AutomationSettingsRead:
        cls._require_enabled()
        tokens = uow.session.scalars(
            select(AutomationWorkerToken).where(AutomationWorkerToken.user_id == owner).order_by(AutomationWorkerToken.created_at)
        )
        return AutomationSettingsRead(
            auto_submit_enabled=settings.AUTOMATION_AUTO_SUBMIT_ENABLED,
            daily_submit_cap=settings.AUTOMATION_DAILY_SUBMIT_CAP,
            submissions_today=cls._submissions_today(uow.session, owner),
            site_allowlist=list(settings.automation_allowlist),
            workers=[WorkerTokenRead.model_validate(t, from_attributes=True).model_copy(
                update={"last_seen_at": worker_idle.latest(t.last_seen_at, t.id)}) for t in tokens],
        )

    # ============================================================ user mutations
    @classmethod
    def queue(cls, owner: UUID, job_id: UUID, mode: str, tailored_revision_id: UUID | None, uow, *,
              application_draft_id: UUID | None = None) -> AutomationJobRead:
        cls._require_enabled()
        session = uow.session
        context = cls._job_context(session, job_id)
        if context is None or not context[0].is_active:
            raise _not_found("Job not found", "JOB_NOT_FOUND")
        normalized, _ = context
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        session.scalar(select(NormalizedJob.id).where(NormalizedJob.id == job_id).with_for_update())
        if session.scalar(select(Application.id).where(Application.user_id == owner, Application.job_id == job_id)):
            raise _conflict("APPLICATION_ALREADY_TRACKED", "This job is already in your applications; it will not be submitted again.")

        if tailored_revision_id is not None:
            owned = session.scalar(
                select(TailoredResumeRevision.id)
                .join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
                .where(
                    TailoredResumeRevision.id == tailored_revision_id,
                    TailoredResumeRun.user_id == owner,
                    TailoredResumeRun.job_id == job_id,
                )
            )
            if owned is None:
                raise _not_found("Tailored resume not found", "TAILORED_RESUME_NOT_FOUND")
        else:
            tailored_revision_id = session.scalar(
                select(TailoredResumeRevision.id)
                .join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
                .where(TailoredResumeRun.user_id == owner, TailoredResumeRun.job_id == job_id, TailoredResumeRun.status == "READY")
                .order_by(TailoredResumeRun.created_at.desc(), TailoredResumeRevision.revision_number.desc())
                .limit(1)
            )

        if application_draft_id is not None:
            cls._usable_draft(session, owner, job_id, application_draft_id, uow)

        application_url = normalized.application_url  # the employer's official page, as published
        decision = portals.classify(application_url, settings.automation_allowlist)
        effective_mode = mode if decision.policy == "AUTOMATION_ALLOWED" else "PREPARE_ONLY"
        canonical = portals.canonical_url(application_url)
        existing = session.scalar(
            select(ApplicationAutomationJob).where(
                ApplicationAutomationJob.user_id == owner,
                (ApplicationAutomationJob.canonical_url == canonical) | (ApplicationAutomationJob.job_id == job_id)
            )
        )
        if existing is not None:
            raise _conflict("AUTOMATION_ALREADY_QUEUED", f"This application is already queued ({existing.id}).")
        job = ApplicationAutomationJob(
            id=uuid4(), user_id=owner, job_id=job_id, tailored_revision_id=tailored_revision_id,
            application_draft_id=application_draft_id, application_url=application_url, canonical_url=canonical, portal=decision.portal,
            site_policy=decision.policy, mode=effective_mode, status="DISCOVERED",
        )
        session.add(job)
        try:
            session.flush()
        except IntegrityError as error:
            uow.rollback()
            raise _conflict("AUTOMATION_ALREADY_QUEUED", "This application is already queued.") from error
        cls._event(session, job, "QUEUED", "USER", to_status="DISCOVERED", requested_mode=mode,
                   effective_mode=effective_mode, site_policy=decision.policy, site_reason=decision.reason,
                   application_draft_id=str(application_draft_id) if application_draft_id else None)
        if effective_mode == "PREPARE_ONLY":
            cls._transition(session, job, "NEEDS_HUMAN", decision.reason if decision.policy != "AUTOMATION_ALLOWED"
                            else "Prepare-only: use the answer sheet and resume to apply yourself.", "SYSTEM")
        else:
            cls._transition(session, job, "READY_TO_APPLY", "Waiting for your local worker.", "SYSTEM")
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def control(cls, owner: UUID, automation_id: UUID, action: str, uow) -> AutomationJobRead:
        cls._require_enabled()
        session = uow.session
        job = cls._owned(session, owner, automation_id, lock=True)
        if action == "start":
            if job.mode == "PREPARE_ONLY":
                raise _conflict("AUTOMATION_PREPARE_ONLY", "Prepare-only applications are submitted by you.")
            if cls._has_submission_attempt(session, job.id):
                raise _conflict("AUTOMATION_ALREADY_SUBMITTED", "A submission was already attempted; it will not be retried.")
            cls._transition(session, job, "READY_TO_APPLY", "Waiting for your local worker.", "USER")
        elif action == "pause":
            if job.status not in {"READY_TO_APPLY", "AWAITING_APPROVAL", "FAILED"}:
                raise _conflict("AUTOMATION_NOT_PAUSABLE", f"Cannot pause while {job.status}.")
            cls._transition(session, job, "NEEDS_HUMAN", "Paused by you.", "USER")
        elif action == "cancel":
            if job.status in {"SUBMITTING", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED"}:
                raise _conflict("AUTOMATION_NOT_CANCELLABLE", f"Cannot cancel while {job.status}.")
            cls._transition(session, job, "SKIPPED", "Cancelled by you.", "USER")
        else:  # pragma: no cover - routed actions only
            raise _not_found()
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def approve(cls, owner: UUID, automation_id: UUID, uow) -> AutomationJobRead:
        """Bind approval to the exact plan of the latest completed fill."""

        cls._require_enabled()
        session = uow.session
        job = cls._owned(session, owner, automation_id, lock=True)
        if job.status != "AWAITING_APPROVAL":
            raise _conflict("AUTOMATION_NOT_AWAITING_APPROVAL", "Run a dry run first, then approve the filled answers.")
        if job.site_policy != "AUTOMATION_ALLOWED":
            raise _conflict("AUTOMATION_SITE_NOT_ALLOWED", "This site is not approved for automatic submission.")
        latest = (cls._attempts(session, job.id) or [None])[-1]
        if latest is None or latest.plan_sha256 is None or answer_engine.unresolved(
            [answer_engine.FieldPlan(**{**p, "options": tuple(p["options"])}) for p in latest.fill_plan]
        ):
            raise _conflict("AUTOMATION_PLAN_INCOMPLETE", "Every required question needs an answer before approval.")
        job.approved_plan_sha256 = latest.plan_sha256
        job.approved_at = utc_now()
        if portals.assisted_only(job.application_url, settings.automation_allowlist):
            job.mode = "ASSISTED"
            message = "Approved: your worker opens the form filled with these answers; you click Submit."
        else:
            job.mode = "AUTO_SUBMIT_APPROVED"
            message = "Approved: the worker may submit these exact answers."
        cls._event(session, job, "APPROVED", "USER", plan_sha256=latest.plan_sha256, attempt=latest.attempt_number)
        cls._transition(session, job, "READY_TO_APPLY", message, "USER")
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def approve_with_readiness(cls, owner: UUID, automation_id: UUID, uow) -> AutomationJobRead:
        """The owner's single approval: readiness review for this job, then the exact-plan approval."""

        from backend.app.schemas.platform import ReadinessReviewInput
        from backend.app.services.automation.readiness import record_readiness, requirements_hash

        job = cls._owned(uow.session, owner, automation_id)
        record_readiness(owner, job.job_id, ReadinessReviewInput(
            authorization_reviewed=True, availability_compatible=True,
            requirements_sha256=requirements_hash(owner, job.job_id, uow)), uow)
        return cls.approve(owner, automation_id, uow)

    @classmethod
    def set_mode(cls, owner: UUID, automation_id: UUID, mode: str, uow) -> AutomationJobRead:
        cls._require_enabled()
        session = uow.session
        job = cls._owned(session, owner, automation_id, lock=True)
        if job.status in {"FILLING", "SUBMITTING", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED"}:
            raise _conflict("AUTOMATION_MODE_LOCKED", f"Cannot change the mode while {job.status}.")
        if job.site_policy != "AUTOMATION_ALLOWED" and mode != "PREPARE_ONLY":
            raise _conflict("AUTOMATION_SITE_NOT_ALLOWED", "This site only supports prepare-only.")
        if mode == "AUTO_SUBMIT_APPROVED" and job.approved_plan_sha256 is None:
            raise _conflict("AUTOMATION_APPROVAL_REQUIRED", "Run a dry run and approve the answers first.")
        if mode == "AUTO_SUBMIT_APPROVED" and portals.assisted_only(job.application_url, settings.automation_allowlist):
            raise _conflict("AUTOMATION_SITE_ASSISTED_ONLY", "On this site you click Submit yourself (Assisted).")
        cls._event(session, job, "MODE_CHANGED", "USER", previous=job.mode, mode=mode)
        job.mode = mode
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def answer_question(cls, owner: UUID, automation_id: UUID, question_id: UUID, payload: QuestionAnswerUpdate, uow) -> AutomationJobRead:
        cls._require_enabled()
        session = uow.session
        job = cls._owned(session, owner, automation_id, lock=True)
        if job.status in {"FILLING", "SUBMITTING", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED"}:
            raise _conflict("AUTOMATION_ANSWERS_LOCKED", f"Answers cannot change while {job.status}.")
        question = session.scalar(
            select(ApplicationQuestionAnswer).where(
                ApplicationQuestionAnswer.id == question_id, ApplicationQuestionAnswer.automation_job_id == job.id
            )
        )
        if question is None:
            raise _not_found("Question not found", "AUTOMATION_QUESTION_NOT_FOUND")
        value = payload.answer_value.strip() if payload.answer_value else None
        if value and question.field_type in {"select", "radio"} and value.casefold() not in {o.casefold() for o in question.options}:
            raise StudentSuccessfulException(422, "ANSWER_NOT_AN_OPTION", "Choose one of the form's options.")
        question.answer_value = value or None
        # Any answer change invalidates a prior approval: the plan hash will differ.
        if job.approved_plan_sha256 is not None:
            job.approved_plan_sha256 = None
            job.approved_at = None
            if job.mode == "AUTO_SUBMIT_APPROVED":
                job.mode = "DRY_RUN"
        cls._event(session, job, "ANSWER_UPDATED", "USER", fingerprint=question.fingerprint,
                   risk_level=question.risk_level, saved_to_bank=bool(payload.save_to_answer_bank and value))
        if payload.save_to_answer_bank and value:
            bank = session.scalar(
                select(ApplicationAnswer).where(
                    ApplicationAnswer.user_id == owner, ApplicationAnswer.normalized_question_key == question.fingerprint
                )
            )
            if bank is None:
                bank = ApplicationAnswer(
                    user_id=owner, normalized_question_key=question.fingerprint,
                    original_question_prompt=question.question_text[:5000],
                    answer_type=question.field_type, is_sensitive=question.risk_level == "SENSITIVE",
                    risk_level=question.risk_level, source="APPLICATION",
                    answer_value=value, user_approved_for_reuse=True,
                )
                session.add(bank)
            else:
                bank.answer_value = value
                bank.user_approved_for_reuse = True
                bank.last_confirmed_at = utc_now()
            normalized = session.get(NormalizedJob, job.job_id)
            bank.country_scope = "CA" if question.risk_level == "SENSITIVE" and normalized.scope_eligible else None
            bank.company_scope_id = normalized.company_id if question.risk_level == "REVIEW" else None
            if question.risk_level != "LOW":
                bank.expires_at = utc_now() + timedelta(days=90)
        if job.status in {"NEEDS_HUMAN", "AWAITING_APPROVAL"} and job.mode != "PREPARE_ONLY":
            reason = "Answers changed: run again to fill the updated answers."
            job.status_reason = reason
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    # ------------------------------------------------------------ answer bank
    @staticmethod
    def _bank_read(row: ApplicationAnswer) -> AnswerBankEntryRead:
        return AnswerBankEntryRead(
            id=row.id, fingerprint=row.normalized_question_key, question=row.original_question_prompt,
            answer_value=row.answer_value, risk_level=row.risk_level, approved_for_reuse=row.user_approved_for_reuse,
            expires_at=row.expires_at, last_confirmed_at=row.last_confirmed_at,
            country_scope=row.country_scope, company_scope_id=row.company_scope_id,
        )

    @classmethod
    def bank_list(cls, owner: UUID, uow) -> list[AnswerBankEntryRead]:
        cls._require_enabled()
        rows = uow.session.scalars(
            select(ApplicationAnswer).where(ApplicationAnswer.user_id == owner).order_by(ApplicationAnswer.normalized_question_key)
        )
        return [cls._bank_read(row) for row in rows]

    @classmethod
    def bank_create(cls, owner: UUID, payload: AnswerBankEntryCreate, uow) -> AnswerBankEntryRead:
        """Save an answer the owner typed for a question they expect on forms (e.g. start date)."""

        from backend.app.services.automation.questions import classify

        cls._require_enabled()
        session = uow.session
        question = " ".join(payload.question.split())
        value = payload.answer_value.strip()
        key = question_fingerprint(question)
        risk = classify(DetectedField(field_id="bank", label=question, type="textarea")).risk
        row = session.scalar(select(ApplicationAnswer).where(
            ApplicationAnswer.user_id == owner, ApplicationAnswer.normalized_question_key == key))
        if row is None:
            row = ApplicationAnswer(
                user_id=owner, normalized_question_key=key, original_question_prompt=question[:5000],
                answer_type="textarea", is_sensitive=risk == "SENSITIVE", risk_level=risk, source="USER",
                answer_value=value, user_approved_for_reuse=True,
            )
            session.add(row)
        else:
            row.answer_value = value
            row.user_approved_for_reuse = True
            row.last_confirmed_at = utc_now()
        if risk != "LOW":
            row.expires_at = utc_now() + timedelta(days=90)
        session.flush()
        result = cls._bank_read(row)
        uow.commit()
        return result

    @classmethod
    def bank_update(cls, owner: UUID, entry_id: UUID, payload: AnswerBankEntryUpdate, uow) -> AnswerBankEntryRead:
        cls._require_enabled()
        row = uow.session.scalar(select(ApplicationAnswer).where(ApplicationAnswer.id == entry_id, ApplicationAnswer.user_id == owner))
        if row is None:
            raise _not_found("Saved answer not found", "ANSWER_NOT_FOUND")
        if "answer_value" in payload.model_fields_set and payload.answer_value:
            row.answer_value = payload.answer_value.strip()
            row.last_confirmed_at = utc_now()
        if "approved_for_reuse" in payload.model_fields_set and payload.approved_for_reuse is not None:
            row.user_approved_for_reuse = payload.approved_for_reuse
        if "expires_at" in payload.model_fields_set:
            row.expires_at = payload.expires_at
        uow.session.flush()
        result = cls._bank_read(row)
        uow.commit()
        return result

    @classmethod
    def bank_delete(cls, owner: UUID, entry_id: UUID, uow) -> None:
        cls._require_enabled()
        row = uow.session.scalar(select(ApplicationAnswer).where(ApplicationAnswer.id == entry_id, ApplicationAnswer.user_id == owner))
        if row is None:
            raise _not_found("Saved answer not found", "ANSWER_NOT_FOUND")
        uow.session.delete(row)
        uow.commit()

    # ------------------------------------------------------------ worker tokens
    @classmethod
    def create_worker_token(cls, owner: UUID, label: str, uow, capabilities=None) -> WorkerTokenCreated:
        cls._require_enabled()
        token = "ssw_" + secrets.token_urlsafe(32)
        row = AutomationWorkerToken(user_id=owner, token_sha256=_sha256(token), label=label.strip(),
            capabilities=capabilities or ["APPLY"], expires_at=utc_now() + timedelta(days=90))
        uow.session.add(row)
        uow.session.flush()
        result = WorkerTokenCreated(**WorkerTokenRead.model_validate(row, from_attributes=True).model_dump(), token=token)
        uow.commit()
        return result

    @classmethod
    def revoke_worker_token(cls, owner: UUID, token_id: UUID, uow) -> None:
        cls._require_enabled()
        row = uow.session.scalar(
            select(AutomationWorkerToken).where(AutomationWorkerToken.id == token_id, AutomationWorkerToken.user_id == owner)
        )
        if row is None:
            raise _not_found("Worker not found", "WORKER_NOT_FOUND")
        if row.revoked_at is None:
            row.revoked_at = utc_now()
        uow.commit()
        worker_idle.forget_tokens()

    @staticmethod
    def authenticate_worker(token: str | None, uow) -> AutomationWorkerToken:
        if not token or not token.startswith("ssw_") or len(token) > 200:
            raise StudentSuccessfulException(401, "WORKER_UNAUTHORIZED", "Worker token is missing or invalid")
        row = uow.session.scalar(
            select(AutomationWorkerToken).where(AutomationWorkerToken.token_sha256 == _sha256(token))
        )
        if row is None or row.revoked_at is not None or (row.expires_at is not None and row.expires_at <= utc_now()):
            raise StudentSuccessfulException(401, "WORKER_UNAUTHORIZED", "Worker token is missing or invalid")
        user = uow.session.get(User, row.user_id)
        if user is None or not user.is_active:
            raise StudentSuccessfulException(401, "WORKER_UNAUTHORIZED", "Worker token is missing or invalid")
        worker_idle.remember_token(_sha256(token), row)
        return row

    @staticmethod
    def cached_worker(token: str | None):
        """A worker token already verified against the database, from memory; None if unknown."""
        if not token or not token.startswith("ssw_") or len(token) > 200:
            return None
        return worker_idle.cached_token(_sha256(token))

    # ============================================================ worker protocol
    @staticmethod
    def _has_submission_attempt(session, job_id) -> bool:
        return session.scalar(
            select(ApplicationAttempt.id).where(
                ApplicationAttempt.automation_job_id == job_id,
                ApplicationAttempt.status.in_(("SUBMIT_PERMITTED", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED")),
            ).limit(1)
        ) is not None

    @classmethod
    def heartbeat(cls, worker: AutomationWorkerToken, uow) -> dict:
        cls._require_enabled()
        worker.last_seen_at = worker_idle.mark_seen(worker.id)
        uow.commit()
        return {"ok": True, "server_time": utc_now(), "auto_submit_enabled": settings.AUTOMATION_AUTO_SUBMIT_ENABLED}

    @classmethod
    def heartbeat_from_memory(cls, worker) -> dict:
        cls._require_enabled()
        return {"ok": True, "server_time": worker_idle.mark_seen(worker.id),
                "auto_submit_enabled": settings.AUTOMATION_AUTO_SUBMIT_ENABLED}

    @classmethod
    def _expire_leases(cls, session, owner: UUID):
        now = utc_now()
        stale = session.scalars(
            select(ApplicationAutomationJob)
            .where(
                ApplicationAutomationJob.user_id == owner,
                ApplicationAutomationJob.status.in_(("FILLING", "SUBMITTING")),
                ApplicationAutomationJob.lease_expires_at < now,
            )
            .with_for_update(skip_locked=True)
        )
        for job in stale:
            attempt = (cls._attempts(session, job.id) or [None])[-1]
            if job.status == "SUBMITTING" or (attempt is not None and attempt.status == "SUBMIT_PERMITTED"):
                # The click may or may not have happened: never retry blindly.
                if attempt is not None and attempt.status == "SUBMIT_PERMITTED":
                    attempt.status = "SUBMISSION_UNVERIFIED"
                    attempt.finished_at = now
                    attempt.error = "Worker lease expired after the submit permit."
                cls._transition(session, job, "SUBMISSION_UNVERIFIED",
                                "The worker stopped after being allowed to submit. Check the portal or your email.", "SYSTEM")
            else:
                if attempt is not None and attempt.status == "FILLING":
                    attempt.status = "ABANDONED"
                    attempt.finished_at = now
                cls._transition(session, job, "FAILED", "The worker stopped responding while filling.", "SYSTEM")

    @classmethod
    def _upgrade_fillable(cls, session, owner: UUID) -> None:
        """Prepare-only applications on careers sites the worker can now fill (including forms
        an employer embeds on its own page) move to a dry run; nothing was ever attempted on them."""
        rows = session.scalars(select(ApplicationAutomationJob).where(
            ApplicationAutomationJob.user_id == owner, ApplicationAutomationJob.site_policy == "PREPARE_ONLY",
            ApplicationAutomationJob.mode == "PREPARE_ONLY", ApplicationAutomationJob.status == "NEEDS_HUMAN",
            ApplicationAutomationJob.attempt_count == 0)).all()
        for job in rows:
            url = job.application_url
            decision = portals.classify(url, settings.automation_allowlist)
            if decision.policy != "AUTOMATION_ALLOWED":
                continue
            canonical = portals.canonical_url(url)
            taken = session.scalar(select(ApplicationAutomationJob.id).where(
                ApplicationAutomationJob.user_id == owner, ApplicationAutomationJob.canonical_url == canonical,
                ApplicationAutomationJob.id != job.id))
            if taken is not None:
                continue
            cls._event(session, job, "SITE_UPGRADED", "SYSTEM", previous_url=job.application_url, application_url=url,
                       site_policy=decision.policy, site_reason=decision.reason)
            job.application_url, job.canonical_url, job.portal = url, canonical, decision.portal
            job.site_policy, job.mode = decision.policy, "DRY_RUN"
            cls._transition(session, job, "READY_TO_APPLY", "Your worker can fill this form now: dry run queued.", "SYSTEM")
        if rows:
            session.flush()

    @classmethod
    def claim(cls, worker: AutomationWorkerToken, uow) -> WorkerClaimRead | None:
        cls._require_enabled()
        session = uow.session
        if PlatformService.paused(worker.user_id, session):
            return None
        # Serialize claims across every device/token belonging to this owner.
        # Locking only a queue row lets two workers claim different rows together.
        session.scalar(select(User.id).where(User.id == worker.user_id).with_for_update())
        worker.last_seen_at = utc_now()
        cls._expire_leases(session, worker.user_id)
        busy = session.scalar(
            select(func.count()).select_from(ApplicationAutomationJob).where(
                ApplicationAutomationJob.user_id == worker.user_id,
                ApplicationAutomationJob.status.in_(("FILLING", "SUBMITTING")),
            )
        )
        if busy:
            uow.commit()
            return None  # concurrency 1 per account
        cls._upgrade_fillable(session, worker.user_id)
        job = session.scalar(
            select(ApplicationAutomationJob)
            .where(ApplicationAutomationJob.user_id == worker.user_id, ApplicationAutomationJob.status.in_(tuple(state.CLAIMABLE)))
            .order_by(ApplicationAutomationJob.updated_at, ApplicationAutomationJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            uow.commit()
            return None
        if job.mode == "PREPARE_ONLY" or job.site_policy != "AUTOMATION_ALLOWED":
            cls._transition(session, job, "NEEDS_HUMAN", "Prepare-only: apply yourself with the answer sheet.", "SYSTEM")
            uow.commit()
            return None
        if cls._has_submission_attempt(session, job.id):
            cls._transition(session, job, "NEEDS_HUMAN", "A submission was already attempted; it will not be retried.", "SYSTEM")
            uow.commit()
            return None
        job.attempt_count += 1
        lease_until = utc_now() + timedelta(seconds=settings.AUTOMATION_LEASE_SECONDS)
        attempt = ApplicationAttempt(
            id=uuid4(), automation_job_id=job.id, attempt_number=job.attempt_count,
            idempotency_key=_sha256(f"{job.user_id}|{job.canonical_url}|{job.attempt_count}"),
            status="FILLING",
        )
        session.add(attempt)
        cls._transition(session, job, "FILLING", f"Worker '{worker.label}' is filling the form.", "WORKER", attempt=attempt.attempt_number)
        job.lease_token_id = worker.id
        job.lease_expires_at = lease_until
        session.flush()
        result = WorkerClaimRead(
            automation_job_id=job.id, attempt_id=attempt.id, attempt_number=attempt.attempt_number,
            idempotency_key=attempt.idempotency_key, application_url=job.application_url, portal=job.portal,
            site_policy=job.site_policy, mode=job.mode,
            allowed_hosts=[(urlsplit(job.application_url).hostname or "").casefold()],
            has_resume_file=job.tailored_revision_id is not None, lease_expires_at=lease_until,
        )
        uow.commit()
        return result

    @classmethod
    def _worker_attempt(cls, session, worker: AutomationWorkerToken, attempt_id: UUID, *, lock=True):
        query = (
            select(ApplicationAttempt, ApplicationAutomationJob)
            .join(ApplicationAutomationJob, ApplicationAutomationJob.id == ApplicationAttempt.automation_job_id)
            .where(ApplicationAttempt.id == attempt_id, ApplicationAutomationJob.user_id == worker.user_id)
        )
        if lock:
            query = query.with_for_update()
        if lock:
            session.scalar(select(User.id).where(User.id == worker.user_id).with_for_update())
        row = session.execute(query).first()
        if row is None:
            raise _not_found("Attempt not found", "ATTEMPT_NOT_FOUND")
        attempt, job = row
        if job.status in {"FILLING", "SUBMITTING"}:
            if job.lease_token_id != worker.id:
                raise _conflict("WORKER_LEASE_OWNER", "This attempt belongs to another worker.")
            if job.lease_expires_at is None or job.lease_expires_at <= utc_now():
                raise _conflict("WORKER_LEASE_EXPIRED", "This worker lease expired; reconcile before continuing.")
        if attempt.attempt_number != job.attempt_count:
            raise _conflict("WORKER_ATTEMPT_SUPERSEDED", "A newer attempt replaced this checkpoint.")
        worker.last_seen_at = utc_now()
        return attempt, job

    @classmethod
    def report_fields(cls, worker: AutomationWorkerToken, attempt_id: UUID, report: WorkerFieldsReport, uow) -> WorkerPlanRead:
        cls._require_enabled()
        session = uow.session
        attempt, job = cls._worker_attempt(session, worker, attempt_id)
        if attempt.status != "FILLING" or job.status != "FILLING":
            raise _conflict("ATTEMPT_NOT_FILLING", "This attempt is no longer filling.")
        if not portals.same_origin(job.application_url, report.page_url):
            raise _conflict("ATTEMPT_ORIGIN_CHANGED", "The form left this application's origin.")
        detected = [
            DetectedField(f.field_id, f.label, f.type, f.required, f.name, tuple(f.options)) for f in report.fields
        ]
        existing = {q.fingerprint: q for q in cls._questions(session, job.id)}
        job_answers = {fp: q.answer_value for fp, q in existing.items() if q.answer_value}
        normalized_context = session.get(NormalizedJob, job.job_id)
        letter_sha, drafted = cls._draft_fill(session, job, uow)
        plans = answer_engine.resolve(
            detected, profile=cls._profile_facts(session, job.user_id), bank=cls._bank(session, job.user_id),
            job_answers=job_answers, now=utc_now(), has_resume_file=job.tailored_revision_id is not None,
            country_code="CA" if normalized_context.scope_eligible else None, company_id=str(normalized_context.company_id),
            cover_letter_sha256=letter_sha, draft_answers=drafted,
        )
        for item in plans:
            if item.fingerprint not in existing:
                row = ApplicationQuestionAnswer(
                    automation_job_id=job.id, fingerprint=item.fingerprint, question_text=item.label[:5000] or item.field_id,
                    field_type=item.type, options=list(item.options), required=item.required, kind=item.kind,
                    risk_level=item.risk,
                )
                session.add(row)
                existing[item.fingerprint] = row
        plan_sha = answer_engine.plan_fingerprint(plans)
        signals = list(dict.fromkeys(report.signals))
        if not report.fields:
            signals.append("FORM_NOT_FOUND")
        decision = state.decide_after_fill(
            mode=job.mode, site_policy=job.site_policy, signals=signals,
            unresolved_count=len(answer_engine.unresolved(plans)), plan_fingerprint=plan_sha,
            approved_fingerprint=job.approved_plan_sha256,
            auto_submit_enabled=settings.AUTOMATION_AUTO_SUBMIT_ENABLED,
            submits_today=cls._submissions_today(session, job.user_id), daily_cap=settings.AUTOMATION_DAILY_SUBMIT_CAP,
        )
        attempt.detected_fields = [f.model_dump() for f in report.fields]
        attempt.fill_plan = [p.as_json() for p in plans]
        attempt.plan_sha256 = plan_sha
        attempt.signals = signals
        attempt.page_url = report.page_url
        cls._event(session, job, "FIELDS_RESOLVED", "WORKER", attempt=attempt.attempt_number, fields=len(plans),
                   unresolved=len(answer_engine.unresolved(plans)), signals=signals, plan_sha256=plan_sha)
        if decision.next_status == "SUBMITTING":
            cls._transition(session, job, "SUBMITTING", decision.reason, "SYSTEM", attempt=attempt.attempt_number)
            job.lease_expires_at = utc_now() + timedelta(seconds=settings.AUTOMATION_LEASE_SECONDS)
        else:
            attempt.status = "AWAITING_APPROVAL" if decision.next_status == "AWAITING_APPROVAL" else "PAUSED"
            if decision.next_status != "NEEDS_HUMAN" or job.mode != "ASSISTED":
                attempt.finished_at = utc_now()
            cls._transition(session, job, decision.next_status, decision.reason, "SYSTEM", attempt=attempt.attempt_number)
        fill = [
            WorkerFillInstruction(field_id=p.field_id, type=p.type, value=p.value, source=p.source)
            for p in plans
            if p.resolution == "RESOLVED"
        ]
        session.flush()
        result = WorkerPlanRead(
            next_status=job.status, reason=decision.reason, fill=fill,
            unresolved=[p.field_id for p in answer_engine.unresolved(plans)], plan_sha256=plan_sha,
            request_submit_permit=decision.may_submit,
        )
        uow.commit()
        return result

    @classmethod
    def submit_permit(cls, worker: AutomationWorkerToken, attempt_id: UUID, uow) -> WorkerSubmitPermitRead:
        """Grant at most one permit per automation job; re-check every gate atomically."""

        cls._require_enabled()
        session = uow.session
        attempt, job = cls._worker_attempt(session, worker, attempt_id)

        def deny(reason: str) -> WorkerSubmitPermitRead:
            cls._event(session, job, "SUBMIT_PERMIT_DENIED", "SYSTEM", attempt=attempt.attempt_number, reason=reason)
            if job.status == "SUBMITTING" and attempt.status == "FILLING":
                attempt.status = "AWAITING_APPROVAL"
                attempt.finished_at = utc_now()
                cls._transition(session, job, "AWAITING_APPROVAL", reason, "SYSTEM")
            uow.commit()
            return WorkerSubmitPermitRead(permitted=False, reason=reason)

        if PlatformService.paused(job.user_id, session):
            return deny("All application work is paused in platform settings.")
        if job.status != "SUBMITTING" or attempt.status != "FILLING":
            return deny("This attempt was not cleared to submit.")
        if job.site_policy != "AUTOMATION_ALLOWED" or job.mode != "AUTO_SUBMIT_APPROVED":
            return deny("Automatic submission is not allowed for this application.")
        if portals.assisted_only(job.application_url, settings.automation_allowlist):
            return deny("On this site you click Submit yourself.")
        if not settings.AUTOMATION_AUTO_SUBMIT_ENABLED:
            return deny("Automatic submission is turned off on this server.")
        if job.approved_plan_sha256 is None or job.approved_plan_sha256 != attempt.plan_sha256:
            return deny("The answers to submit do not match your approval.")
        from backend.app.services.automation.readiness import submission_reasons
        reasons = submission_reasons(job, attempt, uow)
        if reasons:
            return deny(" ".join(reasons))
        if cls._submissions_today(session, job.user_id) >= settings.AUTOMATION_DAILY_SUBMIT_CAP:
            return deny("Today's automatic submission limit is reached.")
        if session.scalar(select(Application.id).where(Application.user_id == job.user_id, Application.job_id == job.job_id)):
            return deny("This job is already in your applications.")
        if cls._has_submission_attempt(session, job.id):
            return deny("A submission was already attempted for this application.")
        attempt.status = "SUBMIT_PERMITTED"
        attempt.submit_permitted_at = utc_now()
        try:
            session.flush()
        except IntegrityError:
            uow.rollback()
            return WorkerSubmitPermitRead(permitted=False, reason="A submission was already attempted for this application.")
        cls._event(session, job, "SUBMIT_PERMITTED", "SYSTEM", attempt=attempt.attempt_number, idempotency_key=attempt.idempotency_key)
        uow.commit()
        return WorkerSubmitPermitRead(permitted=True, reason="Submit once, then report what the page shows.")

    @classmethod
    def report_result(cls, worker: AutomationWorkerToken, attempt_id: UUID, report: WorkerResultReport, uow) -> WorkerResultRead:
        cls._require_enabled()
        session = uow.session
        attempt, job = cls._worker_attempt(session, worker, attempt_id)
        from backend.app.domain.contracts import content_hash
        report_sha = content_hash(report.model_dump(mode="json"))
        recorded_sha = (attempt.confirmation or {}).get("report_sha256")
        if recorded_sha:
            if recorded_sha != report_sha:
                raise _conflict("RESULT_REPLAY_CONFLICT", "This attempt already recorded different result evidence.")
            return WorkerResultRead(status=job.status, confirmed=attempt.status == "SUBMITTED_CONFIRMED",
                                    reason=attempt.confirmation["reason"])
        if not portals.same_origin(job.application_url, report.url_before):
            raise _conflict("ATTEMPT_ORIGIN_CHANGED", "Confirmation does not belong to this application origin.")
        if report.clicked_by == "WORKER":
            if attempt.status != "SUBMIT_PERMITTED":
                raise _conflict("ATTEMPT_NOT_PERMITTED", "This attempt has no submit permit.")
        else:
            # The user clicked Submit in an assisted/paused browser; only a confirmation counts.
            if job.status not in {"NEEDS_HUMAN", "SUBMISSION_UNVERIFIED"} or attempt.status not in {"PAUSED", "SUBMISSION_UNVERIFIED"}:
                raise _conflict("ATTEMPT_NOT_WATCHING", "This attempt is not waiting for your submission.")
        result = confirmation_engine.evaluate(
            portal=job.portal, submit_clicked=report.submit_clicked, url_before=report.url_before,
            url_after=report.url_after, page_text=report.page_text, form_still_present=report.form_still_present,
        )
        now = utc_now()
        evidence = {
            "report_sha256": report_sha, "observed_at": now.isoformat(), "url": report.url_after, "quote": result.quote,
            "receipt_id": result.receipt_id, "url_matched": result.url_matched, "clicked_by": report.clicked_by,
            "signals": list(report.signals), "reason": result.reason,
        }
        if report.submit_clicked and attempt.submit_clicked_at is None:
            attempt.submit_clicked_at = now
        if result.confirmed:
            attempt.status = "SUBMITTED_CONFIRMED"
            attempt.confirmation = evidence
            attempt.finished_at = now
            cls._transition(session, job, "SUBMITTED_CONFIRMED", "Submission confirmed by the portal.", "WORKER",
                            attempt=attempt.attempt_number, evidence=evidence)
            cls._record_application(session, job, attempt, evidence)
            session.flush()
            uow.commit()
            return WorkerResultRead(status=job.status, confirmed=True, reason=result.reason)
        if report.clicked_by == "USER":
            cls._event(session, job, "CONFIRMATION_NOT_OBSERVED", "WORKER", attempt=attempt.attempt_number, evidence=evidence)
            uow.commit()
            return WorkerResultRead(status=job.status, confirmed=False, reason=result.reason)
        attempt.status = "SUBMISSION_UNVERIFIED"
        attempt.confirmation = evidence
        attempt.finished_at = now
        reason = result.reason
        if "CAPTCHA" in report.signals or "OTP" in report.signals:
            reason = state.HUMAN_SIGNALS["CAPTCHA" if "CAPTCHA" in report.signals else "OTP"] + " Finish it in the browser."
        cls._transition(session, job, "SUBMISSION_UNVERIFIED", reason + " It will not be retried automatically.",
                        "WORKER", attempt=attempt.attempt_number, evidence=evidence)
        uow.commit()
        return WorkerResultRead(status=job.status, confirmed=False, reason=reason)

    @classmethod
    def select_latest_resume(cls, owner, automation_id, expected_revision_id, uow):
        """Replace a stale unsubmitted artifact without erasing attempt history."""
        from backend.app.services.automation.readiness import requirements_hash
        cls._require_enabled()
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        job = cls._owned(session, owner, automation_id, lock=True)
        if job.tailored_revision_id != expected_revision_id:
            raise _conflict("RESUME_SELECTION_CONFLICT", "The selected resume changed elsewhere. Reload this application.")
        if job.status in {"FILLING", "SUBMITTING", "SUBMISSION_UNVERIFIED", "SUBMITTED_CONFIRMED", "SKIPPED"} or cls._has_submission_attempt(session, job.id):
            raise _conflict("RESUME_SELECTION_LOCKED", "Stop active work before replacing a resume; submitted or uncertain attempts cannot change files.")
        if session.scalar(select(Application.id).where(Application.user_id == owner, Application.job_id == job.job_id)):
            raise _conflict("APPLICATION_ALREADY_TRACKED", "This job is already recorded in Applications.")
        digest = requirements_hash(owner, job.job_id, uow)
        latest = session.scalar(select(TailoredResumeRevision).join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
            .where(TailoredResumeRun.user_id == owner, TailoredResumeRun.job_id == job.job_id,
                   TailoredResumeRun.status == "READY", TailoredResumeRun.job_snapshot_sha256 == digest)
            .order_by(TailoredResumeRun.created_at.desc(), TailoredResumeRevision.revision_number.desc(), TailoredResumeRevision.id).limit(1))
        if latest is None:
            raise _conflict("CURRENT_RESUME_REQUIRED", "Prepare a resume against the current job requirements first.")
        if latest.id == job.tailored_revision_id:
            return cls._read(session, job)
        previous = job.tailored_revision_id
        for attempt in cls._attempts(session, job.id):
            if attempt.status in {"FILLING", "PAUSED", "AWAITING_APPROVAL", "FAILED"}:
                attempt.status = "ABANDONED"
                attempt.finished_at = utc_now()
        job.tailored_revision_id = latest.id
        job.approved_plan_sha256 = None
        job.approved_at = None
        job.mode = "PREPARE_ONLY" if job.site_policy != "AUTOMATION_ALLOWED" or job.mode == "PREPARE_ONLY" else "DRY_RUN"
        reason = "Resume updated. Run a new dry run and review the new files and answers."
        if job.mode == "PREPARE_ONLY":
            if job.status == "FAILED":
                cls._transition(session, job, "READY_TO_APPLY", reason, "USER")
            cls._transition(session, job, "NEEDS_HUMAN", "Updated prepare-only packet. Review the new resume before applying.", "USER")
        else:
            cls._transition(session, job, "READY_TO_APPLY", reason, "USER")
        cls._event(session, job, "RESUME_REPLACED", "USER", previous_revision=str(previous) if previous else None, revision=str(latest.id))
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def confirm_manual(cls, owner, automation_id, payload, uow):
        """Explicit human attestation reconciles a blocker/uncertain attempt.

        It is never labeled an observed employer receipt or a worker click.
        An active browser must stop before this path can be used.
        """
        cls._require_enabled()
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        job = cls._owned(session, owner, automation_id, lock=True)
        if job.tailored_revision_id != payload.confirmed_revision_id:
            raise _conflict("CONFIRMED_RESUME_MISMATCH", "Confirm the exact resume shown for this job; use Applications for a different file.")
        if job.status == "SUBMITTED_CONFIRMED":
            return cls._read(session, job)
        if job.status not in {"NEEDS_HUMAN", "SUBMISSION_UNVERIFIED"}:
            raise _conflict("MANUAL_CONFIRMATION_NOT_READY", "Pause or reconcile the worker before confirming a manual submission.")
        attempt = session.scalar(select(ApplicationAttempt).where(ApplicationAttempt.automation_job_id == job.id)
            .order_by(ApplicationAttempt.attempt_number.desc()).limit(1).with_for_update())
        if attempt is None or attempt.status == "ABANDONED":
            job.attempt_count += 1
            attempt = ApplicationAttempt(automation_job_id=job.id, attempt_number=job.attempt_count,
                idempotency_key=_sha256(f"manual:{job.id}"), status="PAUSED")
            session.add(attempt)
        now = utc_now()
        evidence = {"source": "USER", "url": job.application_url, "manual_note": payload.note.strip(),
                    "confirmation_type": "USER_ATTESTATION"}
        attempt.status = "SUBMITTED_CONFIRMED"
        attempt.submit_clicked_at = now
        attempt.finished_at = now
        attempt.confirmation = evidence
        cls._record_application(session, job, attempt, evidence)
        cls._transition(session, job, "SUBMITTED_CONFIRMED", "You confirmed manual submission using the selected resume.", "USER")
        session.flush()
        result = cls._read(session, job)
        uow.commit()
        return result

    @classmethod
    def _record_application(cls, session, job, attempt, evidence):
        """Create the tracked application only from confirmed evidence."""

        existing = session.scalar(select(Application).where(Application.user_id == job.user_id, Application.job_id == job.job_id))
        if existing is not None:
            job.application_id = existing.id
            return
        normalized, company = cls._job_context(session, job.job_id)
        pdf_sha = None
        if job.tailored_revision_id is not None:
            revision = session.get(TailoredResumeRevision, job.tailored_revision_id)
            pdf_sha = revision.pdf_sha256 if revision else None
        note = ("Manual submission confirmed by you using the selected resume. " + evidence.get("manual_note", "")) if evidence.get("source") == "USER" else f"Submitted by the StudentSuccessful worker; confirmation observed at {evidence['url']}."
        if evidence.get("receipt_id"):
            note += f" Receipt {evidence['receipt_id']}."
        application = Application(
            user_id=job.user_id, job_id=job.job_id, resume_version_id=None,
            tailored_revision_id=job.tailored_revision_id, status_effective_at=utc_now(),
            resume_title_snapshot="Tailored resume" if pdf_sha else None, resume_hash_snapshot=pdf_sha,
            requirements_snapshot={"title": normalized.title, "company": company, "description": (normalized.description or "")[:8000]},
            job_title_snapshot=normalized.title, company_name_snapshot=company,
            current_status=ApplicationStatus.APPLIED, applied_at=utc_now(), notes=note[:2000],
        )
        session.add(application)
        session.flush()
        session.add(ApplicationStatusHistory(application_id=application.id, previous_status=None, new_status=ApplicationStatus.APPLIED))
        job.application_id = application.id
        cls._event(session, job, "APPLICATION_RECORDED", "SYSTEM", application_id=str(application.id))

    @classmethod
    def report_failure(cls, worker: AutomationWorkerToken, attempt_id: UUID, error: str, uow) -> WorkerResultRead:
        cls._require_enabled()
        session = uow.session
        attempt, job = cls._worker_attempt(session, worker, attempt_id)
        now = utc_now()
        if attempt.status == "SUBMIT_PERMITTED":
            attempt.status = "SUBMISSION_UNVERIFIED"
            attempt.error = error[:500]
            attempt.finished_at = now
            cls._transition(session, job, "SUBMISSION_UNVERIFIED",
                            "The worker failed after being allowed to submit. Check the portal or your email; it will not be retried.", "WORKER")
        elif job.status in {"FILLING", "SUBMITTING"}:
            attempt.status = "FAILED"
            attempt.error = error[:500]
            attempt.finished_at = now
            if job.status == "SUBMITTING":
                cls._transition(session, job, "AWAITING_APPROVAL", f"Worker error before submitting: {error[:200]}", "WORKER")
            else:
                cls._transition(session, job, "FAILED", f"Worker error: {error[:200]}", "WORKER")
        else:
            raise _conflict("ATTEMPT_FINISHED", "This attempt already finished.")
        uow.commit()
        return WorkerResultRead(status=job.status, confirmed=False, reason=job.status_reason or "")

    @classmethod
    def add_screenshot(cls, worker: AutomationWorkerToken, attempt_id: UUID, content: bytes, uow) -> None:
        cls._require_enabled()
        if not content.startswith(b"\x89PNG\r\n\x1a\n") or len(content) > 5 * 1024 * 1024:
            raise StudentSuccessfulException(422, "SCREENSHOT_INVALID", "Upload a PNG screenshot up to 5 MB")
        session = uow.session
        attempt, job = cls._worker_attempt(session, worker, attempt_id)
        if len(attempt.screenshot_keys) >= 10:
            raise _conflict("SCREENSHOT_LIMIT", "This attempt already has 10 screenshots.")
        key = f"automation/{job.user_id.hex}/{job.id.hex}/{attempt.id.hex}-{len(attempt.screenshot_keys)}.png"
        cls.storage_factory().save(key, content)
        attempt.screenshot_keys = [*attempt.screenshot_keys, key]
        uow.commit()

    @classmethod
    def read_screenshot(cls, owner: UUID, automation_id: UUID, attempt_id: UUID, index: int, uow) -> bytes:
        cls._require_enabled()
        job = cls._owned(uow.session, owner, automation_id)
        attempt = uow.session.scalar(
            select(ApplicationAttempt).where(ApplicationAttempt.id == attempt_id, ApplicationAttempt.automation_job_id == job.id)
        )
        if attempt is None or not 0 <= index < len(attempt.screenshot_keys):
            raise _not_found("Screenshot not found", "SCREENSHOT_NOT_FOUND")
        return cls.storage_factory().open(attempt.screenshot_keys[index])

    @staticmethod
    def _usable_draft(session, owner, job_id, draft_id, uow):
        """An owned, current draft for this job whose cover letter may be exported."""

        from backend.app.models.agent_access import ApplicationDraft
        from backend.app.services.application_drafts import ApplicationDraftService

        draft = session.scalar(select(ApplicationDraft).where(
            ApplicationDraft.id == draft_id, ApplicationDraft.user_id == owner, ApplicationDraft.job_id == job_id))
        if draft is None:
            raise _not_found("Application draft not found", "DRAFT_NOT_FOUND")
        if draft.payload.get("cover_letter_status") == "NEEDS_HUMAN":
            raise _conflict("COVER_LETTER_NEEDS_HUMAN", "This draft's cover letter needs your own writing first.")
        if not ApplicationDraftService.is_current(draft, uow):
            raise _conflict("DRAFT_STALE", "Your facts or the job changed since this draft; prepare a new one.")
        return draft

    @classmethod
    def _draft_fill(cls, session, job, uow) -> tuple[str | None, dict[str, answer_engine.DraftAnswerFill]]:
        """The prepared package's letter hash and its grounded, non-sensitive answers.

        A stale or withdrawn draft contributes nothing: its fields then go to the owner.
        """

        if job.application_draft_id is None:
            return None, {}
        try:
            draft = cls._usable_draft(session, job.user_id, job.job_id, job.application_draft_id, uow)
        except Exception:
            return None, {}
        answers: dict[str, answer_engine.DraftAnswerFill] = {}
        for item in draft.payload.get("answers", []):
            value = item.get("answer")
            if item.get("status") not in ("SUGGESTED", "READY") or not value or item.get("risk") == "SENSITIVE":
                continue
            answers.setdefault(question_fingerprint(item["question"]),
                               answer_engine.DraftAnswerFill(value=value, source_id=f"{draft.id}:{item['key']}"))
        return draft.content_sha256, answers

    @classmethod
    def worker_cover_letter(cls, worker: AutomationWorkerToken, attempt_id: UUID, uow) -> bytes:
        from backend.app.services.application_drafts import ApplicationDraftService

        cls._require_enabled()
        attempt, job = cls._worker_attempt(uow.session, worker, attempt_id, lock=False)
        if job.application_draft_id is None or attempt.status not in {"FILLING", "PAUSED", "AWAITING_APPROVAL"}:
            raise _not_found("Cover letter not available", "COVER_LETTER_NOT_AVAILABLE")
        try:
            draft = cls._usable_draft(uow.session, job.user_id, job.job_id, job.application_draft_id, uow)
        except Exception:
            raise _not_found("Cover letter not available", "COVER_LETTER_NOT_AVAILABLE") from None
        content, _ = ApplicationDraftService.cover_letter_file(draft, "pdf", uow)
        uow.commit()
        return content

    @classmethod
    def worker_resume(cls, worker: AutomationWorkerToken, attempt_id: UUID, uow) -> bytes:
        cls._require_enabled()
        attempt, job = cls._worker_attempt(uow.session, worker, attempt_id, lock=False)
        if job.tailored_revision_id is None or attempt.status not in {"FILLING", "PAUSED", "AWAITING_APPROVAL"}:
            raise _not_found("Resume not available", "RESUME_NOT_AVAILABLE")
        from backend.app.services.tailored_resume import stored_revision_file

        revision = uow.session.get(TailoredResumeRevision, job.tailored_revision_id)
        run = uow.session.get(TailoredResumeRun, revision.run_id)
        reservation = PlatformService.reserve(worker.user_id, "resume-" + uuid4().hex, revision.pdf_size_bytes, "DOWNLOAD", False, uow.session)
        content = stored_revision_file(cls.storage_factory(), revision, run, "pdf")
        if content is None:
            raise _not_found("Resume not available", "RESUME_NOT_AVAILABLE")
        PlatformService.settle(reservation, len(content))
        uow.commit()
        return content

