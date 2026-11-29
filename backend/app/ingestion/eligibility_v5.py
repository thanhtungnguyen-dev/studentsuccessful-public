"""Positive undergraduate evidence on top of the frozen Canada/2027 v4 policy.

Generic internship titles or STUDENT labels do not establish undergraduate
eligibility. This version only accepts explicit undergraduate study/eligibility
facts; ambiguous qualification text remains private pending verification.
Migration f5c28d91a0e7 imports this module, so future changes need a new version.
"""

from __future__ import annotations

import re
from dataclasses import replace
from html.parser import HTMLParser

from backend.app.ingestion import eligibility_v4 as v4

POLICY_VERSION = "canada-undergrad-2027-v5"
EligibilityStatus = v4.EligibilityStatus
EligibilityDecision = v4.EligibilityDecision
NEEDS_VERIFICATION_REASONS = v4.NEEDS_VERIFICATION_REASONS | {"UNDERGRADUATE_UNVERIFIED"}

# Compatibility exports used by the existing local policy; implementation of
# these unchanged rules remains frozen in v4 rather than being duplicated here.
_FROZEN_EXPORTS = frozenset({
    "MINIMUM_TERM_YEAR", "HELPDESK_OR_UNRELATED_IT_RE", "EXTRA_CYBER_RE", "EXTRA_QA_RE",
    "GAMING_INDUSTRY_RE", "NEW_GRAD_TITLE_RE", "INTERN_COOP_TITLE_RE", "GRADUATE_ONLY_RE",
    "CLOSED_TEXT_RE", "NON_WORK_DATE_CLAUSE_RE", "normalize_locations", "extract_term", "extract_year_matches", "graduate_only",
})


def __getattr__(name):
    if name in _FROZEN_EXPORTS:
        return getattr(v4, name)
    raise AttributeError(name)


_DEGREE = re.compile(r"\b(?:undergrad(?:uate)?s?|bachelor(?:'s|s)?|baccalaur[eé]at)\b", re.I)
_STUDENT = re.compile(r"\bstudents?\b", re.I)
_ENROLLED = re.compile(
    r"\b(?:enrolled|enrolling|pursuing|studying|registered|working toward(?:s)?|"
    r"working on|completing|in pursuit of)\b", re.I,
)
_NOT_REQUIRED = re.compile(
    r"\b(?:not required|not necessary|need not|not need to|no need to|not enrolled|not pursuing)\b|"
    r"\b(?:not|never)\s+(?:be\s+)?(?:currently\s+)?(?:enrolled|pursuing|studying)\b",
    re.I,
)
_BENEFITS = re.compile(
    r"\b(?:benefits?|tuition|reimbursement|scholarships?|learning budget|course reimbursement)\b",
    re.I,
)
_OTHER_PEOPLE = re.compile(
    r"\b(?:mentor|mentoring|teach|teaching|tutor|tutoring|supervise|supervising|support|supporting|"
    r"serve|serving|train|training|interview|interviewing|help|helping|designed for|used by|software for)\b"
    r"[^.;\n]{0,80}\b(?:undergrad(?:uate)?s?|bachelor)", re.I,
)
_COMPLETED = re.compile(
    r"\b(?:already graduated|have graduated|have completed|has completed|completed (?:your |a |an )?|"
    r"hold(?:ing)? (?:a |an )?|earned (?:a |an )?|received (?:a |an )?)"
    r"[^.;\n]{0,35}\b(?:bachelor|undergrad(?:uate)?)", re.I,
)
_EXCLUDED = re.compile(
    r"\b(?:undergrad(?:uate)?s?|bachelor(?:'s|s)?)\b[^.;\n]{0,70}"
    r"\b(?:not eligible|not accepted|not considered|ineligible|excluded)\b|"
    r"\b(?:not for|not accepting|not considering|excluding|not an?)\b[^.;\n]{0,60}"
    r"\b(?:undergrad(?:uate)?s?|bachelor(?:'s|s)?)\b", re.I,
)
_TITLE_UNDERGRAD = re.compile(r"\bundergrad(?:uate)?s?\b", re.I)
_PAST_STATUS = re.compile(
    r"\b(?:former|past|previous)\s+undergrad(?:uate)?s?\b|"
    r"\b(?:were|was|used to be|previously)\s+(?:an?\s+)?undergrad(?:uate)?s?\b", re.I,
)
_EXPLICIT_UNDERGRAD_ELIGIBILITY = re.compile(
    r"\bundergrad(?:uate)?s?\b[^.;\n]{0,55}\b(?:eligible|welcome|encouraged to apply)\b|"
    r"\b(?:open to|seeking|hiring|accepting|eligible)\b[^.;\n]{0,55}\bundergrad(?:uate)?s?\b|"
    r"\b(?:current|currently an?)\s+undergrad(?:uate)?s?\b", re.I,
)
_GRAD_STUDY = re.compile(r"\b(?:master(?:'s|s)?|doctoral|graduate|ph[. ]?d)\b", re.I)
_PAST_DEGREE = re.compile(
    r"\b(?:after|since|having)\s+(?:already\s+)?"
    r"(?:completing|completed|earning|earned|obtaining|obtained)\b[^.;\n]{0,45}"
    r"\b(?:bachelor|undergrad(?:uate)?)\b", re.I,
)


