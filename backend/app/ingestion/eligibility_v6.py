"""Current Canadian policy with visible bilingual facts and related CS roles.

French interpretation is an ephemeral lexical projection, never source content
or a replacement observation. Every positive gate still needs visible official
evidence. Historical v3/v4/v5 modules remain immutable migration dependencies.
"""

from __future__ import annotations

import re
from dataclasses import replace
from types import SimpleNamespace

from backend.app.ingestion import eligibility_v4 as v4
from backend.app.ingestion import eligibility_v5 as v5
from backend.app.ingestion import scope_v3 as scope
from backend.app.ingestion.normalization import title_facts

POLICY_VERSION = "canada-undergrad-2027-v6"
EligibilityStatus = v4.EligibilityStatus
EligibilityDecision = v4.EligibilityDecision
MINIMUM_TERM_YEAR = v4.MINIMUM_TERM_YEAR
NEEDS_VERIFICATION_REASONS = v5.NEEDS_VERIFICATION_REASONS | {
    "TECHNICAL_RESPONSIBILITIES_UNVERIFIED", "WORK_TERM_CONFLICT", "APPLICATION_DEADLINE_PASSED",
    "APPLICATION_OPEN_UNVERIFIED",
    "PROVIDER_IDENTITY_CONFLICT", "CONFLICTING_OFFICIAL_STATUS",
}
visible_evidence_text = v5.visible_evidence_text

# Existing local enrichment code imports these expressions. They remain frozen
# exclusions; v6 additionally excludes cyber-only titles in ``_scope``.
HELPDESK_OR_UNRELATED_IT_RE = v4.HELPDESK_OR_UNRELATED_IT_RE
EXTRA_CYBER_RE = v4.EXTRA_CYBER_RE
EXTRA_QA_RE = v4.EXTRA_QA_RE
GAMING_INDUSTRY_RE = v4.GAMING_INDUSTRY_RE
NEW_GRAD_TITLE_RE = v4.NEW_GRAD_TITLE_RE
INTERN_COOP_TITLE_RE = v4.INTERN_COOP_TITLE_RE
GRADUATE_ONLY_RE = v4.GRADUATE_ONLY_RE
CLOSED_TEXT_RE = v4.CLOSED_TEXT_RE
NON_WORK_DATE_CLAUSE_RE = v4.NON_WORK_DATE_CLAUSE_RE

