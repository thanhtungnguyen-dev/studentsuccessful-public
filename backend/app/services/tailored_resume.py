"""Create, list and read job-specific tailored resumes for one owner.

Generation is idempotent per (user, job, source version, job snapshot hash,
FactBook hash, rubric, provider): repeating a request returns the stored run.
The source ``ResumeVersion`` and every candidate record are only read.
"""

from __future__ import annotations

import hashlib
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.resume import ResumeVersion
from backend.app.models.tailored_resume import TailoredResumeRevision, TailoredResumeRun
from backend.app.repositories.resume import ResumeRepository
from backend.app.schemas.tailored_resume import (
    TailoredResumeRevisionRead,
    TailoredResumeRunRead,
    TailoredResumeRunSummaryRead,
)
from backend.app.services.job import JobService
from backend.app.services.resume import ResumeService
from backend.app.services.tailoring import ats_check, engine
from backend.app.services.tailoring.documents import TEMPLATE_ID, ResumeDocument
from backend.app.services.tailoring.factbook import FactBook, JobRequirement, JobSnapshot
from backend.app.services.tailoring.factbook_builder import FactBookBuilder
from backend.app.services.tailoring.providers import TailorProvider, configured_provider

MAX_SNAPSHOT_DESCRIPTION_CHARS = 20_000


def _not_found(code="TAILORED_RESUME_NOT_FOUND", detail="Tailored resume not found"):
    return StudentSuccessfulException(404, code, detail)


def stored_revision_file(storage, revision: TailoredResumeRevision, run: TailoredResumeRun, file_format: str) -> bytes:
    """The revision's PDF or DOCX, exactly as recorded, or ``None`` if it cannot be produced.

    A revision prepared on another machine (the local runner) keeps its files in that
    machine's storage. The renderers are deterministic, so the file is rebuilt from the
    stored document and served only when it matches the recorded hash byte for byte;
    the rebuilt file is then saved here for next time.
    """

    from backend.app.services.tailoring.render_docx import render_docx
    from backend.app.services.tailoring.render_pdf import render_pdf

    key, digest = (
        (revision.pdf_storage_key, revision.pdf_sha256) if file_format == "pdf"
        else (revision.docx_storage_key, revision.docx_sha256)
    )
    try:
        content = storage.open(key)
        if _sha256(content) == digest:
            return content
    except Exception:  # missing or unreadable here: try to rebuild below
        pass
    try:
        document = ResumeDocument.model_validate(revision.document)
        if file_format == "pdf":
            content = render_pdf(document, title=f"{document.name} - {run.job_snapshot['title']}")[0]
        else:
            content = render_docx(document)
    except Exception:
        return None
    if _sha256(content) != digest:
        return None  # never serve a file that differs from the recorded one
    try:
        storage.save(key, content)
    except Exception:
        pass  # serving the verified file matters more than caching it
    return content


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _job_snapshot(job) -> JobSnapshot:
    return JobSnapshot(
        job_id=str(job.id),
        title=job.title,
        company_name=job.company_name,
        locations=tuple(job.locations), employment_type=job.employment_type,
        work_mode=job.work_mode, application_url=job.application_url, hours_type=job.hours_type,
        skill_requirements=tuple(
            JobRequirement(r.skill_name, r.importance, r.description) for r in job.skill_requirements
        ),
        education_requirements=tuple(
            f"{r.degree_level}"
            + (f" (graduating {r.target_grad_start} to {r.target_grad_end})" if r.target_grad_start or r.target_grad_end else "")
            for r in job.education_requirements
        ),
        eligibility_requirements=tuple(
            f"{r.requirement_type}: {r.value}" for r in job.eligibility_requirements
        ),
        description=(job.description or "")[:MAX_SNAPSHOT_DESCRIPTION_CHARS] or None,
        full_description_sha256=_sha256((job.description or "").encode("utf-8")),
    )


def _claims(document: ResumeDocument, factbook: FactBook) -> list[dict]:
    facts = factbook.facts_by_id()
    skills = factbook.skill_by_id()
    contacts = {contact.id: contact for contact in factbook.contacts}
    groups = {group.id: group for group in factbook.groups}
    name_trust = "SOURCE_RESUME" if factbook.name_fact_id.startswith("evidence:") else "USER_CONFIRMED"
    claims = [{"fact_id": factbook.name_fact_id, "trust": name_trust, "placement": "HEADER_NAME", "text": factbook.name}]
    for contact in document.contacts:
        source = contacts[contact.fact_id]
        claims.append({"fact_id": source.id, "trust": source.trust, "placement": "HEADER_CONTACT", "text": source.text})
    for section in document.sections:
        for entry in section.entries:
            group = groups[entry.group_id]
            claims.append(
                {
                    "fact_id": group.id,
                    "trust": group.trust,
                    "placement": f"{section.kind}_ENTRY",
                    "text": " | ".join(p for p in (group.title, group.organization, group.location, group.dates) if p),
                }
            )
            for bullet in entry.bullets:
                for fact_id in bullet.fact_ids:
                    fact = facts[fact_id]
                    claims.append({"fact_id": fact.id, "trust": fact.trust, "placement": f"{section.kind}_BULLET", "text": fact.text})
        for skill in section.skills:
            source = skills[skill.fact_id]
            claims.append({"fact_id": source.id, "trust": source.trust, "placement": "SKILL", "text": source.name})
    return claims


