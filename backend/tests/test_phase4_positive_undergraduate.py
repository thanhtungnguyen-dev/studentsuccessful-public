"""Positive undergraduate proof, not absence of a graduate-only exclusion."""

from types import SimpleNamespace

import pytest

from backend.app.ingestion import eligibility_v4, eligibility_v5


def job(description=None, **changes):
    values = dict(title="Software Engineer Intern Summer 2027", role="Software Engineer",
                  locations=("Toronto, Ontario, Canada",), description=description,
                  employment_type="INTERNSHIP", career_level="STUDENT")
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("description", [
    "Currently enrolled in a Bachelor's degree in Computer Science.",
    "You are pursuing a bachelor's or master's degree in computer science.",
    "Bachelor's students welcome; Master's preferred.",
    "Undergraduate co-op students in computer science are eligible.",
    "Current BSc students in computer science.",
    "Current B.Sc. students in computer science.",
    "Currently pursuing a B.Sc. degree in Computer Science.",
    "BS student returning to school after the internship.",
    "You are an undergraduate student, with graduation in 2028.",
    "Qualifications: undergraduate students welcome.",
    "Must be currently enrolled in an undergraduate engineering program.",
    "Undergraduates are welcome to apply.",
    "Open to undergraduate applicants in computer science.",
    "No previous experience is required for undergraduate students.",
])
def test_positive_student_qualifications_are_required_and_allowed(description):
    decision = eligibility_v5.evaluate(job(description))
    assert decision.eligible and decision.reason == "accepted"
    assert decision.policy_version == eligibility_v5.POLICY_VERSION


@pytest.mark.parametrize("description", [
    None, "Build Python services.", "Must be a student in an engineering degree program.",
    "A bachelor's degree is not required.", "No need to be pursuing a bachelor's degree.",
    "We offer undergraduate courses and a learning budget.",
    "Benefits include tuition reimbursement for undergraduate students.",
    "You will mentor undergraduate students on the team.",
    "Build software for undergraduate students.",
    "We support undergraduate students in their education.",
    "Applicants must have completed a bachelor's degree.",
    "We are not accepting undergraduate students.",
    "Undergraduate students are not eligible for this internship.",
    "Applicants need not be enrolled in a bachelor's program.",
    "Current master's students have a bachelor's degree.",
    "Current graduate students with an undergraduate degree.",
    "Currently pursuing a master's degree after completing a bachelor's degree.",
    "Currently enrolled in a Master's degree, supporting undergraduate students.",
    "Candidates must not be currently enrolled in a Bachelor's degree.",
    "No undergraduate applicants are accepted.",
    "Not an undergraduate student.",
    "Students receive undergraduate courses as professional training.",
    "Former undergraduate students are welcome to apply.",
    "You were an undergraduate student before starting this placement.",
])
def test_ambiguous_negative_and_benefit_mentions_remain_needs_verification(description):
    record = job(description)
    assert eligibility_v4.evaluate(record).eligible  # Demonstrates the missing v4 positive gate.
    decision = eligibility_v5.evaluate(record)
    assert decision.status == eligibility_v5.EligibilityStatus.NEEDS_VERIFICATION
    assert decision.reason == "UNDERGRADUATE_UNVERIFIED" and not decision.eligible


def test_explicit_undergraduate_title_and_qualification_metadata_are_evidence():
    assert eligibility_v5.evaluate(job(title="Undergraduate Software Intern Summer 2027")).eligible
    assert eligibility_v5.evaluate(job(qualification_evidence="Currently pursuing a Bachelor degree.")).eligible
    assert eligibility_v5.evaluate(job(metadata={
        "graduation_eligibility": "Undergraduate students graduating in 2028."})).eligible
    assert not eligibility_v5.evaluate(job(evidence="Undergraduate students welcome.")).eligible


