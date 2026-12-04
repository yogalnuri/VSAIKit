import os

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def create_identity_engine() -> AsyncEngine:
    identity_url = os.environ.get("IDENTITY_DATABASE_URL")
    application_url = os.environ.get("DATABASE_URL")
    if not identity_url or not application_url:
        raise RuntimeError("IDENTITY_DATABASE_URL and DATABASE_URL are required")
    identity = make_url(identity_url)
    application = make_url(application_url)
    if identity.drivername != "postgresql+asyncpg" or not identity.database or not application.database:
        raise RuntimeError("Identity and application database URLs must include database names")
    if identity.database == application.database:
        raise RuntimeError("Identity and application databases must have different database names")
    return create_async_engine(identity_url, echo=False, hide_parameters=True)
