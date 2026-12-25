import uuid

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.identity.models import ResourceGrant


async def copy_split_prompt_grants(
    source: AsyncConnection, identity_sessions: async_sessionmaker[AsyncSession],
) -> None:
    rows = (await source.execute(text(
        "SELECT source_id, system_id FROM prompt_split_grants WHERE NOT synced FOR UPDATE"
    ))).all()
    if not rows:
        return
    async with identity_sessions.begin() as identity:
        for row in rows:
            grants = (await identity.execute(select(ResourceGrant).where(
                ResourceGrant.resource_type == "prompt", ResourceGrant.resource_id == row.source_id,
            ))).scalars()
            for grant in grants:
                await identity.execute(insert(ResourceGrant).values(
                    id=uuid.uuid4(), group_id=grant.group_id, user_id=grant.user_id,
                    resource_type="prompt", resource_id=row.system_id,
                ).on_conflict_do_nothing())
    await source.execute(text("UPDATE prompt_split_grants SET synced = true WHERE NOT synced"))
