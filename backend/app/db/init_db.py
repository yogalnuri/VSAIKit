from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def enable_pgvector(session: AsyncSession) -> None:
    await session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
