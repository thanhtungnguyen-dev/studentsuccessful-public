"""Agent grants, audit events and grounded application drafts."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import ConfigDict, Field

from backend.app.schemas.common import StrictBaseModel

AgentKind = Literal["CLAUDE", "CHATGPT", "GEMINI", "ANTIGRAVITY", "OTHER"]
AgentScope = Literal["candidate:read", "applications:read", "applications:prepare"]
ContextSection = Literal[
    "identity", "contact", "education", "employment", "projects", "skills",
    "resume_evidence", "work_authorization", "preferences", "answers", "sensitive_answers",
]


class AgentGrantCreate(StrictBaseModel):
    label: str = Field(min_length=1, max_length=80)
    agent_kind: AgentKind = "OTHER"
    scopes: list[AgentScope] = Field(default_factory=lambda: ["candidate:read"], min_length=1, max_length=3)
    sections: list[ContextSection] | None = Field(default=None, max_length=11)
    expires_in_days: int = Field(default=7, ge=1, le=31)


class AgentGrantRead(StrictBaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    label: str
    agent_kind: AgentKind
    scopes: list[AgentScope]
    sections: list[ContextSection]
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class AgentGrantCreated(AgentGrantRead):
    token: str = Field(description="Shown once. Only its SHA-256 is stored.")


class AgentAccessEventRead(StrictBaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    action: str
    outcome: Literal["ALLOWED", "DENIED", "RATE_LIMITED"]
    detail: str | None
    created_at: datetime


class DraftPrepare(StrictBaseModel):
    resume_version_id: UUID
    extra_questions: list[str] = Field(default_factory=list, max_length=20)


class ProposedTextIn(StrictBaseModel):
    text: str = Field(min_length=1, max_length=1500)
    fact_ids: list[str] = Field(min_length=1, max_length=12)


class AgentDraftProposal(StrictBaseModel):
    resume_version_id: UUID
    cover_letter: list[ProposedTextIn] = Field(default_factory=list, max_length=8)
    answers: dict[str, ProposedTextIn] = Field(default_factory=dict, max_length=30)


ExportableSection = Literal["identity", "education", "employment", "projects", "skills", "resume_evidence"]


class ApplicationPackageImport(StrictBaseModel):
    """An externally prepared package (``ss-application-package-v1``), uploaded by the signed-in owner."""

    format: Literal["ss-application-package-v1"]
    job_id: UUID
    resume_version_id: UUID
    sections: list[ExportableSection] = Field(max_length=6)
    job_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    factbook_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_agent: Literal["CHATGPT", "CLAUDE", "GEMINI", "ANTIGRAVITY", "OTHER"]
    generated_at: datetime
    cover_letter: list[ProposedTextIn] = Field(default_factory=list, max_length=8)
    answers: dict[str, ProposedTextIn] = Field(default_factory=dict, max_length=30)


class DraftParagraph(StrictBaseModel):
    text: str
    fact_ids: list[str]


class DraftAnswerRead(StrictBaseModel):
    key: str
    question: str
    risk: str
    status: Literal["READY", "SUGGESTED", "NEEDS_HUMAN"]
    answer: str | None
    fact_ids: list[str]
    saved_answer_id: str | None
    reason: str | None


class DraftMissing(StrictBaseModel):
    field: str
    reason: str


class ApplicationDraftSummary(StrictBaseModel):
    id: UUID
    job_id: UUID
    resume_version_id: UUID
    source: Literal["SYSTEM", "AGENT"]
    readiness: Literal["READY_FOR_REVIEW", "NEEDS_HUMAN"]
    content_sha256: str
    created_at: datetime
    job_title: str | None = None
    company_name: str | None = None
    imported_from: str | None = None


class ApplicationDraftRead(ApplicationDraftSummary):
    engine_version: str
    factbook_sha256: str
    job_sha256: str
    cover_letter: list[DraftParagraph]
    cover_letter_status: Literal["READY", "SUGGESTED", "NEEDS_HUMAN"]
    answers: list[DraftAnswerRead]
    missing: list[DraftMissing]
    guard_violations: list[dict[str, Any]]
    extra_questions: list[str]
    is_current: bool = Field(description="False once the resume facts or the job posting changed")
    already_applied: bool
    created: bool = False


class AgentJobRead(StrictBaseModel):
    """Verified official job data, plus (on request) the FactBook reduced to the grant's sections."""

    job: dict[str, Any]
    factbook: dict[str, Any] | None = None
    factbook_sha256: str | None = None
    withheld_sections: list[str] = []
