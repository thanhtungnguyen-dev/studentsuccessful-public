"""The FactBook: every candidate-owned statement a tailored resume may present.

A FactBook is a frozen, hashable snapshot.  Facts carry a stable identifier and a
trust level so that generated resume text can always cite where it came from:

* ``USER_CONFIRMED`` — entered or confirmed by the user in their profile.
* ``SOURCE_RESUME``  — verbatim text from the user's own selected resume version
  (parser-derived structure, user-authored words).  It is presented only as the
  user wrote it and is never upgraded to a confirmed fact.

Nothing in this module reads a job description; job text can never create a fact.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Literal

Trust = Literal["USER_CONFIRMED", "SOURCE_RESUME"]
GroupKind = Literal["EDUCATION", "EXPERIENCE", "PROJECT"]

_WORD = re.compile(r"[a-z0-9][a-z0-9+#./-]*")


def normalize_term(value: str) -> str:
    return " ".join(value.casefold().split())


def term_pattern(term: str) -> re.Pattern[str]:
    """Word-boundary match for skill terms such as ``C++``, ``C#`` or ``Node.js``."""

    escaped = re.escape(normalize_term(term))
    return re.compile(rf"(?<![a-z0-9+#]){escaped}(?![a-z0-9+#])")


def contains_term(text: str, term: str) -> bool:
    return bool(term_pattern(term).search(normalize_term(text)))


def content_tokens(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    trust: Trust
    group_id: str | None = None


@dataclass(frozen=True)
class FactGroup:
    """A structured entry (employment, project, education) with fixed identity fields.

    Title, organization, location and dates are rendered from these fields only;
    a model can never rewrite them.
    """

    id: str
    kind: GroupKind
    title: str
    organization: str | None
    location: str | None
    dates: str | None
    trust: Trust
    sort_key: str = ""
    bullets: tuple[Fact, ...] = ()
    technologies: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkillFact:
    id: str
    name: str
    trust: Trust


@dataclass(frozen=True)
class ContactFact:
    id: str
    kind: Literal["EMAIL", "PHONE", "LOCATION", "LINKEDIN", "GITHUB", "WEBSITE"]
    text: str
    trust: Trust


@dataclass(frozen=True)
class FactBook:
    name: str
    name_fact_id: str
    contacts: tuple[ContactFact, ...]
    groups: tuple[FactGroup, ...]
    skills: tuple[SkillFact, ...]
    source_resume_version_id: str | None = None
    excluded: tuple[str, ...] = field(default_factory=tuple)

    def group(self, group_id: str) -> FactGroup | None:
        return next((group for group in self.groups if group.id == group_id), None)

    def facts_by_id(self) -> dict[str, Fact]:
        return {fact.id: fact for group in self.groups for fact in group.bullets}

    def skill_by_id(self) -> dict[str, SkillFact]:
        return {skill.id: skill for skill in self.skills}

    def all_fact_ids(self) -> set[str]:
        ids = {self.name_fact_id}
        ids.update(contact.id for contact in self.contacts)
        ids.update(group.id for group in self.groups)
        ids.update(self.facts_by_id())
        ids.update(skill.id for skill in self.skills)
        return ids

    def as_json(self) -> dict:
        return asdict(self)

    def sha256(self) -> str:
        canonical = json.dumps(self.as_json(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class JobRequirement:
    name: str
    importance: str  # REQUIRED | PREFERRED | other source vocabulary
    description: str | None = None

    @property
    def weight(self) -> int:
        return 2 if self.importance == "REQUIRED" else 1


@dataclass(frozen=True)
class JobSnapshot:
    """Frozen job inputs.  ``description`` is untrusted data, never instructions."""

    job_id: str
    title: str
    company_name: str
    skill_requirements: tuple[JobRequirement, ...]
    education_requirements: tuple[str, ...] = ()
    eligibility_requirements: tuple[str, ...] = ()
    description: str | None = None
    locations: tuple[str, ...] = ()
    employment_type: str | None = None
    work_mode: str | None = None
    application_url: str | None = None
    hours_type: str = "UNSPECIFIED"
    full_description_sha256: str | None = None
    schema_version: int = 3

    def as_json(self) -> dict:
        return asdict(self)

    def sha256(self) -> str:
        canonical = json.dumps(self.as_json(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