class _VisibleEvidence(HTMLParser):
    """Bounded visible text, with qualification/list boundaries preserved."""

    BLOCKS = frozenset({"p", "div", "li", "ul", "ol", "br", "section", "tr", "h1", "h2", "h3", "h4"})
    VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.overflow = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n")
        if self.overflow or len(self.stack) >= 64:
            if tag not in self.VOID:
                self.overflow += 1
            return
        values = dict(attrs)
        style = re.sub(r"\s+", "", values.get("style") or "").casefold()
        hidden = (bool(self.stack and self.stack[-1][1])
                  or tag in {"script", "style", "template", "noscript"}
                  or "hidden" in values or (values.get("aria-hidden") or "").casefold() == "true"
                  or "display:none" in style or "visibility:hidden" in style)
        if tag not in self.VOID:
            self.stack.append((tag, hidden))

    def handle_endtag(self, tag):
        if self.overflow:
            if tag not in self.VOID:
                self.overflow -= 1
            return
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.overflow and not (self.stack and self.stack[-1][1]):
            self.parts.append(data)


def visible_evidence_text(value):
    if not isinstance(value, str):
        return value
    parser = _VisibleEvidence()
    parser.feed(value[:65536])
    parser.close()
    return "".join(parser.parts)


class _EvidenceRecord:
    """Keep the existing record contract while ignoring hidden markup facts."""

    def __init__(self, record):
        self.record = record

    def __getattr__(self, name):
        value = getattr(self.record, name)
        if name == "locations" and value is not None:
            return tuple(visible_evidence_text(item) for item in value) if not isinstance(value, str) else visible_evidence_text(value)
        if name in {"title", "role", "description", "evidence", "term_evidence", "duration"}:
            return visible_evidence_text(value)
        return value


def _normalize(text):
    # Normalize degree abbreviations before sentence splitting: dots in B.Sc.
    # must not separate the degree from its own student/enrollment statement.
    text = visible_evidence_text(text).replace("’", "'").replace("‐", "-")
    return re.sub(r"\bB[. ]*(?:Sc|Eng|S|A)\.?(?![A-Za-z])", "bachelor", text, flags=re.I)


def _texts(record):
    for name in ("description", "qualification_evidence"):
        value = getattr(record, name, None)
        if isinstance(value, str) and value.strip():
            yield value[:65536]
    metadata = getattr(record, "metadata", None)
    if metadata is not None:
        value = (metadata.get("graduation_eligibility") if isinstance(metadata, dict)
                 else getattr(metadata, "graduation_eligibility", None))
        if isinstance(value, str) and value.strip():
            yield value[:500]
    for requirement in getattr(record, "eligibility_requirements", ()) or ():
        kind = (requirement.get("requirement_type") if isinstance(requirement, dict)
                else getattr(requirement, "requirement_type", None))
        if str(kind).upper() not in {"EDUCATION", "STUDENT_STATUS", "STUDENT_STANDING", "STUDENT_ELIGIBILITY", "QUALIFICATIONS"}:
            continue
        for field in ("description", "value"):
            value = (requirement.get(field) if isinstance(requirement, dict)
                     else getattr(requirement, field, None))
            if isinstance(value, str) and value.strip():
                yield value[:2000]


