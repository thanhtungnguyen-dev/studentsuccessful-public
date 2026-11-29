"""Automation workflow states, legal transitions and the pause/submit gates.

These are *automation* states, independent of the hiring outcome tracked in
``applications``.  Only ``SUBMITTED_CONFIRMED`` creates a tracked application.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal[
    "DISCOVERED", "ELIGIBILITY_REVIEW", "TAILORING", "ATS_CHECKED", "READY_TO_APPLY",
    "FILLING", "NEEDS_HUMAN", "AWAITING_APPROVAL", "SUBMITTING", "SUBMISSION_UNVERIFIED",
    "SUBMITTED_CONFIRMED", "FAILED", "SKIPPED",
]
Mode = Literal["DRY_RUN", "ASSISTED", "AUTO_SUBMIT_APPROVED", "PREPARE_ONLY"]
STATUSES: tuple[str, ...] = Status.__args__  # type: ignore[attr-defined]
MODES: tuple[str, ...] = Mode.__args__  # type: ignore[attr-defined]

TERMINAL = frozenset({"SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED", "SKIPPED"})
# Statuses from which the worker may claim the job for a browser run.
CLAIMABLE = frozenset({"READY_TO_APPLY"})

TRANSITIONS: dict[str, frozenset[str]] = {
    "DISCOVERED": frozenset({"READY_TO_APPLY", "NEEDS_HUMAN", "SKIPPED"}),
    "ELIGIBILITY_REVIEW": frozenset({"READY_TO_APPLY", "SKIPPED"}),
    "TAILORING": frozenset({"ATS_CHECKED", "FAILED", "SKIPPED"}),
    "ATS_CHECKED": frozenset({"READY_TO_APPLY", "SKIPPED"}),
    "READY_TO_APPLY": frozenset({"FILLING", "NEEDS_HUMAN", "SKIPPED"}),
    "FILLING": frozenset({"NEEDS_HUMAN", "AWAITING_APPROVAL", "SUBMITTING", "READY_TO_APPLY", "FAILED", "SUBMITTED_CONFIRMED"}),
    "NEEDS_HUMAN": frozenset({"READY_TO_APPLY", "SKIPPED", "SUBMITTED_CONFIRMED"}),
    "AWAITING_APPROVAL": frozenset({"READY_TO_APPLY", "NEEDS_HUMAN", "SKIPPED"}),
    "SUBMITTING": frozenset({"SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED", "AWAITING_APPROVAL"}),  # back only before any click
    "FAILED": frozenset({"READY_TO_APPLY", "SKIPPED"}),
    "SUBMISSION_UNVERIFIED": frozenset({"SUBMITTED_CONFIRMED"}),  # only via evidence or explicit user confirmation
    "SUBMITTED_CONFIRMED": frozenset(),
    "SKIPPED": frozenset(),
}


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())


# Page conditions the worker reports; any of these pauses for a human.
HUMAN_SIGNALS = {
    "CAPTCHA": "A CAPTCHA or bot check is shown. Complete it yourself; it is never bypassed.",
    "OTP": "A one-time code or email verification is required.",
    "LOGIN": "The portal asks you to sign in.",
    "ACCOUNT_CREATION": "The portal asks you to create an account.",
    "PAYMENT": "The page asks for payment.",
    "UNEXPECTED_DOMAIN": "The application moved to a site outside the allowed portal.",
    "FORM_NOT_FOUND": "No application form was found on the page.",
}


@dataclass(frozen=True)
class FillDecision:
    next_status: str
    reason: str
    may_submit: bool = False


def decide_after_fill(
    *,
    mode: str,
    site_policy: str,
    signals: list[str],
    unresolved_count: int,
    plan_fingerprint: str,
    approved_fingerprint: str | None,
    auto_submit_enabled: bool,
    submits_today: int,
    daily_cap: int,
) -> FillDecision:
    """Decide what happens after the worker filled (or tried to fill) a form."""

    blocking = [signal for signal in signals if signal in HUMAN_SIGNALS]
    if blocking:
        return FillDecision("NEEDS_HUMAN", HUMAN_SIGNALS[blocking[0]])
    if unresolved_count:
        return FillDecision(
            "NEEDS_HUMAN",
            f"{unresolved_count} question{'s need' if unresolved_count != 1 else ' needs'} your answer before this application can continue.",
        )
    if mode == "DRY_RUN":
        return FillDecision("AWAITING_APPROVAL", "Dry run complete: review the filled answers. Nothing was submitted.")
    if mode == "ASSISTED":
        return FillDecision("NEEDS_HUMAN", "Form filled. Review it in the browser and click Submit yourself.")
    if mode == "PREPARE_ONLY":
        return FillDecision("NEEDS_HUMAN", "Packet prepared for you to submit.")
    # AUTO_SUBMIT_APPROVED
    if site_policy != "AUTOMATION_ALLOWED":
        return FillDecision("NEEDS_HUMAN", "This site is not approved for automatic submission.")
    if not auto_submit_enabled:
        return FillDecision("AWAITING_APPROVAL", "Automatic submission is turned off on this server.")
    if approved_fingerprint is None:
        return FillDecision("AWAITING_APPROVAL", "Approve these exact answers to allow submission.")
    if approved_fingerprint != plan_fingerprint:
        return FillDecision("AWAITING_APPROVAL", "The form or answers changed since you approved them. Review and approve again.")
    if submits_today >= daily_cap:
        return FillDecision("AWAITING_APPROVAL", "Today's automatic submission limit is reached.")
    return FillDecision("SUBMITTING", "Approved answers match the form; submitting.", may_submit=True)
