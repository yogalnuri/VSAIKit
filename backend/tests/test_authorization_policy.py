import unittest
from uuid import uuid4

from app.domain.authorization import (
    AccessContext,
    UserRole,
    can_access_execution,
    can_assign_to_group,
    can_assign_to_user,
    can_manage_accounts_or_groups,
    can_manage_membership,
    can_modify_resource,
    can_view_resource,
)


class AuthorizationPolicyTests(unittest.TestCase):
    def setUp(self):
        self.first = uuid4()
        self.second = uuid4()
        self.admin = AccessContext(uuid4(), UserRole.ADMINISTRATOR)
        self.manager = AccessContext(
            uuid4(), UserRole.MANAGER, frozenset({self.first}), frozenset({self.first})
        )
        self.developer = AccessContext(uuid4(), UserRole.DEVELOPER, frozenset({self.first}))

    def test_account_management_and_membership(self):
        self.assertTrue(can_manage_accounts_or_groups(self.admin))
        self.assertFalse(can_manage_accounts_or_groups(self.manager))
        self.assertTrue(can_manage_membership(self.manager, self.first, UserRole.DEVELOPER))
        self.assertFalse(can_manage_membership(self.manager, self.first, UserRole.MANAGER))
        self.assertFalse(can_manage_membership(self.manager, self.second, UserRole.DEVELOPER))
        self.assertFalse(can_manage_membership(self.developer, self.first, UserRole.DEVELOPER))

    def test_shared_resource_requires_all_groups_to_be_managed(self):
        managed = frozenset({self.first})
        shared = frozenset({self.first, self.second})
        self.assertTrue(can_view_resource(self.developer, shared))
        self.assertFalse(can_view_resource(self.developer, frozenset({self.second})))
        self.assertTrue(can_modify_resource(self.manager, managed))
        self.assertFalse(can_modify_resource(self.manager, shared))
        self.assertFalse(can_modify_resource(self.manager, frozenset()))
        self.assertFalse(can_modify_resource(self.developer, managed))
        self.assertTrue(can_modify_resource(self.admin, shared))

    def test_group_assignment_requires_manager_flag_and_existing_access(self):
        self.assertTrue(can_assign_to_group(self.manager, self.first, frozenset({self.first}), frozenset()))
        self.assertFalse(can_assign_to_group(self.manager, self.first, frozenset({self.second}), frozenset()))
        self.assertFalse(can_assign_to_group(self.manager, self.second, frozenset({self.first}), frozenset()))
        member_only = AccessContext(uuid4(), UserRole.MANAGER, frozenset({self.first}), frozenset())
        self.assertFalse(can_assign_to_group(member_only, self.first, frozenset({self.first}), frozenset()))
        self.assertFalse(can_assign_to_group(self.developer, self.first, frozenset({self.first}), frozenset()))
        self.assertTrue(can_assign_to_group(self.admin, self.second, frozenset({self.first}), frozenset()))

    def test_user_assignment_allows_any_user_with_existing_access(self):
        resource = frozenset({self.first})
        self.assertTrue(can_assign_to_user(self.manager, resource, frozenset()))
        self.assertFalse(can_assign_to_user(self.manager, frozenset({self.second}), frozenset()))
        self.assertFalse(can_assign_to_user(self.developer, resource, frozenset()))
        self.assertTrue(can_assign_to_user(self.admin, resource, frozenset()))

    def test_direct_user_grant_allows_viewing_without_group(self):
        outsider = AccessContext(uuid4(), UserRole.DEVELOPER)
        self.assertFalse(can_view_resource(outsider, frozenset({self.first})))
        self.assertTrue(can_view_resource(outsider, frozenset({self.first}), frozenset({outsider.user_id})))

    def test_execution_history_is_private_for_all_roles(self):
        for actor in (self.admin, self.manager, self.developer):
            with self.subTest(role=actor.role):
                self.assertTrue(can_access_execution(actor, actor.user_id))
                self.assertFalse(can_access_execution(actor, uuid4()))


if __name__ == "__main__":
    unittest.main()