def positive_undergraduate_evidence(record) -> bool:
    """Require explicit study/eligibility facts; never infer from title INTERN."""
    title = _normalize(getattr(record, "title", None) or "")
    texts = [title, *(_normalize(text) for text in _texts(record))]
    if any(_EXCLUDED.search(re.sub(r"\s+", " ", text)) for text in texts):
        return False
    if (_TITLE_UNDERGRAD.search(title) and not _BENEFITS.search(title)
            and not _PAST_STATUS.search(title)):
        return True
    for text in texts:
        for clause in re.split(r"[.;\n\r]+", text):
            if _BENEFITS.search(clause) or _NOT_REQUIRED.search(clause) or _PAST_STATUS.search(clause):
                continue
            for degree in _DEGREE.finditer(clause):
                prefix = clause[:degree.end()]
                if _PAST_DEGREE.search(prefix):
                    continue
                if re.match(r"\s+(?:courses?|coursework|classes|training)\b", clause[degree.end():], re.I):
                    continue
                # Enrollment elsewhere cannot turn students being mentored or
                # served by this role into the candidate's own qualification.
                if any(degree.start() < mention.end() <= degree.end()
                       for mention in _OTHER_PEOPLE.finditer(clause)):
                    continue
                if _EXPLICIT_UNDERGRAD_ELIGIBILITY.search(clause):
                    return True
                nearby_start = max(0, degree.start() - 150)
                nearby = clause[nearby_start:degree.end() + 150]
                enrolled = _ENROLLED.search(nearby)
                if _OTHER_PEOPLE.search(clause) and enrolled is None:
                    continue
                if _COMPLETED.search(clause) and enrolled is None:
                    continue
                alternatives = bool(v4._DEGREE_ALTERNATIVES_RE.search(clause))
                # Enrollment must refer to this degree, not a current Master's
                # followed by a historical Bachelor's elsewhere in the sentence.
                for enrollment in _ENROLLED.finditer(nearby):
                    position = nearby_start + enrollment.start()
                    between = clause[min(position, degree.start()):max(position, degree.end())]
                    if not _GRAD_STUDY.search(between) or alternatives:
                        return True
                for student in _STUDENT.finditer(nearby):
                    position = nearby_start + student.start()
                    between = clause[min(position, degree.start()):max(position, degree.end())]
                    if _GRAD_STUDY.search(between) and not alternatives:
                        continue
                    # "Master's students have a bachelor's degree" is not
                    # undergraduate enrollment; look behind the student label.
                    if position < degree.start() and _GRAD_STUDY.search(
                        clause[max(0, position - 35):position]
                    ) and not alternatives:
                        continue
                    return True
    return False


def evaluate(record) -> EligibilityDecision:
    decision = replace(v4.evaluate(_EvidenceRecord(record)), policy_version=POLICY_VERSION)
    if decision.eligible and not positive_undergraduate_evidence(record):
        return replace(decision, status=EligibilityStatus.NEEDS_VERIFICATION,
                       reason="UNDERGRADUATE_UNVERIFIED")
    return decision


def status_for_reason(reason: str) -> str:
    if reason in NEEDS_VERIFICATION_REASONS:
        return EligibilityStatus.NEEDS_VERIFICATION
    return v4.status_for_reason(reason)


def publication_status(*, scope_eligible: bool | None, scope_reason: str | None,
                       scope_policy_version: str | None, lifecycle: str) -> str:
    if lifecycle == "CLOSED":
        return EligibilityStatus.CLOSED
    if scope_policy_version != POLICY_VERSION or scope_eligible is None:
        return EligibilityStatus.NEEDS_VERIFICATION
    if scope_eligible:
        return (EligibilityStatus.VERIFIED_ELIGIBLE_OPEN if lifecycle == "ACTIVE"
                else EligibilityStatus.SOURCE_UNAVAILABLE)
    if scope_reason == "accepted":
        return EligibilityStatus.NEEDS_VERIFICATION
    return status_for_reason(scope_reason or "REVERIFY_REQUIRED")
