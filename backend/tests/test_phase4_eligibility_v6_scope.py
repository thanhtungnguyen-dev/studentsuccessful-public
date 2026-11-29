"""Adversarial v6 scope/evidence regressions (Phase 4 final completion).

Synthetic fixtures only; they never represent live job discoveries.
"""

from types import SimpleNamespace

import pytest

from backend.app.ingestion import eligibility_v6 as policy

BACHELOR = "Currently pursuing a Bachelor's degree in Computer Science."


def job(**changes):
    values = dict(title="Software Engineer Intern Summer 2027", role="Unspecified",
                  locations=("Toronto, ON",), employment_type="UNSPECIFIED",
                  career_level="UNSPECIFIED", source_status="OPEN", description=BACHELOR)
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("title,description", [
    ("Software Developer Co-op Winter 2027", BACHELOR),
    ("Backend Engineer Intern Summer 2027", BACHELOR),
    ("Frontend Developer Intern Fall 2027", BACHELOR),
    ("Full Stack Developer Co-op Summer 2027", BACHELOR),
    ("Machine Learning Engineer Intern Summer 2027", BACHELOR),
    ("LLM Engineer Intern Winter 2028", BACHELOR),
    ("Data Engineer Co-op Summer 2027", BACHELOR),
    ("Data Scientist Intern Summer 2027", BACHELOR),
    ("Cloud Engineer Intern Summer 2027", BACHELOR),
    ("DevOps Engineer Co-op Fall 2027", BACHELOR),
    ("Platform Engineer Intern Summer 2027", BACHELOR),
    ("Embedded Software Engineer Intern Summer 2027", BACHELOR),
    ("VR Developer Intern Summer 2027", BACHELOR + " Build medical training simulations."),
])
def test_in_scope_role_priorities_are_eligible_with_full_evidence(title, description):
    decision = policy.evaluate(job(title=title, description=description))
    assert decision.eligible, decision.reason


@pytest.mark.parametrize("title,reason", [
    ("QA Analyst Intern Summer 2027", "QA_ONLY_SPECIALIST"),
    ("Software Tester Co-op Winter 2027", "QA_ONLY_SPECIALIST"),
    ("IT Support Co-op Summer 2027", "HELPDESK_OR_UNRELATED_IT"),
    ("Service Desk Intern Summer 2027", "HELPDESK_OR_UNRELATED_IT"),
    ("Gameplay Programmer Intern Summer 2027", "GAME_SPECIALIST"),
    ("Sales Intern Summer 2027", "NONTECHNICAL_ROLE"),
    ("Marketing Co-op Summer 2027", "NONTECHNICAL_ROLE"),
    ("Accounting Intern Summer 2027", "NONTECHNICAL_ROLE"),
    ("New Grad Software Engineer 2027", "NOT_INTERNSHIP_OR_COOP"),
    ("Software Engineer", "NOT_INTERNSHIP_OR_COOP"),
    ("Cybersecurity Analyst Co-op Summer 2027", "CYBER_SPECIALIST"),
])
def test_out_of_scope_roles_are_never_eligible(title, reason):
    decision = policy.evaluate(job(title=title, description=f"{BACHELOR} Write Python code."))
    assert decision.reason == reason
    assert not decision.eligible


def test_vr_gaming_role_is_excluded_but_non_gaming_vr_is_not():
    gaming = job(title="VR Developer Intern Summer 2027",
                 description=f"{BACHELOR} Join our video game studio in game development.")
    assert policy.evaluate(gaming).reason == "GAME_SPECIALIST"


@pytest.mark.parametrize("title", [
    "Software Developer Intern - Security Platform Summer 2027",
    "Software Engineer Co-op, Cybersecurity Products Winter 2027",
])
def test_mixed_title_with_core_dev_head_requires_assigned_coding_duties(title):
    assert policy.evaluate(job(title=title, description=f"{BACHELOR} Build backend services in Go.")).eligible
    vague = policy.evaluate(job(title=title, description=f"{BACHELOR} Attend security awareness meetings."))
    assert vague.reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"


@pytest.mark.parametrize("title", [
    "Security Analyst / Software Intern Summer 2027",
    "Cybersecurity and IT Intern Summer 2027",
])
def test_mixed_title_without_core_dev_head_remains_cyber_only(title):
    decision = policy.evaluate(job(title=title, description=f"{BACHELOR} Write Python scripts."))
    assert not decision.eligible


@pytest.mark.parametrize("description", [
    "Vous n'êtes pas inscrit au baccalauréat.",
    "Vous ne serez plus étudiant au baccalauréat pendant le stage.",
    "Il n'est pas nécessaire d'être étudiant au baccalauréat.",
])
def test_french_negation_never_becomes_undergraduate_proof(description):
    record = job(title="Stagiaire développeur logiciel — Été 2027", locations=("Montréal, QC",),
                 description=description)
    assert not policy.evaluate(record).eligible