@pytest.mark.parametrize("value,eligible", [
    ("Currently pursuing a Bachelor's degree in Computer Science.", True),
    ("Students preferred.", False),
    ("Undergraduate students are not eligible.", False),
])
def test_existing_student_standing_contract_requires_positive_evidence(value, eligible):
    record = job(eligibility_requirements=({"requirement_type": "STUDENT_STANDING", "value": value},))
    assert eligibility_v5.evaluate(record).eligible is eligible


@pytest.mark.parametrize("changes,reason", [
    ({"locations": ("Seattle, Washington, USA",)}, "OUTSIDE_CANADA"),
    ({"description": "PhD students only. Currently enrolled undergraduate students help with tutoring."}, "GRADUATE_ONLY"),
    ({"title": "Software Engineer Intern Summer 2026"}, "UNSUPPORTED_TERM_BEFORE_2027"),
    ({"source_status": "CLOSED"}, "CLOSED_LISTING"),
    ({"source_status": "UNAVAILABLE"}, "SOURCE_UNAVAILABLE"),
])
def test_undergraduate_gate_never_overrides_existing_exclusions(changes, reason):
    values = {"description": "Currently pursuing a Bachelor's degree in Computer Science.", **changes}
    record = job(**values)
    decision = eligibility_v5.evaluate(record)
    assert decision.reason == reason and not decision.eligible
    assert decision.policy_version == eligibility_v5.POLICY_VERSION


def test_old_publication_policy_and_missing_proof_are_hidden():
    values = dict(scope_eligible=True, scope_reason="accepted", scope_policy_version=eligibility_v5.POLICY_VERSION,
                  lifecycle="ACTIVE")
    assert eligibility_v5.publication_status(**values) == "VERIFIED_ELIGIBLE_OPEN"
    assert eligibility_v5.publication_status(**(values | {"scope_policy_version": eligibility_v4.POLICY_VERSION})) == "NEEDS_VERIFICATION"
    assert eligibility_v5.publication_status(**(values | {"scope_eligible": False,
        "scope_reason": "UNDERGRADUATE_UNVERIFIED"})) == "NEEDS_VERIFICATION"
    assert eligibility_v5.publication_status(**(values | {"lifecycle": "STALE"})) == "SOURCE_UNAVAILABLE"
    assert eligibility_v5.publication_status(**(values | {"lifecycle": "CLOSED"})) == "CLOSED"


@pytest.mark.parametrize("description", [
    "<ul><li>Currently pursuing a Bachelor’s degree in Data Science</li></ul><h3>Benefits</h3><p>Tuition reimbursement</p>",
    "<p>Currently <strong>pursuing</strong> a Bachelor&rsquo;s degree in Computer Science</p><p>Benefits include tuition reimbursement</p>",
])
def test_visible_html_qualification_is_independent_of_following_benefits(description):
    assert eligibility_v5.evaluate(job(description)).eligible


@pytest.mark.parametrize("description", [
    '<div data-note="Currently pursuing a Bachelor\'s degree">Build services</div>',
    '<script>Currently pursuing a Bachelor\'s degree</script><p>Build services</p>',
    '<style>/* Currently pursuing a Bachelor\'s degree */</style><p>Build services</p>',
    '<template>Currently pursuing a Bachelor\'s degree</template><p>Build services</p>',
    '<p hidden>Currently pursuing a Bachelor\'s degree</p><p>Build services</p>',
    '<div aria-hidden="true"><p>Currently pursuing a Bachelor\'s degree</p></div>Build services',
    '<p style="display: none">Currently pursuing a Bachelor\'s degree</p>Build services',
    '<p>Not currently <strong>enrolled</strong> in a Bachelor\'s degree</p>',
])
def test_html_attributes_hidden_text_and_split_negation_are_not_proof(description):
    assert eligibility_v5.evaluate(job(description)).reason == "UNDERGRADUATE_UNVERIFIED"


def test_hidden_html_work_term_cannot_supply_2027_evidence():
    record = job('<script>Summer 2027 internship</script><p>Currently pursuing a Bachelor\'s degree.</p>',
                 title="Software Engineer Intern")
    assert eligibility_v5.evaluate(record).reason == "TERM_REVIEW_REQUIRED"