_LEXICON = (
    (r"\bsoutien informatique\b|\bsupport informatique\b|\bassistance informatique\b", "IT support"),
    (r"\bd[ée]veloppeu(?:r|se)s?\s+(?:de\s+)?logiciel(?:le)?s?\b", "software developer"),
    (r"\bd[ée]veloppement (?:de )?logiciel\b|\bg[ée]nie logiciel\b", "software engineering"),
    (r"\bing[ée]nieur(?:e)?s? (?:en )?logiciel\b", "software engineer"),
    (r"\bg[ée]nie informatique\b|\bing[ée]nieur(?:e)?s? (?:en )?informatique\b", "computer engineering"),
    (r"\bcybers[ée]curit[ée]\b|\bs[ée]curit[ée] informatique\b", "cybersecurity"),
    (r"\bsciences? (?:de l['’])?informatique(?:s)?\b", "computer science"),
    (r"\bintelligence artificielle\b", "artificial intelligence"),
    (r"\bapprentissage (?:automatique|machine)\b", "machine learning"),
    (r"\bscience des donn[ée]es\b", "data science"),
    (r"\bing[ée]nierie des donn[ée]es\b", "data engineering"),
    (r"\bt[ée]l[ée]travail\b|\b[àa] distance\b", "remote"),
    (r"\bcolombie[- ]britannique\b", "British Columbia"),
    (r"\bnouveau[- ]brunswick\b", "New Brunswick"),
    (r"\bnouvelle[- ][ée]cosse\b", "Nova Scotia"),
    (r"\bterre[- ]neuve[- ]et[- ]labrador\b", "Newfoundland and Labrador"),
    (r"\b[îi]le[- ]du[- ]prince[- ][ée]douard\b", "Prince Edward Island"),
    (r"\bterritoires du nord[- ]ouest\b", "Northwest Territories"),
    (r"\bam[ée]rique du nord\b", "North America"),
    (r"\b[ée]tats[- ]unis\b", "United States"),
    (r"\bnouveaux dipl[ôo]m[ée]s\b|\bnouveau dipl[ôo]m[ée]\b", "new grad"),
    (r"\bdate limite (?:de (?:candidature|candidatures|postulation))?\b", "application deadline"),
    (r"\bpostuler avant\b", "apply by"),
    (r"\bcandidatures?\b", "applications"),
    (r"\b(?:date (?:pr[ée]vue )?de )?diplomation\b|\bobtention (?:du|de votre) dipl[ôo]me\b", "graduation"),
    (r"\b(?:offre )?publi[ée]e?\b|\baffich[ée]e?\b", "posted"),
    (r"\bstagiaires?\b", "internship"),
    # English deployment/project "stage" is not an internship relationship.
    (r"\bstage\b(?=\s+(?:en|de|au|[àa]|hiver|printemps|[ée]t[ée]|automne|coop[ée]ratif)\b)", "internship"),
    (r"\b(?:le|un|votre|ce) stage\b", "internship"),
    (r"\bhiver\b", "Winter"), (r"\bprintemps\b", "Spring"),
    (r"\b[ée]t[ée]\b", "Summer"), (r"\bautomne\b", "Fall"),
    (r"\bjanvier\b", "January"), (r"\bf[ée]vrier\b", "February"),
    (r"\bmars\b", "March"), (r"\bavril\b", "April"), (r"\bmai\b", "May"),
    (r"\bjuin\b", "June"), (r"\bjuillet\b", "July"), (r"\bao[ûu]t\b", "August"),
    (r"\bseptembre\b", "September"), (r"\boctobre\b", "October"),
    (r"\bnovembre\b", "November"), (r"\bd[ée]cembre\b", "December"),
    (r"\bcommence(?:nt|ra)?\b|\bd[ée]bute(?:nt|ra)?\b", "starting"),
    (r"\b[ée]tudiant(?:e)?s?\b", "student"),
    (r"\binscrit(?:e)?s?\b", "enrolled"),
    (r"\bpoursuiv(?:re|ant|ez|ent)\b|\bpoursui(?:t|s)\b|\bpr[ée]par(?:ant|ez)\b|\ben cours\b", "pursuing"),
    (r"\bbaccalaur[ée]at\b|\bpremier cycle\b", "bachelor"),
    (r"\bma[îi]trise\b", "master's"), (r"\bdoctorat\b|\bdoctoral(?:e)?\b", "PhD"),
    (r"\bdeuxi[èe]me cycle\b", "master's"), (r"\btroisi[èe]me cycle\b", "PhD"),
    (r"\buniquement\b|\bseulement\b", "only"),
    (r"\bobligatoire\b|\bexig[ée]e?\b|\brequis(?:e)?\b", "required"),
    (r"\bpr[ée]f[ée]r[ée]e?\b|\bun atout\b", "preferred"),
    (r"\bou\b", "or"),
    (r"\b(?:accompagn(?:er|erez|ent)|soutenir|aider|encadrer)\b", "support"),
    (r"\b(?:remboursement|frais de scolarit[ée])\b", "tuition reimbursement"),
    (r"\bcours\b", "courses"), (r"\bformation\b", "training"),
    (r"\bd[ée]velopperez\b", "will develop"),
    (r"\b(?:d[ée]velopper|d[ée]veloppant)\b", "develop"),
    (r"\bvous devez\b", "you must"), (r"\bvous\b", "you"),
    (r"\bconcevoir\b", "design"), (r"\b(?:programmer|[ée]crire)\b", "write"),
    (r"\bautomatiser\b", "automate"), (r"\banalyser\b", "analyse"),
    (r"\btester\b", "test"), (r"\bd[ée]boguer\b", "debug"),
    (r"\boutils de s[ée]curit[ée]\b", "security tools"),
    (r"\bsyst[èe]mes embarqu[ée]s\b", "embedded systems"),
    (r"\bmicrologiciels?\b", "firmware"),
    (r"\btemps plein\b", "full-time"), (r"\bmois\b", "months"),
)
_TRANSLATIONS = tuple((re.compile(pattern, re.I), value) for pattern, value in _LEXICON)
# French words that are also ordinary English words. Rewriting them in English
# text would corrupt facts ("Software Tester" -> "Software test", "Programmer"
# -> "write", "Mars rover" -> "March rover"). They are interpreted only inside a
# clause that independently looks French.
_ENGLISH_COLLISIONS = frozenset({
    r"\b(?:programmer|[ée]crire)\b", r"\btester\b", r"\banalyser\b", r"\bformation\b",
    r"\bmars\b", r"\bcommence(?:nt|ra)?\b|\bd[ée]bute(?:nt|ra)?\b", r"\bcours\b",
    r"\b(?:offre )?publi[ée]e?\b|\baffich[ée]e?\b",
})
_FRENCH_SIGNAL = re.compile(
    r"[àâçéèêëîïôûùüÿœ]|\b(?:les|des|du|au|aux|vous|nous|avec|pour|dans|une|est|sont|et|le|la)\b", re.I)
_TRANSLATIONS = tuple((pattern, value, pattern.pattern in _ENGLISH_COLLISIONS) for pattern, value in _TRANSLATIONS)
# English phrases that carry dates unrelated to the work term. The frozen v4
# expression only recognises "apply by"; v6 strips these clauses before term
# extraction so deadlines/founding dates can never become a work term.
_NON_WORK_DATE_V6 = re.compile(
    r"\b(?:apply (?:before|until|no later than|prior to|by)|deadline|"
    r"applications? (?:close|closes|closed|closing|are due|due|deadline|period|window)|"
    r"application deadline|closing date|due date|closes? on|accepting applications until|"
    r"posted|published|founded|established|incorporated|since \d{4}|"
    r"expected to graduate|graduat(?:e|ing|ion)|class of|degree completion|copyright|©)\b", re.I)
