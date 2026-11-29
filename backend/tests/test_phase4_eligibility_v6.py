"""Current bilingual Canadian policy, without changing frozen migration rules."""

from types import SimpleNamespace

import pytest

from backend.app.ingestion import eligibility_v5 as old
from backend.app.ingestion import eligibility_v6 as policy
from backend.app.ingestion.dto import ExternalJobDTO


def job(**changes):
    values = dict(title="Software Engineer Intern Summer 2027", role="Unspecified",
                  locations=("Toronto, ON",), employment_type="UNSPECIFIED",
                  career_level="UNSPECIFIED", source_status="OPEN",
                  description="Currently pursuing a Bachelor's degree in Computer Science.")
    values.update(changes)
    return SimpleNamespace(**values)


def french(**changes):
    return job(**(dict(title="Stagiaire développeur logiciel — Hiver 2027",
                      locations=("Montréal, Québec, Canada",),
                      description="Vous êtes étudiant inscrit au baccalauréat en informatique.") | changes))


def test_reproduces_frozen_policy_missing_french_and_keeps_cyber_excluded():
    assert not old.evaluate(french()).eligible
    cyber = job(title="Cybersecurity Intern Summer 2027",
                description="Currently pursuing a Bachelor's degree. Develop Python security automation.")
    assert old.evaluate(cyber).reason == "CYBER_SPECIALIST"
    assert policy.evaluate(french()).eligible
    # Product scope excludes cybersecurity-only roles even when they code.
    assert policy.evaluate(cyber).reason == "CYBER_SPECIALIST"
    assert not policy.evaluate(cyber).eligible


@pytest.mark.parametrize("title,term", [
    ("Stagiaire développeuse logicielle — Hiver 2027", "Winter 2027"),
    ("Stage en génie logiciel — Printemps 2028", "Spring 2028"),
    ("Stagiaire en développement logiciel — Été 2027", "Summer 2027"),
    ("Co-op développeur logiciel — Automne 2029", "Fall 2029"),
])
def test_visible_french_work_terms_and_undergraduate_relationships(title, term):
    decision = policy.evaluate(french(title=title))
    assert decision.eligible and decision.term == term
    assert decision.policy_version == policy.POLICY_VERSION


@pytest.mark.parametrize("location", [
    "Remote Canada", "Télétravail Canada", "Montréal, Québec", "Vancouver, Colombie-Britannique",
    "Moncton, Nouveau-Brunswick", "Halifax, Nouvelle-Écosse", "St John's, Terre-Neuve-et-Labrador",
    "Charlottetown, Île-du-Prince-Édouard", "Yellowknife, Territoires du Nord-Ouest",
])
def test_explicit_french_canadian_regions_are_recognized_without_employer_inference(location):
    assert policy.evaluate(french(locations=(location,))).eligible


@pytest.mark.parametrize("description,reason", [
    ("Étudiant inscrit au baccalauréat. Date limite de candidature : été 2027.", "TERM_REVIEW_REQUIRED"),
    ("Étudiante inscrite au baccalauréat. Diplomation prévue en été 2027.", "TERM_REVIEW_REQUIRED"),
    ("Étudiant inscrit au baccalauréat. Postuler avant janvier 2027.", "TERM_REVIEW_REQUIRED"),
    ("Étudiant inscrit au baccalauréat. Offre publiée en janvier 2027.", "TERM_REVIEW_REQUIRED"),
    ("Étudiant inscrit au baccalauréat. Le stage commence en janvier 2027.", "accepted"),
])
def test_french_graduation_deadline_and_posting_years_are_not_work_terms(description, reason):
    decision = policy.evaluate(french(title="Stagiaire développeur logiciel", description=description))
    assert decision.reason == reason


@pytest.mark.parametrize("description", [
    "Étudiant inscrit à la maîtrise uniquement. Baccalauréat terminé.",
    "Doctorat obligatoire. Vous êtes étudiant inscrit au baccalauréat.",
])
def test_french_graduate_only_is_excluded(description):
    assert policy.evaluate(french(description=description)).reason == "GRADUATE_ONLY"


