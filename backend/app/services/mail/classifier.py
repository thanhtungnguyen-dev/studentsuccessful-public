"""Deterministic recruiting-email classification.

Input is a bounded subject + snippet supplied by an external reader (for
example a Gemini automation over the user's Gmail).  That text, and any label
the reader suggests, is untrusted data: these rules decide the event type.  A
reader's suggestion is used only when the rules find nothing, and then only as
a low-confidence proposal for the user to review.

Design follows the rules-first, review-queue approach described for
p95max/JobApply (no LICENSE; nothing copied) and the blueprint's taxonomy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PARSER_VERSION = "mail-rules-v2"

EVENT_TYPES = (
    "APPLICATION_RECEIVED", "ASSESSMENT_INVITE", "ASSESSMENT_COMPLETED", "RECRUITER_SCREEN_INVITE",
    "INTERVIEW_R1_INVITE", "INTERVIEW_R1_COMPLETED", "INTERVIEW_R2_INVITE", "INTERVIEW_R2_COMPLETED",
    "INTERVIEW_UNKNOWN_INVITE", "INTERVIEW_UNKNOWN_COMPLETED", "INTERVIEW_RESCHEDULED", "INTERVIEW_CANCELLED",
    "ADDITIONAL_INTERVIEW", "OFFER", "REJECTION", "WITHDRAWAL", "FOLLOW_UP", "UNKNOWN", "NOT_RECRUITING",
)
# event type -> (stage, phase) appended to the stage history when accepted
STAGE_FOR_EVENT: dict[str, tuple[str, str | None]] = {
    "APPLICATION_RECEIVED": ("APPLIED", "COMPLETED"),
    "ASSESSMENT_INVITE": ("OA", "INVITED"),
    "ASSESSMENT_COMPLETED": ("OA", "COMPLETED"),
    "RECRUITER_SCREEN_INVITE": ("RECRUITER_SCREEN", "INVITED"),
    "INTERVIEW_R1_INVITE": ("R1", "INVITED"),
    "INTERVIEW_R1_COMPLETED": ("R1", "COMPLETED"),
    "INTERVIEW_R2_INVITE": ("R2", "INVITED"),
    "INTERVIEW_R2_COMPLETED": ("R2", "COMPLETED"),
    "INTERVIEW_UNKNOWN_INVITE": ("INTERVIEW_UNKNOWN", "INVITED"),
    "INTERVIEW_UNKNOWN_COMPLETED": ("INTERVIEW_UNKNOWN", "COMPLETED"),
    "INTERVIEW_RESCHEDULED": ("INTERVIEW_UNKNOWN", "RESCHEDULED"),
    "INTERVIEW_CANCELLED": ("INTERVIEW_UNKNOWN", "CANCELLED"),
    "ADDITIONAL_INTERVIEW": ("R3_PLUS", "INVITED"),
    "OFFER": ("OFFER", None),
    "REJECTION": ("REJECTION", None),
    "WITHDRAWAL": ("WITHDRAWAL", None),
}
STAGE_ORDER = ("APPLIED", "OA", "RECRUITER_SCREEN", "INTERVIEW_UNKNOWN", "R1", "R2", "R3_PLUS", "OFFER")


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_MARKETING = _rx(
    r"unsubscribe|newsletter|webinar|% off|limited[- ]time|sale ends|new jobs? (?:for you|matching)|job alert|"
    r"jobs? you may (?:like|be interested)|recommended jobs|similar jobs|people also viewed|weekly digest|"
    r"upgrade to premium|complete your profile"
)
_REJECTION = _rx(
    r"unfortunately|regret to inform|not (?:be )?(?:moving|proceeding|going) forward|will not be (?:moving|proceeding)|"
    r"decided (?:to )?(?:not )?(?:to )?(?:move|pursue|proceed) (?:forward )?with other|pursue other candidates|"
    r"other candidates whose|position has been filled|not (?:been )?selected|unable to offer you|"
    r"won'?t be moving forward|no longer (?:being )?consider"
)
_OFFER = _rx(
    r"pleased to (?:offer|extend)|excited to (?:offer|extend)|offer of employment|offer letter|"
    r"(?:extend|extending) (?:you )?an offer|we(?:'d| would) like to offer you|formal offer|your offer (?:is|from)"
)
_WITHDRAWAL = _rx(r"withdrawn your application|your withdrawal|you(?:'ve| have) withdrawn|application has been withdrawn")
# Future/conditional wording: describes a process, does not invite.
_CONDITIONAL = _rx(
    r"\bif (?:you are |you're |we )?(?:selected|shortlisted|chosen|your (?:qualifications|profile|experience|background) (?:match|align|fit))|"
    r"\b(?:may|might|could) (?:be )?(?:invite|contact|reach|ask)|should (?:your|you be|we)|"
    r"we will (?:contact|reach out to|be in touch with) (?:you|candidates|those|applicants)? ?(?:if|should|whose)|"
    r"only (?:those|candidates|applicants) (?:selected|shortlisted|chosen)|"
    r"(?:selected|shortlisted|successful) candidates will be (?:contacted|invited)|next steps (?:may|might|could) include"
)
_INVITE_VERB = _rx(
    r"invite you|would like to (?:invite|schedule|set up|arrange|speak|chat|meet)|(?:like|love) to (?:schedule|set up|speak|chat|meet)|"
    r"please (?:schedule|book|select|choose|pick|complete|use the link)|schedule (?:a|an|your|time)|book (?:a|your) (?:time|slot)|"
    r"availability|calendly|are you available|has been scheduled|is scheduled|is confirmed|confirm(?:ing|ed)? your interview|"
    r"invitation to|you(?:'ve| have) been (?:selected|invited)|moving (?:you )?(?:forward|on) to|next step is|"
    r"advance(?:d)? (?:you )?to"
)
_ASSESSMENT = _rx(
    r"online assessment|coding (?:challenge|assessment|test)|technical assessment|take[- ]home|hackerrank|codesignal|"
    r"codility|\bOA\b|skills? (?:assessment|test)|assessment (?:invitation|link)"
)
_ASSESSMENT_DONE = _rx(r"(?:received|completed|submitted|thank you for (?:completing|submitting)) (?:your )?(?:online |coding |technical )?(?:assessment|challenge|test)|assessment (?:has been )?(?:received|submitted|completed)")
_INTERVIEW = _rx(r"interview|phone screen|\bscreen(?:ing)? call|intro(?:ductory)? call|initial (?:call|conversation|chat)|onsite|on-site|super ?day")
_SCREEN = _rx(r"recruiter|phone screen|screening call|intro(?:ductory)? call|initial (?:call|conversation|chat)|quick (?:call|chat)|talent (?:team|partner)")
_ROUND_2 = _rx(r"second[- ]round|round (?:2|two)|2nd[- ]round")
_ROUND_3 = _rx(r"third[- ]round|round (?:3|three)|3rd[- ]round|fourth[- ]round|round (?:4|four)|additional interview|one more (?:interview|conversation)")
_ROUND_1 = _rx(r"first[- ]round|round (?:1|one)|1st[- ]round")
_INTERVIEW_DONE = _rx(r"thank(?:s| you) for (?:interviewing|taking the time to (?:interview|speak|meet|chat)|speaking with|meeting with|your time (?:today|yesterday|this week))|great (?:speaking|meeting|chatting) with you")
_RECEIVED = _rx(r"received your application|thank(?:s| you) for (?:applying|your application|your interest)|application (?:has been|was) (?:received|submitted)|successfully (?:applied|submitted)|we(?:'ve| have) got your application")
_FOLLOW_UP = _rx(r"still (?:reviewing|under review|being considered)|under (?:review|consideration)|update on your application|checking in|following up|in the process of reviewing")
_RECRUITING_HINT = _rx(r"application|applied|candidate|recruit|position|role\b|interview|hiring|talent|career|internship|co-?op|offer")


@dataclass(frozen=True)
class Classification:
    event_type: str
    confidence: float
    classifier: str  # RULES | READER_SUGGESTION
    excerpt: str | None
    reason: str


def _excerpt(text: str, match: re.Match[str] | None) -> str | None:
    if match is None:
        return None
    start = max(0, match.start() - 80)
    return " ".join(text[start : match.end() + 120].split())[:300]


def classify(subject: str, snippet: str, *, reached_stages: frozenset[str] = frozenset(), suggested_type: str | None = None) -> Classification:
    """Classify one message. ``reached_stages`` is the matched application's verified history."""

    text = f"{subject}\n{snippet}"

    def hit(pattern, event_type, confidence, reason):
        return Classification(event_type, confidence, "RULES", _excerpt(text, pattern.search(text)), reason)

    if _MARKETING.search(text) and not (_REJECTION.search(text) or _OFFER.search(text) or _INVITE_VERB.search(text)):
        return hit(_MARKETING, "NOT_RECRUITING", 0.9, "Marketing or job-alert wording.")
    if _REJECTION.search(text):
        return hit(_REJECTION, "REJECTION", 0.9, "Explicit rejection wording.")
    if _OFFER.search(text) and not _CONDITIONAL.search(text):
        return hit(_OFFER, "OFFER", 0.9, "Explicit offer wording.")
    if _WITHDRAWAL.search(text):
        return hit(_WITHDRAWAL, "WITHDRAWAL", 0.85, "Withdrawal confirmation wording.")
    if _ASSESSMENT_DONE.search(text):
        return hit(_ASSESSMENT_DONE, "ASSESSMENT_COMPLETED", 0.8, "Assessment receipt wording.")
    # A repeated invitation, final round or thank-you never identifies a round
    # from the application's previous history. Classify only explicit evidence.
    if _INTERVIEW.search(text) and re.search(r"\b(?:cancelled|canceled|cancellation)\b", text, re.I):
        return hit(_INTERVIEW, "INTERVIEW_CANCELLED", 0.85, "Interview cancellation; no completed round inferred.")
    if _INTERVIEW.search(text) and re.search(r"\b(?:reschedul\w*|new time|change of time)\b", text, re.I):
        return hit(_INTERVIEW, "INTERVIEW_RESCHEDULED", 0.85, "Interview time changed; not another round.")
    if _INTERVIEW_DONE.search(text):
        completed = "INTERVIEW_R2_COMPLETED" if _ROUND_2.search(text) else (
            "INTERVIEW_R1_COMPLETED" if _ROUND_1.search(text) else "INTERVIEW_UNKNOWN_COMPLETED"
        )
        return hit(_INTERVIEW_DONE, completed, 0.8, "Post-interview wording; round recorded only when explicit.")

    conditional = _CONDITIONAL.search(text)
    invite = _INVITE_VERB.search(text)
    if invite and not conditional:
        if _ASSESSMENT.search(text):
            return hit(_ASSESSMENT, "ASSESSMENT_INVITE", 0.85, "Assessment invitation.")
        if _INTERVIEW.search(text):
            if _ROUND_3.search(text):
                return hit(_ROUND_3, "ADDITIONAL_INTERVIEW", 0.85, "Explicit additional interview round.")
            if _ROUND_2.search(text):
                return hit(_ROUND_2, "INTERVIEW_R2_INVITE", 0.85, "Explicit second-round interview invitation.")
            if _ROUND_1.search(text):
                return hit(_ROUND_1, "INTERVIEW_R1_INVITE", 0.85, "Explicit first-round interview invitation.")
            if _SCREEN.search(text):
                return hit(_SCREEN, "RECRUITER_SCREEN_INVITE", 0.8, "Recruiter screen invitation.")
            return hit(_INTERVIEW, "INTERVIEW_UNKNOWN_INVITE", 0.8, "Interview invitation; round not stated.")
    if _RECEIVED.search(text):
        reason = "Application acknowledgement" + (" (mentions possible future steps; not an invitation)." if conditional else ".")
        return hit(_RECEIVED, "APPLICATION_RECEIVED", 0.85, reason)
    if conditional and (_INTERVIEW.search(text) or _ASSESSMENT.search(text)):
        return hit(_CONDITIONAL, "FOLLOW_UP", 0.6, "Conditional or future wording; not an invitation.")
    if _FOLLOW_UP.search(text):
        return hit(_FOLLOW_UP, "FOLLOW_UP", 0.7, "Status update wording.")
    if not _RECRUITING_HINT.search(text):
        return Classification("NOT_RECRUITING", 0.7, "RULES", None, "No recruiting wording.")
    if suggested_type in STAGE_FOR_EVENT or suggested_type == "FOLLOW_UP":
        return Classification(suggested_type, 0.4, "READER_SUGGESTION", None, "Suggested by the email reader; rules found no clear wording.")
    return Classification("UNKNOWN", 0.3, "RULES", None, "Recruiting-related, but no clear event wording.")


def rejection_stage(reached_stages: frozenset[str] | set[str]) -> str:
    """Latest verified stage before a rejection; exactly one category per application."""

    for stage, label in (("R3_PLUS", "AFTER_R3_PLUS"), ("R2", "AFTER_R2"), ("R1", "AFTER_R1"), ("RECRUITER_SCREEN", "AFTER_SCREEN"), ("OA", "AFTER_OA")):
        if stage in reached_stages:
            return label
    if "INTERVIEW_UNKNOWN" in reached_stages:
        return "UNKNOWN"
    return "PRE_SCREEN" if "APPLIED" in reached_stages else "UNKNOWN"