_FRENCH_NEGATIVE = re.compile(
    r"\b(?:ne|n['’])[^.;\n]{0,35}\bpas\s+(?:[êe]tre\s+)?(?:actuellement\s+)?inscrit(?:e)?s?\b|"
    r"\bpas\s+(?:actuellement\s+)?inscrit(?:e)?s?\b", re.I)


def interpret_title(value: str | None) -> str:
    """Interpret only explicit visible phrases; keep original facts untouched."""
    text = visible_evidence_text(value or "").replace("’", "'")
    text = _FRENCH_NEGATIVE.sub("not enrolled", text)
    text = re.sub(r"\b(?:ne\s+)?poursuiv(?:re|ant|ez|ent)\s+pas\b", "not pursuing", text, flags=re.I)
    text = re.sub(r"\bpas besoin (?:d'[êe]tre|de rester)\s+inscrit(?:e)?s?\b", "not enrolled", text, flags=re.I)
    text = re.sub(r"\b(?:aucun|pas de) baccalaur[ée]at (?:requis|exig[ée])\b", "bachelor not required", text, flags=re.I)
    text = re.sub(r"\b(?:baccalaur[ée]at) (?:non requis|n'est pas requis)\b", "bachelor not required", text, flags=re.I)
    text = re.sub(r"\bne sont pas admissibles\b|\bnon admissibles\b", "not eligible", text, flags=re.I)
    text = re.sub(r"\btitulaire d'un baccalaur[ée]at\b|\bbaccalaur[ée]at (?:compl[ée]t[ée]|termin[ée])\b", "holding a bachelor degree", text, flags=re.I)
    text = re.sub(r"\bcours de baccalaur[ée]at\b", "bachelor courses", text, flags=re.I)
    text = re.sub(r"\b(?:le )?poste est (?:combl[ée]|ferm[ée])\b|\bn'accepte plus (?:de )?candidatures\b", "position has been filled", text, flags=re.I)
    clauses = re.split(r"([.;\n]+)", text)
    for index in range(0, len(clauses), 2):
        clause = clauses[index]
        french_clause = bool(_FRENCH_SIGNAL.search(clause))
        for pattern, replacement, collision in _TRANSLATIONS:
            if collision and not french_clause:
                continue
            clause = pattern.sub(replacement, clause)
        clauses[index] = clause
    return "".join(clauses)


def _strip_non_work_dates(text: str | None) -> str | None:
    """Remove whole clauses whose dates describe deadlines, founding, etc."""
    if not text:
        return text
    parts = re.split(r"([.;\n]+)", text)
    kept = [part if index % 2 or not _NON_WORK_DATE_V6.search(part) else ""
            for index, part in enumerate(parts)]
    return "".join(kept)


class _InterpretedRecord:
    def __init__(self, record):
        self.record = record

    def __getattr__(self, name):
        value = getattr(self.record, name)
        if name == "locations" and value is not None:
            return tuple(interpret_title(item) for item in value) if not isinstance(value, str) else (interpret_title(value),)
        if name in {"title", "role", "description", "qualification_evidence", "evidence", "term_evidence", "duration"}:
            return interpret_title(value) if value is not None else value
        if name == "metadata" and value is not None:
            graduation = (value.get("graduation_eligibility") if isinstance(value, dict)
                          else getattr(value, "graduation_eligibility", None))
            return {"graduation_eligibility": interpret_title(graduation)}
        if name == "eligibility_requirements" and value:
            return tuple({"requirement_type": (item.get("requirement_type") if isinstance(item, dict)
                                               else getattr(item, "requirement_type", None)),
                          **{field: interpret_title(item.get(field) if isinstance(item, dict) else getattr(item, field, None))
                             for field in ("description", "value")}} for item in value)
        return value


def interpret_record(record):
    return record if isinstance(record, _InterpretedRecord) else _InterpretedRecord(record)


def normalize_locations(locations):
    return v4.normalize_locations(tuple(interpret_title(item) for item in locations or ()))


def geography(locations):
    return scope.geography(normalize_locations(locations))


def extract_year_matches(text: str, *, allow_bare_year: bool = False):
    return v4.extract_year_matches(interpret_title(text), allow_bare_year=allow_bare_year)


_ENROLLED_BULLET = re.compile(
    r"\b(?:currently\s+)?(?:enrolled|enrolling|enroled|registered|attending|pursuing)\b", re.I)
_UNDERGRAD_DEGREE_BULLET = re.compile(
    r"\b(?:undergrad(?:uate)?|bachelor'?s?|baccalaur[ée]at)\b", re.I)
_BULLET_PAST_OR_GRAD = re.compile(
    r"\b(?:completed|earned|holding)\s+(?:an?\s+)?(?:bachelor|undergrad|degree|master|phd|diplom)|"
    r"\b(?:graduate|master'?s?|masters|phd|doctoral|mba|law|med|postgrad)\b", re.I)
