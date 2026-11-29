"""All SQLAlchemy models registered under Base.metadata."""

from backend.app.models.agent_access import AgentAccessEvent, AgentGrant, ApplicationDraft
from backend.app.models.application import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    ResumeEvaluation,
)
from backend.app.models.artifact import CareerArtifact
from backend.app.models.automation import (
    ApplicationAttempt,
    ApplicationAutomationEvent,
    ApplicationAutomationJob,
    ApplicationQuestionAnswer,
    AutomationWorkerToken,
)
from backend.app.models.base import Base, generate_uuid
from backend.app.models.discovery_review import DiscoveryReviewItem
from backend.app.models.job import (
    JobAlert,
    JobAlertDeliveryState,
    JobEducationRequirement,
    JobEligibilityRequirement,
    JobIndustry,
    JobLifecycle,
    JobLocation,
    JobSkillRequirement,
    JobSourceAuthority,
    JobSourceObservation,
    JobSourceRecord,
    LiveSourceHealth,
    LiveSourceState,
    NormalizedJob,
    RawJobSnapshot,
    SavedJobSearch,
    SavedSearchAlertMode,
    UserJobState,
)
from backend.app.models.mail import (
    ApplicationStageEvent,
    MailConnection,
    MailEventProposal,
    RecruitingMailEvent,
)
from backend.app.models.operations import WorkerHeartbeat, WorkerRuntimeState
from backend.app.models.portfolio import Project, ProjectCustomSkill, ProjectSkill, UserCustomSkill
from backend.app.models.preference import (
    CareerPreference,
    CareerPreferenceCustomValue,
    UserPreferredCompany,
    UserPreferredIndustry,
    UserPreferredLocation,
    UserPreferredRole,
    UserPreferredSkill,
)
from backend.app.models.profile import (
    ApplicationAnswer,
    ApplicationProfile,
    EducationRecord,
    EmploymentRecord,
    WorkAuthorization,
)
from backend.app.models.profile_proposal import ProfileUpdateProposal
from backend.app.models.resume import (
    Resume,
    ResumeEvidenceItem,
    ResumeEvidenceSkill,
    ResumeVersion,
    UserSkill,
)
from backend.app.models.resume_review import ResumeTailoringReview, ResumeTailoringReviewItem
from backend.app.models.tailored_resume import TailoredResumeRevision, TailoredResumeRun
from backend.app.models.taxonomy import (
    Company,
    Industry,
    Location,
    Role,
    Skill,
    SkillAlias,
)
from backend.app.models.user import OAuthIdentity, User, UserSession

__all__ = [
    "AgentAccessEvent",
    "AgentGrant",
    "ApplicationDraft",
    "DiscoveryReviewItem",
    "ProfileUpdateProposal",
    "Project",
    "ProjectSkill",
    "ProjectCustomSkill",
    "UserCustomSkill",
    "CareerArtifact",
    "WorkerHeartbeat",
    "WorkerRuntimeState",
    "Base",
    "generate_uuid",
    # User & Session
    "User",
    "UserSession",
    "OAuthIdentity",
    # Profile & Factual Records
    "ApplicationProfile",
    "EducationRecord",
    "EmploymentRecord",
    "WorkAuthorization",
    "ApplicationAnswer",
    # Taxonomy
    "Role",
    "Skill",
    "SkillAlias",
    "Company",
    "Location",
    "Industry",
    # Career Preferences
    "CareerPreference",
    "CareerPreferenceCustomValue",
    "UserPreferredRole",
    "UserPreferredIndustry",
    "UserPreferredLocation",
    "UserPreferredCompany",
    "UserPreferredSkill",
    # Resumes & Skills
    "Resume",
    "ResumeVersion",
    "ResumeEvidenceItem",
    "ResumeEvidenceSkill",
    "UserSkill",
    "ResumeTailoringReview",
    "ResumeTailoringReviewItem",
    "TailoredResumeRun",
    "TailoredResumeRevision",
    "MailConnection",
    "RecruitingMailEvent",
    "MailEventProposal",
    "ApplicationStageEvent",
    "AutomationWorkerToken",
    "ApplicationAutomationJob",
    "ApplicationAttempt",
    "ApplicationQuestionAnswer",
    "ApplicationAutomationEvent",
    # Jobs
    "JobSourceRecord",
    "JobAlert",
    "JobAlertDeliveryState",
    "JobLifecycle",
    "JobSourceAuthority",
    "JobSourceObservation",
    "LiveSourceHealth",
    "LiveSourceState",
    "RawJobSnapshot",
    "NormalizedJob",
    "UserJobState",
    "SavedJobSearch",
    "SavedSearchAlertMode",
    "JobIndustry",
    "JobLocation",
    "JobSkillRequirement",
    "JobEducationRequirement",
    "JobEligibilityRequirement",
    # Applications & Evaluations
    "ResumeEvaluation",
    "Application",
    "ApplicationStatus",
    "ApplicationStatusHistory",
]

from backend.app.models.intelligence import (  # noqa: F401
    JobChangeEvent,
    SourceDiscoveryWork,
    SourceFetchEvidence,
    SourceRegistry,
)
from backend.app.models.platform import (  # noqa: F401  # noqa: F401
    CleanupDeletion,  # noqa: F401
    DiscoveryBatch,
    DiscoveryCandidate,
    JobReadinessReview,
    LocalPreparationTask,
    PlatformPreference,
    ResumeQualityReview,
    TransferReservation,
)
