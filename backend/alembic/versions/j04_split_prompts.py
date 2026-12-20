"""Split combined prompts into separately versioned USER and SYSTEM resources."""

from copy import deepcopy
from uuid import uuid4, uuid5, UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from app.domain.prompt_template import (
    FIELD_NAMES, SYSTEM_GROUPS, adapt_prompt_sections, render_prompt_document, render_prompt_instructions,
)

revision = "j04_split_prompts"
down_revision = "i03_remove_legacy_skill_content"
branch_labels = None
depends_on = None

NAMESPACE = UUID("8b6a48ee-f8fd-4c0f-bc4b-16b020589056")
SYSTEM_FIELDS = {key for _, group in SYSTEM_GROUPS for key, _ in group} | {"legacy_system"}
USER_FIELDS = {"user_instruction", "title", "client_description", "architecture_context", "legacy_user"}


def system_id(item_id):
    return uuid5(NAMESPACE, str(item_id))


def split_snapshot(data, prompt_type, new_id=None):
    result = deepcopy(data)
    original = result.get("prompt_sections") or adapt_prompt_sections(
        result.get("system_prompt") or "", result.get("user_prompt_template") or "",
        result.get("template_content") or "",
    )
    allowed = SYSTEM_FIELDS if prompt_type == "system" else USER_FIELDS
    sections = {key: original.get(key, "") if key in allowed or key == "legacy_documentation" else ""
                for key in FIELD_NAMES}
    system, user = render_prompt_instructions(sections)
    if prompt_type == "system":
        result["slug"] = "system-" + UUID(str(new_id)).hex
        result["name"] = ((result.get("name") or data["slug"])[:90] + " · SYSTEM")[:100]
        result["variables"] = []
        result["output_schema_json"] = None
        if "id" in result:
            result["id"] = str(new_id)
    result.update(prompt_type=prompt_type, prompt_sections=sections,
                  system_prompt=system, user_prompt_template=user)
    result["template_content"] = render_prompt_document(
        result["slug"], result.get("version", 1), result.get("name") or result["slug"],
        result.get("description"), result.get("tools") or [], result.get("variables") or [], sections,
    )
    return result


def split_project_snapshot(data, mapping, defaults):
    result = deepcopy(data)
    old_ids = list(result.get("prompt_ids") or [])
    assigned = []
    for agent in result.get("agents") or []:
        prompt = agent.get("prompt_id") or defaults.get(str(agent["agent_id"]))
        if prompt and str(prompt) in mapping:
            assigned.append(str(prompt))
    for item in assigned:
        if item not in old_ids:
            old_ids.append(item)
    new_ids = [str(mapping[str(item)]) for item in old_ids if str(item) in mapping]
    result["prompt_ids"] = list(dict.fromkeys([*old_ids, *new_ids]))
    candidates = {str(mapping[item]) for item in assigned}
    result["system_prompt_id"] = next(iter(candidates)) if len(candidates) == 1 else None
    return result