_YEAR_STANDING_UNDERGRAD = re.compile(
    r"\b(?:2nd|3rd|4th|second|third|fourth)(?:\s*(?:or|/|to|-)\s*(?:3rd|4th|third|fourth))?"
    r"[\s-]+year\b[^.;\n]{0,55}\b(?:undergrad(?:uate)?|cs|computer\s+science|"
    r"software\s+engineering|computer\s+engineering|engineering|bachelor'?s?|honours?|students?)\b",
    re.I,
)


def _extract_clean_term(clean_title: str, clean_term_evidence: str | None, clean_texts: tuple[str | None, ...]):
    matches: list[tuple[int, str]] = []
    if clean_term_evidence:
        matches.extend(v4.extract_year_matches(clean_term_evidence, allow_bare_year=True))
    if clean_title:
        matches.extend(v4.extract_year_matches(clean_title))
    if not matches:
        for text in clean_texts:
            if text:
                matches.extend(v4._description_term_matches(text))
    if not matches:
        return "UNKNOWN", False, False
    eligible = [(year, label) for year, label in matches if year >= MINIMUM_TERM_YEAR]
    if eligible:
        seasonal = [label for _, label in eligible if not label.isdigit()]
        return (seasonal[0] if seasonal else eligible[0][1]), True, False
    return matches[0][1], False, True


def extract_term(title: str, term_evidence: str | None = None, texts: tuple[str | None, ...] = ()):
    clean_title = _strip_non_work_dates(interpret_title(title)) or ""
    clean_term_evidence = _strip_non_work_dates(interpret_title(term_evidence))
    clean_texts = tuple(_strip_non_work_dates(interpret_title(text)) for text in texts)
    if _work_term_conflict(clean_title, clean_term_evidence, clean_texts):
        return "UNKNOWN", False, False
    return _extract_clean_term(clean_title, clean_term_evidence, clean_texts)


def graduate_only(title: str, texts: tuple[str | None, ...] = ()) -> bool:
    return v4.graduate_only(interpret_title(title), tuple(interpret_title(text) for text in texts))


def positive_undergraduate_evidence(record) -> bool:
    # v5's English safeguards cannot recognize French negation or historical
    # student status. Check original visible clauses before lexical projection;
    # never let a translated degree/student pair turn a denial into proof.
    original = record.record if isinstance(record, _InterpretedRecord) else record
    raw_texts = [v5._normalize(value) for value in v5._texts(original)]
    if any(_FRENCH_EXCLUDED_UNDERGRAD.search(value) for value in raw_texts):
        return False
    qualified: list[str] = []
    year_standing_ok = False
    for text in raw_texts:
        for clause in re.split(r"[.;\n\r]+", text):
            if not _FRENCH_NON_PROOF.search(clause) and not _PAST_ENROLLMENT.search(clause):
                interpreted = interpret_title(clause)
                qualified.append(interpreted)
                if (
                    _YEAR_STANDING_UNDERGRAD.search(interpreted)
                    and not _BULLET_PAST_OR_GRAD.search(interpreted)
                    and not v5._BENEFITS.search(interpreted)
                    and not v5._NOT_REQUIRED.search(interpreted)
                    and not v5._PAST_STATUS.search(interpreted)
                    and not v5._OTHER_PEOPLE.search(interpreted)
                ):
                    year_standing_ok = True
    # Pair consecutive short qualification bullets when one states active school
    # enrollment and the very next specifies an Undergraduate/Bachelor's degree.
    expanded = list(qualified)
    for idx in range(len(qualified) - 1):
        c1, c2 = qualified[idx].strip(), qualified[idx + 1].strip()
        if not c1 or not c2 or len(c1) > 140 or len(c2) > 140:
            continue
        if any(
            _BULLET_PAST_OR_GRAD.search(part)
            or v5._PAST_STATUS.search(part)
            or v5._NOT_REQUIRED.search(part)
            or v5._BENEFITS.search(part)
            or v5._OTHER_PEOPLE.search(part)
            for part in (c1, c2)
        ):
            continue
        if ((_ENROLLED_BULLET.search(c1) and _UNDERGRAD_DEGREE_BULLET.search(c2))
                or (_UNDERGRAD_DEGREE_BULLET.search(c1) and _ENROLLED_BULLET.search(c2))):
            expanded.append(f"{c1} {c2}")
    norm_title = interpret_title(getattr(original, "title", ""))
    if v5.positive_undergraduate_evidence(SimpleNamespace(title=norm_title, description="\n".join(expanded))):
        return True
    if not year_standing_ok:
        return False
    all_norm = [norm_title, *(interpret_title(t) for t in raw_texts)]
    return not any(v5._EXCLUDED.search(re.sub(r"\s+", " ", item)) for item in all_norm)


