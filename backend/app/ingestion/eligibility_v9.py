"""Current Canadian policy: v8 with a wider technical-role gate.

Owner decision (2026-11-28): the role gate rejected plainly technical student postings
("Engineering AI Development", "IT Business Application Development", "ASIC Verification
Intern", "Quantitative Trading Analyst", "AI Automation Co-op"...). A title that names
technical work is now evaluated as a software role; titles about another engineering
discipline or a business function, with no computing work named, stay excluded. Every
other v8 gate (Canada, term, seniority, internship / co-op / new grad, closed) is unchanged.

Rows scoped under v8 stay published: v8 never accepted anything v9 would reject.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import replace
from types import SimpleNamespace

from backend.app.ingestion import eligibility_v8 as v8

POLICY_VERSION = "canada-early-career-2027-v9"
ACCEPTED_VERSIONS = (POLICY_VERSION, v8.POLICY_VERSION)
EligibilityStatus = v8.EligibilityStatus
EligibilityDecision = v8.EligibilityDecision
MINIMUM_TERM_YEAR = v8.MINIMUM_TERM_YEAR
NEEDS_VERIFICATION_REASONS = v8.NEEDS_VERIFICATION_REASONS
visible_evidence_text = v8.visible_evidence_text
interpret_title = v8.interpret_title
interpret_record = v8.interpret_record
normalize_locations = v8.normalize_locations
geography = v8.geography
extract_year_matches = v8.extract_year_matches
extract_term = v8.extract_term
graduate_only = v8.graduate_only
positive_undergraduate_evidence = v8.positive_undergraduate_evidence
status_for_reason = v8.status_for_reason
HELPDESK_OR_UNRELATED_IT_RE = v8.HELPDESK_OR_UNRELATED_IT_RE
EXTRA_CYBER_RE = v8.EXTRA_CYBER_RE
EXTRA_QA_RE = v8.EXTRA_QA_RE
GAMING_INDUSTRY_RE = v8.GAMING_INDUSTRY_RE
INTERN_COOP_TITLE_RE = v8.INTERN_COOP_TITLE_RE
NEW_GRAD_TITLE_RE = v8.NEW_GRAD_TITLE_RE
GRADUATE_ONLY_RE = v8.GRADUATE_ONLY_RE
CLOSED_TEXT_RE = v8.CLOSED_TEXT_RE
NON_WORK_DATE_CLAUSE_RE = v8.NON_WORK_DATE_CLAUSE_RE

TECHNICAL_WORK = re.compile(
    r"\b(?:develop(?:er|ment)|engineer(?:ing)?|software|programm(?:er|ing)|coding|ai|ml|machine learning|"
    r"artificial intelligence|data|analytics|automation|it|information technology|systems?|"
    r"quant(?:itative)?|verification|asic|fpga|hardware|firmware|embedded|dev ?ops|sre|cloud|platform|"
    r"infrastructure|tools?|comput(?:er|ing|ational)|scientist|technical|technology|web|mobile|robotics|"
    r"applications?|network(?:ing)?|database|full[- ]?stack|front[- ]?end|back[- ]?end|digital|research(?:er)?)\b",
    re.IGNORECASE,
)
# Another discipline or business function, when the title names no computing work.
OTHER_DISCIPLINE = re.compile(
    r"\b(?:civil|mechanical|chemical|mining|geolog(?:y|ical)|petroleum|process|structural|environmental|"
    r"reservoir|drilling|geotechnical|metallurg\w*|materials|regulatory|safety|accounting|audit|marketing|"
    r"sales|legal|hr|human resources|finance|financial|compliance|market|clinical|medical|nursing|social|"
    r"psychology|education|policy|communications?)\b",
    re.IGNORECASE,
)
COMPUTING_WORK = re.compile(
    r"\b(?:software|develop(?:er|ment)|programm\w*|coding|ai|ml|machine learning|data|analytics|automation|"
    r"comput(?:er|ing|ational)|web|mobile|cloud|dev ?ops|full[- ]?stack|front[- ]?end|back[- ]?end|"
    r"quant(?:itative)?|asic|fpga|firmware|embedded|verification|application development|it)\b",
    re.IGNORECASE,
)
_RELAXED = {"NONTECHNICAL_ROLE", "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"}


# The posting's own role is a business one ("Marketing Intern, Machine Learning").
BUSINESS_ROLE = re.compile(
    r"\b(?:marketing|sales|recruit\w*|legal|accounting|finance|financial|hr|human resources|communications?)\s+"
    r"(?:intern(?:ship)?|co-?op|analyst|associate|specialist|coordinator|manager|representative)\b"
    r"|\b(?:conseill\w*|advis(?:or|er))\s+(?:trainee|stagiaire)\b",  # Sun Life "Advisor Trainee"
    re.IGNORECASE,
)


def technical_title(title: str | None) -> bool:
    title = title or ""
    if BUSINESS_ROLE.search(title) or not TECHNICAL_WORK.search(title):
        return False
    return not (OTHER_DISCIPLINE.search(title) and not COMPUTING_WORK.search(title))


def _as_software_role(record):
    """The same posting, evaluated as a software role (business words removed from the title)."""
    changes = {"role": "Software Engineer", "title": OTHER_DISCIPLINE.sub(" ", record.title or "").strip()}
    if hasattr(record, "model_copy"):
        return record.model_copy(update=changes)
    if dataclasses.is_dataclass(record):
        return replace(record, **{k: v for k, v in changes.items() if k in {f.name for f in dataclasses.fields(record)}})
    return SimpleNamespace(**{**vars(record), **changes})


QA_WORDS = re.compile(r"\b(?:quality assurance|qa|test(?:ing|er)?|sdet)\b", re.IGNORECASE)
# A QA title that also names building software ("Software Development, Quality Assurance and AI").
BUILDS_SOFTWARE = re.compile(
    r"\b(?:software develop\w*|developer|full[- ]?stack|back[- ]?end|front[- ]?end|data engineer\w*)\b",
    re.IGNORECASE,
)
_YEAR = re.compile(r"\b20\d{2}\b")
_SEASON_YEAR = re.compile(
    r"\b(?:summer|fall|autumn|winter|spring|january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\s*(?:of\s+|term\s+|,\s*)?20\d{2}\b|\b20\d{2}\s+(?:summer|fall|autumn|winter|spring)\b",
    re.IGNORECASE,
)


def _without_qa(record):
    title = QA_WORDS.sub(" ", record.title or "")
    changes = {"role": "Software Engineer", "title": " ".join(title.split())}
    if hasattr(record, "model_copy"):
        return record.model_copy(update=changes)
    if dataclasses.is_dataclass(record):
        return replace(record, **{k: v for k, v in changes.items() if k in {f.name for f in dataclasses.fields(record)}})
    return SimpleNamespace(**{**vars(record), **changes})


def _retry(decide, record, decision):
    title = getattr(record, "title", None) or ""
    if decision.reason in _RELAXED and technical_title(title):
        return decide(_as_software_role(record))
    if decision.reason == "QA_ONLY_SPECIALIST" and BUILDS_SOFTWARE.search(title):
        return decide(_without_qa(record))
    return decision


def _year_never_stated(record) -> bool:
    """A season with no year ("Intern (Summer)") was dated from when it was posted, not stated."""
    stated = " ".join(str(getattr(record, name, None) or "") for name in ("title", "term_evidence"))
    if _YEAR.search(stated):
        return False
    body = " ".join(str(getattr(record, name, None) or "") for name in ("description", "evidence"))
    return not _SEASON_YEAR.search(body)  # "Summer 2026" in the text is a stated term


# Places that are plainly outside Canada. A posting whose every location names one of
# them is outside Canada, not "Canada unverified" waiting for a person.
FOREIGN_PLACE = re.compile(
    r"\b(?:united states|usa|united kingdom|england|scotland|ireland|france|germany|switzerland|"
    r"netherlands|belgium|spain|portugal|italy|austria|poland|romania|czechia|czech republic|hungary|sweden|"
    r"norway|denmark|finland|israel|india|china|hong kong|taiwan|japan|korea|singapore|malaysia|indonesia|"
    r"philippines|vietnam|thailand|australia|new zealand|mexico|brazil|argentina|chile|colombia|costa rica|"
    r"south africa|egypt|nigeria|kenya|united arab emirates|saudi arabia|turkey|serbia|bulgaria|greece|ukraine)\b"
    r"|, (?:ny|wa|tx|ma|il|ga|nc|va|az|ut|pa|nj|fl|mn|oh|mi|md|dc)(?:, (?:us|usa))?$",
    re.IGNORECASE,
)


def _all_foreign(record) -> bool:
    places = [str(p) for p in (getattr(record, "locations", None) or ()) if str(p).strip()]
    return bool(places) and all(
        FOREIGN_PLACE.search(p) and not re.search(r"\bcanada\b", p, re.IGNORECASE) for p in places)


def _outside(record, decision):
    if decision.reason == "CANADA_UNVERIFIED" and _all_foreign(record):
        return replace(decision, status=status_for_reason("OUTSIDE_CANADA"), reason="OUTSIDE_CANADA")
    return decision


def evaluate(record) -> EligibilityDecision:
    decision = _outside(record, _retry(v8.evaluate, record, v8.evaluate(record)))
    if decision.reason == "UNSUPPORTED_TERM_BEFORE_2027" and _year_never_stated(record):
        # Same rule as v8 for an unstated term: an open posting is published, term unverified.
        decision = replace(decision, status=status_for_reason("accepted"), reason="accepted", term_verified=False)
    return replace(decision, policy_version=POLICY_VERSION)


def classify_job(record):
    return _outside(record, _retry(v8.classify_job, record, v8.classify_job(record)))


def scoped_records(records):
    retained = []
    for record in records:
        decision = classify_job(record)
        if decision.accepted:
            retained.append(record.model_copy(update={
                "employment_type": decision.employment_type,
                "hours_type": record.employment_type if record.employment_type in {"FULL_TIME", "PART_TIME"} else record.hours_type,
                "career_level": decision.career_level,
            }))
    return tuple(retained)


def publication_status(*, scope_eligible: bool | None, scope_reason: str | None,
                       scope_policy_version: str | None, lifecycle: str) -> str:
    if scope_policy_version in ACCEPTED_VERSIONS:
        scope_policy_version = v8.POLICY_VERSION
    return v8.publication_status(scope_eligible=scope_eligible, scope_reason=scope_reason,
                                 scope_policy_version=scope_policy_version, lifecycle=lifecycle)
