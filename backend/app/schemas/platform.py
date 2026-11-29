"""Engineering foundations: local settings, intake and scoped sync contracts."""
import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from backend.app.domain.contracts import ScheduleIntent
from backend.app.schemas.common import StrictBaseModel


class PlatformSettingsRead(StrictBaseModel):
    version: int
    paused: bool
    timezone: str
    daily_bytes: int
    critical_bytes: int
    schedules: dict[str, ScheduleIntent]


class PlatformSettingsUpdate(StrictBaseModel):
    expected_version: int = Field(ge=0)
    paused: bool
    timezone: str = "America/Edmonton"
    daily_bytes: int = Field(default=52428800, ge=1048576, le=2147483647)
    critical_bytes: int = Field(default=5242880, ge=65536, le=2147483647)
    schedules: dict[Literal["DISCOVERY", "TAILOR", "REVIEW", "APPLY", "GMAIL"], ScheduleIntent] = Field(default_factory=dict)

    @model_validator(mode="after")
    def limits(self):
        try:
            ZoneInfo(self.timezone)
        except (KeyError, ValueError) as exc:
            raise ValueError("Unknown IANA timezone") from exc
        if self.critical_bytes >= self.daily_bytes:
            raise ValueError("Critical reserve must be less than the daily budget")
        return self


class CandidateInput(StrictBaseModel):
    discovery_id: str = Field(min_length=1, max_length=100)
    source_url: str = Field(min_length=1, max_length=1000)
    application_url: str | None = Field(default=None, max_length=1000)
    title: str = Field(min_length=1, max_length=200)
    company: str = Field(min_length=1, max_length=150)
    locations: list[str] = Field(default_factory=list, max_length=20)
    employment_type: str = Field(default="UNSPECIFIED", max_length=50)
    role: str = Field(default="Unspecified", max_length=100)
    evidence: str | None = Field(default=None, max_length=1000)
    discovered_by: Literal["COLLECTOR", "CODEX", "CLAUDE", "GEMINI", "ANTIGRAVITY", "USER"] = "USER"


class CandidateBatchInput(StrictBaseModel):
    contract_version: Literal[1] = 1
    request_key: str = Field(min_length=1, max_length=100)
    # Validate each item independently so one malformed observation cannot hide
    # valid siblings. The full request is bounded before persistence.
    items: list[dict[str, Any]] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def bounded(self):
        if len(json.dumps(self.model_dump(), allow_nan=False).encode()) > 128 * 1024:
            raise ValueError("Discovery batch exceeds 128 KiB")
        return self


class CampusImportInput(StrictBaseModel):
    """An explicitly user-provided export; never a campus login or browser cookie."""

    request_key: str = Field(min_length=1, max_length=100)
    format: Literal["CSV", "TSV", "HTML", "JSON"]
    content: str = Field(min_length=2, max_length=200_000)

    @model_validator(mode="after")
    def bounded_export(self):
        if len(self.content.encode("utf-8")) > 256 * 1024:
            raise ValueError("Campus export exceeds 256 KiB")
        return self


class CandidateResult(StrictBaseModel):
    discovery_id: str
    candidate_id: UUID | None
    status: str
    reason: str
    canonical_job_id: UUID | None


class CandidateBatchRead(StrictBaseModel):
    id: UUID
    results: list[CandidateResult]


class CapabilityStatus(StrictBaseModel):
    capability: str
    state: str
    last_seen_at: datetime | None
    next_planned_at: datetime | None
    note: str


class PlatformReadiness(StrictBaseModel):
    contract_version: Literal[1] = 1
    settings: PlatformSettingsRead
    capabilities: list[CapabilityStatus]
    platform_bytes_today: int
    accounting_unit: Literal["logical_payload_bytes"] = "logical_payload_bytes"
    provider_transfer_bytes: int | None = None
    provider_budget_bytes: int | None = None


class ReadinessReviewInput(StrictBaseModel):
    authorization_reviewed: bool
    availability_compatible: bool
    requirements_sha256: str = Field(pattern="^[a-f0-9]{64}$")


class QualityReviewInput(StrictBaseModel):
    request_key: str = Field(min_length=1, max_length=100)
    revision_id: UUID
    pdf_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    docx_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    requirements_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    factbook_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    answers_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    verdict: Literal["PASS", "REVISION_REQUIRED", "HUMAN_REVIEW_REQUIRED", "FAIL"]
    reasons: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def bounded_reasons(self):
        if any(not value.strip() or len(value) > 500 for value in self.reasons):
            raise ValueError("Review reasons must contain 1–500 characters")
        return self


class PreparationInput(StrictBaseModel):
    request_key: str = Field(min_length=1, max_length=100)
    job_id: UUID
    resume_version_id: UUID


class PreparationRead(StrictBaseModel):
    id: UUID
    status: str
    generation: int
    input_sha256: str
    result_run_id: UUID | None


class PreparationCompletion(StrictBaseModel):
    generation: int = Field(ge=1)
    input_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    proposal: dict[str, Any]

    @model_validator(mode="after")
    def size_limit(self):
        if len(json.dumps(self.proposal).encode()) > 64 * 1024:
            raise ValueError("Proposal exceeds 64 KiB")
        return self
