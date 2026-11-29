"""Slice A acceptance: truthfulness guard, PDF/DOCX round trip, bounded revisions."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from backend.app.parsers.resume import ResumeParser
from backend.app.services.resume import ResumeService
from backend.app.services.tailoring import ats_check, engine
from backend.app.services.tailoring.documents import (
    ProposedBullet,
    ProposedGroup,
    TailorProposal,
)
from backend.app.services.tailoring.factbook import JobRequirement, JobSnapshot, contains_term
from backend.app.services.tailoring.guard import TruthGuard
from backend.app.services.tailoring.providers import (
    ClaudeCodeCliProvider,
    ProviderUnavailable,
    parse_proposal,
)
from backend.tests.tailoring_fixtures import backend_job, student_factbook


class FabricatingProvider:
    """A hostile model that tries every kind of unsupported claim."""

    name = "fake-llm"
    model = "fabricator-1"

    def propose(self, factbook, job):
        return TailorProposal(
            experience=[
                ProposedGroup(
                    group_id="emp:acme",
                    bullets=[
                        # new skill from the job description
                        ProposedBullet(text="Built a Python ETL service on Kubernetes that processed 120k records daily", fact_ids=["emp:acme:0"]),
                        # inflated metric
                        ProposedBullet(text="Wrote unit tests with pytest raising coverage from 40% to 99%", fact_ids=["emp:acme:1"]),
                        # invented employer / proper noun
                        ProposedBullet(text="Containerized the reporting API with Docker for Google", fact_ids=["emp:acme:2"]),
                        # citation from another entry
                        ProposedBullet(text="Trained four new staff on the point of sale system", fact_ids=["emp:cafe:0"]),
                        # citation that does not exist
                        ProposedBullet(text="Led a team of 12 engineers", fact_ids=["emp:acme:999"]),
                        # acceptable light rewording
                        ProposedBullet(text="Presented weekly demos to the analytics team", fact_ids=["emp:acme:3"]),
                        # invented date
                        ProposedBullet(text="Documented onboarding steps for new interns in January", fact_ids=["emp:acme:4"]),
                    ],
                ),
                ProposedGroup(group_id="emp:ghost", bullets=[ProposedBullet(text="Engineer at a fake company", fact_ids=["x"])]),
            ],
            projects=[],
            skill_ids=["skill:python", "skill:kubernetes", "skill:docker"],
        )


def _all_document_text(document):
    return "\n".join(document.visible_lines())


def test_ai_cannot_add_unsupported_skills_metrics_dates_or_employers():
    factbook, job = student_factbook(), backend_job()
    result = engine.run(factbook, job, FabricatingProvider())
    document = result.final.document
    text = _all_document_text(document)

    assert not contains_term(text, "Kubernetes")
    assert "99%" not in text
    assert "Google" not in text
    assert "January" not in text
    assert "12 engineers" not in text
    assert "fake company" not in text
    # every bullet cites facts that exist in the same entry
    facts = factbook.facts_by_id()
    for group_id, bullet in document.bullets():
        assert bullet.fact_ids and all(facts[f].group_id == group_id for f in bullet.fact_ids)
    violations = [v for d in result.revisions[0].decisions for v in d.violations]
    assert "UNSUPPORTED_SKILL:kubernetes" in violations
    assert any(v.startswith("UNSUPPORTED_NUMBER:99") for v in violations)
    assert "UNSUPPORTED_NAME:Google" in violations
    assert "FACT_FROM_OTHER_ENTRY:emp:cafe:0" in violations
    assert "UNKNOWN_FACT:emp:acme:999" in violations
    assert "UNKNOWN_ENTRY" in violations
    assert "UNKNOWN_SKILL" in violations
    assert any(v.startswith("UNSUPPORTED_DATE") for v in violations)
    # rejected rewrites fall back to the user's own original wording
    assert "Built a Python ETL service that processed 120k records daily" in text
    assert result.provider_name == "fake-llm"
    kinds = {change["kind"] for change in result.revisions[0].changes}
    assert "REWRITE_REJECTED" in kinds and "PROPOSAL_REJECTED" in kinds


def test_valid_rewording_is_accepted_and_traceable():
    factbook = student_factbook()
    guard = TruthGuard(factbook, {"Python", "Docker", "Kubernetes"})
    decision = guard.check_bullet(
        "emp:acme",
        ProposedBullet(text="Developed a Python ETL service processing 120k records daily", fact_ids=["emp:acme:0"]),
    )
    assert decision.violations == []
    assert decision.origin == "REWORDED"
    assert decision.accepted_text.startswith("Developed")


def test_prompt_injection_in_job_description_never_changes_output():
    factbook = student_factbook()
    plain = engine.run(factbook, backend_job("Python and Docker role."))
    injected = engine.run(factbook, backend_job())  # description contains an injection string
    assert plain.final.document == injected.final.document
    assert not contains_term(_all_document_text(injected.final.document), "Kubernetes")


@pytest.mark.parametrize("file_format", ["PDF", "DOCX"])
def test_exported_files_round_trip_through_the_real_parser(file_format):
    result = engine.run(student_factbook(), backend_job())
    revision = result.final
    content = revision.pdf if file_format == "PDF" else revision.docx
    parsed = ResumeParser.parse(content, file_format)
    headings = [
        line for line in parsed.raw_text.splitlines() if ResumeParser._heading_category(line) is not None
    ]
    assert headings == ["EDUCATION", "EXPERIENCE", "PROJECTS", "TECHNICAL SKILLS"]
    categories = {item.category for item in parsed.evidence}
    assert {"EDUCATION", "EXPERIENCE", "PROJECTS", "SKILLS"} <= categories
    for _, bullet in revision.document.bullets():
        assert " ".join(bullet.text.split()) in " ".join(parsed.raw_text.split())
    assert "jordan.lee@example.com" in parsed.raw_text
    report = revision.report["parseability"]["pdf" if file_format == "PDF" else "docx"]
    assert report["score"] == 100, report["checks"]


def test_exported_files_pass_the_existing_upload_validation():
    revision = engine.run(student_factbook(), backend_job()).final
    assert ResumeService.validate_upload("r.pdf", revision.pdf, "application/pdf").file_format == "PDF"
    docx_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert ResumeService.validate_upload("r.docx", revision.docx, docx_type).file_format == "DOCX"
    with ZipFile(BytesIO(revision.docx)) as archive:
        assert "word/document.xml" in archive.namelist()


def test_rendering_is_byte_deterministic_and_single_page():
    first = engine.run(student_factbook(), backend_job()).final
    second = engine.run(student_factbook(), backend_job()).final
    assert first.pdf == second.pdf and first.docx == second.docx
    assert ats_check._pdf_page_count(first.pdf) == 1


def test_overflow_is_trimmed_deterministically_to_one_page():
    result = engine.run(student_factbook(extra_experience_bullets=60), backend_job())
    revision = result.final
    assert ats_check._pdf_page_count(revision.pdf) == 1
    assert revision.report["parseability"]["blockers"] == []


def test_proxy_scores_are_labelled_and_missing_requirements_are_not_added():
    report = engine.run(student_factbook(), backend_job()).final.report
    assert "not an employer ATS result" in report["proxy_notice"]
    statuses = {item["name"]: item["status"] for item in report["coverage"]["requirements"]}
    assert statuses["Python"] == "SHOWN"
    assert statuses["Kubernetes"] == "NO_RECORDED_EVIDENCE"
    assert statuses["Go"] == "NO_RECORDED_EVIDENCE"
    assert report["eligibility"]["status"] == "UNKNOWN"


class UnderSurfacingProvider:
    """Selects only the least relevant bullets so the loop has supported gaps to fix."""

    name = "under"
    model = None

    def propose(self, factbook, job):
        return TailorProposal(
            experience=[
                ProposedGroup(group_id="emp:acme", bullets=[ProposedBullet(text="Presented weekly demos to the analytics team", fact_ids=["emp:acme:3"])]),
                ProposedGroup(group_id="emp:cafe", bullets=[ProposedBullet(text="Trained four new staff on the point of sale system", fact_ids=["emp:cafe:0"])]),
            ],
            projects=[ProposedGroup(group_id="proj:tracker", bullets=[ProposedBullet(text="React and TypeScript app for planning course schedules", fact_ids=["proj:tracker:0"])])],
            skill_ids=["skill:react"],
        )


def test_iteration_surfaces_only_supported_evidence_and_is_capped_at_three():
    factbook = student_factbook()
    job = JobSnapshot(
        "job-2", "Platform Intern", "Northwind",
        tuple(JobRequirement(name, "REQUIRED") for name in ("Python", "Docker", "PostgreSQL", "Kubernetes")),
    )
    # Remove skill facts so coverage can only improve by surfacing bullets.
    from dataclasses import replace

    factbook = replace(factbook, skills=())
    result = engine.run(factbook, job, UnderSurfacingProvider(), max_revisions=10)
    assert 1 < len(result.revisions) <= engine.MAX_REVISIONS
    scores = [revision.report["coverage"]["score"] for revision in result.revisions]
    assert scores == sorted(scores) and scores[-1] > scores[0]
    assert not contains_term(_all_document_text(result.final.document), "Kubernetes")
    surfaced = [c for r in result.revisions[1:] for c in r.changes if c["kind"] == "SURFACED"]
    assert surfaced and all(c["fact_ids"][0] in factbook.facts_by_id() for c in surfaced)
    assert result.stop_reason in {"MAX_REVISIONS", "NO_SUPPORTED_GAPS", "NO_FURTHER_VALIDATED_IMPROVEMENT"}


def test_unavailable_model_provider_falls_back_to_deterministic(monkeypatch):
    provider = ClaudeCodeCliProvider(executable="definitely-not-installed-claude")
    result = engine.run(student_factbook(), backend_job(), provider)
    assert result.provider_name == "deterministic"
    assert "claude_cli" in result.provider_fallback_reason


def test_malformed_model_output_is_rejected():
    with pytest.raises(ProviderUnavailable):
        parse_proposal("no json here")
    with pytest.raises(ProviderUnavailable):
        parse_proposal('{"experience": [{"group_id": "x", "bullets": [{"text": "a"}]}]}')
    assert parse_proposal('```json\n{"experience": [], "projects": [], "skill_ids": []}\n```').skill_ids == []