_FRENCH_DEGREE = r"(?:baccalaur[ée]at|premier cycle)"
_FRENCH_EXCLUDED_UNDERGRAD = re.compile(
    rf"\b{_FRENCH_DEGREE}\b[^.;\n]{{0,80}}\b(?:exclu(?:e)?s?|non admissibles?)\b|"
    rf"\b(?:ne|n')?\s*recrut(?:ons|ez|ent|e)\s+pas\b[^.;\n]{{0,80}}\b{_FRENCH_DEGREE}\b|"
    rf"\bpas\s+(?:au|en|dans (?:un|le))\s+{_FRENCH_DEGREE}\b", re.I)
_FRENCH_NON_PROOF = re.compile(
    rf"\b(?:ancien(?:ne)?s?|ex[- ])\s+[ée]tudiant(?:e)?s?\b[^.;\n]{{0,80}}\b{_FRENCH_DEGREE}\b|"
    r"\b(?:ne|n')[^.;\n]{0,65}\b(?:pas|plus|jamais)\b[^.;\n]{0,65}"
    r"\b(?:[ée]tudiant(?:e)?s?|inscrit(?:e)?s?|poursuiv\w*|baccalaur[ée]at)\b|"
    rf"\b(?:avez|ont|ayant|avoir|d[ée]j[àa])\b[^.;\n]{{0,25}}\b(?:termin[ée]|compl[ée]t[ée]|obtenu)\b"
    rf"[^.;\n]{{0,40}}\b{_FRENCH_DEGREE}\b|"
    rf"\b{_FRENCH_DEGREE}\b[^.;\n]{{0,60}}\b(?:ne|n')[^.;\n]{{0,30}}\b(?:pas|plus)\b|"
    rf"\b(?:offrons|offert(?:e)?s?|re[çc]oivent|recevez|b[ée]n[ée]fic\w*)\b"
    rf"[^.;\n]{{0,60}}\b(?:formation|cours|bourses?|remboursement)\b[^.;\n]{{0,80}}\b{_FRENCH_DEGREE}\b|"
    rf"\b(?:[ée]tiez|[ée]tait|[ée]taient|autrefois|auparavant|pr[ée]c[ée]demment)\b"
    rf"[^.;\n]{{0,80}}\b{_FRENCH_DEGREE}\b|"
    rf"\b{_FRENCH_DEGREE}\b[^.;\n]{{0,30}}\b(?:obtenu|termin[ée]|compl[ée]t[ée])\b",
    re.I)
_PAST_ENROLLMENT = re.compile(
    r"\b(?:previously|formerly|once|used to be|were|was|had been|have been)\b"
    r"[^.;\n]{0,50}\b(?:enrolled|pursuing|studying|registered)\b", re.I)


_RELATED_CS_TITLE = re.compile(
    # Computer engineering, embedded systems, systems programming, and data
    # science/analytics titles are ambiguous on their own, so assigned
    # coding/software/firmware duties are required. Hardware/software
    # integration is never a reason to exclude them.
    r"\b(?:computer engineer(?:ing)?|embedded systems?|"
    r"embedded (?:intern|co[ -]?op|developer|engineer(?:ing)?)|"
    r"firmware (?:intern|co[ -]?op|developer)|systems? programm(?:er|ing)|"
    r"data (?:science|analytics)|software development (?:intern|co[ -]?op|student)|"
    r"artificial intelligence (?:intern|co[ -]?op)|"
    r"g[ée]nie informatique|syst[èe]mes? embarqu[ée]s?)\b", re.I)
# Cybersecurity-only roles are outside the product scope (frozen v3/v4
# contract). Coding duties never re-admit them. French titles are matched after
# lexical interpretation ("cybersécurité" -> "cybersecurity").
_CYBER_ONLY_TITLE = re.compile(
    rf"(?:{scope._CYBER_SPECIALIST.pattern})|(?:{EXTRA_CYBER_RE.pattern})|"
    r"\b(?:soc (?:intern|co[ -]?op)|grc (?:analyst|intern)|"
    r"security (?:operations|compliance|governance|intern|co[ -]?op|specialist)|"
    r"offensive security|defensive security|incident response|"
    r"cyber (?:intern|co[ -]?op|analyst|engineer|specialist))\b", re.I)
# A mixed title whose head role is core software/AI/data/cloud development
# (e.g. "Software Developer Intern - Security Platform") is not cyber-only.
# It must still show assigned technical duties before publication.
_CORE_DEV_TITLE = re.compile(
    r"\b(?:software (?:developer|engineer(?:ing)?|development)|(?:back|front)[ -]?end (?:developer|engineer)|"
    r"full[ -]?stack (?:developer|engineer)|(?:machine learning|ml|ai|llm) (?:engineer|developer)|"
    r"data (?:engineer|scientist)|(?:cloud|devops|platform|infrastructure) (?:engineer|developer)|"
    r"embedded software (?:engineer|developer))\b", re.I)
_FINANCE_ONLY_TITLE = re.compile(
    r"\b(?:finance|corporate finance|investment banking|equity research|portfolio management|"
    r"wealth management|tax|audit|actuarial|treasury|underwriting|financial planning)\b", re.I)
