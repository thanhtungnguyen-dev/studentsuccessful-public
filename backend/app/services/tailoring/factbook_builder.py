"""Build a FactBook from one owner's records and one owned resume version.

Sources, all scoped to ``owner``:

* profile name/contact, education, employment, projects, confirmed catalog skills,
  custom skills (``USER_CONFIRMED``);
* the selected resume version's parsed evidence (``SOURCE_RESUME``) — used for a
  section only when the profile has no structured records for that section, so
  the same experience is never presented twice.

Evidence from any other resume version, raw preference records, and the job are
never read.
"""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID

from sqlalchemy import select

from backend.app.models.portfolio import Project, ProjectCustomSkill, ProjectSkill, UserCustomSkill
from backend.app.models.profile import ApplicationProfile, EducationRecord, EmploymentRecord
from backend.app.models.resume import ResumeEvidenceItem, ResumeVersion, UserSkill
from backend.app.models.taxonomy import Skill
from backend.app.models.user import User
from backend.app.parsers.resume import ResumeParser
from backend.app.services.tailoring.factbook import (
    ContactFact,
    Fact,
    FactBook,
    FactGroup,
    SkillFact,
)

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DEGREES = {"BS": "B.S.", "BA": "B.A.", "MS": "M.S.", "PHD": "Ph.D.", "ASSOCIATES": "Associate"}
_BULLET_PREFIX = re.compile(r"^(?:[•*▪◦\-–—]+|\d+[.)])\s*")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_URL = re.compile(r"(?:https?://)?(?:www\.)?((?:linkedin\.com|github\.com)/[\w./-]+)", re.IGNORECASE)
_SKILL_LABEL = re.compile(r"^[A-Za-z /&]{2,40}:\s*")
MAX_FACT_CHARS = 300


def _month_year(value: date | None) -> str | None:
    return f"{_MONTHS[value.month - 1]} {value.year}" if value else None


def _short_url(url: str | None) -> str | None:
    if not url:
        return None
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")


