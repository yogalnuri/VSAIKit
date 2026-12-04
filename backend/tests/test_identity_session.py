import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.identity import session


@pytest.mark.parametrize(
    ("application", "identity"),
    [
        (None, "postgresql+asyncpg://user:pass@db/identity"),
        ("postgresql+asyncpg://user:pass@db/application", None),
        ("postgresql+asyncpg://user:pass@db/", "postgresql+asyncpg://user:pass@db/identity"),
        ("postgresql+asyncpg://user:pass@db/application", "postgresql+asyncpg://user:pass@db/application"),
        ("postgresql+asyncpg://user:pass@db/application", "postgresql+asyncpg://user:pass@db/"),
        ("postgresql+asyncpg://user:pass@db/application", "postgresql://user:pass@db/identity"),
    ],
)
def test_invalid_or_shared_database_configuration_is_rejected(monkeypatch, application, identity):
    for key, value in (("DATABASE_URL", application), ("IDENTITY_DATABASE_URL", identity)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError):
        session.create_identity_engine()


def test_distinct_identity_database_is_used(monkeypatch):
    url = "postgresql+asyncpg://user:pass@db/identity"
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db/application")
    monkeypatch.setenv("IDENTITY_DATABASE_URL", url)
    marker = object()
    def create_engine(value, *, echo, hide_parameters):
        assert value == url
        assert echo is False
        assert hide_parameters is True
        return marker

    monkeypatch.setattr(session, "create_async_engine", create_engine)
    assert session.create_identity_engine() is marker


def test_identity_migrations_reject_application_database():
    url = "postgresql+asyncpg://user:pass@127.0.0.1/application"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "identity-alembic.ini", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DATABASE_URL": url, "IDENTITY_DATABASE_URL": url},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Identity and application databases must have different database names" in result.stderr
