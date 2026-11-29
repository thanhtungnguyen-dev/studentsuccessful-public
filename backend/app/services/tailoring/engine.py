"""Bounded, evidence-only improvement loop (maximum three revisions).

Revision 1 is the guarded provider proposal.  Later revisions may only
*surface already-supported evidence* that the ATS proxy found missing
(``AVAILABLE_NOT_SHOWN``) and re-fit the page.  The loop stops when:

* ``MAX_REVISIONS`` is reached;
* nothing supported remains to surface (``NO_SUPPORTED_GAPS``);
* the next candidate does not improve coverage without hurting parseability
  (``NO_FURTHER_VALIDATED_IMPROVEMENT``) — that candidate is discarded; or
* a parse blocker cannot be fixed by surfacing evidence (``HARD_BLOCKER``).

No step adds a term from the job description.  Keyword stuffing is impossible
because only cited, pre-existing facts are ever placed in the document.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.app.services.tailoring import ats_check
from backend.app.services.tailoring.documents import (
    SECTION_HEADINGS,
    DocumentBullet,
    DocumentContact,
    DocumentEntry,
    DocumentSection,
    DocumentSkill,
    ResumeDocument,
    TailorProposal,
)
from backend.app.services.tailoring.factbook import FactBook, FactGroup, JobSnapshot
from backend.app.services.tailoring.guard import GuardDecision, TruthGuard
from backend.app.services.tailoring.providers import (
    EXPERIENCE_BULLETS,
    PROJECT_BULLETS,
    DeterministicProvider,
    ProviderUnavailable,
    TailorProvider,
    relevance,
)
from backend.app.services.tailoring.render_docx import render_docx
from backend.app.services.tailoring.render_pdf import layout, render_pdf

MAX_REVISIONS = 3
MAX_SKILLS = 30


@dataclass
class RevisionResult:
    number: int
    document: ResumeDocument
    report: dict
    pdf: bytes
    docx: bytes
    decisions: list[GuardDecision]
    changes: list[dict]
    trims: list[str]
    surfaced_fact_ids: list[str]

    @property
    def ready(self) -> bool:
        return ats_check.is_ready(self.report)

    def score_tuple(self) -> tuple[int, int]:
        return (self.report["parseability"]["score"], self.report["coverage"]["score"] or 0)


@dataclass
class EngineResult:
    revisions: list[RevisionResult]
    stop_reason: str
    provider_name: str
    provider_model: str | None
    provider_fallback_reason: str | None = None
    known_terms: list[str] = field(default_factory=list)

    @property
    def final(self) -> RevisionResult:
        return self.revisions[-1]


def _date_sort_key(group: FactGroup) -> str:
    return group.sort_key


class _Builder:
    def __init__(self, factbook: FactBook, job: JobSnapshot, max_pages: int):
        self.factbook = factbook
        self.job = job
        self.max_pages = max_pages

    def build(
        self,
        accepted: dict[str, list[DocumentBullet]],
        skill_ids: list[str],
        project_order: list[str],
        forced_fact_ids: set[str],
        forced_skill_ids: set[str],
    ) -> tuple[ResumeDocument, list[str]]:
        facts = self.factbook.facts_by_id()
        entries: dict[str, DocumentEntry] = {}
        for group in self.factbook.groups:
            bullets = list(accepted.get(group.id, []))
            if group.kind != "EDUCATION" and not bullets:
                limit = EXPERIENCE_BULLETS if group.kind == "EXPERIENCE" else PROJECT_BULLETS
                ranked = sorted(group.bullets, key=lambda fact: relevance(fact.text, self.job), reverse=True)
                bullets = [DocumentBullet(text=fact.text, fact_ids=[fact.id], origin="VERBATIM") for fact in ranked[:limit]]
            present = {fact_id for bullet in bullets for fact_id in bullet.fact_ids}
            for fact_id in sorted(forced_fact_ids):
                fact = facts.get(fact_id)
                if fact is not None and fact.group_id == group.id and fact_id not in present:
                    bullets.insert(0, DocumentBullet(text=fact.text, fact_ids=[fact.id], origin="VERBATIM"))
            for bullet in bullets:
                bullet.relevance = relevance(bullet.text, self.job) + (100 if set(bullet.fact_ids) & forced_fact_ids else 0)
            entries[group.id] = DocumentEntry(
                group_id=group.id,
                title=group.title,
                organization=group.organization,
                location=group.location,
                dates=group.dates,
                technologies=list(group.technologies),
                bullets=bullets if group.kind != "EDUCATION" else [
                    DocumentBullet(text=fact.text, fact_ids=[fact.id], origin="VERBATIM") for fact in group.bullets
                ],
            )

        education = [entries[g.id] for g in self.factbook.groups if g.kind == "EDUCATION"]
        experience_groups = sorted(
            (g for g in self.factbook.groups if g.kind == "EXPERIENCE"), key=_date_sort_key, reverse=True
        )
        experience = [entries[g.id] for g in experience_groups]
        project_ids = [gid for gid in project_order if gid in entries] + [
            g.id for g in self.factbook.groups if g.kind == "PROJECT" and g.id not in project_order
        ]
        projects = [entries[gid] for gid in dict.fromkeys(project_ids) if self.factbook.group(gid).kind == "PROJECT"]

        skills_by_id = self.factbook.skill_by_id()
        ordered_skill_ids = list(forced_skill_ids & set(skills_by_id))
        ordered_skill_ids.sort()
        ordered_skill_ids += [sid for sid in skill_ids if sid not in ordered_skill_ids]
        ordered_skill_ids += [s.id for s in self.factbook.skills if s.id not in ordered_skill_ids]
        seen_names: set[str] = set()
        skills: list[DocumentSkill] = []
        for sid in ordered_skill_ids:
            skill = skills_by_id[sid]
            key = skill.name.casefold()
            if key in seen_names:
                continue
            seen_names.add(key)
            skills.append(DocumentSkill(name=skill.name, fact_id=skill.id))
        skills = skills[:MAX_SKILLS]

        def sections():
            out = []
            for kind, items in (("EDUCATION", education), ("EXPERIENCE", experience), ("PROJECTS", projects)):
                if items:
                    out.append(DocumentSection(kind=kind, heading=SECTION_HEADINGS[kind], entries=items))
            if skills:
                out.append(DocumentSection(kind="SKILLS", heading=SECTION_HEADINGS["SKILLS"], skills=skills))
            return out

        document = ResumeDocument(
            name=self.factbook.name,
            name_fact_id=self.factbook.name_fact_id,
            contacts=[
                DocumentContact(kind=contact.kind, text=contact.text, fact_id=contact.id)
                for contact in self.factbook.contacts
            ],
            sections=sections(),
        )
        trims = self._fit(document, forced_fact_ids, skills)
        return document, trims

    def _fit(self, document: ResumeDocument, forced: set[str], skills: list[DocumentSkill]) -> list[str]:
        """Deterministically trim lowest-relevance content until the page limit holds."""

        trims: list[str] = []
        for _ in range(200):
            if layout(document).page_count <= self.max_pages:
                return trims
            candidates = []
            for section in document.sections:
                for entry in section.entries:
                    if section.kind == "EDUCATION" or len(entry.bullets) <= 1:
                        continue
                    for index, bullet in enumerate(entry.bullets):
                        candidates.append((bullet.relevance, -index, section.kind == "PROJECTS", entry, bullet))
            if candidates:
                candidates.sort(key=lambda item: (item[0], item[2] is False, item[1]))
                _, _, _, entry, bullet = candidates[0]
                entry.bullets.remove(bullet)
                trims.append(f"BULLET:{bullet.fact_ids[0]}")
                continue
            projects = next((s for s in document.sections if s.kind == "PROJECTS"), None)
            if projects and len(projects.entries) > 1:
                removed = projects.entries.pop()
                trims.append(f"PROJECT:{removed.group_id}")
                continue
            skill_section = next((s for s in document.sections if s.kind == "SKILLS"), None)
            if skill_section and len(skill_section.skills) > 12:
                removed_skill = skill_section.skills.pop()
                trims.append(f"SKILL:{removed_skill.fact_id}")
                continue
            break
        return trims


def _changes(
    document: ResumeDocument,
    factbook: FactBook,
    decisions: list[GuardDecision],
    previous: ResumeDocument | None,
    trims: list[str],
    surfaced: list[str],
) -> list[dict]:
    facts = factbook.facts_by_id()
    changes: list[dict] = []
    for group_id, bullet in document.bullets():
        if bullet.origin == "REWORDED":
            changes.append(
                {
                    "kind": "REWORDED",
                    "group_id": group_id,
                    "text": bullet.text,
                    "before": [facts[f].text for f in bullet.fact_ids if f in facts],
                    "fact_ids": bullet.fact_ids,
                }
            )
    for decision in decisions:
        if decision.violations:
            changes.append(
                {
                    "kind": "REWRITE_REJECTED" if decision.accepted_text else "PROPOSAL_REJECTED",
                    "group_id": decision.group_id,
                    "text": decision.accepted_text,
                    "before": [decision.proposed_text],
                    "fact_ids": decision.fact_ids,
                    "violations": decision.violations,
                }
            )
    shown = {fact_id for _, bullet in document.bullets() for fact_id in bullet.fact_ids}
    omitted = [fact_id for fact_id in facts if fact_id not in shown]
    if omitted:
        changes.append({"kind": "OMITTED", "count": len(omitted), "fact_ids": omitted[:50]})
    if previous is not None:
        before = {fact_id for _, bullet in previous.bullets() for fact_id in bullet.fact_ids}
        for fact_id in sorted(shown - before):
            changes.append({"kind": "SURFACED", "text": facts[fact_id].text, "fact_ids": [fact_id]})
        for fact_id in sorted(before - shown):
            changes.append({"kind": "REMOVED", "text": facts[fact_id].text, "fact_ids": [fact_id]})
    for skill_id in surfaced:
        if skill_id in factbook.skill_by_id():
            changes.append({"kind": "SKILL_PROMOTED", "fact_ids": [skill_id]})
    for trim in trims:
        changes.append({"kind": "TRIMMED_FOR_PAGE_LIMIT", "detail": trim})
    return changes


def known_terms(factbook: FactBook, job: JobSnapshot, catalog_terms: set[str]) -> set[str]:
    terms = set(catalog_terms)
    terms.update(requirement.name for requirement in job.skill_requirements)
    terms.update(skill.name for skill in factbook.skills)
    for group in factbook.groups:
        terms.update(group.technologies)
    return {term for term in terms if len(term.strip()) >= 1}


def run(
    factbook: FactBook,
    job: JobSnapshot,
    provider: TailorProvider | None = None,
    *,
    catalog_terms: set[str] | None = None,
    max_pages: int = 1,
    max_revisions: int = MAX_REVISIONS,
) -> EngineResult:
    max_revisions = max(1, min(max_revisions, MAX_REVISIONS))
    provider = provider or DeterministicProvider()
    fallback_reason = None
    try:
        proposal = provider.propose(factbook, job)
        provider_name, provider_model = provider.name, provider.model
    except ProviderUnavailable as error:
        fallback_reason = f"{provider.name}: {error}"
        deterministic = DeterministicProvider()
        proposal = deterministic.propose(factbook, job)
        provider_name, provider_model = deterministic.name, None
    if not isinstance(proposal, TailorProposal):
        raise TypeError("Provider must return a TailorProposal")

    terms = known_terms(factbook, job, catalog_terms or set())
    guard = TruthGuard(factbook, terms)
    accepted, skill_ids, decisions = guard.apply(proposal)
    project_order = [group.group_id for group in proposal.projects]
    builder = _Builder(factbook, job, max_pages)

    revisions: list[RevisionResult] = []
    forced_facts: set[str] = set()
    forced_skills: set[str] = set()
    stop_reason = "MAX_REVISIONS"
    for number in range(1, max_revisions + 1):
        document, trims = builder.build(
            {gid: [b.model_copy() for b in bullets] for gid, bullets in accepted.items()},
            skill_ids,
            project_order,
            forced_facts,
            forced_skills,
        )
        pdf, placed = render_pdf(document, title=f"{factbook.name} - {job.title}")
        docx = render_docx(document)
        report = ats_check.full_report(
            document, factbook, job, pdf, docx, max_pages=max_pages, substitutions=placed.substitutions
        )
        previous = revisions[-1] if revisions else None
        candidate = RevisionResult(
            number=number,
            document=document,
            report=report,
            pdf=pdf,
            docx=docx,
            decisions=decisions if number == 1 else [],
            changes=_changes(
                document, factbook, decisions if number == 1 else [],
                previous.document if previous else None, trims, sorted(forced_skills),
            ),
            trims=trims,
            surfaced_fact_ids=sorted(forced_facts | forced_skills),
        )
        if previous is not None:
            parse_now, coverage_now = candidate.score_tuple()
            parse_before, coverage_before = previous.score_tuple()
            if coverage_now <= coverage_before or parse_now < min(parse_before, ats_check.READY_PARSEABILITY):
                stop_reason = "NO_FURTHER_VALIDATED_IMPROVEMENT"
                break
        revisions.append(candidate)
        if number == max_revisions:
            stop_reason = "MAX_REVISIONS"
            break

        gaps = [
            item for item in report["coverage"]["requirements"] if item["status"] == "AVAILABLE_NOT_SHOWN"
        ]
        facts = factbook.facts_by_id()
        skills = factbook.skill_by_id()
        new_facts = set(forced_facts)
        new_skills = set(forced_skills)
        for gap in gaps:
            for fact_id in gap["supporting_fact_ids"]:
                if fact_id in facts:
                    new_facts.add(fact_id)
                    break
                if fact_id in skills:
                    new_skills.add(fact_id)
                    break
                group = factbook.group(fact_id)
                if group is not None and group.kind == "PROJECT":
                    if fact_id in project_order:
                        project_order.remove(fact_id)
                    project_order.insert(0, fact_id)
                    new_skills.add(f"__project__:{fact_id}")
                    break
        if report["parseability"]["blockers"]:
            stop_reason = "HARD_BLOCKER"
            break
        if new_facts == forced_facts and new_skills == forced_skills:
            stop_reason = "NO_SUPPORTED_GAPS" if not gaps else "NO_FURTHER_VALIDATED_IMPROVEMENT"
            break
        forced_facts, forced_skills = new_facts, new_skills

    return EngineResult(
        revisions=revisions,
        stop_reason=stop_reason,
        provider_name=provider_name,
        provider_model=provider_model,
        provider_fallback_reason=fallback_reason,
        known_terms=sorted(terms),
    )
