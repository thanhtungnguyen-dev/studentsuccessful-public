"""API contracts for recruiting-email import, proposals and stage history."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from backend.app.schemas.common import StrictBaseModel


class MailMessageIn(StrictBaseModel):
    """A bounded summary of one email, supplied by the reader. All text is untrusted."""

    message_id: str = Field(min_length=1, max_length=200)
    event_index: int = Field(default=0, ge=0, le=19)
    occurred_at: datetime | None = None
    thread_id: str | None = Field(default=None, max_length=200)
    sender: str = Field(max_length=320)
    subject: str = Field(max_length=500)
    received_at: datetime
    snippet: str = Field(default="", max_length=2000)
    suggested_type: str | None = Field(default=None, max_length=40)

    @field_validator("received_at", "occurred_at")
    @classmethod
    def utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("received_at must include a timezone")
        return value.astimezone(timezone.utc)


class MailImportRequest(StrictBaseModel):
    messages: list[MailMessageIn] = Field(min_length=1, max_length=100)


class MailImportResult(StrictBaseModel):
    received: int
    new_events: int
    duplicates: int
    not_recruiting: int
    proposals_created: int
    auto_applied: int
    needs_review: int


class MailConnectionCreate(StrictBaseModel):
    label: str = Field(min_length=1, max_length=80)
    provider: Literal["GEMINI_GMAIL", "SCRIPT_GMAIL"] = "GEMINI_GMAIL"


class MailConnectionRead(StrictBaseModel):
    id: UUID
    provider: str
    label: str
    created_at: datetime
    last_sync_at: datetime | None
    revoked_at: datetime | None


class MailConnectionCreated(MailConnectionRead):
    token: str = Field(description="Shown once. Give it only to your own email reader.")


class ApplicationOption(StrictBaseModel):
    id: UUID
    job_title: str
    company_name: str


class MailProposalRead(StrictBaseModel):
    id: UUID
    status: Literal["PENDING", "ACCEPTED", "IGNORED", "AUTO_APPLIED"]
    event_type: str
    suggested_action: str
    application_id: UUID | None
    application: ApplicationOption | None
    candidates: list[ApplicationOption]
    subject: str | None
    sender_domain: str | None
    received_at: datetime
    evidence_excerpt: str | None
    classifier: str
    confidence: float
    classification_reason: str
    match_method: str
    match_confidence: float
    match_reason: str
    outcome_note: str | None
    decided_at: datetime | None


class MailProposalList(StrictBaseModel):
    proposals: list[MailProposalRead]
    applications: list[ApplicationOption]
    connections: list[MailConnectionRead]
    auto_apply_confirmations: bool


class MailProposalLink(StrictBaseModel):
    application_id: UUID | None


class StageEventRead(StrictBaseModel):
    id: UUID
    stage: str
    phase: str | None
    rejection_stage: str | None
    occurred_at: datetime
    source: str
    note: str | None


class StageHistoryRead(StrictBaseModel):
    application_id: UUID
    reached: list[str]
    highest_stage: str
    events: list[StageEventRead]
