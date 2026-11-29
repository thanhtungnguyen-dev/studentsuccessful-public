"""Truthfulness guard: every presented statement must be supported by cited facts.

A provider (deterministic or model-based) only *proposes* bullets.  This guard
accepts a proposed bullet only when all of the following hold for the text of
the facts it cites (the "support"):

1. every cited id exists and belongs to the same FactBook entry as the bullet;
2. every number/metric in the bullet appears in the support (no new metrics);
3. every known skill/technology term in the bullet appears in the support
   (no added skills, no keyword stuffing from the job description);
4. every date-like token and capitalized proper noun/acronym appears in the support
   (no new employers, schools, dates, or credentials);
5. the share of new content words is bounded, so a "rewrite" stays a rewording.

A rejected bullet falls back to the verbatim text of its first valid cited fact,
or is dropped.  Every decision is recorded for the review UI and audit trail.

The number pattern below is adapted from Resume-Matcher's
``apps/backend/app/services/resume_preservation.py`` (Apache-2.0, Copyright
srbhr and contributors, commit 5dd37fe); see ``THIRD_PARTY_NOTICES.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.app.services.tailoring.documents import (
    DocumentBullet,
    ProposedBullet,
    ProposedGroup,
    TailorProposal,
)
from backend.app.services.tailoring.factbook import (
    Fact,
    FactBook,
    contains_term,
    content_tokens,
    normalize_term,
)

MAX_BULLET_CHARS = 300
MAX_NOVEL_RATIO = 0.5
MAX_NOVEL_TOKENS = 8

_NUMBER_RE = re.compile(
    r"(?<![\w.])(?P<currency>[$€£])?(?P<number>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<unit>thousand|million|billion|percent|times|ms|gb|mb|tb|[kmb%x]))?"
    r"(?![A-Za-z])",
    re.IGNORECASE,
)
_MONTH_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.IGNORECASE,
)
_PROPER_RE = re.compile(r"(?<![\w])([A-Z][A-Za-z0-9+#.]*[A-Z0-9+#][A-Za-z0-9+#.]*|[A-Z][a-z]+)")
_STOP_WORDS = frozenset(
    "a an and as at by for from in into of on or the to using with via over across "
    "our their its this that these those was were is are be been being".split()
)
# Common resume verbs/connectors a rewording may introduce without adding a fact.
_SAFE_WORDS = frozenset(
    "built developed created implemented designed delivered led wrote shipped improved "
    "reduced increased automated maintained managed collaborated contributed supported "
    "analyzed tested deployed integrated refactored optimized migrated documented "
    "engineered established launched produced resolved streamlined configured used "
    "applied enabled helped worked team teams feature features application applications "
    "system systems service services tool tools project projects end user users".split()
)


@dataclass
class GuardDecision:
    group_id: str
    proposed_text: str
    accepted_text: str | None
    fact_ids: list[str]
    origin: str
    violations: list[str] = field(default_factory=list)

    def as_json(self) -> dict:
        return {
            "group_id": self.group_id,
            "proposed_text": self.proposed_text,
            "accepted_text": self.accepted_text,
            "fact_ids": self.fact_ids,
            "origin": self.origin,
            "violations": self.violations,
        }


def _bare_numbers(text: str) -> set[str]:
    out = set()
    for match in _NUMBER_RE.finditer(text):
        number = match.group("number").replace(",", "")
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        out.add(number)
    return out


class TruthGuard:
    """Validates proposals against one FactBook and a known-term vocabulary."""

    def __init__(self, factbook: FactBook, known_terms: set[str]):
        self.factbook = factbook
        self.facts = factbook.facts_by_id()
        self.known_terms = sorted(
            {normalize_term(term) for term in known_terms if term and term.strip()},
            key=len,
            reverse=True,
        )

    # ------------------------------------------------------------ bullets
    def check_text(self, text: str, support: str) -> list[str]:
        violations: list[str] = []
        if len(text) > MAX_BULLET_CHARS:
            violations.append("TOO_LONG")
        support_norm = normalize_term(support)
        support_numbers = _bare_numbers(support)
        for match in _NUMBER_RE.finditer(text):
            number = match.group("number").replace(",", "")
            if "." in number:
                number = number.rstrip("0").rstrip(".")
            if number not in support_numbers:
                violations.append(f"UNSUPPORTED_NUMBER:{match.group(0).strip()}")
        for term in self.known_terms:
            if contains_term(text, term) and not contains_term(support, term):
                violations.append(f"UNSUPPORTED_SKILL:{term}")
        for month in {m.group(1).casefold()[:3] for m in _MONTH_RE.finditer(text)}:
            if month not in {m.group(1).casefold()[:3] for m in _MONTH_RE.finditer(support)}:
                violations.append(f"UNSUPPORTED_DATE:{month}")
        support_tokens = set(content_tokens(support))
        for match in _PROPER_RE.finditer(text):
            word = match.group(1)
            is_sentence_start = match.start() == 0 or text[: match.start()].rstrip().endswith((".", ";", ":"))
            if word.casefold() in support_tokens or word.casefold() in support_norm:
                continue
            if is_sentence_start and word[1:].islower():
                continue  # an ordinary capitalized first word, e.g. "Built"
            if word.casefold() in _SAFE_WORDS or word.casefold() in _STOP_WORDS:
                continue
            violations.append(f"UNSUPPORTED_NAME:{word}")
        tokens = [token for token in content_tokens(text) if token not in _STOP_WORDS and len(token) >= 3]
        novel = [token for token in tokens if token not in support_tokens and token not in _SAFE_WORDS]
        if tokens and (len(novel) > MAX_NOVEL_TOKENS or len(novel) / len(tokens) > MAX_NOVEL_RATIO):
            violations.append(f"TOO_MUCH_NEW_CONTENT:{len(novel)}/{len(tokens)}")
        # Duplicate entries in the list are not informative for the reviewer.
        return list(dict.fromkeys(violations))

    def check_bullet(self, group_id: str, bullet: ProposedBullet) -> GuardDecision:
        cited: list[Fact] = []
        violations: list[str] = []
        for fact_id in dict.fromkeys(bullet.fact_ids):
            fact = self.facts.get(fact_id)
            if fact is None:
                violations.append(f"UNKNOWN_FACT:{fact_id}")
            elif fact.group_id != group_id:
                violations.append(f"FACT_FROM_OTHER_ENTRY:{fact_id}")
            else:
                cited.append(fact)
        text = " ".join(bullet.text.split())
        if cited:
            group = self.factbook.group(group_id)
            support = " ".join(
                [fact.text for fact in cited]
                + ([group.title, group.organization or ""] if group else [])
                + (list(group.technologies) if group else [])
            )
            violations.extend(self.check_text(text, support))
        else:
            violations.append("NO_VALID_CITATION")

        if not violations:
            verbatim = len(cited) == 1 and normalize_term(cited[0].text) == normalize_term(text)
            return GuardDecision(
                group_id, bullet.text, text, [fact.id for fact in cited],
                "VERBATIM" if verbatim else "REWORDED",
            )
        if cited:
            # Safe fallback: the user's own original wording of the first cited fact.
            return GuardDecision(
                group_id, bullet.text, cited[0].text, [cited[0].id], "FALLBACK_VERBATIM", violations
            )
        return GuardDecision(group_id, bullet.text, None, [], "REJECTED", violations)

    # ------------------------------------------------------------ proposals
    def apply(self, proposal: TailorProposal) -> tuple[dict[str, list[DocumentBullet]], list[str], list[GuardDecision]]:
        """Return accepted bullets per group, accepted skill ids, and all decisions."""

        decisions: list[GuardDecision] = []
        accepted: dict[str, list[DocumentBullet]] = {}
        for proposed_group in [*proposal.experience, *proposal.projects]:
            accepted.setdefault(proposed_group.group_id, [])
            if self.factbook.group(proposed_group.group_id) is None:
                decisions.append(
                    GuardDecision(proposed_group.group_id, "", None, [], "REJECTED", ["UNKNOWN_ENTRY"])
                )
                accepted.pop(proposed_group.group_id, None)
                continue
            seen_texts: set[str] = set()
            for bullet in proposed_group.bullets:
                decision = self.check_bullet(proposed_group.group_id, bullet)
                decisions.append(decision)
                if decision.accepted_text is None:
                    continue
                key = normalize_term(decision.accepted_text)
                if key in seen_texts:
                    continue
                seen_texts.add(key)
                accepted[proposed_group.group_id].append(
                    DocumentBullet(
                        text=decision.accepted_text,
                        fact_ids=decision.fact_ids,
                        origin=decision.origin,  # type: ignore[arg-type]
                    )
                )
        skills = self.factbook.skill_by_id()
        skill_ids: list[str] = []
        for skill_id in proposal.skill_ids:
            if skill_id in skills and skill_id not in skill_ids:
                skill_ids.append(skill_id)
            elif skill_id not in skills:
                decisions.append(GuardDecision("SKILLS", skill_id, None, [], "REJECTED", ["UNKNOWN_SKILL"]))
        return accepted, skill_ids, decisions


def proposal_group_ids(proposal: TailorProposal) -> list[str]:
    return [group.group_id for group in [*proposal.experience, *proposal.projects]]


__all__ = ["GuardDecision", "ProposedGroup", "TruthGuard", "proposal_group_ids"]
