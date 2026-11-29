"""API contracts for the application automation queue, answer bank and local worker."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, model_validator

from backend.app.domain.contracts import Capability
from backend.app.schemas.common import StrictBaseModel

Mode = Literal["DRY_RUN", "ASSISTED", "AUTO_SUBMIT_APPROVED", "PREPARE_ONLY"]
Risk = Literal["LOW", "REVIEW", "SENSITIVE"]
FieldType = Literal["text", "email", "tel", "url", "textarea", "select", "radio", "checkbox", "file", "date", "number"]
Signal = Literal["CAPTCHA", "OTP", "LOGIN", "ACCOUNT_CREATION", "PAYMENT", "UNEXPECTED_DOMAIN", "FORM_NOT_FOUND"]


# ------------------------------------------------------------------ user side
class AutomationQueueCreate(StrictBaseModel):
    job_id: UUID
    mode: Mode = "DRY_RUN"
    tailored_revision_id: UUID | None = None
    application_draft_id: UUID | None = None


class AutomationModeUpdate(StrictBaseModel):
    mode: Mode


class QuestionAnswerUpdate(StrictBaseModel):
    answer_value: str | None = Field(default=None, max_length=10000)
    save_to_answer_bank: bool = False


class AutomationQuestionRead(StrictBaseModel):
    id: UUID
    fingerprint: str
    question_text: str
    field_type: str
    options: list[str]
    required: bool
    kind: str
    risk_level: Risk
    answer_value: str | None
    planned_value: str | None
    planned_source: str | None
    resolution: str | None
    reason: str | None


class AutomationEventRead(StrictBaseModel):
    id: UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    actor: str
    detail: dict[str, Any]
    created_at: datetime


class AutomationAttemptRead(StrictBaseModel):
    id: UUID
    attempt_number: int
    status: str
    plan_sha256: str | None
    signals: list[str]
    page_url: str | None
    screenshot_count: int
    submit_permitted_at: datetime | None
    submit_clicked_at: datetime | None
    confirmation: dict[str, Any] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class AutomationJobSummaryRead(StrictBaseModel):
    id: UUID
    job_id: UUID
    job_title: str
    company_name: str
    application_url: str
    portal: str
    site_policy: str
    mode: Mode
    status: str
    status_reason: str | None
    approved: bool
    application_id: UUID | None
    tailored_revision_id: UUID | None
    application_draft_id: UUID | None = None
    attempt_count: int
    needs_answer_count: int
    created_at: datetime
    updated_at: datetime


class AnswerSheetItem(StrictBaseModel):
    question: str
    answer: str | None
    risk_level: Risk | None
    note: str | None


class AutomationJobRead(AutomationJobSummaryRead):
    canonical_url: str
    questions: list[AutomationQuestionRead]
    attempts: list[AutomationAttemptRead]
    events: list[AutomationEventRead]
    answer_sheet: list[AnswerSheetItem]
    resume_download_url: str | None
    cover_letter_download_url: str | None = None


class AutomationSettingsRead(StrictBaseModel):
    auto_submit_enabled: bool
    daily_submit_cap: int
    submissions_today: int
    site_allowlist: list[str]
    workers: list["WorkerTokenRead"]


class WorkerTokenCreate(StrictBaseModel):
    label: str = Field(min_length=1, max_length=80)
    capabilities: list[Capability] = Field(default_factory=lambda: ["APPLY"], min_length=1, max_length=4)

    @model_validator(mode="after")
    def independent_roles(self):
        if "TAILOR" in self.capabilities and "REVIEW" in self.capabilities:
            raise ValueError("Tailoring and independent review need separate worker credentials")
        self.capabilities = sorted(set(self.capabilities))
        return self



class WorkerTokenRead(StrictBaseModel):
    capabilities: list[Capability] = Field(default_factory=lambda: ["APPLY"])
    expires_at: datetime | None = None
    id: UUID
    label: str
    created_at: datetime
    last_seen_at: datetime | None
    revoked_at: datetime | None


class WorkerTokenCreated(WorkerTokenRead):
    token: str = Field(description="Shown once. Store it only in the local worker's environment.")


class AnswerBankEntryRead(StrictBaseModel):
    country_scope: str | None = None
    company_scope_id: UUID | None = None
    id: UUID
    fingerprint: str
    question: str
    answer_value: str
    risk_level: Risk
    approved_for_reuse: bool
    expires_at: datetime | None
    last_confirmed_at: datetime


class AnswerBankEntryCreate(StrictBaseModel):
    question: str = Field(min_length=3, max_length=2000)
    answer_value: str = Field(min_length=1, max_length=10000)


class AnswerBankEntryUpdate(StrictBaseModel):
    answer_value: str | None = Field(default=None, min_length=1, max_length=10000)
    approved_for_reuse: bool | None = None
    expires_at: datetime | None = None


# ------------------------------------------------------------------ worker side
class WorkerDetectedField(StrictBaseModel):
    field_id: str = Field(min_length=1, max_length=200)
    label: str = Field(max_length=2000)
    type: FieldType
    required: bool = False
    name: str | None = Field(default=None, max_length=200)
    options: list[str] = Field(default_factory=list, max_length=200)


class WorkerHeartbeatRead(StrictBaseModel):
    ok: bool
    server_time: datetime
    auto_submit_enabled: bool


class WorkerClaimRead(StrictBaseModel):
    automation_job_id: UUID
    attempt_id: UUID
    attempt_number: int
    idempotency_key: str
    application_url: str
    portal: str
    site_policy: str
    mode: Mode
    allowed_hosts: list[str]
    has_resume_file: bool
    lease_expires_at: datetime


class WorkerFieldsReport(StrictBaseModel):
    page_url: str = Field(max_length=2000)
    fields: list[WorkerDetectedField] = Field(max_length=300)
    signals: list[Signal] = Field(default_factory=list)


class WorkerFillInstruction(StrictBaseModel):
    field_id: str
    type: str
    value: str | None
    source: str


class WorkerPlanRead(StrictBaseModel):
    next_status: str
    reason: str
    fill: list[WorkerFillInstruction]
    unresolved: list[str]
    plan_sha256: str
    request_submit_permit: bool


class WorkerSubmitPermitRead(StrictBaseModel):
    permitted: bool
    reason: str


class WorkerResultReport(StrictBaseModel):
    submit_clicked: bool
    clicked_by: Literal["WORKER", "USER"] = "WORKER"
    url_before: str = Field(max_length=2000)
    url_after: str = Field(max_length=2000)
    page_text: str = Field(max_length=20000)
    form_still_present: bool
    signals: list[Signal] = Field(default_factory=list)


class WorkerResultRead(StrictBaseModel):
    status: str
    confirmed: bool
    reason: str


class WorkerFailureReport(StrictBaseModel):
    error: str = Field(min_length=1, max_length=500)


class ManualSubmissionConfirmation(StrictBaseModel):
    confirmed_revision_id: UUID
    note: str = Field(min_length=5, max_length=500)


class ResumeSelectionUpdate(StrictBaseModel):
    expected_revision_id: UUID | None
