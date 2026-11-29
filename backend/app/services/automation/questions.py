"""Question fingerprints, field kinds and risk levels.

Risk levels:

* ``LOW``       — standard identity/contact/education fields filled from profile facts.
* ``REVIEW``    — needs an answer the user wrote or approved (open-ended, salary,
  start date, legal attestations, anything unrecognized).
* ``SENSITIVE`` — immigration/sponsorship, citizenship, clearance, demographic,
  disability, veteran, criminal history, government ID, date of birth.  Never
  inferred from a resume or profile; only an explicit answer the user saved for
  that exact question, approved for reuse, may fill it.

Classification errs toward the higher risk: a question matching any sensitive
pattern is SENSITIVE even if it also looks like a standard field.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Literal

Risk = Literal["LOW", "REVIEW", "SENSITIVE"]
FieldType = Literal["text", "email", "tel", "url", "textarea", "select", "radio", "checkbox", "file", "date", "number"]


@dataclass(frozen=True)
class DetectedField:
    """One form control as the worker saw it.  All strings are untrusted page text."""

    field_id: str
    label: str
    type: FieldType
    required: bool = False
    name: str | None = None
    options: tuple[str, ...] = field(default_factory=tuple)


_SENSITIVE: list[tuple[str, re.Pattern[str]]] = [
    ("SPONSORSHIP", re.compile(r"sponsor|visa|h-?1b|\bopt\b|\bcpt\b|immigration")),
    ("WORK_AUTHORIZATION", re.compile(r"authori[sz]ed to work|work authori[sz]ation|eligible to work|legally (?:able|permitted|eligible)|right to work")),
    ("CITIZENSHIP", re.compile(r"citizen|nationality|permanent resident|green card")),
    ("SECURITY_CLEARANCE", re.compile(r"clearance")),
    ("DISABILITY", re.compile(r"disabilit|accommodation")),
    ("VETERAN", re.compile(r"veteran|military|armed forces")),
    ("GENDER", re.compile(r"\bgender\b|\bsex\b|pronoun|transgender")),
    ("RACE_ETHNICITY", re.compile(r"\brace\b|ethnic|hispanic|latin[oax]|indigenous|aboriginal|first nations")),
    ("SEXUAL_ORIENTATION", re.compile(r"sexual orientation|lgbt")),
    ("AGE", re.compile(r"date of birth|birth ?date|\bage\b|over (?:the age of )?1[89]")),
    ("CRIMINAL_HISTORY", re.compile(r"criminal|convicted|felony|background check")),
    ("GOVERNMENT_ID", re.compile(r"social security|\bssn\b|\bsin\b|social insurance|passport|driver'?s licen")),
]
_REVIEW: list[tuple[str, re.Pattern[str]]] = [
    ("LEGAL_ATTESTATION", re.compile(r"i certify|i agree|i acknowledge|i consent|i confirm|i understand|attest|privacy (?:policy|notice)|terms|accurate and complete")),
    ("SALARY", re.compile(r"salary|compensation|pay expectation|desired pay|hourly rate")),
    ("START_DATE", re.compile(r"start date|available to start|availability|when can you start|notice period")),
    ("RELOCATION", re.compile(r"relocat|commute|on-?site|in office|hybrid")),
    ("HOW_HEARD", re.compile(r"how did you (?:hear|find)|referr")),
]
_LOW: list[tuple[str, re.Pattern[str]]] = [
    ("FIRST_NAME", re.compile(r"^(?:legal )?first name|^given name")),
    ("LAST_NAME", re.compile(r"^(?:legal )?last name|^family name|^surname")),
    ("PREFERRED_NAME", re.compile(r"^preferred (?:first )?name")),
    ("FULL_NAME", re.compile(r"^(?:full |legal )?name$")),
    ("EMAIL", re.compile(r"e-?mail")),
    ("PHONE", re.compile(r"phone|mobile")),
    ("LINKEDIN", re.compile(r"linkedin")),
    ("GITHUB", re.compile(r"github")),
    ("WEBSITE", re.compile(r"website|portfolio|personal (?:site|url)")),
    ("LOCATION", re.compile(r"^(?:current )?(?:location|city)\b")),
    ("RESUME", re.compile(r"resume|r[ée]sum[ée]|\bcv\b")),
    ("COVER_LETTER", re.compile(r"cover letter")),
    ("SCHOOL", re.compile(r"school|university|college|institution")),
    ("DEGREE", re.compile(r"^degree")),
    ("DISCIPLINE", re.compile(r"major|discipline|field of study|program of study")),
    ("GRADUATION_DATE", re.compile(r"graduat")),
]


def normalize_question(text: str) -> str:
    text = text.casefold()
    text = re.sub(r"\((?:required|optional)\)|\*", " ", text)
    text = re.sub(r"[^\w\s'/-]", " ", text)
    return " ".join(text.split())


def fingerprint(text: str) -> str:
    """Readable, bounded key for ``application_answers.normalized_question_key``."""

    normalized = normalize_question(text)
    if len(normalized) <= 100:
        return normalized
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    return f"{normalized[:87]}#{digest}"


@dataclass(frozen=True)
class Classification:
    kind: str
    risk: Risk


def classify(question: DetectedField) -> Classification:
    text = normalize_question(" ".join(part for part in (question.label, question.name or "") if part))
    for kind, pattern in _SENSITIVE:
        if pattern.search(text):
            return Classification(kind, "SENSITIVE")
    for kind, pattern in _REVIEW:
        if pattern.search(text):
            return Classification(kind, "REVIEW")
    if question.type == "file":
        if re.search(r"cover letter", text):
            return Classification("COVER_LETTER", "LOW")
        return Classification("RESUME", "LOW") if re.search(r"resume|r[ée]sum[ée]|\bcv\b|attach", text) else Classification("OTHER_FILE", "REVIEW")
    if question.type == "textarea":
        return Classification("OPEN_ENDED", "REVIEW")
    label = normalize_question(question.label)
    for kind, pattern in _LOW:
        if pattern.search(label):
            return Classification(kind, "LOW")
    return Classification("OTHER", "REVIEW")
