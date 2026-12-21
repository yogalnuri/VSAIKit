from uuid import uuid4

import pytest

from app.domain.projects import (
    ROUTER_ROLE, TYPE_1_ROLE, TYPE_2_ROLE, ProjectAssignmentError, require_agent_hierarchy, require_reachable_from_router,
)


def test_workflow_agents_must_descend_from_its_router():
    router, type_1, type_2, orphan = uuid4(), uuid4(), uuid4(), uuid4()
    parents = {type_1: [router], type_2: [type_1]}

    require_reachable_from_router(router, {router, type_1, type_2}, parents)
    with pytest.raises(ProjectAssignmentError):
        require_reachable_from_router(router, {router, orphan}, parents)
    with pytest.raises(ProjectAssignmentError):
        require_reachable_from_router(type_1, {type_1, router}, parents)


def test_router_type_1_and_type_2_chain_is_valid():
    router, type_1, type_2 = uuid4(), uuid4(), uuid4()
    roles = {router: ROUTER_ROLE, type_1: TYPE_1_ROLE, type_2: TYPE_2_ROLE}

    require_agent_hierarchy(roles, {router: [], type_1: [router], type_2: [type_1]})


def test_type_1_and_type_2_can_exist_without_a_router():
    type_1, type_2 = uuid4(), uuid4()
    roles = {type_1: TYPE_1_ROLE, type_2: TYPE_2_ROLE}

    require_agent_hierarchy(roles, {type_1: [], type_2: [type_1]})


def test_type_1_can_exist_without_a_router_or_parent():
    type_1 = uuid4()

    require_agent_hierarchy({type_1: TYPE_1_ROLE}, {type_1: []})


def test_type_2_still_requires_a_type_1_parent_without_a_router():
    type_2 = uuid4()

    with pytest.raises(ProjectAssignmentError):
        require_agent_hierarchy({type_2: TYPE_2_ROLE}, {type_2: []})


@pytest.mark.parametrize("case", ["type_1_without_parent", "type_2_under_router", "router_with_parent", "parent_not_assigned"])
def test_invalid_hierarchies_are_rejected(case):
    router, type_1, type_2, outsider = uuid4(), uuid4(), uuid4(), uuid4()
    roles = {router: ROUTER_ROLE, type_1: TYPE_1_ROLE, type_2: TYPE_2_ROLE}
    cases = {
        "type_1_without_parent": {type_1: []},
        "type_2_under_router": {type_2: [router]},
        "router_with_parent": {router: [type_1]},
        "parent_not_assigned": {type_1: [outsider]},
    }

    with pytest.raises(ProjectAssignmentError):
        require_agent_hierarchy(roles, cases[case])
