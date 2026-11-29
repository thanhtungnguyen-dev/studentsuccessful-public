"""Resolve each detected field to a value, or to an explicit question for the user.

Sources, in order of precedence:

1. an answer the user gave for *this* application (``job_answers``);
2. an answer-bank row for the same question fingerprint the user approved for reuse
   and that has not expired (``bank``);
3. a grounded answer from the owner's prepared application draft for this job
   (``draft_answers``), never for a SENSITIVE question;
4. for LOW-risk standard fields only, a profile fact (``profile``).

SENSITIVE questions can be answered only by sources 1 or 2.  Draft answers are shown
in the plan the owner approves, so the approval fingerprint covers their exact text.  Nothing is ever
inferred from a resume.  A value for a choice field must match one of the
page's options exactly (case-insensitive), or its leading clause must ("Yes, under my
study permit." -> "Yes"); otherwise the field goes to the user.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

from backend.app.services.automation.questions import (
    Classification,
    DetectedField,
    classify,
    fingerprint,
)

Resolution = Literal["RESOLVED", "NEEDS_USER", "SKIPPED_OPTIONAL"]
Source = Literal["JOB_ANSWER", "ANSWER_BANK", "PROFILE", "RESUME_FILE", "COVER_LETTER_FILE", "DRAFT_ANSWER", "NONE"]

PROFILE_KINDS = {
    "FIRST_NAME": "first_name",
    "LAST_NAME": "last_name",
    "PREFERRED_NAME": "preferred_name",
    "FULL_NAME": "full_name",
    "EMAIL": "email",
    "PHONE": "phone",
    "LINKEDIN": "linkedin_url",
    "GITHUB": "github_url",
    "WEBSITE": "portfolio_url",
    "LOCATION": "location",
    "SCHOOL": "school",
    "DEGREE": "degree",
    "DISCIPLINE": "discipline",
    "GRADUATION_DATE": "graduation_date",
}


@dataclass(frozen=True)
class BankAnswer:
    id: str
    fingerprint: str
    value: str
    risk_level: str
    approved_for_reuse: bool
    expires_at: datetime | None = None
    country_scope: str | None = None
    company_scope_id: str | None = None


@dataclass(frozen=True)
class DraftAnswerFill:
    """A grounded, non-sensitive answer from a prepared application draft."""

    value: str
    source_id: str  # "<draft id>:<answer key>"


@dataclass(frozen=True)
class FieldPlan:
    field_id: str
    label: str
    type: str
    required: bool
    options: tuple[str, ...]
    fingerprint: str
    kind: str
    risk: str
    resolution: Resolution
    source: Source
    value: str | None
    source_id: str | None = None
    reason: str = ""

    def as_json(self) -> dict:
        data = asdict(self)
        data["options"] = list(self.options)
        return data


def _choose_option(value: str, options: tuple[str, ...]) -> str | None:
    def norm(text: str) -> str:
        return " ".join(text.split()).casefold().rstrip(".")

    wanted = norm(value)
    for option in options:
        if norm(option) == wanted:
            return option
    # A saved sentence such as "Yes, under my study permit." answers a Yes/No choice with
    # its leading clause, but only when exactly one option is that clause.
    lead = norm(value.replace(";", ",").split(",")[0])
    matches = [option for option in options if norm(option) == lead]
    return matches[0] if len(matches) == 1 else None


def resolve_field(
    detected: DetectedField,
    *,
    profile: dict[str, str | None],
    bank: dict[str, BankAnswer],
    job_answers: dict[str, str],
    now: datetime,
    has_resume_file: bool,
    country_code: str | None = None,
    company_id: str | None = None,
    cover_letter_sha256: str | None = None,
    draft_answers: dict[str, DraftAnswerFill] | None = None,
) -> FieldPlan:
    classification: Classification = classify(detected)
    key = fingerprint(detected.label or detected.name or detected.field_id)
    base = {
        "field_id": detected.field_id,
        "label": detected.label,
        "type": detected.type,
        "required": detected.required,
        "options": tuple(detected.options),
        "fingerprint": key,
        "kind": classification.kind,
        "risk": classification.risk,
    }

    def plan(resolution: Resolution, source: Source, value=None, source_id=None, reason=""):
        if value is not None and detected.type in {"select", "radio"}:
            chosen = _choose_option(value, detected.options)
            if chosen is None:
                return FieldPlan(**base, resolution="NEEDS_USER", source="NONE", value=None,
                                 reason="The saved answer does not match any option on this form.")
            value = chosen
        if value is not None and detected.type == "checkbox" and value.casefold() not in {"true", "false"}:
            return FieldPlan(**base, resolution="NEEDS_USER", source="NONE", value=None,
                             reason="A checkbox needs an explicit yes or no from you.")
        return FieldPlan(**base, resolution=resolution, source=source, value=value, source_id=source_id, reason=reason)

    if detected.type == "file":
        if classification.kind == "RESUME":
            if has_resume_file:
                return plan("RESOLVED", "RESUME_FILE", "tailored_resume.pdf", reason="Upload the selected resume file.")
            return plan("NEEDS_USER", "NONE", reason="No resume file is selected for this application.")
        if classification.kind == "COVER_LETTER" and cover_letter_sha256:
            # The file name carries the letter's content hash, so the approved plan fingerprint
            # is bound to the exact letter: any change to the letter invalidates the approval.
            return plan("RESOLVED", "COVER_LETTER_FILE", f"cover_letter_{cover_letter_sha256[:12]}.pdf",
                        reason="Upload the cover letter from your prepared application.")
        if not detected.required:
            return plan("SKIPPED_OPTIONAL", "NONE", reason="Optional attachment left empty.")
        return plan("NEEDS_USER", "NONE", reason="This attachment needs a file you choose.")

    if key in job_answers:
        return plan("RESOLVED", "JOB_ANSWER", job_answers[key], reason="Your answer for this application.")

    saved = bank.get(key)
    scope_matches = saved is not None and (
        saved.country_scope is None or saved.country_scope == country_code
    ) and (saved.company_scope_id is None or saved.company_scope_id == company_id)
    if classification.risk == "SENSITIVE":
        scope_matches = scope_matches and country_code is not None and saved.country_scope == country_code
    if saved is not None and scope_matches and saved.approved_for_reuse and (saved.expires_at is None or saved.expires_at > now):
        return plan("RESOLVED", "ANSWER_BANK", saved.value, source_id=saved.id, reason="Your saved answer for this exact question.")

    drafted = (draft_answers or {}).get(key)
    if drafted is not None and classification.risk != "SENSITIVE" and detected.type != "checkbox":
        return plan("RESOLVED", "DRAFT_ANSWER", drafted.value, source_id=drafted.source_id,
                    reason="From your prepared application; check it before approving.")

    if classification.risk == "LOW" and classification.kind in PROFILE_KINDS:
        value = profile.get(PROFILE_KINDS[classification.kind])
        if value:
            return plan("RESOLVED", "PROFILE", value, reason="From your profile.")

    if not detected.required and classification.risk != "LOW":
        return plan("SKIPPED_OPTIONAL", "NONE", reason="Optional question left unanswered.")
    if not detected.required:
        return plan("SKIPPED_OPTIONAL", "NONE", reason="No profile value for this optional field.")
    reasons = {
        "SENSITIVE": "Sensitive question: answer it yourself. It is never inferred from your resume or profile.",
        "REVIEW": "Needs your answer.",
        "LOW": "Your profile has no value for this required field.",
    }
    return plan("NEEDS_USER", "NONE", reason=reasons[classification.risk])


def resolve(
    fields: list[DetectedField],
    *,
    profile: dict[str, str | None],
    bank: dict[str, BankAnswer],
    job_answers: dict[str, str],
    now: datetime,
    has_resume_file: bool,
    country_code: str | None = None,
    company_id: str | None = None,
    cover_letter_sha256: str | None = None,
    draft_answers: dict[str, DraftAnswerFill] | None = None,
) -> list[FieldPlan]:
    return [
        resolve_field(f, profile=profile, bank=bank, job_answers=job_answers, now=now, has_resume_file=has_resume_file, country_code=country_code, company_id=company_id,
                      cover_letter_sha256=cover_letter_sha256, draft_answers=draft_answers)
        for f in fields
    ]


def plan_fingerprint(plans: list[FieldPlan]) -> str:
    """Hash of exactly what would be submitted; approval is bound to it."""

    payload = [
        {"field": p.field_id, "label": p.label, "value": p.value, "resolution": p.resolution}
        for p in sorted(plans, key=lambda p: p.field_id)
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def unresolved(plans: list[FieldPlan]) -> list[FieldPlan]:
    return [p for p in plans if p.resolution == "NEEDS_USER"]
