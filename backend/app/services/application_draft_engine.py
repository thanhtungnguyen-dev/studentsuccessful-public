"""Grounded application drafts: cover letter + suggested answers from one FactBook.

Pure and deterministic. Inputs are a frozen ``FactBook`` (candidate-owned facts only),
a frozen ``JobSnapshot`` (verified official job data, treated as untrusted text) and
the owner's saved reusable answers. No model is called.

Rules:

* Every candidate claim is the user's own fact text, cited by fact id. Template
  connectives never assert anything about the candidate.
* Legal / sponsorship / work-authorization / demographic questions are answered only
  from an exact, approved, unexpired saved answer. Otherwise they are ``NEEDS_HUMAN``.
* Missing information is reported in ``missing``; it is never filled with a guess.
* An agent-written proposal is accepted only if every sentence passes ``TruthGuard``
  against the facts it cites (plus job title/company/requirement names).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Literal

from backend.app.services.automation.questions import DetectedField, classify, fingerprint
from backend.app.services.tailoring.factbook import FactBook, FactGroup, JobSnapshot, contains_term
from backend.app.services.tailoring.guard import TruthGuard

ENGINE_VERSION = "application-draft-v1"
AnswerStatus = Literal["READY", "SUGGESTED", "NEEDS_HUMAN"]

PROGRAMMING_LANGUAGES = frozenset(
    "python java c c++ c# javascript typescript go golang rust kotlin swift sql r ruby php scala "
    "matlab bash shell haskell dart elixir julia perl lua objective-c assembly verilog vhdl".split()
)

# Words an agent's cover-letter sentence may use without a citation. They carry no
# facts: no names, numbers, dates, employers or technologies.
LETTER_CONNECTIVES = (
    "i am my me we you your this that the a an and or to of for in on at with as by from "
    "apply applying application applications position role internship co-op coop opportunity team "
    "interested interest excited eager keen motivated believe would like love enjoy welcome "
    "experience experiences skills skill background work worked working studies studying student "
    "relevant related strong practical hands-on learn learning grow growth contribute contributing "
    "thank thanks considering consideration discuss look forward hearing sincerely regards "
    "particularly especially also including includes involved gave given helped allowed taught "
    "developing building build built designing engineering software computer science program degree "
    "posting asks requires required preferred qualifications responsibilities"
)


@dataclass(frozen=True)
class SavedAnswer:
    question_key: str
    prompt: str
    value: str
    risk: str  # LOW | REVIEW | SENSITIVE
    approved_for_reuse: bool
    expires_at: datetime | None = None
    answer_id: str | None = None

    def usable(self, now: datetime) -> bool:
        return self.approved_for_reuse and (self.expires_at is None or self.expires_at > now)


@dataclass
class Paragraph:
    text: str
    fact_ids: list[str]


@dataclass
class DraftAnswer:
    key: str
    question: str
    risk: str
    status: AnswerStatus
    answer: str | None
    fact_ids: list[str] = field(default_factory=list)
    saved_answer_id: str | None = None
    reason: str | None = None


@dataclass
class Draft:
    engine_version: str
    job_id: str
    factbook_sha256: str
    job_sha256: str
    cover_letter: list[Paragraph]
    cover_letter_status: AnswerStatus
    answers: list[DraftAnswer]
    missing: list[dict]
    readiness: Literal["READY_FOR_REVIEW", "NEEDS_HUMAN"]
    source: Literal["SYSTEM", "AGENT"] = "SYSTEM"
    guard_violations: list[dict] = field(default_factory=list)

    def as_json(self) -> dict:
        return asdict(self)

    def content_sha256(self) -> str:
        canonical = json.dumps(self.as_json(), sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ helpers
def _sentence(text: str) -> str:
    text = " ".join(text.split())
    return text if text.endswith((".", "!", "?")) else text + "."


def _job_terms(job: JobSnapshot, factbook: FactBook | None = None) -> list[tuple[str, int]]:
    terms = [(r.name, r.weight) for r in job.skill_requirements if r.name.strip()]
    if factbook is not None and job.description:
        # Postings often name skills the catalog did not extract. The owner's own skills and
        # technologies that the posting text names count too (weight 1): each term is in both.
        known = {name.casefold() for name, _ in terms}
        own = [s.name for s in factbook.skills] + [t for g in factbook.groups for t in g.technologies]
        for name in own:
            if name.strip() and name.casefold() not in known and contains_term(job.description, name):
                known.add(name.casefold())
                terms.append((name, 1))
    return sorted(dict(terms).items(), key=lambda item: (-item[1], item[0].casefold()))


def _group_support(group: FactGroup) -> str:
    return " ".join([group.title, group.organization or "", *group.technologies, *(b.text for b in group.bullets)])


def _group_score(group: FactGroup, job: JobSnapshot, terms: list[tuple[str, int]] | None = None) -> int:
    support = _group_support(group)
    return sum(weight for term, weight in (terms if terms is not None else _job_terms(job)) if contains_term(support, term))


def _best_bullet(group: FactGroup, job: JobSnapshot, terms: list[tuple[str, int]] | None = None):
    if not group.bullets:
        return None
    terms = terms if terms is not None else _job_terms(job)
    scored = [
        (sum(w for t, w in terms if contains_term(b.text, t)), -index, b)
        for index, b in enumerate(group.bullets)
    ]
    return max(scored, key=lambda item: (item[0], item[1]))[2]


def relevant_groups(factbook: FactBook, job: JobSnapshot, limit: int = 2) -> list[FactGroup]:
    candidates = [g for g in factbook.groups if g.kind in ("EXPERIENCE", "PROJECT") and g.bullets]
    terms = _job_terms(job, factbook)
    scored = [(_group_score(g, job, terms), g) for g in candidates]
    scored = [item for item in scored if item[0] > 0]
    scored.sort(key=lambda item: (-item[0], item[1].sort_key, item[1].id))
    return [g for _, g in scored[:limit]]


def matched_skills(factbook: FactBook, job: JobSnapshot) -> list:
    required = [term for term, _ in _job_terms(job)]
    description = job.description or ""
    out = []
    for skill in factbook.skills:
        if any(contains_term(skill.name, term) and contains_term(term, skill.name) for term in required) or (
            description and contains_term(description, skill.name)
        ):
            out.append(skill)
    return out


def _education(factbook: FactBook) -> FactGroup | None:
    education = [g for g in factbook.groups if g.kind == "EDUCATION"]
    return sorted(education, key=lambda g: (g.sort_key, g.id))[0] if education else None


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _contact(factbook: FactBook, kind: str):
    return next((c for c in factbook.contacts if c.kind == kind), None)


# ------------------------------------------------------------------ cover letter
_LEADS = {
    "EXPERIENCE": "In my role as {title}{org}{dates}, this is what I did:",
    "PROJECT": "In my project {title}{dates}:",
}


def compose_cover_letter(factbook: FactBook, job: JobSnapshot) -> tuple[list[Paragraph], list[dict]]:
    missing: list[dict] = []
    paragraphs: list[Paragraph] = []
    education = _education(factbook)
    opening = f"I am applying for the {job.title} position at {job.company_name}."
    ids = [factbook.name_fact_id]
    if education is not None:
        org = f" at {education.organization}" if education.organization else ""
        dates = f" ({education.dates})" if education.dates else ""
        opening += f" I am studying {education.title}{org}{dates}."
        ids.append(education.id)
    else:
        missing.append({"field": "education", "reason": "No education entry in the selected resume or profile"})
    paragraphs.append(Paragraph(opening, ids))

    groups = relevant_groups(factbook, job)
    if not groups:
        missing.append({"field": "relevant_experience",
                        "reason": "No experience or project in your facts mentions this posting's skills"})
    letter_terms = _job_terms(job, factbook)
    for group in groups:
        bullet = _best_bullet(group, job, letter_terms)
        lead = _LEADS[group.kind].format(
            title=group.title,
            org=f" at {group.organization}" if group.organization else "",
            dates=f" ({group.dates})" if group.dates else "",
        )
        paragraphs.append(Paragraph(f"{lead} {_sentence(bullet.text)}", [group.id, bullet.id]))

    skills = matched_skills(factbook, job)
    if skills:
        names = [s.name for s in skills[:8]]
        paragraphs.append(Paragraph(
            f"Skills from my background that this posting asks for: {_join(names)}.", [s.id for s in skills[:8]]
        ))
    paragraphs.append(Paragraph(
        f"Thank you for considering my application to {job.company_name}.", [factbook.name_fact_id]
    ))
    return paragraphs, missing


# ------------------------------------------------------------------ answers
STANDARD_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("WHY_INTERESTED", "Why are you interested in this position?"),
    ("RELEVANT_PROJECTS", "Which relevant projects have you built?"),
    ("LANGUAGES", "What programming languages have you used?"),
    ("AVAILABILITY", "When are you available to start?"),
    ("WORK_AUTHORIZATION", "Are you legally authorized to work in Canada?"),
    ("SPONSORSHIP", "Will you now or in the future require sponsorship to work in Canada?"),
)


def _saved(prompt: str, saved: list[SavedAnswer], now: datetime) -> SavedAnswer | None:
    key = fingerprint(prompt)
    for answer in saved:
        if answer.question_key == key and answer.usable(now):
            return answer
    return None


def _risk(prompt: str) -> str:
    return classify(DetectedField(field_id="draft", label=prompt, type="textarea")).risk


def compose_answers(
    factbook: FactBook, job: JobSnapshot, saved: list[SavedAnswer], now: datetime,
    extra_questions: list[str] | None = None,
) -> list[DraftAnswer]:
    questions = list(STANDARD_QUESTIONS)
    for term, weight in _job_terms(job)[:2]:
        if weight >= 2:
            questions.append((f"EXPERIENCE_WITH:{term}", f"What experience do you have with {term}?"))
    for index, prompt in enumerate(extra_questions or []):
        questions.append((f"EMPLOYER_QUESTION:{index}", prompt))

    out: list[DraftAnswer] = []
    for key, prompt in questions:
        risk = "SENSITIVE" if key in ("WORK_AUTHORIZATION", "SPONSORSHIP") else _risk(prompt)
        saved_answer = _saved(prompt, saved, now)
        if saved_answer is not None:
            out.append(DraftAnswer(key, prompt, risk, "READY", saved_answer.value,
                                   saved_answer_id=saved_answer.answer_id, reason="Your saved, approved answer"))
            continue
        if risk == "SENSITIVE" or key in ("AVAILABILITY",) or key.startswith("EMPLOYER_QUESTION:"):
            reason = ("Legal or personal question: only your own saved answer is used"
                      if risk == "SENSITIVE" else "Needs your own answer")
            out.append(DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None, reason=reason))
            continue
        out.append(_grounded_answer(key, prompt, risk, factbook, job))
    return out


def _grounded_answer(key: str, prompt: str, risk: str, factbook: FactBook, job: JobSnapshot) -> DraftAnswer:
    if key == "WHY_INTERESTED":
        skills = matched_skills(factbook, job)
        if not skills:
            return DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None, reason="No matching skills to ground an answer")
        names = _join([s.name for s in skills[:5]])
        return DraftAnswer(key, prompt, risk, "SUGGESTED",
                           f"The {job.title} role at {job.company_name} uses {names}, which I have worked with.",
                           [s.id for s in skills[:5]], reason="Drafted from your skills; edit it to add your own motivation")
    if key == "RELEVANT_PROJECTS":
        projects = [g for g in relevant_groups(factbook, job, limit=3) if g.kind == "PROJECT"] or [
            g for g in factbook.groups if g.kind == "PROJECT" and g.bullets][:2]
        if not projects:
            return DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None, reason="No projects in your facts")
        parts, ids = [], []
        for group in projects:
            bullet = _best_bullet(group, job)
            parts.append(f"{group.title}: {_sentence(bullet.text)}")
            ids += [group.id, bullet.id]
        return DraftAnswer(key, prompt, risk, "SUGGESTED", " ".join(parts), ids, reason="Your own project descriptions")
    if key == "LANGUAGES":
        languages = [s for s in factbook.skills if s.name.casefold() in PROGRAMMING_LANGUAGES]
        if not languages:
            return DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None, reason="No programming languages in your facts")
        return DraftAnswer(key, prompt, risk, "SUGGESTED", _join([s.name for s in languages]) + ".",
                           [s.id for s in languages], reason="Languages listed in your facts")
    if key.startswith("EXPERIENCE_WITH:"):
        term = key.split(":", 1)[1]
        for group in [g for g in factbook.groups if g.kind in ("EXPERIENCE", "PROJECT")]:
            bullet = next((b for b in group.bullets if contains_term(b.text, term)), None)
            if bullet is not None:
                where = f"{group.title}" + (f" at {group.organization}" if group.organization else "")
                return DraftAnswer(key, prompt, risk, "SUGGESTED", f"{where}: {_sentence(bullet.text)}",
                                   [group.id, bullet.id], reason="Quoted from your own experience")
        return DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None,
                           reason=f"No recorded experience with {term}; answer only if you have it")
    return DraftAnswer(key, prompt, risk, "NEEDS_HUMAN", None, reason="Needs your own answer")


# ------------------------------------------------------------------ assembly
def _missing_contacts(factbook: FactBook) -> list[dict]:
    out = []
    if not factbook.name.strip():
        out.append({"field": "name", "reason": "No name on your profile or resume"})
    for kind, label in (("EMAIL", "email"), ("PHONE", "phone")):
        if _contact(factbook, kind) is None:
            out.append({"field": label, "reason": f"No {label} on your profile or resume"})
    return out


def _finish(factbook, job, paragraphs, missing, answers, source, violations=None) -> Draft:
    missing = list(missing)
    for answer in answers:
        if answer.status == "NEEDS_HUMAN":
            missing.append({"field": f"answer:{answer.key}", "reason": answer.reason or "Needs your answer"})
    # A letter with no experience matching the posting would be generic: the owner must write it.
    letter_status: AnswerStatus = (
        "NEEDS_HUMAN" if any(m["field"] == "relevant_experience" for m in missing) else "SUGGESTED"
    )
    # READY_FOR_REVIEW means "nothing left for the owner to fill in", never "safe to submit":
    # submission additionally needs owner approval of the exact package and a one-time permit
    # in the automation queue. Any unanswered question, missing contact or generic letter blocks it.
    blocking = letter_status == "NEEDS_HUMAN" or bool(missing)
    return Draft(
        engine_version=ENGINE_VERSION,
        job_id=job.job_id,
        factbook_sha256=factbook.sha256(),
        job_sha256=job.sha256(),
        cover_letter=paragraphs,
        cover_letter_status=letter_status,
        answers=answers,
        missing=missing,
        readiness="NEEDS_HUMAN" if blocking else "READY_FOR_REVIEW",
        source=source,
        guard_violations=violations or [],
    )


def compose_draft(factbook: FactBook, job: JobSnapshot, saved: list[SavedAnswer], now: datetime,
                  extra_questions: list[str] | None = None, *, contacts_from: FactBook | None = None) -> Draft:
    paragraphs, missing = compose_cover_letter(factbook, job)
    missing = _missing_contacts(contacts_from or factbook) + missing
    answers = compose_answers(factbook, job, saved, now, extra_questions)
    return _finish(factbook, job, paragraphs, missing, answers, "SYSTEM")


# ------------------------------------------------------------------ agent proposals
@dataclass(frozen=True)
class ProposedText:
    text: str
    fact_ids: tuple[str, ...]


_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _support_for(factbook: FactBook, fact_ids: tuple[str, ...]) -> tuple[str, list[str]]:
    facts = factbook.facts_by_id()
    groups = {g.id: g for g in factbook.groups}
    skills = factbook.skill_by_id()
    contacts = {c.id: c for c in factbook.contacts}
    parts, unknown = [], []
    for fact_id in fact_ids:
        if fact_id in facts:
            fact = facts[fact_id]
            parts.append(fact.text)
            group = groups.get(fact.group_id or "")
            if group:
                parts.append(_group_support(group))
        elif fact_id in groups:
            parts.append(_group_support(groups[fact_id]))
        elif fact_id in skills:
            parts.append(skills[fact_id].name)
        elif fact_id in contacts:
            parts.append(contacts[fact_id].text)
        elif fact_id == factbook.name_fact_id:
            parts.append(factbook.name)
        else:
            unknown.append(fact_id)
    return " ".join(parts), unknown


def check_proposed_text(guard: TruthGuard, factbook: FactBook, job: JobSnapshot, item: ProposedText) -> list[str]:
    support, unknown = _support_for(factbook, item.fact_ids)
    violations = [f"UNKNOWN_FACT:{fact_id}" for fact_id in unknown]
    job_support = " ".join([job.title, job.company_name, *(r.name for r in job.skill_requirements)])
    full_support = " ".join([support, job_support, LETTER_CONNECTIVES, factbook.name])
    for sentence in [s for s in _SPLIT.split(" ".join(item.text.split())) if s]:
        violations.extend(guard.check_text(sentence.rstrip(".!?"), full_support))
    # The skill-term check must use candidate facts only: a job requirement name is
    # allowed as a word, but never as a claimed skill the facts do not support.
    for requirement in job.skill_requirements:
        if contains_term(item.text, requirement.name) and not contains_term(support, requirement.name):
            violations.append(f"UNSUPPORTED_SKILL_CLAIM:{requirement.name}")
    return [v for v in dict.fromkeys(violations) if not v.startswith("TOO_LONG")]


def apply_agent_proposal(
    factbook: FactBook, job: JobSnapshot, saved: list[SavedAnswer], now: datetime, known_terms: set[str],
    cover_letter: list[ProposedText], answers: dict[str, ProposedText], *,
    contacts_from: FactBook | None = None,
) -> Draft:
    """Accept an agent's wording only where it is grounded; fall back to the system draft otherwise.

    ``contacts_from`` is the owner's full FactBook when the draft is built on the owner's side
    (a package import): contact details are never exported, so they are checked there instead.
    """

    base = compose_draft(factbook, job, saved, now, contacts_from=contacts_from)
    guard = TruthGuard(factbook, known_terms)
    violations: list[dict] = []
    accepted_letter: list[Paragraph] = []
    for index, item in enumerate(cover_letter[:8]):
        problems = check_proposed_text(guard, factbook, job, item)
        if problems or not item.fact_ids:
            violations.append({"target": f"cover_letter:{index}", "violations": problems or ["NO_CITATION"]})
        else:
            accepted_letter.append(Paragraph(" ".join(item.text.split()), list(item.fact_ids)))
    paragraphs = accepted_letter if accepted_letter and not violations else base.cover_letter

    merged: list[DraftAnswer] = []
    for answer in base.answers:
        proposal = answers.get(answer.key)
        # Saved answers and sensitive questions are never overwritten by an agent.
        if proposal is None or answer.status == "READY" or answer.risk == "SENSITIVE" or answer.key == "AVAILABILITY":
            if proposal is not None and answer.status != "READY":
                violations.append({"target": f"answer:{answer.key}", "violations": ["SENSITIVE_OR_OWNER_ONLY"]})
            merged.append(answer)
            continue
        problems = check_proposed_text(guard, factbook, job, proposal)
        if problems or not proposal.fact_ids:
            violations.append({"target": f"answer:{answer.key}", "violations": problems or ["NO_CITATION"]})
            merged.append(answer)
        else:
            merged.append(DraftAnswer(answer.key, answer.question, answer.risk, "SUGGESTED",
                                      " ".join(proposal.text.split()), list(proposal.fact_ids),
                                      reason="Agent wording, checked against your cited facts"))
    missing = [m for m in base.missing if not m["field"].startswith("answer:")]
    return _finish(factbook, job, paragraphs, missing, merged, "AGENT", violations)


def cover_letter_text(draft: Draft, factbook: FactBook) -> list[str]:
    header = [factbook.name] + [c.text for c in factbook.contacts if c.kind in ("EMAIL", "PHONE", "LOCATION")]
    return [" | ".join(header), *[p.text for p in draft.cover_letter], "Sincerely,", factbook.name]
