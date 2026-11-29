"""Owner-scoped, revocable, expiring access for AI agents (provider-neutral).

An agent never gets database access or a session cookie. It gets a bearer token
(``ssa_…``, shown once, stored as SHA-256) bound to:

* one owner, a label and a display-only ``agent_kind``;
* explicit scopes (``candidate:read`` / ``applications:read`` / ``applications:prepare``);
  submission is not a grantable scope;
* explicit context sections; everything else is withheld;
* an expiry of at most 31 days.

Every request, allowed or refused, is written to the append-only audit table, and a
per-grant rate limit applies. Missing facts are returned as explicit ``missing``
entries, never as invented values.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.agent_access import (
    AGENT_KINDS,
    AGENT_SCOPES,
    CONTEXT_SECTIONS,
    DEFAULT_SECTIONS,
    AgentAccessEvent,
    AgentGrant,
)
from backend.app.models.base import utc_now
from backend.app.models.profile import ApplicationAnswer
from backend.app.models.user import User

TOKEN_PREFIX = "ssa_"
MAX_GRANT_DAYS = 31
DEFAULT_GRANT_DAYS = 7
RATE_LIMIT_PER_MINUTE = 60
MAX_ACTIVE_GRANTS = 10
CONTEXT_SCHEMA = "studentsuccessful.candidate-context.v1"

_IDENTITY_FIELDS = ("legal_first_name", "legal_middle_name", "legal_last_name", "preferred_name",
                    "linkedin_url", "github_url", "portfolio_url")
# Street address and postal code are never released to agents.
_CONTACT_FIELDS = ("phone_number", "address_city", "address_state_province", "address_country_code")


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


# ------------------------------------------------------------------ pure context builder
def build_agent_context(profile: dict, sections: list[str], *, account_email: str | None,
                        answers: list[dict], now: datetime) -> dict:
    """Filter a ``CandidateProfileRead`` JSON dump down to the granted sections.

    ``answers`` are the owner's saved answers (dicts with prompt/value/risk/approved/
    expires_at/id). Only answers approved for reuse and unexpired are ever released;
    SENSITIVE ones additionally need the ``sensitive_answers`` section.
    """

    granted = set(sections)
    person = profile.get("profile") or {}
    out: dict = {"schema": CONTEXT_SCHEMA, "facts_source": "ADDED_BY_USER", "sections": sorted(granted),
                 "generated_at": now.isoformat()}
    missing: list[dict] = []

    def need(section: str, field: str, reason: str) -> None:
        missing.append({"section": section, "field": field, "reason": reason})

    if "identity" in granted:
        out["identity"] = {key: person.get(key) for key in _IDENTITY_FIELDS}
        if not person:
            need("identity", "legal_name", "No application profile saved")
        for key in ("linkedin_url", "github_url"):
            if not person.get(key):
                need("identity", key, "Not provided")
    if "contact" in granted:
        out["contact"] = {"email": account_email, **{key: person.get(key) for key in _CONTACT_FIELDS}}
        for key in ("phone_number", "address_city", "address_country_code"):
            if not person.get(key):
                need("contact", key, "Not provided")
    if "education" in granted:
        out["education"] = profile.get("education", [])
        if not out["education"]:
            need("education", "education", "No education entries")
        elif not any(row.get("expected_grad_year") for row in out["education"]):
            need("education", "graduation_date", "No graduation or expected graduation date")
    if "employment" in granted:
        out["employment"] = profile.get("employment", [])
        if not out["employment"]:
            need("employment", "employment", "No employment or internship entries")
    if "projects" in granted:
        out["projects"] = profile.get("projects", [])
        if not out["projects"]:
            need("projects", "projects", "No projects")
    if "skills" in granted:
        out["skills"] = profile.get("skills", [])
        out["custom_skills"] = profile.get("custom_skills", [])
        if not out["skills"] and not out["custom_skills"]:
            need("skills", "skills", "No confirmed or evidenced skills")
    if "resume_evidence" in granted:
        out["resume_evidence"] = profile.get("resume_evidence", [])
    if "work_authorization" in granted:
        rows = profile.get("work_authorizations", [])
        out["work_authorizations"] = rows
        if not any((row.get("country_code") or "").upper() == "CA" for row in rows):
            need("work_authorization", "CA", "No confirmed Canadian work authorization; do not assume one")
    if "preferences" in granted:
        out["preferences"] = profile.get("preferences", {})
    if "answers" in granted or "sensitive_answers" in granted:
        released = []
        for answer in answers:
            expires = answer.get("expires_at")
            if not answer.get("approved") or (expires is not None and expires <= now):
                continue
            if answer.get("risk") == "SENSITIVE" and "sensitive_answers" not in granted:
                continue
            if answer.get("risk") != "SENSITIVE" and "answers" not in granted:
                continue
            released.append({"id": answer["id"], "question": answer["prompt"], "answer": answer["value"],
                             "risk": answer.get("risk"), "expires_at": _iso(expires)})
        out["approved_answers"] = released
        if not any("start" in a["question"].casefold() or "availab" in a["question"].casefold() for a in released):
            need("answers", "availability", "No approved availability / start-date answer")
    withheld = sorted(set(CONTEXT_SECTIONS) - granted)
    out["withheld_sections"] = withheld
    out["missing"] = missing
    return out


_GROUP_SECTIONS = {"EDUCATION": "education", "EXPERIENCE": "employment", "PROJECT": "projects"}
_CONTACT_SECTIONS = {"EMAIL": "contact", "PHONE": "contact", "LOCATION": "contact",
                     "LINKEDIN": "identity", "GITHUB": "identity", "WEBSITE": "identity"}
WITHHELD_NAME = ""


def _from_resume(fact_id: str) -> bool:
    return fact_id.startswith(("evidence:", "evidence-section:"))


def scope_factbook(factbook, sections):
    """Return a FactBook containing only what ``sections`` allow.

    This is the single filter for every agent-facing read *and* write: the job detail,
    proposal checking and system draft composition all use the scoped book, so a fact the
    owner did not release can be neither read nor cited. Facts parsed from the uploaded
    resume additionally require ``resume_evidence``.
    """

    from dataclasses import replace

    granted = set(sections)
    evidence_ok = "resume_evidence" in granted

    def allowed(fact_id: str, section: str | None) -> bool:
        return section in granted and (evidence_ok or not _from_resume(fact_id))

    groups = tuple(g for g in factbook.groups if allowed(g.id, _GROUP_SECTIONS.get(g.kind)))
    contacts = tuple(c for c in factbook.contacts if allowed(c.id, _CONTACT_SECTIONS.get(c.kind)))
    skills = tuple(s for s in factbook.skills if allowed(s.id, "skills"))
    name = factbook.name if allowed(factbook.name_fact_id, "identity") else WITHHELD_NAME
    return replace(factbook, name=name, contacts=contacts, groups=groups, skills=skills)


def scope_saved_answers(saved, sections):
    """Saved answers an agent-prepared draft may use: approved ones only, sensitive ones only when granted."""

    granted = set(sections)
    return [a for a in saved if a.approved_for_reuse and (
        ("sensitive_answers" in granted) if a.risk == "SENSITIVE" else ("answers" in granted))]


def validate_grant_request(scopes: list[str], sections: list[str], agent_kind: str, days: int) -> None:
    if not scopes or set(scopes) - set(AGENT_SCOPES):
        raise StudentSuccessfulException(422, "AGENT_SCOPE_INVALID", "Unknown or empty scope")
    if set(sections) - set(CONTEXT_SECTIONS):
        raise StudentSuccessfulException(422, "AGENT_SECTION_INVALID", "Unknown context section")
    if agent_kind not in AGENT_KINDS:
        raise StudentSuccessfulException(422, "AGENT_KIND_INVALID", "Unknown agent kind")
    if not 1 <= days <= MAX_GRANT_DAYS:
        raise StudentSuccessfulException(422, "AGENT_EXPIRY_INVALID", f"Expiry must be 1 to {MAX_GRANT_DAYS} days")


_UNAUTHORIZED = ("AGENT_UNAUTHORIZED", "Agent token is missing, expired, revoked or invalid")


class AgentAccessService:
    # -------------------------------------------------------------- owner side
    @staticmethod
    def create(owner, *, label: str, agent_kind: str, scopes: list[str], sections: list[str] | None,
               days: int, uow) -> tuple[AgentGrant, str]:
        sections = list(DEFAULT_SECTIONS) if sections is None else sections
        validate_grant_request(scopes, sections, agent_kind, days)
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        now = utc_now()
        active = session.scalar(select(func.count()).select_from(AgentGrant).where(
            AgentGrant.user_id == owner, AgentGrant.revoked_at.is_(None), AgentGrant.expires_at > now))
        if active >= MAX_ACTIVE_GRANTS:
            raise StudentSuccessfulException(409, "AGENT_GRANT_LIMIT", "Revoke an existing agent before adding another")
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        row = AgentGrant(user_id=owner, label=label.strip(), agent_kind=agent_kind,
                         scopes=sorted(set(scopes)), sections=sorted(set(sections)), token_sha256=sha256(token),
                         created_at=now, expires_at=now + timedelta(days=days))
        session.add(row)
        session.flush()
        return row, token

    @staticmethod
    def list(owner, uow) -> list[AgentGrant]:
        return list(uow.session.scalars(select(AgentGrant).where(AgentGrant.user_id == owner)
                                        .order_by(AgentGrant.created_at.desc())))

    @staticmethod
    def _owned(owner, grant_id, uow) -> AgentGrant:
        row = uow.session.scalar(select(AgentGrant).where(AgentGrant.id == grant_id, AgentGrant.user_id == owner))
        if row is None:
            raise StudentSuccessfulException(404, "AGENT_GRANT_NOT_FOUND", "Agent grant not found")
        return row

    @classmethod
    def revoke(cls, owner, grant_id, uow) -> AgentGrant:
        row = cls._owned(owner, grant_id, uow)
        if row.revoked_at is None:
            row.revoked_at = utc_now()
        uow.session.flush()
        return row

    @classmethod
    def events(cls, owner, grant_id, uow, limit: int = 100) -> list[AgentAccessEvent]:
        cls._owned(owner, grant_id, uow)
        return list(uow.session.scalars(
            select(AgentAccessEvent).where(AgentAccessEvent.grant_id == grant_id, AgentAccessEvent.user_id == owner)
            .order_by(AgentAccessEvent.created_at.desc()).limit(limit)))

    # -------------------------------------------------------------- agent side
    @staticmethod
    def _record(uow, grant: AgentGrant, action: str, outcome: str, detail: str | None = None) -> None:
        uow.session.add(AgentAccessEvent(grant_id=grant.id, user_id=grant.user_id, action=action[:60],
                                         outcome=outcome, detail=(detail or None) and detail[:200]))

    @classmethod
    def _refuse(cls, uow, grant: AgentGrant, action: str, outcome: str, detail: str) -> None:
        """Record a refusal in its own commit so it survives the request's rollback."""

        cls._record(uow, grant, action, outcome, detail)
        uow.commit()

    @classmethod
    def record_outcome(cls, uow, grant: AgentGrant, action: str, detail: str) -> None:
        """Record a failed operation after authorization (e.g. preparation refused)."""

        uow.rollback()
        cls._record(uow, grant, action, "DENIED", detail)
        uow.commit()

    @classmethod
    def authorize(cls, token: str | None, scope: str, action: str, uow) -> AgentGrant:
        """Authenticate, check scope and rate limit, and audit. Refusals are committed before raising."""

        if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
            raise StudentSuccessfulException(401, *_UNAUTHORIZED)
        session = uow.session
        grant = session.scalar(select(AgentGrant).where(AgentGrant.token_sha256 == sha256(token)).with_for_update())
        if grant is None:
            raise StudentSuccessfulException(401, *_UNAUTHORIZED)
        now = utc_now()
        user = session.get(User, grant.user_id)
        reason = ("revoked" if grant.revoked_at is not None else "expired" if grant.expires_at <= now
                  else "owner inactive" if user is None or not user.is_active else None)
        if reason is not None:
            cls._refuse(uow, grant, action, "DENIED", reason)
            raise StudentSuccessfulException(401, *_UNAUTHORIZED)
        if scope not in grant.scopes:
            cls._refuse(uow, grant, action, "DENIED", f"missing scope {scope}")
            raise StudentSuccessfulException(403, "AGENT_SCOPE_REQUIRED", f"This agent was not granted {scope}")
        # Rate-limited refusals do not count, so hammering cannot extend a lockout; every other
        # request (served or refused after authentication) does.
        recent = session.scalar(select(func.count()).select_from(AgentAccessEvent).where(
            AgentAccessEvent.grant_id == grant.id, AgentAccessEvent.outcome != "RATE_LIMITED",
            AgentAccessEvent.created_at > now - timedelta(minutes=1)))
        if recent >= RATE_LIMIT_PER_MINUTE:
            cls._refuse(uow, grant, action, "RATE_LIMITED", f"over {RATE_LIMIT_PER_MINUTE}/min")
            raise StudentSuccessfulException(429, "AGENT_RATE_LIMITED", "Too many agent requests; retry in a minute")
        grant.last_used_at = now
        cls._record(uow, grant, action, "ALLOWED")
        session.flush()
        return grant

    @staticmethod
    def candidate_context(grant: AgentGrant, uow) -> dict:
        from backend.app.services.candidate_profile import CandidateProfileService

        session = uow.session
        profile = CandidateProfileService.read(grant.user_id, uow).model_dump(mode="json")
        user = session.get(User, grant.user_id)
        answers = [
            {"id": str(row.id), "prompt": row.original_question_prompt, "value": row.answer_value,
             "risk": row.risk_level, "approved": row.user_approved_for_reuse, "expires_at": row.expires_at}
            for row in session.scalars(select(ApplicationAnswer).where(ApplicationAnswer.user_id == grant.user_id))
        ]
        context = build_agent_context(profile, list(grant.sections), account_email=user.email if user else None,
                                      answers=answers, now=utc_now())
        context["grant"] = {"id": str(grant.id), "label": grant.label, "scopes": list(grant.scopes),
                            "expires_at": grant.expires_at.isoformat()}
        return context