def upgrade():
    op.add_column("prompt_templates", sa.Column("prompt_type", sa.String(10), nullable=False, server_default="user"))
    op.create_check_constraint("ck_prompt_type", "prompt_templates", "prompt_type IN ('system', 'user')")
    op.add_column("projects", sa.Column("system_prompt_id", PGUUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_project_system_prompt", "projects", "prompt_templates",
                          ["system_prompt_id"], ["id"], ondelete="RESTRICT")
    op.create_table(
        "prompt_split_grants",
        sa.Column("source_id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("system_id", PGUUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("synced", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    connection = op.get_bind()
    meta = sa.MetaData()
    prompts = sa.Table("prompt_templates", meta, autoload_with=connection)
    versions = sa.Table("prompt_versions", meta, autoload_with=connection)
    states = sa.Table("publication_states", meta, autoload_with=connection)
    snapshots = sa.Table("published_snapshots", meta, autoload_with=connection)
    projects = sa.Table("projects", meta, autoload_with=connection)
    project_prompts = sa.Table("project_prompts", meta, autoload_with=connection)
    project_agents = sa.Table("project_agents", meta, autoload_with=connection)
    agents = sa.Table("agent_configs", meta, autoload_with=connection)
    mapping = {}
    for row in connection.execute(sa.select(prompts)).mappings().all():
        old_id = row["id"]
        new_id = system_id(old_id)
        mapping[str(old_id)] = new_id
        user = split_snapshot(dict(row), "user")
        system = split_snapshot(dict(row), "system", new_id)
        system["id"] = new_id
        connection.execute(prompts.insert().values(**system))
        connection.execute(prompts.update().where(prompts.c.id == old_id).values(**{
            key: user[key] for key in ("prompt_type", "prompt_sections", "system_prompt",
                                       "user_prompt_template", "template_content")
        }))
        connection.execute(sa.text("INSERT INTO prompt_split_grants (source_id,system_id) VALUES (:source,:system)"),
                           {"source": old_id, "system": new_id})

    for row in connection.execute(sa.select(versions)).mappings().all():
        new_id = mapping.get(str(row["prompt_id"]))
        if new_id is None:
            continue
        user = split_snapshot(row["snapshot"], "user")
        system = split_snapshot(row["snapshot"], "system", new_id)
        cloned = dict(row)
        cloned.update(id=uuid4(), prompt_id=new_id, slug=system["slug"], snapshot=system)
        connection.execute(versions.insert().values(**cloned))
        connection.execute(versions.update().where(versions.c.id == row["id"]).values(snapshot=user))

    for row in connection.execute(sa.select(states).where(states.c.kind == "prompts")).mappings().all():
        new_id = mapping.get(str(row["resource_id"]))
        if new_id is None:
            continue
        clone = dict(row)
        draft = row["draft_snapshot"]
        clone.update(id=uuid4(), resource_id=new_id,
                     draft_snapshot=split_snapshot(draft, "system", new_id) if draft else None)
        connection.execute(states.insert().values(**clone))
        if draft:
            connection.execute(states.update().where(states.c.id == row["id"]).values(
                draft_snapshot=split_snapshot(draft, "user")))
    for row in connection.execute(sa.select(snapshots).where(snapshots.c.kind == "prompts")).mappings().all():
        new_id = mapping.get(str(row["resource_id"]))
        if new_id is None:
            continue
        clone = dict(row)
        clone.update(id=uuid4(), resource_id=new_id, snapshot=split_snapshot(row["snapshot"], "system", new_id))
        connection.execute(snapshots.insert().values(**clone))
        connection.execute(snapshots.update().where(snapshots.c.id == row["id"]).values(
            snapshot=split_snapshot(row["snapshot"], "user")))

    defaults = {str(row.id): str(row.prompt_id) for row in connection.execute(
        sa.select(agents.c.id, agents.c.prompt_id)).all() if row.prompt_id}
    for project in connection.execute(sa.select(projects)).mappings().all():
        current_ids = [str(item) for item in connection.execute(sa.select(project_prompts.c.prompt_id).where(
            project_prompts.c.project_id == project["id"])).scalars()]
        assignments = [{"agent_id": str(row.agent_id),
                        "prompt_id": str(row.prompt_id) if row.prompt_id else None}
                       for row in connection.execute(sa.select(project_agents).where(
                           project_agents.c.project_id == project["id"])).all()]
        result = split_project_snapshot({"prompt_ids": current_ids, "agents": assignments}, mapping, defaults)
        for item in set(result["prompt_ids"]) - set(current_ids):
            connection.execute(project_prompts.insert().values(id=uuid4(), project_id=project["id"], prompt_id=UUID(item)))
        if result["system_prompt_id"]:
            connection.execute(projects.update().where(projects.c.id == project["id"]).values(
                system_prompt_id=UUID(result["system_prompt_id"])))
    for table, column in ((states, states.c.draft_snapshot), (snapshots, snapshots.c.snapshot)):
        for row in connection.execute(sa.select(table.c.id, column).where(
            table.c.kind == "projects", column.is_not(None))).all():
            if row[1] is None:
                continue
            connection.execute(table.update().where(table.c.id == row.id).values(
                {column.name: split_project_snapshot(row[1], mapping, defaults)}))


def downgrade():
    raise RuntimeError("La separación de prompts no puede revertirse automáticamente.")
