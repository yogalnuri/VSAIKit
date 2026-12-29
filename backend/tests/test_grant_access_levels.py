from uuid import uuid4

import pytest

from app.application.grants import GrantService, Membership, Principal, ResourceAccessError
from app.domain.authorization import ResourceType, UserRole


class FakeGrantRepository:
    def __init__(self, memberships: list[Membership] | None = None):
        self.group_grants: dict[tuple, str] = {}
        self.user_grants: dict[tuple, str] = {}
        self._memberships = memberships or []

    async def memberships(self, user_id):
        return list(self._memberships)

    async def resource_groups(self, kind, resource_id):
        return frozenset(key[0] for key in self.group_grants if key[1:] == (kind, resource_id))

    async def resource_users(self, kind, resource_id):
        return frozenset(key[0] for key in self.user_grants if key[1:] == (kind, resource_id))

    async def user_exists(self, user_id):
        return True

    async def group_exists(self, group_id):
        return True

    async def group_access_level(self, group_id, kind, resource_id):
        return self.group_grants.get((group_id, kind, resource_id))

    async def add_grant(self, group_id, kind, resource_id, access_level):
        self.group_grants[(group_id, kind, resource_id)] = access_level

    async def set_group_access_level(self, group_id, kind, resource_id, access_level):
        self.group_grants[(group_id, kind, resource_id)] = access_level

    async def access_levels(self, kind, resource_id, user_id, group_ids):
        levels = [level for key, level in self.user_grants.items() if key == (user_id, kind, resource_id)]
        levels += [level for key, level in self.group_grants.items()
                   if key[0] in group_ids and key[1:] == (kind, resource_id)]
        return levels

    async def user_access_level(self, user_id, kind, resource_id):
        return self.user_grants.get((user_id, kind, resource_id))


async def _exists(kind, resource_id):
    return True


def _admin() -> Principal:
    return Principal(id=uuid4(), role=UserRole.ADMINISTRATOR, active=True)


@pytest.mark.asyncio
async def test_group_grant_is_created_then_its_access_level_is_updated_without_duplicates() -> None:
    repository = FakeGrantRepository()
    service = GrantService(repository)
    group_id, project_id = uuid4(), uuid4()

    await service.grant(_admin(), group_id, ResourceType.PROJECT, project_id, _exists, "read")
    await service.grant(_admin(), group_id, ResourceType.PROJECT, project_id, _exists, "write")

    assert repository.group_grants == {(group_id, ResourceType.PROJECT, project_id): "write"}


@pytest.mark.asyncio
async def test_group_grant_rejects_unknown_access_level() -> None:
    service = GrantService(FakeGrantRepository())

    with pytest.raises(ResourceAccessError):
        await service.grant(_admin(), uuid4(), ResourceType.PROJECT, uuid4(), _exists, "admin")


@pytest.mark.asyncio
async def test_effective_access_takes_the_highest_level_from_direct_and_group_grants() -> None:
    user = Principal(id=uuid4(), role=UserRole.DEVELOPER, active=True)
    group_id, project_id = uuid4(), uuid4()
    repository = FakeGrantRepository(memberships=[Membership(group_id, is_manager=False)])
    repository.user_grants[(user.id, ResourceType.PROJECT, project_id)] = "read"
    repository.group_grants[(group_id, ResourceType.PROJECT, project_id)] = "write"
    service = GrantService(repository)

    assert await service.effective_access_level(user.id, ResourceType.PROJECT, project_id) == "write"
    repository.group_grants[(group_id, ResourceType.PROJECT, project_id)] = "read"
    assert await service.effective_access_level(user.id, ResourceType.PROJECT, project_id) == "read"
    assert await service.effective_access_level(user.id, ResourceType.PROJECT, uuid4()) is None
