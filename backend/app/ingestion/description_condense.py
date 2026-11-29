"""Shorten a job posting without losing what the job is.

Only text that is provably not about the job is removed, and every removed line is
recorded with its reason:

- TRANSLATION: any French text (unless the line also states the term or pay in English)
- COMPANY: company boilerplate sections ("Who we are", culture, benefits, perks)
- LEGAL: equal-opportunity, accommodation, background-check and privacy notices
- FRAUD: recruitment-fraud warnings
- LINK: lines that are only links, hashtags or social handles
- DUPLICATE: a line already kept word for word
- LABEL: empty ATS labels such as "Job:" or "Job Level: N/A"

Everything else (role, work, requirements, what you learn, mentorship, term, duration,
pay, unknown sections) is kept verbatim and in order. There is no length cut: the
original full text stays in the local pipeline and the posting link stays on the job.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

REASONS = ("TRANSLATION", "COMPANY", "LEGAL", "FRAUD", "LINK", "DUPLICATE", "LABEL", "BUDGET")
MAX_CONDENSED_CHARS = 3000

_HEADING_MAX = 70
_LONG_LINE = 400
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(•\-–])")
_COMPANY_HEADINGS = re.compile(
    r"^(?:who we are|about us|about (?!(?:the|this) (?:role|position|job|team|opportunity)|you\b|the team)[\w&.\- ]{2,40}$|"
    r"our (?:culture|story|mission|values|company)|what you'?ll learn|what success looks like|why you'?ll love|"
    r"why (?:join|work)|life at|what we (?:can )?offer(?: you)?|benefits?|perks|what's in it for you|"
    r"health & wellbeing|personal & professional development|unconditional inclusion|let'?s stay connected)",
    re.IGNORECASE,
)
_LEGAL_HEADINGS = re.compile(
    r"^(?:accessibility|equal (?:employment )?opportunit|eeo|diversity(?: and| &) inclusion|privacy|"
    r"accommodation|our commitment to (?:diversity|inclusion)|disclaimer)",
    re.IGNORECASE,
)
_FRAUD_HEADINGS = re.compile(r"^(?:recruitment fraud|fraud alert|beware of (?:fraud|scams))", re.IGNORECASE)
# A heading that clearly starts job content again ends any skipped section.
_JOB_HEADINGS = re.compile(
    r"^(?:about (?:the|this) (?:role|position|job|team|opportunity)|about you|job description|the role|the opportunity|"
    r"responsibilit|what you'?ll (?:do|work|be doing|bring|need|own)|what you will (?:do|work|be doing|bring|need)|your (?:role|day)|duties|qualifications|requirements|"
    r"what we'?re looking for|who you are|you (?:have|may be)|skills|nice to have|assets|preferred|minimum|"
    r"basic|mentorship|term|duration|start date|location|schedule|compensation|salary|pay|working in)",
    re.IGNORECASE,
)
_LEGAL_LINE = re.compile(
    r"equal (?:employment )?opportunit|\beeo\b|protected (?:veteran|category)|individuals? with disabilit|"
    r"we do not discriminate|without regard to|regardless of (?:race|gender|age)|criminal histor|"
    r"arrest and conviction|background check|e-verify|reasonable (?:accommodation|adjustment)|"
    r"accommodation (?:during|request)|égalité des chances|accommodement|genre masculin|"
    r"diversity, equity|equity,? (?:and|&) inclusion|\bDEI\b|inclusion committee|unconscious bias|(?:final|automated) hiring decisions|uses ai to (?:help )?screen",
    re.IGNORECASE,
)
_FRAUD_LINE = re.compile(r"recruitment fraud|fraudulent|impersonat|never (?:charge|request) .*fee|scam", re.IGNORECASE)
_LINK_LINE = re.compile(r"^(?:#\w+|follow @\S+.*|(?:.*\s)?https?://\S+\s*\.?|www\.\S+)$", re.IGNORECASE)
_LABEL_LINE = re.compile(r"^(?:job|job level|req(?:uisition)? id)\s*:\s*(?:n/?a)?\s*$|^(?:n/a|administration)$", re.IGNORECASE)
# Anything that says what the job is, needs, pays or where it is: never removed by a section rule.
_JOB_SIGNAL = re.compile(
    r"\b(?:you(?:'ll| will| would)?|your|intern(?:ship)?s?|co-?op|student|degree|bachelor|master|enrolled|"
    r"experience|skills?|familiar|knowledge|proficien\w*|ability|responsib\w*|requir\w*|qualif\w*|preferred|nice to have|"
    r"develop\w*|build\w*|design\w*|implement\w*|maintain\w*|test\w*|debug\w*|deploy\w*|support\w*|contribut\w*|collaborat\w*|"
    r"python|java|c\+\+|c#|golang|rust|typescript|javascript|react|sql|nosql|linux|git|aws|azure|gcp|cloud|"
    r"api|backend|frontend|full[- ]stack|machine learning|ml|ai|data|software|systems?|network\w*|infrastructure|"
    r"salary|pay|wage|compensation|hourly|stipend|per hour|hybrid|remote|on-?site|office|location|"
    r"term|months?|start|duration|full[- ]time|part[- ]time|hours?)\b|\$\s?\d",
    re.IGNORECASE,
)
# A sentence that speaks to the candidate or names the work: never treated as company talk.
_STRONG_JOB = re.compile(
    r"\b(?:you(?:'ll| will| would| are|'re)?|your|intern(?:ship)?s?|co-?op|student|candidate|degree|bachelor|"
    r"enrolled|requirement|qualif\w*|experience (?:with|in)|proficien\w*|familiar\w*|knowledge of|responsib\w*|"
    r"python|java|c\+\+|c#|golang|rust|typescript|javascript|react|sql|nosql|linux|git|aws|azure|gcp|kubernetes|"
    r"docker|pytorch|tensorflow|llms?|api|backend|frontend|full[- ]stack|embedded|firmware)\b",
    re.IGNORECASE,
)
# Company voice: the employer describing itself, its mission, customers or culture.
_COMPANY_VOICE = re.compile(
    r"^(?:<p>)?(?:we(?:'re| are| have| believe| know| value| strive| invest| help| make| aim)?\b|our\b|at [A-Z]|"
    r"[A-Z][\w&.\-]+(?: [A-Z][\w&.\-]+){0,4} (?:is|are|was|has|builds|powers|helps|offers|leads)\b|"
    r"as (?:the|a) (?:global|leading|world)|founded|join (?:us|our)|with (?:over|more than) \d)",
)
_PERKS = re.compile(
    r"\b(?:benefits?|perks?|vacation|paid time off|pto|insurance|dental|wellness|wellbeing|pension|rrsp|"
    r"equity|stock options|parental leave|gym|snacks|lunches|social events|retirement|flexible (?:hours|vacation))\b",
    re.IGNORECASE,
)
_REQ_HEADINGS = re.compile(r"qualif|requirement|looking for|who you are|you (?:have|may be)|about you|skills|nice to have|assets|preferred|minimum|basic|eligib", re.IGNORECASE)
_DUTY_HEADINGS = re.compile(r"responsib|what you'?ll|what you will|your (?:role|day)|duties|the role|about (?:the|this) (?:role|position|job)|job description|the opportunity", re.IGNORECASE)
_PLACE = re.compile(r"\b(?:hybrid|remote|on-?site|in[- ]office|days? (?:a|per) week)\b", re.IGNORECASE)
# Facts eligibility and the job tags read: work term, duration and pay.
# Work content (not just "you"): what ends a skipped company section.
_STRONG_WORK = re.compile(
    r"\b(?:intern(?:ship)?s?|co-?op|degree|bachelor|enrolled|requirement|qualif\w*|experience (?:with|in)|"
    r"proficien\w*|familiar\w*|knowledge of|responsib\w*|python|java|c\+\+|c#|golang|rust|typescript|javascript|"
    r"react|sql|nosql|linux|git|aws|azure|gcp|kubernetes|docker|pytorch|tensorflow|llms?|api|backend|frontend|"
    r"full[- ]stack|embedded|firmware)\b",
    re.IGNORECASE,
)
_FACT = re.compile(
    r"\b(?:winter|spring|summer|fall|autumn|january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\s+20\d{2}\b|\bwork term\b|\b\d{1,2}\s*(?:-|–|to)?\s*\d{0,2}\s*-?\s*months?\b|"
    r"\bsalary\b|\bhourly\b|\bwage\b|\bper hour\b|\$\s?\d",
    re.IGNORECASE,
)
# English term or pay wording that can share a line with French (e.g. "... The Opportunity: Work term starting in January 2027.").
_ENGLISH_FACT = re.compile(
    r"\b(?:winter|spring|summer|fall|autumn|january|february|march|april|june|july|august|september|october|"
    r"november|december)\s+20\d{2}\b|\bwork term\b|\bsalary\b|\bhourly\b|\bper hour\b|\bstarting\b",
    re.IGNORECASE,
)
_FRENCH_WORDS = frozenset(
    "le la les des du de vous nous et pour avec dans sur une un est sont votre vos notre nos au aux "
    "ce cette qui que être avoir stage stagiaire poste équipe travail selon afin ainsi".split()
)


@dataclass
class CondenseResult:
    text: str | None
    removed: dict[str, int] = field(default_factory=dict)  # reason -> characters removed
    removed_lines: list[tuple[str, str]] = field(default_factory=list)  # (reason, line)


def _is_french(line: str) -> bool:
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", line.lower())
    if len(words) < 4:
        return bool(re.search(r"[àâçéèêëîïôûùüÿœ]", line)) and len(words) >= 2
    return sum(w in _FRENCH_WORDS for w in words) / len(words) >= 0.22


def _is_heading(line: str) -> bool:
    return len(line) <= _HEADING_MAX and not line.endswith((".", ";", ",")) and len(line.split()) <= 9


def condense(text: str | None, max_chars: int = MAX_CONDENSED_CHARS) -> CondenseResult:
    if not text or not text.strip():
        return CondenseResult(None)
    raw_lines = [" ".join(line.split()) for line in str(text).replace("\r", "\n").split("\n")]
    lines: list[str] = []
    for line in raw_lines:
        if not line:
            continue
        if len(line) > _LONG_LINE:
            # A whole posting on one line: judge sentence by sentence, never the block at once.
            lines.extend(part for part in _SENTENCE_SPLIT.split(line) if part.strip())
        else:
            lines.append(line)


    seen: set[str] = set()
    result = CondenseResult(None)
    section: str | None = None  # reason of the boilerplate section being skipped

    def drop(reason: str, line: str) -> None:
        result.removed[reason] = result.removed.get(reason, 0) + len(line)
        result.removed_lines.append((reason, line))

    job_section = "other"  # which job section the current line belongs to
    entries: list[tuple[str, int, bool]] = []  # (line, priority, is_heading)

    def keep(line: str, priority: int, heading: bool = False) -> None:
        if line.casefold() in seen:
            drop("DUPLICATE", line)
            return
        seen.add(line.casefold())
        entries.append((line, priority, heading))

    def priority_of(line: str) -> int:
        if _FACT.search(line) or _PLACE.search(line):
            return 0
        if job_section == "req" or _STRONG_WORK.search(line):
            return 1
        if job_section == "duty":
            return 2
        return 3

    for index, line in enumerate(lines):
        french = _is_french(line)
        if french and not _ENGLISH_FACT.search(line):
            drop("TRANSLATION", line)  # French text is always removed (owner decision)
            continue
        if _FACT.search(line) and not _LEGAL_LINE.search(line) and not _FRAUD_LINE.search(line):
            # Work term, duration and pay facts are never removed, whatever language or section.
            keep(line, 0)
            continue
        is_heading = _is_heading(line)
        if is_heading and (index > 0 or _COMPANY_HEADINGS.search(line.rstrip(":").strip())):
            heading = line.rstrip(":").strip()
            if _JOB_HEADINGS.search(heading):
                section = None
                job_section = "req" if _REQ_HEADINGS.search(heading) else "duty" if _DUTY_HEADINGS.search(heading) else "other"
            elif _FRAUD_HEADINGS.search(heading):
                section = "FRAUD"
            elif _LEGAL_HEADINGS.search(heading):
                section = "LEGAL"
            elif _COMPANY_HEADINGS.search(heading):
                section = "COMPANY"
        if section:
            if _STRONG_WORK.search(line) and not (_LEGAL_LINE.search(line) or _FRAUD_LINE.search(line)):
                section = None  # job content resumes; keep it below
            else:
                drop(section, line)
                continue
        if len(line) > 300 and len({m.group(0).lower() for m in _STRONG_JOB.finditer(line)}) >= 3:
            keep(line, priority_of(line))  # long and rich in job facts: kept even if it mentions a notice
            continue
        if _FRAUD_LINE.search(line):
            drop("FRAUD", line)
        elif _LEGAL_LINE.search(line):
            drop("LEGAL", line)
        elif _LINK_LINE.search(line):
            drop("LINK", line)
        elif _LABEL_LINE.search(line):
            drop("LABEL", line)
        elif not _STRONG_JOB.search(line) and (_COMPANY_VOICE.search(line) or _PERKS.search(line)):
            drop("COMPANY", line)  # the employer about itself, or generic perks
        else:
            keep(line, priority_of(line), heading=is_heading)

    # Fill the budget by importance (facts, then requirements and skills, then duties, then the rest),
    # then print the chosen lines in their original order.
    chosen: set[int] = set()
    used = 0
    for priority in range(4):
        for i, (line, p, heading) in enumerate(entries):
            if p != priority or heading:
                continue
            if priority > 0 and used + len(line) + 1 > max_chars:
                continue
            chosen.add(i)
            used += len(line) + 1
    out: list[str] = []
    for i, (line, _p, heading) in enumerate(entries):
        if heading:
            # A heading stays only when something under it stays.
            nxt = next((j for j in range(i + 1, len(entries)) if entries[j][2]), len(entries))
            if any(j in chosen for j in range(i + 1, nxt)):
                out.append(line)
            continue
        if i in chosen:
            out.append(line)
        else:
            drop("BUDGET", line)
    result.text = "\n".join(out).strip() or None
    return result


def condense_description(text: str | None, max_chars: int = MAX_CONDENSED_CHARS) -> str | None:
    return condense(text, max_chars).text