_RESPONSIBILITY = re.compile(
    r"\b(?:develop(?:ing)?|build(?:ing)?|implement(?:ing)?|design(?:ing)?|writ(?:e|ing)|test(?:ing)?|"
    r"debug(?:ging)?|program(?:ming)?|automat(?:e|ing)|analy[sz](?:e|ing)|research(?:ing)?|"
    r"integrat(?:e|ing)|deploy(?:ing)?|optimi[sz](?:e|ing)|architect(?:ing)?)\b"
    r"[^.;\n]{0,90}\b(?:source code|code|software|scripts?|python|c|c\+\+|c#|java|go|golang|rust|sql|"
    r"pytorch|tensorflow|firmware|embedded systems?|embedded software|microcontrollers?|device drivers?|"
    r"kernel|fpga|rtl|verilog|vhdl|apis?|services?|microservices?|backends?|frontends?|pipelines?|"
    r"data pipelines?|models?|algorithms?|databases?|hardware[/ ]software)\b", re.I)
_NON_DUTY = re.compile(
    r"\b(?:not|never|no|experience|experienced|knowledge|skills?|familiarity|proficiency|"
    r"train|training|courses?|optional|benefits?|reimbursement|exp[ée]rience|connaissances?|"
    r"comp[ée]tences?|formation|facultatif|avantages?)\b", re.I)
_PERMANENT_TITLE = re.compile(r"\b(?:permanent|indeterminate|dur[ée]e ind[ée]termin[ée]e)\b", re.I)
_DUTY_SUBJECT = re.compile(
    r"\s*(?:[-*•]\s*)?(?:in this role,?\s+)?"
    r"(?:(?:(?:your )?responsibilities?(?: include| involve)?|this role (?:includes|involves))\s*:?\s*)?"
    r"(?:(?:you(?:'ll| will| would| must| are responsible for| are expected to)?|"
    r"(?:the )?(?:intern|student)s? (?:will|must)|help(?: to)?|contribute to)\s+)?"
    r"(?:collaborat(?:e|ing) with [a-z /]{1,35}\s+(?:to|and)\s+)?", re.I)
_LANGUAGE_DEVELOPER = re.compile(
    r"(?<!\w)(?:java|python|c\+\+|c#|golang|ruby|php|javascript|typescript|kotlin|scala|rust|\.net)"
    r"\s+(?:software )?(?:developer|engineer)(?:\b|$)", re.I)


def _assigned_technical_action(record) -> bool:
    """A role's assigned action, rather than company/customer background."""
    for value in (getattr(record, "description", None), getattr(record, "evidence", None)):
        for clause in re.split(r"[.;\n]+", value or ""):
            if _NON_DUTY.search(clause):
                continue
            for match in _RESPONSIBILITY.finditer(clause):
                if _DUTY_SUBJECT.fullmatch(clause[:match.start()]):
                    return True
    return False


def _technical_responsibilities(record) -> bool:
    return _assigned_technical_action(record)


_HISTORICAL_TERM = re.compile(
    r"\b(?:past|previous|historical|prior)\b[^.;\n]{0,35}\b(?:intern|co[ -]?op|program|experience|project)|"
    r"\bintern projects?\b|\b(?:was|were) (?:hosted|held)\b|\b(?:last year|previously)\b", re.I)
_WORK_START = re.compile(
    r"\b(?:start(?:s|ing)?|begin(?:s|ning)?|work term|employment term|commenc\w*)\b|"
    r"\bfull[- ]time\b[^.;\n]{0,50}\b(?:semester|term)\b|"
    r"\b(?:this|the|your)\s+(?:internship|co[ -]?op|placement)\b|"
    r"\b(?:internship|co[ -]?op|placement)\s+(?:will\s+)?(?:runs?|during|from|for|in)\b|"
    r"\b(?:Winter|Spring|Summer|Fall|Autumn)\s+20\d{2}\s+(?:semester|term|internship|co[ -]?op)\b", re.I)
_PROGRAM = re.compile(r"\b(?:internship|co[ -]?op) program\b", re.I)
_CLOSED_TITLE = re.compile(
    r"(?:^|[([]|\s[-–—:]\s)\s*(?:cancelled|canceled|closed|filled|withdrawn|not accepting applications|annul[ée]e?|ferm[ée]e?)\b", re.I)
_CURRENT_CLOSED = re.compile(
    r"\b(?:this|the)\s+(?:position|role|job|posting|internship|requisition)\s+"
    r"(?:is|has been)\s+(?:no longer open|closed|filled|canceled|cancelled|withdrawn)\b|"
    r"\b(?:ce|le) poste est (?:ferm[ée]|combl[ée]|annul[ée])\b|"
    r"\bno longer hiring for (?:this|the) (?:position|role|job|internship)\b|"
    r"\bapplications for (?:this|the) (?:internship|position|role|job) (?:are )?closed\b", re.I)
_CONDITIONAL_CLOSED = re.compile(r"\b(?:if|when|once|unless|may|might|will|would|past|previous|historical)\b", re.I)
_NOT_OFFERED = re.compile(
    r"\bwe (?:will not|won't|are not|aren't) (?:be )?offering (?:an? )?"
    r"(?:(?:Winter|Spring|Summer|Fall|Autumn) 20\d{2} )?internship\b", re.I)