def description_lines(text: str | None) -> list[str]:
    """Split user-entered descriptions into bullet facts without changing words."""

    if not text:
        return []
    lines = [_BULLET_PREFIX.sub("", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if len(line) >= 3]
    if len(lines) == 1 and len(lines[0]) > 160:
        lines = [part.strip() for part in _SENTENCE_SPLIT.split(lines[0]) if len(part.strip()) >= 3]
    return [line[:MAX_FACT_CHARS] for line in lines]


class FactBookBuilder:
    def __init__(self, session):
        self.session = session

    def catalog_terms(self) -> set[str]:
        return set(self.session.scalars(select(Skill.name).where(Skill.is_active.is_(True))))

    def build(self, owner: UUID, version: ResumeVersion) -> FactBook:
        session = self.session
        user = session.get(User, owner)
        profile = session.scalar(select(ApplicationProfile).where(ApplicationProfile.user_id == owner))
        evidence = list(
            session.scalars(
                select(ResumeEvidenceItem)
                .where(ResumeEvidenceItem.resume_version_id == version.id)
                .order_by(ResumeEvidenceItem.ordinal)
            )
        )
        resume_groups, resume_skills, header_lines = self._resume_groups(version, evidence)

        groups: list[FactGroup] = []
        education = self._education(owner)
        groups += education or [g for g in resume_groups if g.kind == "EDUCATION"]
        employment = self._employment(owner)
        groups += employment or [g for g in resume_groups if g.kind == "EXPERIENCE"]
        projects = self._projects(owner)
        groups += projects or [g for g in resume_groups if g.kind == "PROJECT"]

        name, name_id = self._name(profile, header_lines)
        return FactBook(
            name=name,
            name_fact_id=name_id,
            contacts=tuple(self._contacts(user, profile, header_lines)),
            groups=tuple(groups),
            skills=tuple(self._skills(owner) + resume_skills),
            source_resume_version_id=str(version.id),
        )

    # ------------------------------------------------------------ profile
    @staticmethod
    def _name(profile, header_lines) -> tuple[str, str]:
        if profile is not None:
            first = profile.preferred_name or profile.legal_first_name
            return f"{first} {profile.legal_last_name}".strip(), f"profile:{profile.id}:name"
        if header_lines:
            evidence_id, text = header_lines[0]
            return text[:100], f"evidence:{evidence_id}"
        return "Candidate", "profile:none:name"

    @staticmethod
    def _contacts(user, profile, header_lines) -> list[ContactFact]:
        contacts: list[ContactFact] = []
        if profile is not None:
            pid = profile.id
            if user is not None:
                contacts.append(ContactFact(f"user:{user.id}:email", "EMAIL", user.email, "USER_CONFIRMED"))
            if profile.phone_number:
                contacts.append(ContactFact(f"profile:{pid}:phone", "PHONE", profile.phone_number, "USER_CONFIRMED"))
            place = ", ".join(p for p in (profile.address_city, profile.address_state_province) if p)
            if place:
                contacts.append(ContactFact(f"profile:{pid}:location", "LOCATION", place, "USER_CONFIRMED"))
            for kind, url in (("LINKEDIN", profile.linkedin_url), ("GITHUB", profile.github_url), ("WEBSITE", profile.portfolio_url)):
                if url:
                    contacts.append(ContactFact(f"profile:{pid}:{kind.lower()}", kind, _short_url(url), "USER_CONFIRMED"))
            return contacts
        joined = [(eid, text) for eid, text in header_lines[1:]]
        for evidence_id, text in joined:
            for kind, pattern in (("EMAIL", _EMAIL), ("PHONE", _PHONE)):
                match = pattern.search(text)
                if match and not any(c.kind == kind for c in contacts):
                    contacts.append(ContactFact(f"evidence:{evidence_id}:{kind.lower()}", kind, match.group(0).strip(), "SOURCE_RESUME"))
            for match in _URL.finditer(text):
                kind = "LINKEDIN" if "linkedin" in match.group(1).casefold() else "GITHUB"
                if not any(c.kind == kind for c in contacts):
                    contacts.append(ContactFact(f"evidence:{evidence_id}:{kind.lower()}", kind, match.group(1), "SOURCE_RESUME"))
        if not any(c.kind == "EMAIL" for c in contacts) and user is not None:
            contacts.insert(0, ContactFact(f"user:{user.id}:email", "EMAIL", user.email, "USER_CONFIRMED"))
        return contacts

    def _education(self, owner) -> list[FactGroup]:
        rows = self.session.scalars(
            select(EducationRecord)
            .where(EducationRecord.user_id == owner)
            .order_by(EducationRecord.is_primary.desc(), EducationRecord.expected_grad_year.desc())
        )
        groups = []
        today = date.today()
        for row in rows:
            gid = f"education:{row.id}"
            degree = _DEGREES.get(row.degree_level)
            title = f"{degree} {row.major}" if degree else row.major
            grad = date(row.expected_grad_year, row.expected_grad_month, 1)
            dates = ("Expected " if grad > today else "") + _month_year(grad)
            bullets = []
            if row.minor:
                bullets.append(Fact(f"{gid}:minor", f"Minor: {row.minor}", "USER_CONFIRMED", gid))
            if row.gpa_include_on_apps and row.gpa_value is not None and row.gpa_scale is not None:
                bullets.append(
                    Fact(f"{gid}:gpa", f"GPA: {row.gpa_value.normalize():f}/{row.gpa_scale.normalize():f}", "USER_CONFIRMED", gid)
                )
            groups.append(
                FactGroup(gid, "EDUCATION", title, row.institution_name, None, dates, "USER_CONFIRMED", grad.isoformat(), tuple(bullets))
            )
        return groups

    def _employment(self, owner) -> list[FactGroup]:
        rows = self.session.scalars(select(EmploymentRecord).where(EmploymentRecord.user_id == owner))
        groups = []
        for row in rows:
            gid = f"employment:{row.id}"
            end = "Present" if row.currently_employed or row.end_date is None else _month_year(row.end_date)
            bullets = tuple(
                Fact(f"{gid}:{index}", line, "USER_CONFIRMED", gid)
                for index, line in enumerate(description_lines(row.description))
            )
            groups.append(
                FactGroup(
                    gid, "EXPERIENCE", row.job_title, row.employer_name, row.location,
                    f"{_month_year(row.start_date)} – {end}", "USER_CONFIRMED", row.start_date.isoformat(), bullets,
                )
            )
        return groups

    def _projects(self, owner) -> list[FactGroup]:
        rows = list(self.session.scalars(select(Project).where(Project.user_id == owner).order_by(Project.created_at)))
        groups = []
        for row in rows:
            gid = f"project:{row.id}"
            catalog = self.session.scalars(
                select(Skill.name).join(ProjectSkill, ProjectSkill.skill_id == Skill.id)
                .where(ProjectSkill.project_id == row.id).order_by(Skill.name)
            )
            custom = self.session.scalars(
                select(ProjectCustomSkill.value).where(ProjectCustomSkill.project_id == row.id).order_by(ProjectCustomSkill.value)
            )
            bullets = tuple(
                Fact(f"{gid}:{index}", line, "USER_CONFIRMED", gid)
                for index, line in enumerate(description_lines(row.description))
            )
            groups.append(
                FactGroup(
                    gid, "PROJECT", row.title, None, None, None, "USER_CONFIRMED",
                    row.created_at.isoformat() if row.created_at else "", bullets,
                    tuple(dict.fromkeys([*catalog, *custom])),
                )
            )
        return groups

    def _skills(self, owner) -> list[SkillFact]:
        confirmed = self.session.execute(
            select(UserSkill.id, Skill.name)
            .join(Skill, Skill.id == UserSkill.skill_id)
            .where(UserSkill.user_id == owner, UserSkill.confirmed_by_user.is_(True))
            .order_by(Skill.name)
        ).all()
        custom = self.session.execute(
            select(UserCustomSkill.id, UserCustomSkill.value)
            .where(UserCustomSkill.user_id == owner)
            .order_by(UserCustomSkill.value)
        ).all()
        return [SkillFact(f"user-skill:{sid}", name, "USER_CONFIRMED") for sid, name in confirmed] + [
            SkillFact(f"custom-skill:{sid}", value, "USER_CONFIRMED") for sid, value in custom
        ]

    # ------------------------------------------------------------ resume
    @staticmethod
    def _resume_groups(version: ResumeVersion, evidence: list[ResumeEvidenceItem]):
        """Recover entries/bullets from the selected version's own parsed lines."""

        raw_lines = [
            line.strip()
            for line in (version.raw_extracted_text or "").splitlines()
            if line.strip() and ResumeParser._heading_category(line.strip()) is None
        ]
        aligned = len(raw_lines) == len(evidence)
        kinds = {"EDUCATION": "EDUCATION", "EXPERIENCE": "EXPERIENCE", "PROJECTS": "PROJECT"}
        groups: list[FactGroup] = []
        skills: list[SkillFact] = []
        header_lines: list[tuple[UUID, str]] = []
        current: dict | None = None
        seen_skill: set[str] = set()

        def close():
            if current and current["bullets"]:
                groups.append(
                    FactGroup(
                        current["id"], current["kind"], current["title"], None, None,
                        current["meta"], "SOURCE_RESUME", f"{9999 - current['ordinal']:05d}",
                        tuple(current["bullets"]),
                    )
                )

        seen_section = False
        for index, item in enumerate(evidence):
            raw = raw_lines[index] if aligned else item.bullet_text
            # Without a reliable raw-line alignment, every line is a bullet of its section.
            is_bullet = bool(_BULLET_PREFIX.match(raw)) if aligned else True
            text = item.bullet_text[:MAX_FACT_CHARS]
            if item.category == "OTHER":
                if not seen_section:
                    header_lines.append((item.id, text))
                continue
            seen_section = True
            if item.category == "SKILLS":
                body = _SKILL_LABEL.sub("", text)
                for part in re.split(r"[,;|•]", body):
                    name = part.strip(" .")
                    if 1 <= len(name) <= 60 and name.casefold() not in seen_skill:
                        seen_skill.add(name.casefold())
                        skills.append(SkillFact(f"evidence:{item.id}:{len(skills)}", name, "SOURCE_RESUME"))
                continue
            kind = kinds.get(item.category)
            if kind is None:
                continue
            if current is not None and current["kind"] != kind:
                close()
                current = None
            if not is_bullet:
                if current is not None and not current["bullets"] and current["meta"] is None:
                    current["meta"] = text  # e.g. a dates/location line under the entry title
                    continue
                close()
                current = {"id": f"evidence:{item.id}", "kind": kind, "title": text, "meta": None, "bullets": [], "ordinal": item.ordinal}
                continue
            if current is None:
                current = {
                    "id": f"evidence-section:{version.id}:{item.ordinal}", "kind": kind,
                    "title": item.section_header or item.category.title(), "meta": None,
                    "bullets": [], "ordinal": item.ordinal,
                }
            current["bullets"].append(Fact(f"evidence:{item.id}", text, "SOURCE_RESUME", current["id"]))
        close()
        return groups, skills, header_lines
