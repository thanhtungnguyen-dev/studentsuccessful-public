"""API contracts for job-specific tailored resumes and their local proxy reports."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from backend.app.schemas.common import StrictBaseModel
from backend.app.services.tailoring.documents import ResumeDocument


class TailoredResumeCreate(StrictBaseModel):
    resume_version_id: UUID


class ProxyCheckRead(StrictBaseModel):
    id: str
    category: str
    severity: Literal["high", "medium", "low"]
    status: Literal["pass", "warn", "fail"]
    params: dict[str, Any] = Field(default_factory=dict)


class FileParseReportRead(StrictBaseModel):
    format: Literal["PDF", "DOCX"]
    score: int
    checks: list[ProxyCheckRead]
    extracted_text: str


class ParseabilityRead(StrictBaseModel):
    score: int
    ready_threshold: int
    blockers: list[str]
    pdf: FileParseReportRead
    docx: FileParseReportRead


class CoverageRequirementRead(StrictBaseModel):
    name: str
    importance: str
    status: Literal["SHOWN", "AVAILABLE_NOT_SHOWN", "NO_RECORDED_EVIDENCE"]
    supporting_fact_ids: list[str]


class CoverageRead(StrictBaseModel):
    score: int | None
    requirements: list[CoverageRequirementRead]
    note: str


class EligibilityRead(StrictBaseModel):
    status: Literal["COMPATIBLE", "INCOMPATIBLE", "UNKNOWN"]
    requirements: list[str]
    note: str


class FormatRead(StrictBaseModel):
    score: int


class ProxyReportRead(StrictBaseModel):
    rubric_version: str
    proxy_notice: str
    parseability: ParseabilityRead
    format: FormatRead
    coverage: CoverageRead
    eligibility: EligibilityRead


class ClaimRead(StrictBaseModel):
    fact_id: str
    trust: Literal["USER_CONFIRMED", "SOURCE_RESUME"]
    placement: str
    text: str


class GuardDecisionRead(StrictBaseModel):
    group_id: str
    proposed_text: str
    accepted_text: str | None
    fact_ids: list[str]
    origin: str
    violations: list[str]


class ChangeRead(StrictBaseModel):
    kind: str
    group_id: str | None = None
    text: str | None = None
    before: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)
    violations: list[str] = Field(default_factory=list)
    count: int | None = None
    detail: str | None = None


class TailoredResumeRevisionRead(StrictBaseModel):
    id: UUID
    revision_number: int
    document: ResumeDocument
    claims: list[ClaimRead]
    guard_decisions: list[GuardDecisionRead]
    changes: list[ChangeRead]
    report: ProxyReportRead
    parseability_score: int
    coverage_score: int | None
    format_score: int
    eligibility_status: Literal["COMPATIBLE", "INCOMPATIBLE", "UNKNOWN"]
    pdf_sha256: str
    pdf_size_bytes: int
    docx_sha256: str
    docx_size_bytes: int
    created_at: datetime


class TailoredResumeRunSummaryRead(StrictBaseModel):
    id: UUID
    job_id: UUID
    source_resume_version_id: UUID
    status: Literal["READY", "BLOCKED"]
    stop_reason: str
    revision_count: int
    provider: str
    provider_model: str | None
    provider_fallback_reason: str | None
    rubric_version: str
    template: str
    final_revision_id: UUID
    final_parseability_score: int
    final_coverage_score: int | None
    created_at: datetime


class TailoredResumeRunRead(TailoredResumeRunSummaryRead):
    job_title: str
    company_name: str
    job_snapshot_sha256: str
    factbook_sha256: str
    source_resume_unchanged: bool = Field(
        description="True when the source ResumeVersion hash still matches the uploaded file."
    )
    revisions: list[TailoredResumeRevisionRead]
