"""Persist grounded application drafts for one verified job and one owned resume version.

Drafts are immutable and content-addressed: preparing the same job with the same facts,
answers and wording returns the existing row. The job must be visible through the
same active/verified lookup the job pages use, so unverified jobs cannot be drafted.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.agent_access import CONTEXT_SECTIONS, AgentGrant, ApplicationDraft
from backend.app.models.application import Application
from backend.app.models.base import utc_now
from backend.app.models.profile import ApplicationAnswer, WorkAuthorization
from backend.app.repositories.resume import ResumeRepository
from backend.app.services.agent_access import scope_factbook, scope_saved_answers
from backend.app.services.application_draft_engine import (
    STANDARD_QUESTIONS,
    ProposedText,
    SavedAnswer,
    apply_agent_proposal,
    compose_draft,
    cover_letter_text,
)
from backend.app.services.automation.questions import fingerprint
from backend.app.services.job import JobService
from backend.app.services.tailored_resume import _job_snapshot
from backend.app.services.tailoring.engine import known_terms
from backend.app.services.tailoring.factbook_builder import FactBookBuilder
from backend.app.services.tailoring.render_docx import paragraph_xml, write_docx
from backend.app.services.tailoring.render_pdf import (
    BODY,
    NAME,
    Style,
    layout_paragraphs,
    write_pdf,
)

MAX_EXTRA_QUESTIONS = 20
REQUEST_FORMAT = "ss-application-request-v1"
PACKAGE_FORMAT = "ss-application-package-v1"
# Sections an owner may release in a preparation request. Contact details and saved or
# sensitive answers are never exported: the owner adds them on the site or the form.
EXPORTABLE_SECTIONS = ("identity", "education", "employment", "projects", "skills", "resume_evidence")
_LETTER_BODY = Style(BODY.font, 10.5, 14, 9)


_AUTHORIZED = {
    "CITIZEN": "Yes.",
    "PERMANENT_RESIDENT": "Yes.",
    "STUDENT_WORK_AUTHORIZATION": "Yes, under my study permit.",
    "TEMPORARY_WORK_AUTHORIZATION": "Yes, under my work permit.",
    "WORK_VISA": "Yes, under my work permit.",
}


def _work_authorization_answers(session, owner) -> list[SavedAnswer]:
    """The owner's confirmed Work Authorization (Canada) answers the two standard legal questions.

    Saved as SENSITIVE, so agent-scoped drafts never see them unless sensitive answers are granted.
    """

    row = session.scalar(select(WorkAuthorization).where(WorkAuthorization.user_id == owner,
                                                         WorkAuthorization.country_code == "CA"))
    if row is None:
        return []
    prompts = dict(STANDARD_QUESTIONS)
    out = []
    authorized = _AUTHORIZED.get(row.authorization_status)
    if authorized:
        prompt = prompts["WORK_AUTHORIZATION"]
        out.append(SavedAnswer(fingerprint(prompt), prompt, authorized, "SENSITIVE", True, None, f"work-authorization:{row.id}"))
    prompt = prompts["SPONSORSHIP"]
    sponsorship = "Yes." if row.requires_current_sponsorship or row.requires_future_sponsorship else "No."
    out.append(SavedAnswer(fingerprint(prompt), prompt, sponsorship, "SENSITIVE", True, None, f"work-authorization:{row.id}"))
    return out


def _saved_answers(session, owner) -> list[SavedAnswer]:
    rows = [
        SavedAnswer(row.normalized_question_key, row.original_question_prompt, row.answer_value, row.risk_level,
                    bool(row.user_approved_for_reuse), row.expires_at, str(row.id))
        for row in session.scalars(select(ApplicationAnswer).where(ApplicationAnswer.user_id == owner))
    ]
    # An answer the owner saved explicitly wins over the one derived from the profile.
    keys = {row.question_key for row in rows if row.approved_for_reuse}
    return rows + [a for a in _work_authorization_answers(session, owner) if a.question_key not in keys]


def _factbook(owner, resume_version_id, uow, sections=None):
    version = ResumeRepository(uow.session).owned_version(owner, resume_version_id)
    if version is None:
        raise StudentSuccessfulException(404, "RESUME_VERSION_NOT_FOUND", "Resume version not found")
    factbook = FactBookBuilder(uow.session).build(owner, version)
    return factbook if sections is None else scope_factbook(factbook, sections)


def _inputs(owner, job_id, resume_version_id, uow, sections=None):
    job = JobService.get_active(job_id, uow, owner)
    return job, _factbook(owner, resume_version_id, uow, sections), _job_snapshot(job)


def _grant_sections(row: ApplicationDraft, uow):
    imported = (row.payload or {}).get("import")
    if imported is not None:
        # An externally prepared package is checked against exactly the sections it was built from.
        return list(imported.get("sections") or [])
    if row.grant_id is None:
        return None
    grant = uow.session.get(AgentGrant, row.grant_id)
    return list(grant.sections) if grant is not None else []


class ApplicationDraftService:
    @staticmethod
    def agent_factbook(grant: AgentGrant, resume_version_id, uow):
        """The owner's FactBook for an owned resume version, reduced to what the grant releases."""

        return _factbook(grant.user_id, resume_version_id, uow, list(grant.sections))

    @staticmethod
    def prepare(owner, job_id, resume_version_id, uow, *, extra_questions=None, grant: AgentGrant | None = None,
                cover_letter=None, answers=None) -> tuple[ApplicationDraft, bool]:
        """Return ``(draft, created)``. ``cover_letter``/``answers`` are an agent's proposal."""

        extra = [" ".join(q.split())[:500] for q in (extra_questions or []) if q and q.strip()][:MAX_EXTRA_QUESTIONS]
        sections = list(grant.sections) if grant is not None else None
        job, factbook, snapshot = _inputs(owner, job_id, resume_version_id, uow, sections)
        session = uow.session
        now = utc_now()
        saved = _saved_answers(session, owner)
        if grant is not None:
            # An agent-prepared draft is composed only from what the grant releases, so neither
            # system wording nor reused answers can carry withheld facts back to the agent.
            saved = scope_saved_answers(saved, sections)
            extra = []
        if grant is not None and (cover_letter or answers):
            draft = apply_agent_proposal(
                factbook, snapshot, saved, now, known_terms(factbook, snapshot, set()),
                [ProposedText(p["text"], tuple(p["fact_ids"])) for p in cover_letter or []],
                {key: ProposedText(v["text"], tuple(v["fact_ids"])) for key, v in (answers or {}).items()},
            )
        else:
            draft = compose_draft(factbook, snapshot, saved, now, extra)
        payload = draft.as_json()
        payload["extra_questions"] = extra
        payload["job_title"], payload["company_name"] = snapshot.title, snapshot.company_name
        digest = draft.content_sha256()
        existing = session.scalar(select(ApplicationDraft).where(
            ApplicationDraft.user_id == owner, ApplicationDraft.job_id == job_id,
            ApplicationDraft.resume_version_id == resume_version_id, ApplicationDraft.content_sha256 == digest))
        if existing is not None:
            return existing, False
        row = ApplicationDraft(
            user_id=owner, job_id=job_id, resume_version_id=resume_version_id,
            grant_id=grant.id if grant else None, source=draft.source, engine_version=draft.engine_version,
            readiness=draft.readiness, factbook_sha256=draft.factbook_sha256, job_sha256=draft.job_sha256,
            content_sha256=digest, payload=payload,
        )
        session.add(row)
        session.flush()
        return row, True

    @staticmethod
    def preparation_request(owner, job_id, resume_version_id, sections, uow) -> dict:
        """A self-contained, owner-approved input for an external agent (no site access needed).

        Holds the verified job, the FactBook reduced to ``sections`` and both hashes. It never
        contains contact details, saved answers or sensitive answers.
        """

        sections = sorted(set(sections))
        if not set(sections) <= set(EXPORTABLE_SECTIONS):
            raise StudentSuccessfulException(422, "SECTION_NOT_EXPORTABLE",
                                             "Contact details and saved answers are never exported")
        job, factbook, snapshot = _inputs(owner, job_id, resume_version_id, uow, sections)
        job_data = snapshot.as_json()
        job_data["description"] = job.description
        job_data["description_is_untrusted_employer_text"] = True
        return {
            "format": REQUEST_FORMAT, "job_id": str(job_id), "resume_version_id": str(resume_version_id),
            "sections": sections, "withheld_sections": sorted(set(CONTEXT_SECTIONS) - set(sections)),
            "job": job_data, "job_sha256": snapshot.sha256(),
            "factbook": factbook.as_json(), "factbook_sha256": factbook.sha256(),
            "questions": [{"key": key, "question": prompt} for key, prompt in STANDARD_QUESTIONS],
            "rules": [
                "Cite fact_ids from this factbook for every paragraph and answer; uncited or unsupported text is rejected.",
                "Never state work authorization, sponsorship, availability, dates, grades or skills not in the factbook.",
                "Leave sensitive questions (work authorization, sponsorship) unanswered: the owner answers them.",
                "Return format ss-application-package-v1 with job_sha256 and factbook_sha256 copied unchanged.",
            ],
        }

    @staticmethod
    def import_package(owner, job_id, package: dict, uow) -> tuple[ApplicationDraft, bool]:
        """Validate an externally prepared package and store it as a draft for owner review.

        The package is rejected as stale if the job or the released facts changed since the
        request. Text is checked by the same TruthGuard path as agent proposals: anything not
        grounded in cited facts falls back to the system wording or to "needs your input".
        """

        sections = sorted(set(package["sections"]))
        if not set(sections) <= set(EXPORTABLE_SECTIONS):
            raise StudentSuccessfulException(422, "SECTION_NOT_EXPORTABLE",
                                             "Contact details and saved answers are never exported")
        resume_version_id = UUID(str(package["resume_version_id"]))
        _, factbook, snapshot = _inputs(owner, job_id, resume_version_id, uow, sections)
        if snapshot.sha256() != package["job_sha256"] or factbook.sha256() != package["factbook_sha256"]:
            raise StudentSuccessfulException(409, "PACKAGE_STALE",
                                             "The job or your facts changed since this package was requested")
        session = uow.session
        now = utc_now()
        # The import runs on the owner's side and nothing goes back to the agent, so the owner's
        # own contact details and saved answers fill what the released sections left out.
        full_factbook = _factbook(owner, resume_version_id, uow)
        saved = _saved_answers(session, owner)
        draft = apply_agent_proposal(
            factbook, snapshot, saved, now, known_terms(factbook, snapshot, set()),
            [ProposedText(p["text"], tuple(p["fact_ids"])) for p in package["cover_letter"]],
            {key: ProposedText(v["text"], tuple(v["fact_ids"])) for key, v in package["answers"].items()},
            contacts_from=full_factbook,
        )
        payload = draft.as_json()
        payload["extra_questions"] = []
        payload["job_title"], payload["company_name"] = snapshot.title, snapshot.company_name
        payload["import"] = {"format": PACKAGE_FORMAT, "source_agent": package["source_agent"],
                             "generated_at": package["generated_at"], "sections": sections}
        digest = draft.content_sha256()
        existing = session.scalar(select(ApplicationDraft).where(
            ApplicationDraft.user_id == owner, ApplicationDraft.job_id == job_id,
            ApplicationDraft.resume_version_id == resume_version_id, ApplicationDraft.content_sha256 == digest))
        if existing is not None:
            return existing, False
        row = ApplicationDraft(
            user_id=owner, job_id=job_id, resume_version_id=resume_version_id, grant_id=None,
            source=draft.source, engine_version=draft.engine_version, readiness=draft.readiness,
            factbook_sha256=draft.factbook_sha256, job_sha256=draft.job_sha256, content_sha256=digest, payload=payload,
        )
        session.add(row)
        session.flush()
        return row, True

    @staticmethod
    def list_for_job(owner, job_id, uow) -> list[ApplicationDraft]:
        return list(uow.session.scalars(select(ApplicationDraft).where(
            ApplicationDraft.user_id == owner, ApplicationDraft.job_id == job_id)
            .order_by(ApplicationDraft.created_at.desc()).limit(20)))

    @staticmethod
    def list_recent(owner, uow, limit: int = 50) -> list[ApplicationDraft]:
        return list(uow.session.scalars(select(ApplicationDraft).where(ApplicationDraft.user_id == owner)
                                        .order_by(ApplicationDraft.created_at.desc()).limit(limit)))

    @staticmethod
    def get(owner, draft_id, uow) -> ApplicationDraft:
        row = uow.session.scalar(select(ApplicationDraft).where(
            ApplicationDraft.id == draft_id, ApplicationDraft.user_id == owner))
        if row is None:
            raise StudentSuccessfulException(404, "DRAFT_NOT_FOUND", "Application draft not found")
        return row

    @staticmethod
    def already_applied(owner, job_id, uow) -> bool:
        return uow.session.scalar(select(Application.id).where(
            Application.user_id == owner, Application.job_id == job_id).limit(1)) is not None

    @staticmethod
    def is_current(row: ApplicationDraft, uow) -> bool:
        """True while the draft's facts and job snapshot still match the live inputs."""

        try:
            _, factbook, snapshot = _inputs(row.user_id, row.job_id, row.resume_version_id, uow,
                                            _grant_sections(row, uow))
        except StudentSuccessfulException:
            return False
        return factbook.sha256() == row.factbook_sha256 and snapshot.sha256() == row.job_sha256

    @staticmethod
    def cover_letter_file(row: ApplicationDraft, file_format: str, uow) -> tuple[bytes, str]:
        payload = row.payload
        if payload.get("cover_letter_status") == "NEEDS_HUMAN":
            raise StudentSuccessfulException(409, "COVER_LETTER_NEEDS_HUMAN",
                                             "This cover letter needs your own writing before export")
        version = ResumeRepository(uow.session).owned_version(row.user_id, row.resume_version_id)
        if version is None:
            raise StudentSuccessfulException(404, "RESUME_VERSION_NOT_FOUND", "Resume version not found")
        factbook = FactBookBuilder(uow.session).build(row.user_id, version)

        class _View:  # the stored paragraphs, not a re-composition
            cover_letter = [type("P", (), {"text": p["text"]}) for p in payload["cover_letter"]]

        lines = cover_letter_text(_View, factbook)
        if file_format == "pdf":
            blocks = [(lines[0], NAME)] + [(text, _LETTER_BODY) for text in lines[1:]]
            return write_pdf(layout_paragraphs(blocks), "Cover letter"), "application/pdf"
        if file_format == "docx":
            body = [paragraph_xml(lines[0], bold=True, size_half_points=28)]
            body += [paragraph_xml(text, before=180, size_half_points=21) for text in lines[1:]]
            return write_docx(body), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        raise StudentSuccessfulException(404, "FORMAT_NOT_FOUND", "Use pdf or docx")
