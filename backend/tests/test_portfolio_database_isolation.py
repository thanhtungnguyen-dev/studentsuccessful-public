import pytest

from backend.app.core.portfolio_database import require_local_database


@pytest.mark.parametrize("dsn", [
    "postgresql+psycopg2://localhost:5432/studentsuccessful_demo",
    "postgresql://127.0.0.1/studentsuccessful_demo_test",
    "postgresql://[::1]/studentsuccessful_demo",
])
def test_local_demo_database(dsn):
    assert require_local_database(dsn).database.startswith("studentsuccessful_demo")


@pytest.mark.parametrize("dsn", [
    "postgresql://example.invalid/studentsuccessful_demo",
    "postgresql://localhost/production",
    "postgresql://localhost/studentsuccessful_demo?host=example.invalid",
    "postgresql://localhost/studentsuccessful_demo?service=prod",
    "postgresql:///studentsuccessful_demo",
    "sqlite:///studentsuccessful_demo",
])
def test_reject_non_demo_targets(dsn):
    with pytest.raises(ValueError):
        require_local_database(dsn)
