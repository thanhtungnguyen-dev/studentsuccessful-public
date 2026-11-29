"""Skills the open jobs ask for that the user has not added yet, with how many jobs ask.

Counted straight from each open posting's title and description, so it works before any
structured skill extraction exists.
"""

from __future__ import annotations

import re

from sqlalchemy import select

from backend.app.models.job import NormalizedJob, published_eligible
from backend.app.models.portfolio import UserCustomSkill
from backend.app.models.resume import UserSkill
from backend.app.models.taxonomy import Skill

# Display name -> pattern found in a posting. Aliases count as the same skill.
SKILLS: dict[str, str] = {
    "Python": r"python", "Java": r"java(?!script)", "JavaScript": r"javascript|\bjs\b", "TypeScript": r"typescript",
    "C++": r"c\+\+", "C#": r"c#|\.net\b", "Go": r"golang",
    "Rust": r"\brust\b", "Kotlin": r"kotlin", "Swift": r"\bswift\b", "SQL": r"\bsql\b",
    "MATLAB": r"matlab", "Bash / shell scripting": r"\bbash\b|shell script", "Linux": r"linux|unix",
    "React": r"react(?!ive)", "Angular": r"angular", "Vue": r"\bvue", "Node.js": r"node\.?js", "Django": r"django",
    "Flask / FastAPI": r"flask|fastapi", "Spring": r"\bspring\b", "HTML / CSS": r"\bhtml|\bcss\b",
    "REST APIs": r"\brest(?:ful)?\b|\bapis?\b", "GraphQL": r"graphql", "Git": r"\bgit\b|github|gitlab",
    "Docker": r"docker|container", "Kubernetes": r"kubernetes|\bk8s\b", "AWS": r"\baws\b|amazon web services",
    "Azure": r"azure", "Google Cloud": r"\bgcp\b|google cloud", "CI/CD": r"ci/cd|continuous integration|github actions|jenkins",
    "Terraform": r"terraform|infrastructure as code", "PostgreSQL": r"postgres", "MongoDB / NoSQL": r"mongo|nosql|dynamodb",
    "Redis": r"\bredis\b", "Kafka": r"kafka", "Spark": r"\bspark\b|databricks", "Airflow": r"airflow",
    "Machine learning": r"machine learning|\bml\b", "Deep learning": r"deep learning|neural network",
    "PyTorch": r"pytorch", "TensorFlow": r"tensorflow|keras", "LLMs / generative AI": r"\bllms?\b|large language|generative ai|genai",
    "Data analysis": r"data analy", "Pandas / NumPy": r"pandas|numpy", "Tableau / Power BI": r"tableau|power ?bi",
    "Excel": r"\bexcel\b", "Statistics": r"statistic", "Data structures and algorithms": r"data structures|algorithms",
    "System design": r"system design|distributed systems|scalab", "Object-oriented design": r"object[- ]oriented|\boop\b",
    "Testing": r"unit test|automated test|test automation|\bqa\b|pytest|jest", "Agile / Scrum": r"agile|scrum",
    "Microservices": r"microservice", "Security": r"security|cyber", "Networking": r"computer network|network(?:ing)? (?:protocol|engineer|stack|security)|tcp/ip|\broute|switching",
    "Embedded systems": r"embedded|firmware|microcontroller", "Verilog / FPGA": r"verilog|vhdl|fpga",
    "Mobile development": r"android|\bios\b|mobile app", "Figma / UX": r"figma|user experience|\bux\b",
}
_PATTERNS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in SKILLS.items()}


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", value.lower())


def skills_to_learn(session, user_id, limit: int = 12) -> dict:
    jobs = session.execute(select(NormalizedJob.title, NormalizedJob.description).where(published_eligible())).all()
    have = {_norm(v) for v in session.scalars(select(UserCustomSkill.value).where(UserCustomSkill.user_id == user_id))}
    have |= {_norm(v) for v in session.scalars(
        select(Skill.name).join(UserSkill, UserSkill.skill_id == Skill.id).where(UserSkill.user_id == user_id))}
    counts: dict[str, int] = {}
    for title, description in jobs:
        text = f"{title or ''}\n{description or ''}"
        for name, pattern in _PATTERNS.items():
            if pattern.search(text):
                counts[name] = counts.get(name, 0) + 1
    def owned(name: str) -> bool:
        return any(_norm(part) in have for part in re.split(r" / |, ", name)) or _norm(name) in have
    items = [{"skill": n, "jobs": c} for n, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if not owned(n)]
    return {"total_jobs": len(jobs), "items": items[:limit]}
