"""Import recruiting-email summaries, classify, match, propose, and apply on approval.

Invariants:

* Replaying an import changes nothing: one event per (user, message id), one
  stage event per (mail event, stage).
* An email never changes an application without a link to exactly one
  application and a user's acceptance.  The only automatic case is an
  application acknowledgement with high match and rule confidence, and only
  when ``MAIL_AUTO_APPLY_CONFIRMATIONS`` is enabled; it adds history, never a
  status change.
* Stage history is append-only.  A rejection records the highest stage
  previously reached and never erases it.
* Non-recruiting messages keep only their id and type (for de-duplication).
"""

from __future__ import annotations

import hashlib
import secrets
from uuid import UUID

from sqlalchemy import select

from backend.app.core.config import settings
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.application import Application, ApplicationStatus, ApplicationStatusHistory
from backend.app.models.automation import ApplicationAttempt, ApplicationAutomationJob
from backend.app.models.base import utc_now
from backend.app.models.mail import (
    ApplicationStageEvent,
    MailConnection,
    MailEventProposal,
    RecruitingMailEvent,
)
from backend.app.models.user import User
from backend.app.schemas.mail import (
    ApplicationOption,
    MailConnectionCreated,
    MailConnectionRead,
    MailImportResult,
    MailMessageIn,
    MailProposalList,
    MailProposalRead,
    StageEventRead,
    StageHistoryRead,
)
from backend.app.services.mail import classifier, matcher

MAX_SNIPPET_CHARS = 1000
ACTIONS = {
    "APPLICATION_RECEIVED": "Record that the employer acknowledged your application",
    "ASSESSMENT_INVITE": "Record an online assessment invitation",
    "ASSESSMENT_COMPLETED": "Record that your assessment was received",
    "RECRUITER_SCREEN_INVITE": "Record a recruiter screen invitation and mark as Interview",
    "INTERVIEW_R1_INVITE": "Record a first-round interview invitation and mark as Interview",
    "INTERVIEW_R1_COMPLETED": "Record that your first-round interview happened",
    "INTERVIEW_R2_INVITE": "Record a second-round interview invitation",
    "INTERVIEW_R2_COMPLETED": "Record that your second-round interview happened",
    "INTERVIEW_UNKNOWN_INVITE": "Record an interview invitation with round not recorded",
    "INTERVIEW_UNKNOWN_COMPLETED": "Record an interview with round not recorded",
    "INTERVIEW_RESCHEDULED": "Record an interview time change",
    "INTERVIEW_CANCELLED": "Record an interview cancellation",
    "ADDITIONAL_INTERVIEW": "Record an additional interview round",
    "OFFER": "Mark as Offer",
    "REJECTION": "Mark as Rejected and record the stage you had reached",
    "WITHDRAWAL": "Mark as Withdrawn",
}
_INTERVIEW_STAGES = {"INTERVIEW_UNKNOWN", "RECRUITER_SCREEN", "R1", "R2", "R3_PLUS"}


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _not_found(detail: str, code: str):
    return StudentSuccessfulException(404, code, detail)