def _closed_by_text(record) -> bool:
    title = record.title or ""
    if CLOSED_TEXT_RE.search(title) or _CLOSED_TITLE.search(title):
        return True
    title_years = set(re.findall(r"\b20\d{2}\b", title))
    for value in (getattr(record, "description", None), getattr(record, "evidence", None)):
        for clause in re.split(r"[.;\n]+", value or ""):
            if _CONDITIONAL_CLOSED.search(clause) or _HISTORICAL_TERM.search(clause):
                continue
            years = set(re.findall(r"\b20\d{2}\b", clause))
            if title_years and years and not title_years.intersection(years):
                continue
            if CLOSED_TEXT_RE.search(clause) or _CURRENT_CLOSED.search(clause):
                return True
    return False


def _work_term_conflict(title, term_evidence, texts) -> bool:
    """Conflicting actual work dates require review, unlike unrelated years.

    A concrete current start can disambiguate an old generic program sentence.
    A title alone cannot settle a conflicting actual semester/start date.
    """
    declared = set()
    for text, bare in ((title, False), (term_evidence, True)):
        if text and not _NON_WORK_DATE_V6.search(text):
            declared.update(year for year, _ in v4.extract_year_matches(text, allow_bare_year=bare))
    if len(declared) > 1:
        return True
    concrete = set()
    generic_program = set()
    for text in texts:
        for clause in re.split(r"[.;\n]+", text or ""):
            if _NON_WORK_DATE_V6.search(clause) or _HISTORICAL_TERM.search(clause):
                continue
            # End dates may cross a calendar year without contradicting starts.
            start_clause = re.split(r"\b(?:ending|ends|end date|until|through)\b", clause, maxsplit=1, flags=re.I)[0]
            if _WORK_START.search(start_clause):
                concrete.update(year for year, _ in v4.extract_year_matches(start_clause))
            elif _PROGRAM.search(start_clause):
                generic_program.update(int(value) for value in re.findall(r"\b20\d{2}\b", start_clause))
    if len(declared | concrete) > 1:
        return True
    reference = declared | concrete
    return bool(generic_program - reference) and not (declared and concrete == declared)


def _scope(record):
    title = record.title or ""
    role = getattr(record, "role", None) or "Unspecified"
    locations = v4.normalize_locations(getattr(record, "locations", ()) or ())
    body = "\n".join(text for text in (getattr(record, "description", None), getattr(record, "evidence", None)) if text)
    base = scope._technical_scope(SimpleNamespace(title=title, role=role, locations=locations,
        employment_type=getattr(record, "employment_type", None) or "UNSPECIFIED",
        career_level=getattr(record, "career_level", None) or "UNSPECIFIED", description=body))
    _, relationship, _ = title_facts(title)
    employment = relationship if relationship in {"INTERNSHIP", "CO_OP"} else base.employment_type
    if employment == "UNSPECIFIED" and re.search(r"\b(?:student|placement)\b", title, re.I):
        if re.search(r"\b(?:co[ -]?op|internship|work placement|cooperative education)\b", body, re.I):
            employment = "INTERNSHIP"
    has_canada = any(scope.geography((loc,)) == "CA" for loc in scope._split_location_values(locations))
    has_core_dev = bool(_CORE_DEV_TITLE.search(title))
    has_security_signal = bool(_CYBER_ONLY_TITLE.search(f"{title} | {role}") or re.search(r"\bsecurity\b", f"{title} | {role}", re.I))
    cyber_only = bool(_CYBER_ONLY_TITLE.search(f"{title} | {role}")) and not has_core_dev
    mixed_security = has_security_signal and has_core_dev and not cyber_only
    related_cs = (bool(_RELATED_CS_TITLE.search(f"{title} | {role}")) and not base.technical) or mixed_security
    language_developer = bool(_LANGUAGE_DEVELOPER.search(title))
    technical = (_technical_responsibilities(record) if related_cs or language_developer else base.technical)
    texts = (getattr(record, "description", None), getattr(record, "evidence", None))
    reason = "accepted"
    # Known contrary facts stay exclusions. Missing facts can be retained for
    # verification, after unrelated roles and permanent jobs have been removed.
    if not has_canada and (base.geography in {"US", "OUTSIDE"} or
                           (locations and all(v4._explicitly_outside(loc) for loc in locations))):
        reason = "OUTSIDE_CANADA"
    elif v4.graduate_only(title, texts):
        reason = "GRADUATE_ONLY"
    elif HELPDESK_OR_UNRELATED_IT_RE.search(title):
        reason = "HELPDESK_OR_UNRELATED_IT"
    elif cyber_only:
        reason = "CYBER_SPECIALIST"
    elif scope._GAME_SPECIALIST.search(title) or GAMING_INDUSTRY_RE.search(f"{title} | {role}") or re.search(r"\bgaming[- ]industry\b|\bgame development\b", body, re.I):
        reason = "GAME_SPECIALIST"
    elif scope._QA_ONLY_SPECIALIST.search(title) or EXTRA_QA_RE.search(title):
        reason = "QA_ONLY_SPECIALIST"
    elif scope._NONTECH.search(title) or re.search(r"\bbusiness develop(?:er|ment)\b", title, re.I) or (_FINANCE_ONLY_TITLE.search(title) and not has_core_dev and not base.technical):
        reason = "NONTECHNICAL_ROLE"
    elif _PERMANENT_TITLE.search(title) or (NEW_GRAD_TITLE_RE.search(title) and not INTERN_COOP_TITLE_RE.search(title)):
        reason = "NOT_INTERNSHIP_OR_COOP"
    elif not technical and not (related_cs or language_developer):
        reason = "NONTECHNICAL_ROLE"
    elif employment not in {"INTERNSHIP", "CO_OP"}:
        reason = "NOT_INTERNSHIP_OR_COOP"
    elif base.career_level in {"SENIOR", "STAFF", "PRINCIPAL", "LEAD"}:
        reason = "SENIORITY_CONFLICT"
    elif (related_cs or language_developer) and not technical:
        reason = "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"
    elif not has_canada:
        reason = "CANADA_UNVERIFIED"
    return replace(base, accepted=reason == "accepted", geography="CA" if has_canada else base.geography,
                   technical=technical, employment_type=employment,
                   career_level="STUDENT" if employment in {"INTERNSHIP", "CO_OP"} else base.career_level,
                   priority="VERY_HIGH" if employment in {"INTERNSHIP", "CO_OP"} else base.priority, reason=reason)


