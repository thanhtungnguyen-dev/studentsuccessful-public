"""Offline tests by default. Explicit disposable PostgreSQL opt-in for integration."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEST_URL = None


def pytest_addoption(parser):
    parser.addoption("--integration", action="store_true", help="Run opt-in disposable local PostgreSQL tests")


def pytest_configure(config):
    global TEST_URL
    if not config.getoption("--integration"):
        return
    from backend.app.core.portfolio_database import require_local_database
    raw = os.environ.get("TEST_DATABASE_URL", "")
    if os.environ.get("ALLOW_DISPOSABLE_TEST_DATABASE") != "1" or not raw:
        raise pytest.UsageError("Explicit TEST_DATABASE_URL and ALLOW_DISPOSABLE_TEST_DATABASE=1 required")
    if os.environ.get("APP_ENV") == "production":
        raise pytest.UsageError("Refusing integration in production")
    try:
        url = require_local_database(raw)
        if url.drivername != "postgresql+psycopg2" or not (url.database or "").startswith("studentsuccessful_demo_test_"):
            raise ValueError("Use a dedicated studentsuccessful_demo_test_* PostgreSQL database")
    except Exception as exc:
        raise pytest.UsageError("Invalid disposable integration database target") from exc
    TEST_URL = raw
    os.environ["DATABASE_URL"] = raw
    os.environ["DATABASE_MIGRATION_URL"] = raw
    os.environ["APP_ENV"] = "test"


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--integration"):
        skip = pytest.mark.skip(reason="Opt in with --integration and a disposable local PostgreSQL database")
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def database_engine():
    if TEST_URL is None:
        pytest.skip("Disposable database not configured")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from backend.app.core.portfolio_database import require_local_database

    require_local_database(TEST_URL)
    engine = create_engine(TEST_URL)
    try:
        with engine.connect() as connection:
            version = int(connection.exec_driver_sql("SHOW server_version_num").scalar_one())
            if not 160000 <= version < 170000:
                pytest.fail("Integration tests require PostgreSQL 16")
        cfg = Config(str(ROOT / "backend/alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", TEST_URL.replace("%", "%%"))
        command.upgrade(cfg, "head")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def isolated_database(database_engine, monkeypatch, tmp_path):
    from sqlalchemy.orm import sessionmaker
    from backend.app.core import unit_of_work
    from backend.app.core.config import settings
    from backend.app.services import worker_idle

    worker_idle.reset_for_tests()
    monkeypatch.setattr(settings, "STORAGE_LOCAL_ROOT", str(tmp_path / "storage"))
    with database_engine.connect() as connection:
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
        monkeypatch.setattr(unit_of_work, "SessionLocal", factory)
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture(autouse=True)
def integration_isolation(request, monkeypatch, tmp_path):
    if request.node.get_closest_marker("integration"):
        if TEST_URL is None:
            pytest.skip("Integration requires explicit disposable database")
        request.getfixturevalue("isolated_database")
