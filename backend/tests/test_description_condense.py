"""Job descriptions are stored shorter without losing anything about the job."""

from backend.app.ingestion.description_condense import (
    MAX_CONDENSED_CHARS,
    REASONS,
    condense,
    condense_description,
)

HPE_LIKE = """Software Development Intern, AI-Assisted Development (Winter 2027) / Stagiaire en développement de logiciel (Hiver 2027)
This role has been designed as 'Hybrid' with a requirement that you will work on average 2 days per week from an office.
Who We Are:
We make bold moves, together, and are a force for good.
Job Description:
About the Role
We are looking for a motivated Software Engineering Intern to work closely with senior developers on a network management service.
What You'll Work On
Developing end-to-end test scenarios for realistic user, network, or device workflows.
What You'll Learn
Professional code review and engineering practices.
Mentorship
You'll work closely with a senior developer who will help define and scope your project.
About You
Experience with Rust, Linux or Git is helpful, but not required.
Stagiaire en développement de logiciel, développement assisté par l'IA (Hiver 2027)
Nous recherchons un(e) stagiaire en génie logiciel motivé(e) qui travaillera en étroite collaboration avec des développeurs expérimentés sur un service de gestion de réseau.
Vous utiliserez des outils modernes pour comprendre du code existant et analyser des problèmes dans le cadre de votre stage.
Accessibility
Example Co is committed to an inclusive workplace and encourages applications from individuals with disabilities.
What We Can Offer You:
Health & Wellbeing
We strive to provide a comprehensive suite of benefits.
Compensation
– Canada: Hourly Salary CAD $17.95 - $31.00
Example Co is an Equal Employment Opportunity employer. We do not discriminate on the basis of race.
Recruitment Fraud Alert
Individuals impersonate our company to offer fake opportunities. Report it at https://example.com/fraud.
Follow @ExampleCareers on Instagram to see the latest.
#canada
Job:
Job Level: N/A
We are looking for a motivated Software Engineering Intern to work closely with senior developers on a network management service.
"""

JOB_CONTENT = (
    "(Winter 2027)", "Hybrid", "Software Engineering Intern to work closely", "Developing end-to-end test scenarios",
    "Mentorship", "define and scope your project",
    "About You", "Rust, Linux or Git", "Hourly Salary CAD $17.95 - $31.00",
)
NOT_JOB_CONTENT = (
    "bold moves", "What You'll Learn", "Professional code review", "Nous recherchons", "individuals with disabilities", "suite of benefits",
    "Equal Employment", "impersonate", "https://", "Follow @", "#canada", "Job Level",
)


def test_keeps_every_part_of_the_job_and_drops_only_boilerplate():
    out = condense_description(HPE_LIKE)
    for kept in JOB_CONTENT:
        assert kept in out, kept
    for dropped in NOT_JOB_CONTENT:
        assert dropped not in out, dropped
    assert out.count("We are looking for a motivated") == 1  # duplicate removed once
    assert len(out) < len(HPE_LIKE) * 0.6


def test_every_removed_line_has_a_reason():
    result = condense(HPE_LIKE)
    assert result.removed_lines
    assert all(reason in REASONS for reason, _ in result.removed_lines)
    original = {" ".join(line.split()) for line in HPE_LIKE.splitlines() if line.strip()}
    explained = set(result.text.splitlines()) | {line for _, line in result.removed_lines}
    assert original <= explained | {line for line in original if line.rstrip(":") != line}  # kept or explained


def test_budget_keeps_facts_and_requirements_first_in_original_order():
    filler = "\n".join(f"The team ships feature number {i} to many happy users every quarter." for i in range(120))
    text = ("About the role\n" + filler + "\nWhat we're looking for\nExperience with Python and SQL.\n"
            "Enrolled in a Bachelor's degree.\nCompensation\n$30 per hour\nStart date: January 2027")
    result = condense(text)
    out = result.text
    assert len(out) <= MAX_CONDENSED_CHARS + 200
    for must in ("Experience with Python and SQL.", "Enrolled in a Bachelor's degree.", "$30 per hour", "Start date: January 2027"):
        assert must in out, must
    assert out.index("Experience with Python") < out.index("$30 per hour")  # original order kept
    assert any(reason == "BUDGET" for reason, _ in result.removed_lines)


def test_short_text_french_only_and_empty_input():
    assert condense_description("Build software in Python.") == "Build software in Python."
    french = ("Nous recherchons un stagiaire en développement logiciel pour l'équipe.\n"
              "Vous travaillerez avec des développeurs sur des services de réseau pour le stage.\n")
    assert condense_description(french) is None  # French is always removed
    assert condense_description("   ") is None
    assert condense_description(None) is None


def test_one_line_posting_loses_only_the_notice_sentence():
    blob = ("Build and ship backend services in Python with the platform team during your co-op. "
            "You will write tests, review code and deploy to production every week. " * 4
            + "We are proud to be an equal opportunity employer and consider all qualified applicants regardless of race.")
    out = condense_description(blob)
    assert "Build and ship backend services" in out and "write tests" in out
    assert "equal opportunity" not in out


def test_term_and_pay_on_a_mixed_language_line_are_kept():
    english = "Develop Power Automate flows and SharePoint solutions for project managers. " * 8
    mixed = "Fourchette de rémunération: $25,50 à $35,00 The Opportunity: Work term starting in January 2027."
    out = condense_description(english + "\n" + mixed + "\nLe rôle est axé sur l'optimisation des opérations et des processus.")
    assert "Work term starting in January 2027" in out
    assert "Le rôle est axé" not in out