@pytest.mark.parametrize("description", [
    "Aucun baccalauréat requis.",
    "Vous ne devez pas être inscrit au baccalauréat.",
    "Vous ne poursuivez pas un baccalauréat.",
    "Pas besoin d'être inscrit au baccalauréat.",
    "Les étudiants au baccalauréat ne sont pas admissibles.",
    "Titulaire d'un baccalauréat complété.",
    "Vous accompagnerez les étudiants inscrits au baccalauréat.",
    "Nous offrons un remboursement des frais de scolarité aux étudiants au baccalauréat.",
    "Les étudiants reçoivent des cours de baccalauréat comme formation.",
    "Ancien étudiant au baccalauréat en informatique.",
    "Vous n’êtes plus étudiant au baccalauréat en informatique.",
    "Vous avez terminé votre baccalauréat et êtes étudiant.",
    "Vous devez être étudiant, mais pas au baccalauréat.",
    "Les étudiants au baccalauréat sont exclus de ce stage.",
    "Nous ne recrutons pas les étudiants au baccalauréat.",
    "Vous ne devez pas être étudiant inscrit au baccalauréat.",
    "Vous étiez inscrit au baccalauréat en informatique.",
    "Vous êtes étudiant en deuxième cycle après votre baccalauréat.",
    "Vous n'avez jamais été inscrit au baccalauréat.",
    "Baccalauréat obtenu et maintenant étudiant à la maîtrise.",
])
def test_french_negative_historical_benefit_and_other_people_are_not_undergraduate_proof(description):
    assert policy.evaluate(french(description=description)).reason == "UNDERGRADUATE_UNVERIFIED"


@pytest.mark.parametrize("changes,reason", [
    ({"locations": ("Seattle, Washington, USA",)}, "OUTSIDE_CANADA"),
    ({"locations": ("Télétravail Amérique du Nord",)}, "CANADA_UNVERIFIED"),
    ({"title": "Développeur logiciel permanent — Hiver 2027", "employment_type": "INTERNSHIP"}, "NOT_INTERNSHIP_OR_COOP"),
    ({"title": "Étudiant développeur logiciel — Hiver 2027"}, "NOT_INTERNSHIP_OR_COOP"),
    ({"title": "Stagiaire développeur logiciel — Été 2026"}, "UNSUPPORTED_TERM_BEFORE_2027"),
    ({"source_status": "CLOSED"}, "CLOSED_LISTING"),
    ({"source_status": "UNAVAILABLE"}, "SOURCE_UNAVAILABLE"),
    ({"description": "Le poste est comblé. Étudiant inscrit au baccalauréat."}, "CLOSED_LISTING"),
])
def test_bilingual_interpretation_never_skips_country_relationship_term_or_open_gates(changes, reason):
    assert policy.evaluate(french(**changes)).reason == reason


@pytest.mark.parametrize("title,work", [
    ("Computer Engineering Intern Summer 2027", "Develop embedded firmware using C++."),
    ("Embedded Systems Co-op Winter 2027", "Write C code for microcontrollers and integrate sensor hardware."),
    ("Firmware Engineering Intern Fall 2027", "Debug device drivers on custom boards."),
    ("Stagiaire en génie informatique — Été 2027", "Programmer des systèmes embarqués et développer des micrologiciels."),
])
def test_computer_engineering_and_embedded_require_technical_responsibilities(title, work):
    record = job(title=title, description=f"Currently pursuing a Bachelor's degree. {work}")
    assert policy.evaluate(record).eligible
    assert policy.classify_job(record).accepted


