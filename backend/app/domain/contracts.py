"""Versioned, bounded handoff data. No connector, model or scheduler runs here."""
import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from backend.app.schemas.common import StrictBaseModel

CONTRACT_VERSION = 1
Capability = Literal["APPLY", "DISCOVERY", "TAILOR", "REVIEW"]
ReviewVerdict = Literal["PASS", "REVISION_REQUIRED", "HUMAN_REVIEW_REQUIRED", "FAIL"]


def content_hash(value) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


class ScheduleIntent(StrictBaseModel):
    enabled: bool = False
    times: list[str] = Field(default_factory=lambda: ["08:00", "20:00"], max_length=4)

    @field_validator("times")
    @classmethod
    def valid_times(cls, values):
        for value in values:
            if len(value) != 5:
                raise ValueError("Use HH:MM local time")
            try:
                datetime.strptime(value, "%H:%M")
            except ValueError as exc:
                raise ValueError("Use HH:MM local time") from exc
        return sorted(set(values))


class HandoffCheckpoint(StrictBaseModel):
    contract_version: Literal[1] = 1
    task_id: str = Field(min_length=1, max_length=100)
    attempt_id: str | None = Field(default=None, max_length=100)
    generation: int = Field(ge=1)
    stage: Literal["PREPARE", "REVIEW", "FILL", "HUMAN", "UNCERTAIN", "DONE"]
    job_id: str = Field(min_length=1, max_length=100)
    requirements_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    artifact_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    # References only: no cookies, OTPs, credentials, live DOM refs or raw mailbox.
    blocker: str | None = Field(default=None, max_length=500)
