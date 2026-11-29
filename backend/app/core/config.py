"""Application configuration loaded from environment variables."""

import re
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Determine project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class Settings(BaseSettings):
    APP_NAME: str = "StudentSuccessful"
    APP_ENV: str = "development"
    DEBUG: bool = True
    PLATFORM_TIMEZONE: str = "America/Edmonton"
    PLATFORM_DAILY_TRANSFER_BYTES: int = Field(default=50 * 1024 * 1024, ge=1048576)
    PLATFORM_CRITICAL_RESERVE_BYTES: int = Field(default=5 * 1024 * 1024, ge=65536)
    PLATFORM_MONTHLY_PROVIDER_BYTES: int | None = Field(default=None, ge=1048576)

    # PostgreSQL is authoritative in development and integration tests.
    DATABASE_URL: str = "postgresql+psycopg2://localhost:5432/studentsuccessful_demo"
    # An optional direct/admin PostgreSQL connection used only by Alembic.
    # Application requests and workers always continue to use DATABASE_URL.
    DATABASE_MIGRATION_URL: str | None = None
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 5
    DATABASE_POOL_TIMEOUT_SECONDS: int = 30
    DATABASE_POOL_RECYCLE_SECONDS: int = 1_800
    DATABASE_CONNECT_TIMEOUT_SECONDS: int = 10

    # Server Host & Port
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Session & Security
    # Opaque DB sessions store SHA-256 token hashes in `user_sessions`.
    # CSRF tokens are random 256-bit tokens with SHA-256 stored in `user_sessions`.
    SESSION_COOKIE_NAME: str = "ss_demo_session"
    SESSION_COOKIE_SECURE: bool = False
    SESSION_EXPIRE_DAYS: int = 14
    # Optional: Google Web OAuth client; never use OAuth secrets in Next.js.
    GOOGLE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_OAUTH_CLIENT_SECRET: str = ""
    FRONTEND_ORIGIN: str = "http://localhost:3000"

    # Storage Adapter (local in development; private S3-compatible storage in production)
    STORAGE_BACKEND: str = "local"
    # Demo/staging-only opt-in for platforms with ephemeral local filesystems.
    ALLOW_EPHEMERAL_LOCAL_STORAGE: bool = False
    STORAGE_LOCAL_ROOT: str = str(PROJECT_ROOT / "data" / "resumes")
    STORAGE_S3_BUCKET: str = ""
    STORAGE_S3_REGION: str = ""
    STORAGE_S3_ENDPOINT_URL: str | None = None
    STORAGE_S3_PREFIX: str = "resumes"

    # A JSON array of public, credential-free ATS board configurations. It is
    # parsed only by the manual live-ingestion command, so a bad operational
    # configuration cannot stop the web application from starting.
    LIVE_SOURCE_DISCOVERY_ENABLED: bool = False
    LIVE_JOB_SOURCES_JSON: str = "[]"
    LIVE_JOB_HTTP_TIMEOUT_SECONDS: float = 10.0
    LIVE_COLLECTOR_CONCURRENCY: int = 3
    LIVE_COLLECTOR_MAX_BACKOFF_SECONDS: int = 3600

    # Worker heartbeats make a stopped collector distinguishable from an
    # individual source failure. The lease protects deploy overlap and restart.
    WORKER_LEASE_SECONDS: int = 120
    WORKER_HEARTBEAT_STALE_SECONDS: int = 180

    # Canonical job lifecycle is deliberately conservative: one complete
    # successful absence makes a job stale, while two are needed for closure.
    JOB_NEW_WINDOW_HOURS: int = 72
    JOB_CLOSE_AFTER_SUCCESSFUL_ABSENCES: int = 2
    # Only this market is active. Provider/queue machinery delegates country
    # interpretation to a versioned policy; no US sources/policy are activated.
    JOB_MARKET_CODE: Literal["CA"] = "CA"
    JOB_VERIFICATION_MAX_AGE_HOURS: int = Field(default=72, ge=1, le=168)
    JOB_VERIFICATION_REFRESH_MIN_HOURS: int = Field(default=6, ge=1, le=24)
    LIVE_FETCH_EVIDENCE_MAX_BYTES: int = Field(default=32*1024*1024, ge=1024*1024, le=128*1024*1024)
    LIVE_FETCH_EVIDENCE_RETENTION_DAYS: int = Field(default=7, ge=1, le=30)
    LIVE_FETCH_EVIDENCE_PER_SOURCE: int = Field(default=2, ge=1, le=10)

    # Job-specific tailored resumes. The deterministic provider needs no network,
    # credits or model; model providers are explicit, local opt-ins and fall back
    # to deterministic selection when unavailable. Consumer chat plans are not
    # assumed to include API credits.
    FEATURE_TAILORED_RESUMES: bool = True
    RESUME_TAILOR_PROVIDER: Literal["deterministic", "claude_cli", "ollama"] = "deterministic"
    RESUME_TAILOR_MODEL: str | None = None
    RESUME_TAILOR_CLAUDE_CLI: str = "claude"
    RESUME_TAILOR_OLLAMA_URL: str = "http://127.0.0.1:11434"
    RESUME_TAILOR_TIMEOUT_SECONDS: float = Field(default=120.0, gt=0, le=600)
    RESUME_TAILOR_MAX_PAGES: int = Field(default=1, ge=1, le=2)

    # Application automation (Slice B). The browser runs in a local worker, never in
    # an API request. Automatic submission is off unless explicitly enabled, and
    # even then only on allowlisted employer ATS hosts for approved answers.
    FEATURE_APPLICATION_AUTOMATION: bool = False
    AUTOMATION_AUTO_SUBMIT_ENABLED: bool = False
    AUTOMATION_SITE_ALLOWLIST: str = "boards.greenhouse.io,job-boards.greenhouse.io,jobs.lever.co,jobs.ashbyhq.com"
    AUTOMATION_DAILY_SUBMIT_CAP: int = Field(default=10, ge=0, le=100)
    AUTOMATION_LEASE_SECONDS: int = Field(default=900, ge=60, le=7200)

    # Recruiting email updates (Slice C). An external reader (e.g. a Gemini automation)
    # pushes bounded summaries; no mailbox credentials are stored here. Status changes
    # always need the user's acceptance; this flag only auto-records acknowledgements.
    FEATURE_MAIL_INTELLIGENCE: bool = False
    MAIL_AUTO_APPLY_CONFIRMATIONS: bool = False
    FEATURE_ANALYTICS: bool = True

    # Accounts allowed to see the private discovery Needs Review queue (comma-separated
    # emails). Empty means nobody: the route then answers 404 for every user.
    DISCOVERY_REVIEW_OPERATOR_EMAILS: str = ""

    @property
    def discovery_review_operators(self) -> frozenset[str]:
        return frozenset(e.strip().casefold() for e in self.DISCOVERY_REVIEW_OPERATOR_EMAILS.split(",") if e.strip())

    @property
    def automation_allowlist(self) -> tuple[str, ...]:
        return tuple(
            domain.strip().casefold() for domain in self.AUTOMATION_SITE_ALLOWLIST.split(",") if domain.strip()
        )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    @property
    def migration_database_url(self) -> str:
        """Use a direct migration connection when one is explicitly configured."""
        return self.DATABASE_MIGRATION_URL or self.DATABASE_URL

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        """Enforces fast failure when entering production with insecure or missing configurations."""
        from zoneinfo import ZoneInfo
        # Public portfolio edition: reject live infrastructure and automation.
        if self.APP_ENV not in {"development", "test"}:
            raise ValueError("Public portfolio backend supports local development and tests only")
        for dsn in (self.DATABASE_URL, self.DATABASE_MIGRATION_URL):
            if dsn:
                target = urlsplit(dsn)
                if target.scheme not in {"postgresql", "postgresql+psycopg2"} or target.hostname not in {"localhost", "127.0.0.1", "::1"} or target.query or target.fragment:
                    raise ValueError("Public portfolio requires a loopback PostgreSQL database with no URL options")
        if self.HOST not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Public portfolio backend must bind to loopback")
        if (self.STORAGE_BACKEND != "local" or self.GOOGLE_OAUTH_CLIENT_ID or self.GOOGLE_OAUTH_CLIENT_SECRET
                or self.LIVE_SOURCE_DISCOVERY_ENABLED or self.LIVE_JOB_SOURCES_JSON != "[]"
                or self.AUTOMATION_AUTO_SUBMIT_ENABLED or self.FEATURE_APPLICATION_AUTOMATION
                or self.FEATURE_MAIL_INTELLIGENCE or self.MAIL_AUTO_APPLY_CONFIRMATIONS
                or self.RESUME_TAILOR_PROVIDER != "deterministic" or self.DISCOVERY_REVIEW_OPERATOR_EMAILS):
            raise ValueError("External integrations and live automation are disabled in the public portfolio")
        ZoneInfo(self.PLATFORM_TIMEZONE)
        if self.PLATFORM_CRITICAL_RESERVE_BYTES >= self.PLATFORM_DAILY_TRANSFER_BYTES:
            raise ValueError("Critical reserve must be smaller than the daily budget")
        if bool(self.GOOGLE_OAUTH_CLIENT_ID) != bool(self.GOOGLE_OAUTH_CLIENT_SECRET):
            raise ValueError("Google OAuth requires both client ID and client secret")
        if self.APP_ENV not in {"development", "test", "production"}:
            raise ValueError("APP_ENV must be development, test, or production")
        if self.STORAGE_S3_ENDPOINT_URL is not None:
            self.STORAGE_S3_ENDPOINT_URL = self.STORAGE_S3_ENDPOINT_URL.strip() or None
        origin = urlsplit(self.FRONTEND_ORIGIN)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.username is not None
            or origin.password is not None
            or origin.path not in {"", "/"}
            or origin.query
            or origin.fragment
            or "*" in self.FRONTEND_ORIGIN
        ):
            raise ValueError("FRONTEND_ORIGIN must be a single explicit HTTP(S) origin")
        # Browser Origin serialization omits default ports and a trailing slash.
        port = origin.port
        hostname = origin.hostname.lower()
        host = f"[{hostname}]" if ":" in hostname else hostname
        if port is not None and (origin.scheme, port) not in {("http", 80), ("https", 443)}:
            host += f":{port}"
        self.FRONTEND_ORIGIN = f"{origin.scheme}://{host}"

        if not 1 <= self.DATABASE_POOL_SIZE <= 50:
            raise ValueError("DATABASE_POOL_SIZE must be between 1 and 50")
        if not 0 <= self.DATABASE_MAX_OVERFLOW <= 50:
            raise ValueError("DATABASE_MAX_OVERFLOW must be between 0 and 50")
        if not 1 <= self.DATABASE_POOL_TIMEOUT_SECONDS <= 120:
            raise ValueError("DATABASE_POOL_TIMEOUT_SECONDS must be between 1 and 120")
        if not 60 <= self.DATABASE_POOL_RECYCLE_SECONDS <= 86_400:
            raise ValueError("DATABASE_POOL_RECYCLE_SECONDS must be between 60 and 86400")
        if not 1 <= self.DATABASE_CONNECT_TIMEOUT_SECONDS <= 60:
            raise ValueError("DATABASE_CONNECT_TIMEOUT_SECONDS must be between 1 and 60")
        if not 60 <= self.WORKER_LEASE_SECONDS <= 3_600:
            raise ValueError("WORKER_LEASE_SECONDS must be between 60 and 3600")
        if not self.WORKER_LEASE_SECONDS <= self.WORKER_HEARTBEAT_STALE_SECONDS <= 7_200:
            raise ValueError(
                "WORKER_HEARTBEAT_STALE_SECONDS must be at least the worker lease and at most 7200"
            )
        if self.STORAGE_BACKEND not in {"local", "s3"}:
            raise ValueError("STORAGE_BACKEND must be local or s3")
        if self.STORAGE_BACKEND == "s3":
            prefix = PurePosixPath(self.STORAGE_S3_PREFIX)
            if (
                not self.STORAGE_S3_BUCKET
                or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", self.STORAGE_S3_BUCKET)
            ):
                raise ValueError("STORAGE_S3_BUCKET must be a valid bucket name")
            if not self.STORAGE_S3_REGION.strip():
                raise ValueError("STORAGE_S3_REGION is required for S3 storage")
            if (
                not self.STORAGE_S3_PREFIX
                or "\\" in self.STORAGE_S3_PREFIX
                or prefix.is_absolute()
                or any(part in {"", ".", ".."} for part in prefix.parts)
            ):
                raise ValueError("STORAGE_S3_PREFIX must be a safe relative object prefix")
            if self.STORAGE_S3_ENDPOINT_URL:
                endpoint = urlsplit(self.STORAGE_S3_ENDPOINT_URL)
                if (
                    endpoint.scheme not in {"http", "https"}
                    or not endpoint.hostname
                    or endpoint.username is not None
                    or endpoint.password is not None
                    or endpoint.query
                    or endpoint.fragment
                ):
                    raise ValueError("STORAGE_S3_ENDPOINT_URL must be an explicit HTTP(S) endpoint")
        if self.APP_ENV == "production":
            if self.DEBUG:
                raise ValueError("Production requires DEBUG=false")
            if not self.SESSION_COOKIE_SECURE:
                raise ValueError("Production requires SESSION_COOKIE_SECURE=true")
            if self.SESSION_COOKIE_NAME != "__Host-ss_session":
                raise ValueError("Production requires SESSION_COOKIE_NAME=__Host-ss_session")
            if origin.scheme != "https":
                raise ValueError("Production requires an HTTPS FRONTEND_ORIGIN")
            if not self.DATABASE_URL.startswith("postgresql"):
                raise ValueError(
                    "CRITICAL: a production PostgreSQL DATABASE_URL is required."
                )
            if self.STORAGE_BACKEND != "s3" and not (
                self.STORAGE_BACKEND == "local" and self.ALLOW_EPHEMERAL_LOCAL_STORAGE
            ):
                raise ValueError("Production requires private S3-compatible resume storage")
            if self.STORAGE_S3_ENDPOINT_URL and not self.STORAGE_S3_ENDPOINT_URL.startswith("https://"):
                raise ValueError("Production S3 endpoints must use HTTPS")
        return self


settings = Settings()