@pytest.mark.parametrize("title,work", [
    ("Cybersecurity Intern Summer 2027", "Develop Python security automation and analyse network traffic."),
    ("Information Security Co-op Winter 2027", "Perform penetration testing of software services."),
    ("Security Analyst Intern Summer 2027", "Write Python scripts to triage alerts."),
    ("Application Security Engineer Intern Summer 2027", "Write code to fix vulnerabilities."),
    ("SOC Analyst Co-op Fall 2027", "Automate detection pipelines in Python."),
    ("Threat Intelligence Intern Summer 2027", "Build software to collect indicators."),
    ("Red Team Intern Summer 2027", "Develop exploit code."),
    ("Stagiaire cybersécurité — Hiver 2027", "Développer des outils de sécurité et des scripts Python."),
    ("Stagiaire en sécurité informatique — Été 2027", "Programmer des scripts Python."),
])
def test_cybersecurity_only_roles_are_excluded_even_with_coding_duties(title, work):
    record = job(title=title, description=f"Currently pursuing a Bachelor's degree. {work}")
    decision = policy.evaluate(record)
    assert decision.reason == "CYBER_SPECIALIST" and not decision.eligible
    assert decision.status == "VERIFIED_INELIGIBLE"
    assert not policy.classify_job(record).accepted


@pytest.mark.parametrize("description", [
    "Currently pursuing a Bachelor's degree. Coordinate risk policy meetings.",
    "Currently pursuing a Bachelor's degree. Python experience is preferred.",
    "Currently pursuing a Bachelor's degree. Do not develop software or scripts.",
    "Currently pursuing a Bachelor's degree. <script>Develop Python security automation.</script>",
    "Currently pursuing a Bachelor's degree. Developing Python scripts is not required.",
    "Currently pursuing a Bachelor's degree. Develop no software or scripts.",
    "Currently pursuing a Bachelor's degree. We offer optional training to develop Python scripts.",
    "Currently pursuing a Bachelor's degree. Must have experience developing Python scripts.",
    "Currently pursuing a Bachelor's degree. We train new hires to build Python scripts.",
    "Currently pursuing a Bachelor's degree. Our customers develop Python scripts.",
])
def test_missing_technical_responsibility_stays_private(description):
    decision = policy.evaluate(job(title="Computer Engineering Intern Summer 2027", description=description))
    assert not decision.eligible
    assert decision.reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"


@pytest.mark.parametrize("title", ["IT Support Intern Summer 2027", "Helpdesk Intern Summer 2027",
                                  "Stagiaire soutien informatique — Hiver 2027"])
def test_support_is_not_promoted_by_technical_keywords(title):
    assert policy.evaluate(job(title=title, description="Currently pursuing a Bachelor's degree. Develop Python scripts.")).reason == "HELPDESK_OR_UNRELATED_IT"


def test_computer_engineering_missing_qualification_is_reviewable_but_never_published():
    record = job(title="Computer Engineering Intern Summer 2027", description="Develop embedded firmware in C++.")
    assert policy.evaluate(record).reason == "UNDERGRADUATE_UNVERIFIED"
    assert policy.classify_job(record).accepted
    assert not policy.evaluate(record).eligible


def test_prefilter_retains_reviewable_missing_proof_without_mutating_source_text():
    original = ExternalJobDTO(adapter_key="fixture", external_id="1", source_url="https://example.org/1",
        application_url="https://example.org/1", company="Fixture", title="Stagiaire développeur logiciel",
        role="Unspecified", employment_type="FULL_TIME", locations=("Montréal, QC",),
        description="Étudiant inscrit au baccalauréat en informatique.")
    snapshot = original.model_dump()
    assert policy.evaluate(original).reason == "TERM_REVIEW_REQUIRED"
    [retained] = policy.scoped_records((original,))
    assert original.model_dump() == snapshot
    assert retained.title == original.title and retained.description == original.description
    assert retained.employment_type == "INTERNSHIP" and retained.hours_type == "FULL_TIME"
    assert policy.interpret_record(original).title == "internship software developer"
    assert policy.interpret_title(original.title) == "internship software developer"


def test_intake_filters_unknown_country_before_ingestion_but_retains_missing_term_or_degree():
    missing = job(title="Software Engineer Intern", description="Develop software.")
    assert policy.classify_job(missing).accepted
    assert policy.classify_job(missing).reason == "accepted"
    assert not policy.evaluate(missing).eligible
    for location in ("Remote North America", "Remote", "Anywhere"):
        assert not policy.classify_job(job(locations=(location,))).accepted


