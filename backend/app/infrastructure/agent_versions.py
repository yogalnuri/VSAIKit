from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentConfig, AgentVersion
from app.schemas.configuration import AgentCreate


def snapshot_version(
    session: AsyncSession, agent: AgentConfig, source_version: int | None = None,
) -> None:
    session.add(AgentVersion(
        agent_id=agent.id, version=agent.version, source_version=source_version,
        snapshot=AgentCreate.model_validate(agent).model_dump(mode="json"),
    ))