def evaluate(record) -> EligibilityDecision:
    """All content/open gates; interpretation never creates absent proof."""
    interpreted = interpret_record(record)
    base = _scope(interpreted)

    def decide(reason, term="UNKNOWN", verified=False):
        return EligibilityDecision(status_for_reason(reason), reason, term, verified, base.geography,
                                   base.employment_type, base.career_level, base.technical, POLICY_VERSION)

    source_status = (getattr(interpreted, "source_status", None) or "OPEN").upper()
    if source_status == "CLOSED" or _closed_by_text(interpreted):
        return decide("CLOSED_LISTING")
    if source_status == "UNAVAILABLE":
        return decide("SOURCE_UNAVAILABLE")
    if any(_NOT_OFFERED.search(getattr(interpreted, field, None) or "") for field in ("description", "evidence")):
        return decide("APPLICATION_OPEN_UNVERIFIED")
    if base.reason != "accepted":
        return decide(base.reason)
    clean_title = _strip_non_work_dates(interpreted.title) or ""
    term_evidence = _strip_non_work_dates(getattr(interpreted, "term_evidence", None))
    term_texts = tuple(_strip_non_work_dates(getattr(interpreted, field, None)) for field in ("evidence", "description", "duration"))
    if _work_term_conflict(clean_title, term_evidence, term_texts):
        return decide("WORK_TERM_CONFLICT")
    term, verified, before_target = _extract_clean_term(clean_title, term_evidence, term_texts)
    if before_target:
        return decide("UNSUPPORTED_TERM_BEFORE_2027", term)
    if not verified:
        return decide("TERM_REVIEW_REQUIRED", term)
    if not positive_undergraduate_evidence(record):
        return decide("UNDERGRADUATE_UNVERIFIED", term, True)
    return decide("accepted", term, True)


def classify_job(record):
    """Bounded Canada-only intake, independent of publication readiness.

    Acceptance here is permission to ingest an observation, not publication.
    Missing term/undergraduate evidence is checked by ``evaluate`` after intake.
    Unknown geography stays outside shared ingestion until discovery verifies
    Canada; otherwise global boards transfer thousands of unverified records.
    Relevant closed observations still reach canonical lifecycle reconciliation.
    """
    interpreted = interpret_record(record)
    base = _scope(interpreted)
    reviewable_technical = base.reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED" and base.geography == "CA"
    return replace(base, accepted=base.accepted or reviewable_technical)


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


def status_for_reason(reason: str) -> str:
    if reason == "SOURCE_UNAVAILABLE":
        return EligibilityStatus.SOURCE_UNAVAILABLE
    if reason in NEEDS_VERIFICATION_REASONS:
        return EligibilityStatus.NEEDS_VERIFICATION
    return v4.status_for_reason(reason)


def publication_status(*, scope_eligible: bool | None, scope_reason: str | None,
                       scope_policy_version: str | None, lifecycle: str) -> str:
    if lifecycle == "CLOSED":
        return EligibilityStatus.CLOSED
    if scope_policy_version != POLICY_VERSION or scope_eligible is None:
        return EligibilityStatus.NEEDS_VERIFICATION
    if scope_eligible:
        return (EligibilityStatus.VERIFIED_ELIGIBLE_OPEN if lifecycle == "ACTIVE"
                else EligibilityStatus.SOURCE_UNAVAILABLE)
    if scope_reason == "accepted":
        return EligibilityStatus.NEEDS_VERIFICATION
    return status_for_reason(scope_reason or "REVERIFY_REQUIRED")