@pytest.mark.parametrize("title", ["Software Engineer Student Stage 2 Summer 2027", "Software Engineer Student Summer 2027"])
def test_english_deployment_stage_does_not_invent_an_internship_relationship(title):
    record = job(title=title, description="Currently pursuing a Bachelor's degree. Stage production deployments.")
    assert policy.evaluate(record).reason == "NOT_INTERNSHIP_OR_COOP"


def test_hidden_french_qualifications_terms_and_country_are_not_proof():
    assert policy.evaluate(french(description='<p hidden>Étudiant inscrit au baccalauréat.</p>')).reason == "UNDERGRADUATE_UNVERIFIED"
    assert policy.evaluate(french(title="Stagiaire développeur logiciel",
        description='<script>Stage été 2027</script><p>Étudiant inscrit au baccalauréat.</p>')).reason == "TERM_REVIEW_REQUIRED"
    assert not policy.evaluate(french(locations=('<span hidden>Canada</span>Remote',))).eligible


def test_frozen_positive_undergraduate_adversaries_remain_unverified():
    for text in ("No need to be pursuing a bachelor's degree.",
                 "We support undergraduate students in their education.",
                 "Current master's students have a bachelor's degree."):
        assert policy.evaluate(job(description=text)).reason == "UNDERGRADUATE_UNVERIFIED"


@pytest.mark.parametrize("text", [
    "Previously enrolled in a Bachelor's degree in Computer Science.",
    "You were enrolled in a Bachelor's degree in Computer Science.",
    "You had been pursuing a Bachelor's degree in Computer Science.",
])
def test_past_enrollment_is_not_current_undergraduate_proof(text):
    assert policy.evaluate(job(description=text)).reason == "UNDERGRADUATE_UNVERIFIED"


def test_mandatory_present_enrollment_and_candidate_duties_remain_positive():
    for duty in ("Develop C++ firmware.", "You will develop C++ firmware.",
                 "Your responsibilities include developing C++ firmware.",
                 "The intern will develop C++ firmware."):
        record = job(title="Embedded Software Intern Summer 2027",
                     description=f"Must be enrolled in a Bachelor's degree. {duty}")
        assert policy.evaluate(record).eligible


def test_current_french_degree_alternatives_from_public_lyft_listing_are_positive():
    # Short original facts from the freshly sampled official Montreal posting;
    # API compatibility and source permission are tested independently.
    record = french(title="Développeur Logiciels (Stagiaire), Backend (l'été 2027 - Montreal)",
        description="Poursuit actuellement un baccalauréat ou une maîtrise en informatique "
                    "dans une université canadienne (obligatoire). Disponible pendant l'été 2027 pour le stage à Montréal.")
    assert policy.evaluate(record).eligible


@pytest.mark.parametrize("title", ["Java Developer Co-op Winter 2027", "C# Developer Intern Summer 2027",
                                  "Python Developer Intern Fall 2027"])
def test_specific_language_development_requires_real_assigned_coding_duties(title):
    record = job(title=title, description="Write unit tests and integration tests for your code.")
    assert policy.evaluate(record).reason == "UNDERGRADUATE_UNVERIFIED"
    assert policy.evaluate(job(title=title, description="Our customers write software.")).reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"
    assert policy.evaluate(job(title="Business Developer Co-op Winter 2027", description="Write code.")).reason == "NONTECHNICAL_ROLE"


@pytest.mark.parametrize("text", [
    "This position is no longer open.", "The role has been cancelled.", "Ce poste est fermé.",
    "No longer hiring for this position.", "Applications for the internship closed last week.",
])
def test_unambiguous_current_closed_statement_overrides_open_provider_field(text):
    assert policy.evaluate(job(description=f"Currently pursuing a Bachelor's degree. {text}")).reason == "CLOSED_LISTING"


def test_closed_title_marker_is_not_an_open_internship():
    assert policy.evaluate(job(title="Software Engineer Intern Summer 2027 (cancelled)")).reason == "CLOSED_LISTING"
    assert policy.evaluate(job(title="Software Engineer Intern Summer 2027 - Not accepting applications")).reason == "CLOSED_LISTING"


