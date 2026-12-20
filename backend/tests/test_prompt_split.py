import importlib.util
from pathlib import Path
from uuid import uuid4


path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "j04_split_prompts.py"
spec = importlib.util.spec_from_file_location("prompt_split_migration", path)
assert spec and spec.loader
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def test_split_snapshot_preserves_content_and_revision_per_type():
    item_id = uuid4()
    original = {
        "id": str(item_id), "slug": "example", "name": "Example", "version": 3,
        "system_prompt": "System instructions", "user_prompt_template": "Request {ticket}",
        "prompt_sections": {}, "tools": [], "variables": ["ticket"],
    }
    new_id = migration.system_id(item_id)
    system = migration.split_snapshot(original, "system", new_id)
    user = migration.split_snapshot(original, "user")
    assert system["id"] == str(new_id)
    assert system["version"] == user["version"] == 3
    assert "System instructions" in system["system_prompt"]
    assert system["user_prompt_template"] == ""
    assert user["user_prompt_template"] == "Request {ticket}"
    assert user["system_prompt"] == ""


def test_project_snapshot_keeps_assignments_and_leaves_conflicts_unselected():
    first, second, agent1, agent2 = (str(uuid4()) for _ in range(4))
    mapping = {first: migration.system_id(first), second: migration.system_id(second)}
    original = {
        "prompt_ids": [first, second],
        "agents": [{"agent_id": agent1, "prompt_id": first}, {"agent_id": agent2, "prompt_id": second}],
    }
    result = migration.split_project_snapshot(original, mapping, {})
    assert result["agents"] == original["agents"]
    assert set(result["prompt_ids"]) == {first, second, str(mapping[first]), str(mapping[second])}
    assert result["system_prompt_id"] is None
    single = migration.split_project_snapshot({**original, "agents": original["agents"][:1]}, mapping, {})
    assert single["system_prompt_id"] == str(mapping[first])
