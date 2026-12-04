import unittest
from uuid import uuid4

from app.domain.authorization import (
    AccessContext,
    UserRole,
    can_access_execution,
    can_assign_resource,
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

    def test_resource_assignment_requires_managed_group_and_existing_access(self):
        self.assertTrue(can_assign_resource(self.manager, self.first, frozenset({self.first})))
        self.assertFalse(can_assign_resource(self.manager, self.first, frozenset({self.second})))
        self.assertFalse(can_assign_resource(self.manager, self.second, frozenset({self.first})))
        self.assertFalse(can_assign_resource(self.developer, self.first, frozenset({self.first})))

    def test_execution_history_is_private_for_all_roles(self):
        for actor in (self.admin, self.manager, self.developer):
            with self.subTest(role=actor.role):
                self.assertTrue(can_access_execution(actor, actor.user_id))
                self.assertFalse(can_access_execution(actor, uuid4()))


if __name__ == "__main__":
    unittest.main()