def test_intake_preserves_explicit_closure_observations_for_existing_job_lifecycle():
    record = ExternalJobDTO(adapter_key="fixture", external_id="closed-1", source_url="https://example.org/closed-1",
        application_url="https://example.org/closed-1", company="Fixture", title="Software Engineer Intern Summer 2027",
        role="Unspecified", employment_type="INTERNSHIP", locations=("Toronto, ON",), source_status="CLOSED")
    assert policy.classify_job(record).accepted
    assert policy.scoped_records((record,))[0].source_status == "CLOSED"
    assert not policy.evaluate(record).eligible


def test_explicit_not_offered_statement_cannot_be_published_as_open():
    assert policy.evaluate(job(description="Currently pursuing a Bachelor's degree. "
        "We will not be offering a Summer 2027 internship.")).reason == "APPLICATION_OPEN_UNVERIFIED"


@pytest.mark.parametrize("text", [
    "If the position is closed, contact recruiting.",
    "Applications are closed for the previous program.",
    "Applications are closed for the Summer 2026 program.",
])
def test_conditional_and_unrelated_historical_closure_does_not_close_current_role(text):
    assert policy.evaluate(job(description=f"Currently pursuing a Bachelor's degree. {text}")).eligible


@pytest.mark.parametrize("text", [
    "This is a full-time Winter 2025 semester internship.",
    "The internship starts in January 2026.",
    "Work term: Summer 2028.",
])
def test_conflicting_actual_work_term_is_quarantined(text):
    record = job(description=f"Currently pursuing a Bachelor's degree. {text}")
    assert policy.evaluate(record).reason == "WORK_TERM_CONFLICT"
    assert policy.classify_job(record).accepted
    assert policy.extract_term(record.title, texts=(record.description,)) == ("UNKNOWN", False, False)


def test_concrete_current_start_disambiguates_old_program_boilerplate():
    record = job(description="Currently pursuing a Bachelor's degree. "
        "The 2026 internship program will be hosted onsite in Toronto. "
        "You are available for a May or June 2027 start date. "
        "Examples of past intern projects: Summer 2024 intern projects.")
    assert policy.evaluate(record).eligible


def test_title_alone_does_not_disambiguate_conflicting_program_year():
    assert policy.evaluate(job(description="Currently pursuing a Bachelor's degree. "
        "The 2026 internship program will be hosted onsite in Toronto.")).reason == "WORK_TERM_CONFLICT"


def test_work_term_conflicts_ignore_deadlines_graduation_and_explicit_past_projects():
    record = job(description="Currently pursuing a Bachelor's degree. "
        "Graduation in Summer 2028. Application deadline Winter 2026. "
        "Examples of past intern projects: Summer 2025. "
        "This internship starts May 2027 and ends August 2028.")
    assert policy.evaluate(record).eligible


def test_french_exclusion_cannot_be_overridden_by_another_positive_clause():
    record = french(description="Étudiant inscrit au baccalauréat. Les étudiants au baccalauréat sont exclus de ce stage.")
    assert policy.evaluate(record).reason == "UNDERGRADUATE_UNVERIFIED"


def test_publication_requires_current_policy_and_active_lifecycle():
    values = dict(scope_eligible=True, scope_reason="accepted", scope_policy_version=policy.POLICY_VERSION,
                  lifecycle="ACTIVE")
    assert policy.publication_status(**values) == "VERIFIED_ELIGIBLE_OPEN"
    assert policy.publication_status(**(values | {"scope_policy_version": old.POLICY_VERSION})) == "NEEDS_VERIFICATION"
    assert policy.publication_status(**(values | {"lifecycle": "STALE"})) == "SOURCE_UNAVAILABLE"
    assert policy.publication_status(**(values | {"lifecycle": "CLOSED"})) == "CLOSED"
    for reason in ("APPLICATION_DEADLINE_PASSED", "PROVIDER_IDENTITY_CONFLICT", "CONFLICTING_OFFICIAL_STATUS"):
        assert policy.status_for_reason(reason) == "NEEDS_VERIFICATION"
    assert policy.status_for_reason("SOURCE_UNAVAILABLE") == "SOURCE_UNAVAILABLE"
    assert policy.evaluate(job(source_status="UNAVAILABLE")).status == "SOURCE_UNAVAILABLE"

