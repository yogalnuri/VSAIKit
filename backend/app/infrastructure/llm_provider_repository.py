from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LLMProvider


async def list_llm_providers_ordered(session: AsyncSession) -> list[LLMProvider]:
    rows = await session.scalars(select(LLMProvider).order_by(LLMProvider.kind))
    return list(rows.all())
