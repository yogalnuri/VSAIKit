from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.resource_lifecycle import purge_expired as purge_expired_use_case
from app.domain.resource_lifecycle import RETENTION as RETENTION, require_restorable, trash_timestamp
from app.infrastructure.resource_lifecycle_repository import SqlAlchemyExpiredResourceRepository
from app.infrastructure.agent_templates import PydanticAgentSectionsValidator
from app.models.resource_lifecycle import ResourceLifecycle

def move_to_trash(resource: ResourceLifecycle) -> None:
    resource.deleted_at = trash_timestamp(resource.deleted_at, datetime.now(timezone.utc))


def restore(resource: ResourceLifecycle) -> None:
    require_restorable(resource.deleted_at, datetime.now(timezone.utc))
    resource.deleted_at = None


async def purge_expired(session: AsyncSession) -> None:
    await purge_expired_use_case(
        SqlAlchemyExpiredResourceRepository(session), datetime.now(timezone.utc), PydanticAgentSectionsValidator()
    )
