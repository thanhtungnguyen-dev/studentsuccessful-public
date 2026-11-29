"""Shared isolation checks for the public portfolio database."""
from sqlalchemy.engine import make_url


def require_local_database(value):
    """Reject non-loopback targets, URL overrides, and non-demo database names."""
    url = make_url(value)
    if (url.drivername not in {"postgresql", "postgresql+psycopg2"}
            or url.host not in {"localhost", "127.0.0.1", "::1"}
            or url.query
            or not url.database
            or not (url.database == "studentsuccessful_demo"
                    or url.database.startswith("studentsuccessful_demo_"))):
        raise ValueError("Public portfolio requires a loopback StudentSuccessful demo database")
    return url
