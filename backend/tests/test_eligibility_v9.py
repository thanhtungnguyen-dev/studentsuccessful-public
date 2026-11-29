"""v9 widens the technical-role gate; every other gate stays as in v8."""

import pytest

from backend.app.ingestion import eligibility_v8 as v8
from backend.app.ingestion import eligibility_v9 as v9
from backend.app.ingestion.job_scope import ACCEPTED_POLICY_VERSIONS, POLICY_VERSION, classify_job
from backend.app.ingestion.dto import ExternalJobDTO


def job(**updates):
    values = dict(
        adapter_key="fixture",
        external_id="1",
        source_url="https://example.org/jobs/1",
        application_url="https://example.org/jobs/1",
        company="Scope Fixture",
        title="Software Engineer Intern",
        role="Unspecified",
        employment_type="UNSPECIFIED",
        locations=("Toronto, ON",),
    )
    values.update(updates)
    return ExternalJobDTO(**values)

WRONGLY_REJECTED_BY_V8 = [
    "Student Intern, Engineering AI Development",
    "Student Intern, IT Business Application Development",
    "Student Intern, AI Agent Developer and Sales Enablement",
    "ASIC Verification Intern - Summer 2027",
    "Hardware Characterization Automation Co-op (Winter 2027)",
    "AI Automation Co-op (Spring 2027)",
    "Platform Applications Engineer Intern/Co-op (Tools & Validation Infrastructure)",
    "Services Business Intelligence & Analytics Intern",
    "Data Analyst Intern",  # owner: data work is in scope (v8 dropped it)
]


def test_current_policy_is_v9_and_v8_rows_stay_published():
    assert POLICY_VERSION == v9.POLICY_VERSION
    assert set(ACCEPTED_POLICY_VERSIONS) == {v9.POLICY_VERSION, v8.POLICY_VERSION}
    assert v9.publication_status(scope_eligible=True, scope_reason="accepted",
                                 scope_policy_version=v8.POLICY_VERSION, lifecycle="ACTIVE") == \
        v8.publication_status(scope_eligible=True, scope_reason="accepted",
                              scope_policy_version=v8.POLICY_VERSION, lifecycle="ACTIVE")


@pytest.mark.parametrize("title", WRONGLY_REJECTED_BY_V8)
def test_technical_student_titles_are_accepted(title):
    decision = classify_job(job(title=title))
    assert decision.accepted, (title, decision.reason)


@pytest.mark.parametrize("title", [
    "January 2027 Mining and Geology Systems Co-op",
    "Safety Methodologies Internship/Co-op 2027",
    "Marketing Intern",
    "Accounting Co-op",
    "Mechanical Engineering Co-op",
    "Software Engineering Recruiter",
    "Solutions Engineer - Sales",
])
def test_other_disciplines_and_business_roles_stay_excluded(title):
    assert not classify_job(job(title=title)).accepted


def test_other_gates_are_unchanged():
    assert not classify_job(job(title="Student Intern, Engineering AI Development", locations=("Seattle, WA",))).accepted
    assert not classify_job(job(title="Senior Software Engineer, AI Development")).accepted