@pytest.mark.parametrize("locations", [
    ("Toronto, ON, United States",),
    ("Vancouver, WA",),
    ("Remote - US only",),
    ("Remote North America",),
    ("Remote",),
])
def test_contradictory_or_ambiguous_geography_is_not_canadian(locations):
    assert not policy.evaluate(job(locations=locations)).eligible


def test_remote_within_canada_is_canadian():
    assert policy.evaluate(job(locations=("Remote - Canada",))).eligible


@pytest.mark.parametrize("description", [
    f"{BACHELOR} Our company was founded in 2027 by former interns.",
    f"{BACHELOR} Apply before January 2027.",
    f"{BACHELOR} Expected graduation: 2028.",
    f"{BACHELOR} Posted January 2027.",
])
def test_work_term_is_never_inferred_from_dates_deadlines_or_graduation(description):
    decision = policy.evaluate(job(title="Software Engineer Intern", description=description))
    assert not decision.eligible
    assert decision.reason in {"TERM_REVIEW_REQUIRED", "WORK_TERM_CONFLICT"}


@pytest.mark.parametrize("description", [
    '<p style="display:none">Currently pursuing a Bachelor\'s degree.</p>',
    '<div aria-hidden="true">Currently pursuing a Bachelor\'s degree.</div>',
    '<template>Currently pursuing a Bachelor\'s degree.</template>',
    '<!-- Currently pursuing a Bachelor\'s degree. -->',
    '<img alt="Currently pursuing a Bachelor\'s degree.">',
])
def test_hidden_html_is_not_undergraduate_proof(description):
    assert policy.evaluate(job(description=description)).reason == "UNDERGRADUATE_UNVERIFIED"


@pytest.mark.parametrize("description", [
    "Previously enrolled in a Bachelor's degree in Computer Science.",
    "Our team members were once pursuing a Bachelor's degree here.",
    "Alumni who completed a Bachelor's degree are welcome.",
])
def test_historical_qualifications_are_not_current_proof(description):
    assert policy.evaluate(job(description=description)).reason == "UNDERGRADUATE_UNVERIFIED"


def test_misleading_marketing_description_cannot_make_a_sales_title_technical():
    record = job(title="Business Development Intern Summer 2027",
                 description=f"{BACHELOR} Our AI software platform uses Python and machine learning.")
    assert policy.evaluate(record).reason == "NONTECHNICAL_ROLE"


def test_full_time_hours_are_allowed_for_genuine_internships():
    record = job(title="Software Engineering Co-op (Full-time, 4 months) Summer 2027", employment_type="FULL_TIME")
    assert policy.evaluate(record).eligible


def test_older_listing_with_2027_term_still_qualifies_while_open():
    record = job(description=f"{BACHELOR} Posted March 2025. This internship starts in May 2027.")
    assert policy.evaluate(record).eligible


def test_embedded_and_ce_with_hardware_software_integration_are_not_excluded():
    ce = job(
        title="Computer Engineering Co-op Winter 2027",
        description=f"{BACHELOR} Write C firmware and collaborate with hardware teams on hardware/software integration.",
    )
    assert policy.evaluate(ce).eligible
    embedded = job(
        title="Embedded Systems Intern Summer 2027",
        description=f"{BACHELOR} Develop embedded software in C++ and integrate hardware sensors.",
    )
    assert policy.evaluate(embedded).eligible


def test_data_science_requires_substantial_programming_while_finance_is_excluded():
    ds_coding = job(
        title="Data Science Intern Summer 2027",
        description=f"{BACHELOR} Build Python and SQL models and data pipelines.",
    )
    assert policy.evaluate(ds_coding).eligible
    ds_noncoding = job(
        title="Data Science Intern Summer 2027",
        description=f"{BACHELOR} Prepare slide decks for leadership.",
    )
    assert policy.evaluate(ds_noncoding).reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"
    fin = job(title="Finance Intern Summer 2027", description=f"{BACHELOR} Build financial spreadsheets.")
    assert policy.evaluate(fin).reason == "NONTECHNICAL_ROLE"


def test_stale_evidence_or_non_active_lifecycle_is_never_published():
    from datetime import datetime, timedelta, timezone

    from backend.app.ingestion.publication import official_proof_is_fresh, verification_window

    now = datetime.now(timezone.utc)
    stale_at = now - verification_window() - timedelta(minutes=1)
    assert not official_proof_is_fresh(stale_at, now=now)
    assert policy.publication_status(
        scope_eligible=True, scope_reason="accepted",
        scope_policy_version=policy.POLICY_VERSION, lifecycle="STALE",
    ) == "SOURCE_UNAVAILABLE"
