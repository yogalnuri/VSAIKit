"""SQL database health probe."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.health import DatabaseUnavailable


class SqlAlchemyDatabaseProbe:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def check(self) -> None:
        try:
            await self._session.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise DatabaseUnavailable("Database unavailable") from exc