class TailoredResumeService:
    storage_factory = staticmethod(lambda: ResumeService.storage_factory())
    provider_factory = staticmethod(configured_provider)

    @staticmethod
    def _require_enabled():
        if not settings.FEATURE_TAILORED_RESUMES:
            raise StudentSuccessfulException(404, "FEATURE_DISABLED", "Tailored resumes are not enabled")

    # ------------------------------------------------------------ reads
    @staticmethod
    def _owned_run(session, owner: UUID, run_id: UUID) -> TailoredResumeRun | None:
        return session.scalar(
            select(TailoredResumeRun).where(TailoredResumeRun.id == run_id, TailoredResumeRun.user_id == owner)
        )

    @staticmethod
    def _revisions(session, run_id) -> list[TailoredResumeRevision]:
        return list(
            session.scalars(
                select(TailoredResumeRevision)
                .where(TailoredResumeRevision.run_id == run_id)
                .order_by(TailoredResumeRevision.revision_number)
            )
        )

    @classmethod
    def _summary(cls, run: TailoredResumeRun, final: TailoredResumeRevision) -> dict:
        return {
            "id": run.id,
            "job_id": run.job_id,
            "source_resume_version_id": run.source_resume_version_id,
            "status": run.status,
            "stop_reason": run.stop_reason,
            "revision_count": run.revision_count,
            "provider": run.provider,
            "provider_model": run.provider_model,
            "provider_fallback_reason": run.provider_fallback_reason,
            "rubric_version": run.rubric_version,
            "template": run.template,
            "final_revision_id": final.id,
            "final_parseability_score": final.parseability_score,
            "final_coverage_score": final.coverage_score,
            "created_at": run.created_at,
        }

    @classmethod
    def _read(cls, session, run: TailoredResumeRun) -> TailoredResumeRunRead:
        revisions = cls._revisions(session, run.id)
        version = session.get(ResumeVersion, run.source_resume_version_id)
        unchanged = version is not None and version.file_hash_sha256 == run.source_resume_sha256
        if unchanged:
            try:
                unchanged = _sha256(cls.storage_factory().open(version.storage_key)) == run.source_resume_sha256
            except (FileNotFoundError, OSError, ValueError):
                unchanged = False
        return TailoredResumeRunRead(
            **cls._summary(run, revisions[-1]),
            job_title=run.job_snapshot["title"],
            company_name=run.job_snapshot["company_name"],
            job_snapshot_sha256=run.job_snapshot_sha256,
            factbook_sha256=run.factbook_sha256,
            source_resume_unchanged=unchanged,
            revisions=[
                TailoredResumeRevisionRead(
                    id=row.id,
                    revision_number=row.revision_number,
                    document=row.document,
                    claims=row.claims,
                    guard_decisions=row.guard_decisions,
                    changes=row.changes,
                    report=row.report,
                    parseability_score=row.parseability_score,
                    coverage_score=row.coverage_score,
                    format_score=row.format_score,
                    eligibility_status=row.eligibility_status,
                    pdf_sha256=row.pdf_sha256,
                    pdf_size_bytes=row.pdf_size_bytes,
                    docx_sha256=row.docx_sha256,
                    docx_size_bytes=row.docx_size_bytes,
                    created_at=row.created_at,
                )
                for row in revisions
            ],
        )

    @classmethod
    def get(cls, owner: UUID, run_id: UUID, uow) -> TailoredResumeRunRead:
        cls._require_enabled()
        run = cls._owned_run(uow.session, owner, run_id)
        if run is None:
            raise _not_found()
        return cls._read(uow.session, run)

    @classmethod
    def list_for_job(cls, owner: UUID, job_id: UUID, resume_version_id: UUID | None, uow) -> list[TailoredResumeRunSummaryRead]:
        cls._require_enabled()
        query = select(TailoredResumeRun).where(
            TailoredResumeRun.user_id == owner, TailoredResumeRun.job_id == job_id
        )
        if resume_version_id is not None:
            query = query.where(TailoredResumeRun.source_resume_version_id == resume_version_id)
        runs = list(uow.session.scalars(query.order_by(TailoredResumeRun.created_at.desc(), TailoredResumeRun.id)))
        return [
            TailoredResumeRunSummaryRead(**cls._summary(run, cls._revisions(uow.session, run.id)[-1]))
            for run in runs
        ]

    @classmethod
    def read_file(cls, owner: UUID, revision_id: UUID, file_format: str, uow) -> tuple[bytes, str]:
        cls._require_enabled()
        row = uow.session.execute(
            select(TailoredResumeRevision, TailoredResumeRun)
            .join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
            .where(TailoredResumeRevision.id == revision_id, TailoredResumeRun.user_id == owner)
        ).first()
        if row is None:
            raise _not_found()
        revision, run = row
        content = stored_revision_file(cls.storage_factory(), revision, run, file_format)
        if content is None:
            # Never serve a file that no longer matches its recorded immutable hash.
            raise _not_found()
        company = "".join(c for c in run.job_snapshot["company_name"] if c.isascii() and (c.isalnum() or c in " -_")).strip()
        filename = f"resume-{company or 'job'}-r{revision.revision_number}.{file_format}".replace(" ", "-")
        return content, filename

    # ------------------------------------------------------------ create
    @classmethod
    def create(cls, owner: UUID, job_id: UUID, resume_version_id: UUID, uow, provider: TailorProvider | None = None):
        cls._require_enabled()
        session = uow.session
        job = JobService.get_active(job_id, uow, owner)
        version = ResumeRepository(session).owned_version(owner, resume_version_id)
        if version is None:
            raise _not_found("RESUME_VERSION_NOT_FOUND", "Resume version not found")

        builder = FactBookBuilder(session)
        factbook = builder.build(owner, version)
        if not any(group.kind in {"EXPERIENCE", "PROJECT"} for group in factbook.groups):
            raise StudentSuccessfulException(
                409,
                "TAILORING_NEEDS_EVIDENCE",
                "Add employment or project records, or parse a resume version with experience "
                "or project sections, before generating a tailored resume.",
            )
        snapshot = _job_snapshot(job)
        if provider is None and settings.RESUME_TAILOR_PROVIDER != "deterministic":
            raise StudentSuccessfulException(409, "LOCAL_PREPARATION_REQUIRED", "Queue this job for the local preparation worker. Model calls do not run inside web requests.")
        provider = provider or cls.provider_factory()
        identity = {
            "user_id": owner,
            "job_id": job.id,
            "source_resume_version_id": version.id,
            "job_snapshot_sha256": snapshot.sha256(),
            "factbook_sha256": factbook.sha256(),
            "rubric_version": ats_check.RUBRIC_VERSION,
            "provider": provider.name,
        }
        existing = session.scalar(select(TailoredResumeRun).filter_by(**identity))
        if existing is not None:
            return cls._read(session, existing), False

        result = engine.run(
            factbook,
            snapshot,
            provider,
            catalog_terms=builder.catalog_terms(),
            max_pages=settings.RESUME_TAILOR_MAX_PAGES,
        )
        if result.provider_name != provider.name:
            # A fallback run is stored under the provider that actually produced it.
            identity["provider"] = result.provider_name
            existing = session.scalar(select(TailoredResumeRun).filter_by(**identity))
            if existing is not None:
                return cls._read(session, existing), False

        run_id = uuid4()
        storage = cls.storage_factory()
        written: list[str] = []
        try:
            run = TailoredResumeRun(
                id=run_id,
                **identity,
                source_resume_sha256=version.file_hash_sha256,
                job_snapshot=snapshot.as_json(),
                template=TEMPLATE_ID,
                provider_model=result.provider_model,
                provider_fallback_reason=(result.provider_fallback_reason or None) and result.provider_fallback_reason[:300],
                status="READY" if result.final.ready else "BLOCKED",
                stop_reason=result.stop_reason,
                revision_count=len(result.revisions),
            )
            session.add(run)
            session.flush()
            for revision in result.revisions:
                revision_id = uuid4()
                prefix = f"tailored/{owner.hex}/{run_id.hex}/{revision_id.hex}"
                pdf_key, docx_key = f"{prefix}.pdf", f"{prefix}.docx"
                storage.save(pdf_key, revision.pdf)
                written.append(pdf_key)
                storage.save(docx_key, revision.docx)
                written.append(docx_key)
                report = revision.report
                session.add(
                    TailoredResumeRevision(
                        id=revision_id,
                        run_id=run_id,
                        revision_number=revision.number,
                        document=revision.document.model_dump(mode="json"),
                        claims=_claims(revision.document, factbook),
                        guard_decisions=[decision.as_json() for decision in revision.decisions],
                        changes=revision.changes,
                        report=report,
                        parseability_score=report["parseability"]["score"],
                        coverage_score=report["coverage"]["score"],
                        format_score=report["format"]["score"],
                        eligibility_status=report["eligibility"]["status"],
                        pdf_storage_key=pdf_key,
                        pdf_sha256=_sha256(revision.pdf),
                        pdf_size_bytes=len(revision.pdf),
                        docx_storage_key=docx_key,
                        docx_sha256=_sha256(revision.docx),
                        docx_size_bytes=len(revision.docx),
                    )
                )
            session.flush()
            read = cls._read(session, run)
            uow.commit()
            return read, True
        except IntegrityError:
            uow.rollback()
            cls._cleanup(storage, written)
            existing = session.scalar(select(TailoredResumeRun).filter_by(**identity))
            if existing is None:
                raise
            return cls._read(session, existing), False
        except Exception:
            cls._cleanup(storage, written)
            raise

    @staticmethod
    def _cleanup(storage, keys):
        for key in keys:
            try:
                storage.delete(key)
            except Exception:
                pass
