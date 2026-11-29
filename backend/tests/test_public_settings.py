import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings


@pytest.mark.parametrize("override", [
    {"APP_ENV": "production"},
    {"HOST": "0.0.0.0"},
    {"FRONTEND_ORIGIN": "https://example.invalid"},
    {"FRONTEND_ORIGIN": "http://localhost.example.invalid"},
    {"DATABASE_URL": "postgresql://example.invalid/studentsuccessful_demo"},
    {"DATABASE_MIGRATION_URL": "postgresql://localhost/production"},
    {"STORAGE_BACKEND": "s3"},
    {"GOOGLE_OAUTH_CLIENT_ID": "synthetic-id"},
    {"LIVE_SOURCE_DISCOVERY_ENABLED": True},
    {"FEATURE_APPLICATION_AUTOMATION": True},
    {"AUTOMATION_AUTO_SUBMIT_ENABLED": True},
    {"FEATURE_MAIL_INTELLIGENCE": True},
    {"RESUME_TAILOR_PROVIDER": "ollama"},
])
def test_settings_reject_live_configuration(override):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **override)


def test_settings_accept_local_origin():
    settings = Settings(_env_file=None, FRONTEND_ORIGIN="http://127.0.0.1:3000/")
    assert settings.FRONTEND_ORIGIN == "http://127.0.0.1:3000"
