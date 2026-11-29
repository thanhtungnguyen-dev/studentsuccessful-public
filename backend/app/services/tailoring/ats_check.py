"""Local proxy ATS checks over the *exported* PDF/DOCX bytes.

Every check runs on what StudentSuccessful's own ``ResumeParser`` extracts from
the generated file (the same code path used for uploaded resumes), not on the
in-memory document.  Scores are self-consistency and coverage *proxies*; they
are never a statement that any employer's ATS accepted or ranked the resume.

Token normalization, the Kendall-tau order fidelity and the parse-check
categories are adapted from Resume-Matcher ``apps/backend/app/services/ats_parse``
(``normalize.py``, ``roundtrip.py``, ``checks.py``; Apache-2.0, Copyright srbhr
and contributors, commit 5dd37fe).  See ``THIRD_PARTY_NOTICES.md``.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from io import BytesIO

from backend.app.parsers.resume import ResumeParser, ResumeParserError
from backend.app.services.tailoring.documents import ResumeDocument
from backend.app.services.tailoring.factbook import FactBook, JobSnapshot, contains_term

RUBRIC_VERSION = "local-proxy-v1"
PROXY_NOTICE = (
    "Local proxy checks computed by StudentSuccessful on the exported file. "
    "They are not an employer ATS result and do not predict interviews."
)
MAX_FILE_BYTES = 5 * 1024 * 1024
READY_PARSEABILITY = 90
MIN_TEXT_CHARACTERS = 50
FOUND_THRESHOLD = 0.9

_TOKEN = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+|\w+", re.UNICODE)
_HYPHEN_BREAK = re.compile(r"(\w)-\n\s*(\w)")
_GARBLED = re.compile(r"\(cid:\d+\)|�")
_EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _HYPHEN_BREAK.sub(r"\1-\2", text)
    return re.sub(r"[ \t ]+", " ", text).casefold().strip()


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(normalize(text))


def kendall_fidelity(positions: list[int]) -> float:
    """Kendall tau of observed positions vs expected order, mapped to 0..1."""

    n = len(positions)
    if n < 2:
        return 1.0
    concordant = discordant = 0
    for i in range(n):
        for j in range(i + 1, n):
            if positions[j] > positions[i]:
                concordant += 1
            elif positions[j] < positions[i]:
                discordant += 1
    pairs = n * (n - 1) / 2
    return round(((concordant - discordant) / pairs + 1) / 2, 3)


def _check(check_id: str, category: str, severity: str, status: str, **params) -> dict:
    return {"id": check_id, "category": category, "severity": severity, "status": status, "params": params}


def _line_recall(expected: list[str], extracted_tokens: list[str]) -> tuple[float, float, list[str]]:
    """Token recall per expected line plus reading-order fidelity of found lines."""

    index: dict[str, list[int]] = defaultdict(list)
    for position, token in enumerate(extracted_tokens):
        index[token].append(position)
    available = set(index)
    weighted = total = 0.0
    positions: list[int] = []
    missing: list[str] = []
    cursor = -1
    for line in expected:
        line_tokens = tokens(line)
        if not line_tokens:
            continue
        found = sum(1 for token in line_tokens if token in available) / len(line_tokens)
        weighted += found * len(line_tokens)
        total += len(line_tokens)
        if found < FOUND_THRESHOLD:
            missing.append(line)
            continue
        first = line_tokens[0]
        later = [position for position in index.get(first, []) if position > cursor]
        position = later[0] if later else (index.get(first) or [cursor])[0]
        positions.append(position)
        cursor = max(cursor, position)
    return (round(weighted / total, 3) if total else 1.0), kendall_fidelity(positions), missing


def _pdf_page_count(content: bytes) -> int | None:
    try:
        from pypdf import PdfReader

        return len(PdfReader(BytesIO(content)).pages)
    except Exception:
        return None


def check_file(content: bytes, file_format: str, document: ResumeDocument, *, max_pages: int = 1) -> dict:
    checks: list[dict] = []
    try:
        parsed = ResumeParser.parse(content, file_format)
    except ResumeParserError as error:
        checks.append(_check("parser_round_trip", "extraction", "high", "fail", error=type(error).__name__))
        return {"format": file_format, "score": 0, "checks": checks, "extracted_text": ""}

    text = parsed.raw_text
    visible = sum(1 for character in text if not character.isspace())
    checks.append(
        _check("text_layer", "extraction", "high", "pass" if visible >= MIN_TEXT_CHARACTERS else "fail", characters=visible)
    )
    garbled = len(_GARBLED.findall(text))
    checks.append(_check("character_integrity", "extraction", "high", "pass" if garbled == 0 else "fail", garbled=garbled))

    extracted_tokens = tokens(text)
    recall, order, missing = _line_recall(document.visible_lines(), extracted_tokens)
    checks.append(
        _check(
            "content_round_trip", "content", "high",
            "pass" if recall >= 0.98 else "warn" if recall >= 0.9 else "fail",
            content_recall=recall, missing_lines=missing[:10],
        )
    )
    checks.append(
        _check("reading_order", "layout", "high", "pass" if order >= 0.98 else "warn" if order >= 0.9 else "fail", order_fidelity=order)
    )

    # Headings must be recognized by the *same* parser vocabulary, in order.
    expected_headings = [section.heading for section in document.sections]
    recognized = [
        line for line in text.splitlines() if ResumeParser._heading_category(line.strip()) is not None
    ]
    normalized_recognized = [normalize(line) for line in recognized]
    heading_ok = normalized_recognized == [normalize(heading) for heading in expected_headings]
    checks.append(
        _check(
            "section_headings", "layout", "high", "pass" if heading_ok else "fail",
            expected=expected_headings, extracted=recognized,
        )
    )

    # Every bullet must land in the evidence category of its section.
    category_for = {"EDUCATION": "EDUCATION", "EXPERIENCE": "EXPERIENCE", "PROJECTS": "PROJECTS", "SKILLS": "SKILLS"}
    evidence_text = defaultdict(str)
    for item in parsed.evidence:
        evidence_text[item.category] += " " + item.bullet_text
    misplaced = []
    for section in document.sections:
        haystack = set(tokens(evidence_text[category_for[section.kind]]))
        for entry in section.entries:
            for bullet in entry.bullets:
                bullet_tokens = tokens(bullet.text)
                if bullet_tokens and sum(token in haystack for token in bullet_tokens) / len(bullet_tokens) < FOUND_THRESHOLD:
                    misplaced.append(bullet.text[:80])
    checks.append(
        _check("bullet_completeness", "content", "medium", "pass" if not misplaced else "fail", misplaced=misplaced[:10])
    )

    lowered = normalize(text)
    contact_missing = [contact.kind for contact in document.contacts if normalize(contact.text) not in lowered]
    name_found = normalize(document.name) in lowered
    has_email = bool(_EMAIL.search(text))
    checks.append(
        _check(
            "contact_fields", "content", "high",
            "pass" if name_found and not contact_missing and (has_email or not any(c.kind == "EMAIL" for c in document.contacts)) else "fail",
            name_found=name_found, missing=contact_missing,
        )
    )
    checks.append(
        _check("file_size", "layout", "medium", "pass" if len(content) <= MAX_FILE_BYTES else "fail", bytes=len(content))
    )
    if file_format == "PDF":
        pages = _pdf_page_count(content)
        checks.append(
            _check("page_count", "layout", "medium", "pass" if pages is not None and pages <= max_pages else "warn", pages=pages, limit=max_pages)
        )
    weights = {"high": 3, "medium": 2, "low": 1}
    earned = possible = 0.0
    for item in checks:
        weight = weights[item["severity"]]
        possible += weight
        earned += weight * {"pass": 1.0, "warn": 0.5, "fail": 0.0}[item["status"]]
    return {
        "format": file_format,
        "score": round(100 * earned / possible) if possible else 0,
        "checks": checks,
        "extracted_text": text[:4000],
    }


def coverage(document: ResumeDocument, factbook: FactBook, job: JobSnapshot, extracted_text: str) -> dict:
    """Requirement evidence coverage: SHOWN, AVAILABLE_NOT_SHOWN, or NO_RECORDED_EVIDENCE.

    A requirement counts as shown only when the term is visible in the extracted
    text *and* that text comes from a cited fact — the job never adds a term.
    """

    shown_text = " ".join(
        [bullet.text for _, bullet in document.bullets()]
        + [skill.name for section in document.sections for skill in section.skills]
        + [tech for section in document.sections for entry in section.entries for tech in entry.technologies]
    )
    all_fact_text: dict[str, str] = {}
    for group in factbook.groups:
        for fact in group.bullets:
            all_fact_text[fact.id] = fact.text
        if group.technologies:
            all_fact_text[group.id] = " ".join(group.technologies)
    for skill in factbook.skills:
        all_fact_text[skill.id] = skill.name

    items = []
    earned = possible = 0
    for requirement in job.skill_requirements:
        possible += requirement.weight
        supporting = [fact_id for fact_id, text in all_fact_text.items() if contains_term(text, requirement.name)]
        if contains_term(shown_text, requirement.name) and contains_term(extracted_text, requirement.name):
            status = "SHOWN"
            earned += requirement.weight
        elif supporting:
            status = "AVAILABLE_NOT_SHOWN"
        else:
            status = "NO_RECORDED_EVIDENCE"
        items.append(
            {
                "name": requirement.name,
                "importance": requirement.importance,
                "status": status,
                "supporting_fact_ids": supporting[:10],
            }
        )
    return {
        "score": round(100 * earned / possible) if possible else None,
        "requirements": items,
        "note": (
            "Coverage counts only requirements visible in the exported file and backed by your "
            "recorded facts. Requirements without recorded evidence were not added, and that is not a "
            "judgment of your ability."
        ),
    }


def eligibility(job: JobSnapshot) -> dict:
    # The existing fit/alignment services deliberately do not evaluate legal and
    # policy terms; tailoring keeps the same boundary.
    return {
        "status": "UNKNOWN",
        "requirements": list(job.eligibility_requirements) + list(job.education_requirements),
        "note": "Eligibility and education requirements are shown for manual review and are not evaluated.",
    }


def full_report(
    document: ResumeDocument,
    factbook: FactBook,
    job: JobSnapshot,
    pdf_bytes: bytes,
    docx_bytes: bytes,
    *,
    max_pages: int,
    substitutions: list[str],
) -> dict:
    pdf = check_file(pdf_bytes, "PDF", document, max_pages=max_pages)
    docx = check_file(docx_bytes, "DOCX", document, max_pages=max_pages)
    if substitutions:
        pdf["checks"].append(
            _check("font_transliteration", "extraction", "low", "warn", characters=sorted(set(substitutions))[:20])
        )
    parse_blockers = [
        f"{report['format']}:{item['id']}"
        for report in (pdf, docx)
        for item in report["checks"]
        if item["severity"] == "high" and item["status"] == "fail"
    ]
    parseability = min(pdf["score"], docx["score"])
    format_checks = [item for item in pdf["checks"] if item["category"] == "layout"]
    format_score = round(
        100 * sum({"pass": 1.0, "warn": 0.5, "fail": 0.0}[item["status"]] for item in format_checks) / len(format_checks)
    ) if format_checks else 0
    return {
        "rubric_version": RUBRIC_VERSION,
        "proxy_notice": PROXY_NOTICE,
        "parseability": {
            "score": parseability,
            "ready_threshold": READY_PARSEABILITY,
            "blockers": parse_blockers,
            "pdf": pdf,
            "docx": docx,
        },
        "format": {"score": format_score},
        "coverage": coverage(document, factbook, job, pdf["extracted_text"]),
        "eligibility": eligibility(job),
    }


def is_ready(report: dict) -> bool:
    parse = report["parseability"]
    return not parse["blockers"] and parse["score"] >= parse["ready_threshold"]