class MailIntelligenceService:
    @staticmethod
    def _require_enabled():
        if not settings.FEATURE_MAIL_INTELLIGENCE:
            raise StudentSuccessfulException(404, "FEATURE_DISABLED", "Email updates are not enabled")

    # ------------------------------------------------------------ connections
    @classmethod
    def connect(cls, owner: UUID, label: str, provider: str, uow) -> MailConnectionCreated:
        cls._require_enabled()
        token = "ssm_" + secrets.token_urlsafe(32)
        row = MailConnection(user_id=owner, provider=provider, label=label.strip(), token_sha256=_sha256(token))
        uow.session.add(row)
        uow.session.flush()
        result = MailConnectionCreated(**MailConnectionRead.model_validate(row, from_attributes=True).model_dump(), token=token)
        uow.commit()
        return result

    @classmethod
    def disconnect(cls, owner: UUID, connection_id: UUID, uow) -> None:
        cls._require_enabled()
        row = uow.session.scalar(
            select(MailConnection).where(MailConnection.id == connection_id, MailConnection.user_id == owner)
        )
        if row is None:
            raise _not_found("Email connection not found", "MAIL_CONNECTION_NOT_FOUND")
        if row.revoked_at is None:
            row.revoked_at = utc_now()
        uow.commit()

    @staticmethod
    def authenticate(token: str | None, uow) -> MailConnection:
        error = StudentSuccessfulException(401, "MAIL_READER_UNAUTHORIZED", "Import token is missing or invalid")
        if not token or not token.startswith("ssm_") or len(token) > 200:
            raise error
        row = uow.session.scalar(select(MailConnection).where(MailConnection.token_sha256 == _sha256(token)))
        if row is None or row.revoked_at is not None:
            raise error
        user = uow.session.get(User, row.user_id)
        if user is None or not user.is_active:
            raise error
        return row

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _application_refs(session, owner: UUID) -> list[matcher.ApplicationRef]:
        receipts: dict[UUID, list[str]] = {}
        rows = session.execute(
            select(ApplicationAutomationJob.application_id, ApplicationAttempt.confirmation)
            .join(ApplicationAttempt, ApplicationAttempt.automation_job_id == ApplicationAutomationJob.id)
            .where(
                ApplicationAutomationJob.user_id == owner,
                ApplicationAutomationJob.application_id.is_not(None),
                ApplicationAttempt.status == "SUBMITTED_CONFIRMED",
            )
        )
        for application_id, confirmation in rows:
            receipt = (confirmation or {}).get("receipt_id")
            if receipt:
                receipts.setdefault(application_id, []).append(str(receipt))
        return [
            matcher.ApplicationRef(
                str(a.id), a.company_name_snapshot or "", a.job_title_snapshot or "", a.applied_at,
                tuple(receipts.get(a.id, ())),
            )
            for a in session.scalars(select(Application).where(Application.user_id == owner))
        ]

    @staticmethod
    def reached_stages(session, application_id, *, at=None) -> frozenset[str]:
        stages = set(
            session.scalars(
                select(ApplicationStageEvent.stage).where(
                    ApplicationStageEvent.application_id == application_id,
                    ApplicationStageEvent.phase.is_(None) | ApplicationStageEvent.phase.in_(("INVITED", "COMPLETED")),
                    *([ApplicationStageEvent.occurred_at <= at] if at is not None else []),
                )
            )
        )
        stages.add("APPLIED")  # a tracked application was applied to
        return frozenset(stages - {"REJECTION", "WITHDRAWAL"})

    @staticmethod
    def _thread_application(session, owner: UUID, thread_id: str | None, mailbox_scope="manual") -> str | None:
        if not thread_id:
            return None
        application_ids = set(session.scalars(
            select(MailEventProposal.application_id)
            .join(RecruitingMailEvent, RecruitingMailEvent.id == MailEventProposal.mail_event_id)
            .where(
                RecruitingMailEvent.user_id == owner,
                RecruitingMailEvent.thread_key == thread_id,
                RecruitingMailEvent.mailbox_scope == mailbox_scope,
                MailEventProposal.status.in_(("ACCEPTED", "AUTO_APPLIED")),
                MailEventProposal.application_id.is_not(None),
            )
            .order_by(MailEventProposal.decided_at.desc())
        ))
        return str(next(iter(application_ids))) if len(application_ids) == 1 else None

    # ------------------------------------------------------------ import
    @classmethod
    def ingest(cls, owner: UUID, messages: list[MailMessageIn], source: str, connection: MailConnection | None, uow) -> MailImportResult:
        cls._require_enabled()
        session = uow.session
        counts = dict(received=len(messages), new_events=0, duplicates=0, not_recruiting=0, proposals_created=0, auto_applied=0, needs_review=0)
        # Serialize bounded imports per owner, including competing reader tokens.
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        mailbox_scope = str(connection.id) if connection else "manual"
        seen: set[tuple[str, int]] = set()
        refs = cls._application_refs(session, owner)
        for message in messages:
            identity = (message.message_id, message.event_index)
            if identity in seen or session.scalar(
                select(RecruitingMailEvent.id).where(
                    RecruitingMailEvent.user_id == owner, RecruitingMailEvent.provider_message_key == message.message_id,
                    RecruitingMailEvent.mailbox_scope == mailbox_scope, RecruitingMailEvent.event_index == message.event_index
                )
            ):
                counts["duplicates"] += 1
                continue
            seen.add(identity)
            snippet = message.snippet[:MAX_SNIPPET_CHARS]
            first = classifier.classify(message.subject, snippet, suggested_type=message.suggested_type)
            if first.event_type == "NOT_RECRUITING":
                match = matcher.MatchResult(None, "NONE", 0.0, (), "Not a recruiting email.")
                result = first
            else:
                match = matcher.match(
                    subject=message.subject, snippet=snippet, sender=message.sender, received_at=message.received_at,
                    applications=refs, thread_application_id=cls._thread_application(session, owner, message.thread_id, mailbox_scope),
                )
                reached = cls.reached_stages(session, UUID(match.application_id)) if match.application_id else frozenset()
                result = classifier.classify(message.subject, snippet, reached_stages=reached, suggested_type=message.suggested_type)
            recruiting = result.event_type != "NOT_RECRUITING"
            event = RecruitingMailEvent(
                user_id=owner, connection_id=connection.id if connection else None, source=source,
                mailbox_scope=mailbox_scope, event_index=message.event_index, occurred_at=message.occurred_at,
                provider_message_key=message.message_id, thread_key=message.thread_id if recruiting else None,
                sender_domain=(message.sender.rsplit("@", 1)[-1].strip("> ").casefold()[:255] or None) if recruiting and "@" in message.sender else None,
                subject=message.subject if recruiting else None, received_at=message.received_at,
                event_type=result.event_type, classifier=result.classifier, parser_version=classifier.PARSER_VERSION,
                confidence=result.confidence, classification_reason=result.reason[:300],
                evidence_excerpt=result.excerpt if recruiting else None,
                reader_suggested_type=message.suggested_type if recruiting else None,
                match_method=match.method, match_confidence=match.confidence, match_reason=match.reason[:300],
                match_candidates=list(match.candidates),
            )
            session.add(event)
            session.flush()
            counts["new_events"] += 1
            if not recruiting:
                counts["not_recruiting"] += 1
                continue
            if result.event_type not in classifier.STAGE_FOR_EVENT:
                continue  # FOLLOW_UP / UNKNOWN: kept as history, nothing to apply
            proposal = MailEventProposal(
                user_id=owner, mail_event_id=event.id, event_type=result.event_type,
                application_id=UUID(match.application_id) if match.application_id else None,
            )
            session.add(proposal)
            session.flush()
            counts["proposals_created"] += 1
            if (
                settings.MAIL_AUTO_APPLY_CONFIRMATIONS
                and result.event_type == "APPLICATION_RECEIVED"
                and result.classifier == "RULES"
                and result.confidence >= 0.85
                and match.confidence >= 0.9
            ):
                cls._apply(session, proposal, event, "SYSTEM")
                counts["auto_applied"] += 1
            else:
                counts["needs_review"] += 1
        if connection is not None:
            connection.last_sync_at = utc_now()
        uow.commit()
        return MailImportResult(**counts)

    # ------------------------------------------------------------ apply
    @classmethod
    def _apply(cls, session, proposal: MailEventProposal, event: RecruitingMailEvent, actor: str) -> None:
        application = session.scalar(
            select(Application)
            .where(Application.id == proposal.application_id, Application.user_id == proposal.user_id)
            .with_for_update()
        )
        if application is None:
            raise StudentSuccessfulException(409, "MAIL_PROPOSAL_NEEDS_APPLICATION", "Choose which application this email is about first.")
        stage, phase = classifier.STAGE_FOR_EVENT[proposal.event_type]
        effective_at = event.occurred_at or event.received_at
        reached = cls.reached_stages(session, application.id, at=effective_at)
        rejected_after = classifier.rejection_stage(reached) if stage == "REJECTION" else None
        exists = session.scalar(
            select(ApplicationStageEvent.id).where(
                ApplicationStageEvent.mail_event_id == event.id, ApplicationStageEvent.stage == stage
            )
        )
        if exists is None:
            session.add(
                ApplicationStageEvent(
                    user_id=proposal.user_id, application_id=application.id, stage=stage, phase=phase,
                    rejection_stage=rejected_after, occurred_at=effective_at, source="EMAIL",
                    mail_event_id=event.id, note=(event.subject or "")[:300] or None,
                )
            )
        target = None
        if stage == "REJECTION":
            target = ApplicationStatus.REJECTED
        elif stage == "OFFER":
            target = ApplicationStatus.OFFER
        elif stage == "WITHDRAWAL":
            target = ApplicationStatus.WITHDRAWN
        elif stage in _INTERVIEW_STAGES and phase in {"INVITED", "COMPLETED"} and application.current_status == ApplicationStatus.APPLIED:
            target = ApplicationStatus.INTERVIEW
        note = "Stage history updated."
        stale = (application.manual_status_at is not None and effective_at <= application.manual_status_at) or (
            application.status_effective_at is not None and effective_at < application.status_effective_at
        )
        if target is not None and stale:
            note = "Historical stage recorded; current status kept because newer or manual evidence takes precedence."
        elif target is not None and target != application.current_status:
            session.add(
                ApplicationStatusHistory(
                    application_id=application.id, previous_status=application.current_status, new_status=target,
                    rejection_stage=rejected_after,
                    notes=f"From email received {event.received_at.date().isoformat()}: {(event.subject or '')[:200]}",
                )
            )
            note = f"Status changed from {application.current_status} to {target}."
            application.current_status = target
            application.status_effective_at = effective_at
            application.version += 1
            application.updated_at = utc_now()
        elif stage in _INTERVIEW_STAGES and application.current_status != ApplicationStatus.INTERVIEW:
            note = f"Stage recorded; status kept as {application.current_status}."
        if rejected_after:
            note += f" Rejection recorded as {rejected_after}."
        proposal.status = "AUTO_APPLIED" if actor == "SYSTEM" else "ACCEPTED"
        proposal.decided_by = actor
        proposal.decided_at = utc_now()
        proposal.outcome_note = note[:300]
        session.flush()

    @staticmethod
    def _owned_proposal(session, owner: UUID, proposal_id: UUID):
        row = session.execute(
            select(MailEventProposal, RecruitingMailEvent)
            .join(RecruitingMailEvent, RecruitingMailEvent.id == MailEventProposal.mail_event_id)
            .where(MailEventProposal.id == proposal_id, MailEventProposal.user_id == owner)
            .with_for_update(of=MailEventProposal)
        ).first()
        if row is None:
            raise _not_found("Email update not found", "MAIL_PROPOSAL_NOT_FOUND")
        return row

    @classmethod
    def decide(cls, owner: UUID, proposal_id: UUID, action: str, uow) -> MailProposalRead:
        cls._require_enabled()
        session = uow.session
        proposal, event = cls._owned_proposal(session, owner, proposal_id)
        if proposal.status != "PENDING":
            return cls._read(session, proposal, event)  # idempotent
        if action == "accept":
            cls._apply(session, proposal, event, "USER")
        else:
            proposal.status = "IGNORED"
            proposal.decided_by = "USER"
            proposal.decided_at = utc_now()
        session.flush()
        result = cls._read(session, proposal, event)
        uow.commit()
        return result

    @classmethod
    def link(cls, owner: UUID, proposal_id: UUID, application_id: UUID | None, uow) -> MailProposalRead:
        cls._require_enabled()
        session = uow.session
        proposal, event = cls._owned_proposal(session, owner, proposal_id)
        if proposal.status != "PENDING":
            raise StudentSuccessfulException(409, "MAIL_PROPOSAL_DECIDED", "This email update was already decided.")
        if application_id is not None and session.scalar(
            select(Application.id).where(Application.id == application_id, Application.user_id == owner)
        ) is None:
            raise _not_found("Application not found", "APPLICATION_NOT_FOUND")
        proposal.application_id = application_id
        session.flush()
        result = cls._read(session, proposal, event)
        uow.commit()
        return result

    # ------------------------------------------------------------ reads
    @staticmethod
    def _options(session, owner: UUID) -> dict[UUID, ApplicationOption]:
        return {
            a.id: ApplicationOption(id=a.id, job_title=a.job_title_snapshot or "Untitled role", company_name=a.company_name_snapshot or "")
            for a in session.scalars(
                select(Application).where(Application.user_id == owner).order_by(Application.company_name_snapshot, Application.job_title_snapshot)
            )
        }

    @classmethod
    def _read(cls, session, proposal: MailEventProposal, event: RecruitingMailEvent, options=None) -> MailProposalRead:
        options = options if options is not None else cls._options(session, proposal.user_id)
        candidates = [options[UUID(c)] for c in event.match_candidates if UUID(c) in options]
        return MailProposalRead(
            id=proposal.id, status=proposal.status, event_type=proposal.event_type,
            suggested_action=ACTIONS[proposal.event_type], application_id=proposal.application_id,
            application=options.get(proposal.application_id), candidates=candidates, subject=event.subject,
            sender_domain=event.sender_domain, received_at=event.received_at, evidence_excerpt=event.evidence_excerpt,
            classifier=event.classifier, confidence=float(event.confidence),
            classification_reason=event.classification_reason, match_method=event.match_method,
            match_confidence=float(event.match_confidence), match_reason=event.match_reason,
            outcome_note=proposal.outcome_note, decided_at=proposal.decided_at,
        )

    @classmethod
    def proposals(cls, owner: UUID, uow) -> MailProposalList:
        cls._require_enabled()
        session = uow.session
        options = cls._options(session, owner)
        rows = session.execute(
            select(MailEventProposal, RecruitingMailEvent)
            .join(RecruitingMailEvent, RecruitingMailEvent.id == MailEventProposal.mail_event_id)
            .where(MailEventProposal.user_id == owner)
            .order_by((MailEventProposal.status != "PENDING"), RecruitingMailEvent.received_at.desc(), MailEventProposal.id)
            .limit(200)
        ).all()
        connections = session.scalars(
            select(MailConnection).where(MailConnection.user_id == owner, MailConnection.revoked_at.is_(None)).order_by(MailConnection.created_at)
        )
        return MailProposalList(
            proposals=[cls._read(session, p, e, options) for p, e in rows],
            applications=list(options.values()),
            connections=[MailConnectionRead.model_validate(c, from_attributes=True) for c in connections],
            auto_apply_confirmations=settings.MAIL_AUTO_APPLY_CONFIRMATIONS,
        )

    @classmethod
    def stage_history(cls, owner: UUID, application_id: UUID, uow) -> StageHistoryRead:
        cls._require_enabled()
        session = uow.session
        if session.scalar(select(Application.id).where(Application.id == application_id, Application.user_id == owner)) is None:
            raise _not_found("Application not found", "APPLICATION_NOT_FOUND")
        events = list(
            session.scalars(
                select(ApplicationStageEvent)
                .where(ApplicationStageEvent.application_id == application_id)
                .order_by(ApplicationStageEvent.occurred_at, ApplicationStageEvent.created_at)
            )
        )
        reached = cls.reached_stages(session, application_id)
        ordered = [stage for stage in classifier.STAGE_ORDER if stage in reached]
        return StageHistoryRead(
            application_id=application_id, reached=ordered, highest_stage=ordered[-1],
            events=[StageEventRead.model_validate(e, from_attributes=True) for e in events],
        )
