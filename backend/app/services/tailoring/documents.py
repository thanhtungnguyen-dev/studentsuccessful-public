"""Typed model proposals and the validated, renderable resume document."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TEMPLATE_ID = "swe-one-page-v1"
SectionKind = Literal["EDUCATION", "EXPERIENCE", "PROJECTS", "SKILLS"]
SECTION_HEADINGS: dict[str, str] = {
    # Every heading is an exact entry in the StudentSuccessful parser vocabulary,
    # so the exported file round-trips into the same evidence categories.
    "EDUCATION": "EDUCATION",
    "EXPERIENCE": "EXPERIENCE",
    "PROJECTS": "PROJECTS",
    "SKILLS": "TECHNICAL SKILLS",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- proposals
class ProposedBullet(_Strict):
    text: str = Field(min_length=1, max_length=400)
    fact_ids: list[str] = Field(min_length=1, max_length=6)


class ProposedGroup(_Strict):
    group_id: str = Field(min_length=1, max_length=200)
    bullets: list[ProposedBullet] = Field(default_factory=list, max_length=8)


class TailorProposal(_Strict):
    """What a provider may suggest: selection, order and wording only."""

    experience: list[ProposedGroup] = Field(default_factory=list, max_length=12)
    projects: list[ProposedGroup] = Field(default_factory=list, max_length=12)
    skill_ids: list[str] = Field(default_factory=list, max_length=60)


# ---------------------------------------------------------------- document
class DocumentBullet(_Strict):
    text: str
    fact_ids: list[str]
    origin: Literal["VERBATIM", "REWORDED", "FALLBACK_VERBATIM"]
    relevance: int = 0


class DocumentEntry(_Strict):
    group_id: str
    title: str
    organization: str | None = None
    location: str | None = None
    dates: str | None = None
    technologies: list[str] = Field(default_factory=list)
    bullets: list[DocumentBullet] = Field(default_factory=list)


class DocumentSkill(_Strict):
    name: str
    fact_id: str


class DocumentSection(_Strict):
    kind: SectionKind
    heading: str
    entries: list[DocumentEntry] = Field(default_factory=list)
    skills: list[DocumentSkill] = Field(default_factory=list)


class DocumentContact(_Strict):
    kind: str
    text: str
    fact_id: str


class ResumeDocument(_Strict):
    template: str = TEMPLATE_ID
    name: str
    name_fact_id: str
    contacts: list[DocumentContact] = Field(default_factory=list)
    sections: list[DocumentSection] = Field(default_factory=list)

    def bullets(self) -> list[tuple[str, DocumentBullet]]:
        return [
            (entry.group_id, bullet)
            for section in self.sections
            for entry in section.entries
            for bullet in entry.bullets
        ]

    def cited_fact_ids(self) -> set[str]:
        ids = {self.name_fact_id, *(contact.fact_id for contact in self.contacts)}
        for section in self.sections:
            ids.update(skill.fact_id for skill in section.skills)
            for entry in section.entries:
                ids.add(entry.group_id)
                for bullet in entry.bullets:
                    ids.update(bullet.fact_ids)
        return ids

    def visible_lines(self) -> list[str]:
        """The logical text lines a parser should recover, in reading order."""

        lines = [self.name]
        if self.contacts:
            lines.append(" | ".join(contact.text for contact in self.contacts))
        for section in self.sections:
            lines.append(section.heading)
            for entry in section.entries:
                lines.append(entry_title_line(entry))
                meta = entry_meta_line(entry)
                if meta:
                    lines.append(meta)
                lines.extend(bullet.text for bullet in shown_bullets(entry))
            lines.extend(skill_lines(section.skills))
        return lines


# Jake Ryan style: technologies sit on the entry's title line, skills are grouped by kind.
_TECH_BULLET = re.compile(r"^\s*(?:technologies|tech stack|tools|stack)\s*(?:used)?\s*:\s*(.+?)\.?\s*$", re.IGNORECASE)
_SKILL_GROUPS: tuple[tuple[str, frozenset[str]], ...] = (
    ("Languages", frozenset({"python", "java", "c", "c++", "c#", "javascript", "typescript", "go", "rust", "kotlin",
                             "swift", "sql", "r", "matlab", "bash", "html", "css", "html/css", "scala", "ruby", "php",
                             "assembly", "arm assembly", "dart"})),
    ("Frameworks", frozenset({"react", "next.js", "node.js", "express", "fastapi", "flask", "django", "spring",
                              "spring boot", "angular", "vue", "vue.js", "svelte", "tailwind css", "tailwind", ".net",
                              "react native", "flutter", "junit", "pytest", "jest", "vitest"})),
    ("Developer Tools", frozenset({"git", "github", "github actions", "docker", "kubernetes", "aws", "gcp", "azure",
                                   "linux", "vs code", "postgresql", "mysql", "mongodb", "redis", "sqlite", "vercel",
                                   "render", "neon", "ci/cd", "jira", "figma", "terraform", "playwright", "postman"})),
    ("Libraries", frozenset({"sqlalchemy", "alembic", "pandas", "numpy", "scikit-learn", "pytorch", "tensorflow",
                             "matplotlib", "pydantic", "opencv", "keras", "langchain", "three.js", "d3.js"})),
)


def _split_list(text: str) -> list[str]:
    return [part.strip() for part in re.split(r",|;|\band\b", text) if part.strip()]


def entry_technologies(entry: DocumentEntry) -> list[str]:
    """Technologies for the title line: the entry's own list plus a 'Technologies: ...' bullet."""
    techs = list(entry.technologies)
    for bullet in entry.bullets:
        match = _TECH_BULLET.match(bullet.text)
        if match:
            techs.extend(tech for tech in _split_list(match.group(1)) if tech not in techs)
    return techs


def shown_bullets(entry: DocumentEntry) -> list[DocumentBullet]:
    return [bullet for bullet in entry.bullets if not _TECH_BULLET.match(bullet.text)]


def skill_lines(skills: list[DocumentSkill]) -> list[str]:
    groups: dict[str, list[str]] = {name: [] for name, _ in _SKILL_GROUPS}
    other: list[str] = []
    for skill in skills:
        key = skill.name.casefold().strip()
        target = next((name for name, members in _SKILL_GROUPS if key in members), None)
        (groups[target] if target else other).append(skill.name)
    lines = [f"{name}: {', '.join(values)}" for name, values in groups.items() if values]
    if other:
        lines.append(f"{'Other' if lines else 'Skills'}: {', '.join(other)}")
    return lines


def entry_title_line(entry: DocumentEntry) -> str:
    title = f"{entry.title} — {entry.organization}" if entry.organization else entry.title
    techs = entry_technologies(entry)
    return f"{title} | {', '.join(techs)}" if techs else title


def entry_meta_line(entry: DocumentEntry) -> str:
    return " | ".join(part for part in (entry.location, entry.dates) if part)
