import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Project(Base):
    __tablename__ = "projects"
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    execution_target: Mapped[str] = mapped_column(String(20), default="client", server_default="client")
    response_output_dir: Mapped[str] = mapped_column(String(260), default="", server_default="")


class ProjectWorkflow(Base):
    __tablename__ = "project_workflows"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    definition_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class ProjectPrompt(Base):
    __tablename__ = "project_prompts"
    __table_args__ = (UniqueConstraint("project_id", "prompt_id", name="uq_project_prompt"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    prompt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prompt_templates.id", ondelete="RESTRICT"))


class ProjectSkill(Base):
    __tablename__ = "project_skills"
    __table_args__ = (UniqueConstraint("project_id", "skill_id", name="uq_project_skill"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    skill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skill_packages.id", ondelete="RESTRICT"))


class ProjectLLMProvider(Base):
    __tablename__ = "project_llm_providers"
    __table_args__ = (UniqueConstraint("project_id", "provider_kind", name="uq_project_llm_provider"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    provider_kind: Mapped[str] = mapped_column(String(50))


class ProjectAgentModel(Base):
    __tablename__ = "project_agent_models"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_id", name="uq_project_agent_model"),
        ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_model_agent", ondelete="CASCADE",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id", ondelete="RESTRICT"))
    llm_model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("llm_model_configs.id", ondelete="RESTRICT"))


class ProjectMCP(Base):
    __tablename__ = "project_mcps"
    __table_args__ = (UniqueConstraint("project_id", "server_id", name="uq_project_mcp"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mcp_server_configs.id", ondelete="RESTRICT"))
    tools_json: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")


class ProjectAgent(Base):
    __tablename__ = "project_agents"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_id", name="uq_project_agent"),
        ForeignKeyConstraint(
            ["project_id", "prompt_id"], ["project_prompts.project_id", "project_prompts.prompt_id"],
            name="fk_project_agent_prompt", ondelete="RESTRICT",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id", ondelete="RESTRICT"))
    prompt_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)


class ProjectAgentParent(Base):
    __tablename__ = "project_agent_parents"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_id", "parent_agent_id", name="uq_project_agent_parent"),
        ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_parent_child", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["project_id", "parent_agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_parent_parent", ondelete="CASCADE",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id", ondelete="RESTRICT"))
    parent_agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id", ondelete="RESTRICT"))


class ProjectAgentSkill(Base):
    __tablename__ = "project_agent_skills"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_id", "skill_id", name="uq_project_agent_skill"),
        ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_skill_agent", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["project_id", "skill_id"], ["project_skills.project_id", "project_skills.skill_id"],
            name="fk_project_agent_skill_skill", ondelete="RESTRICT",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column()
    agent_id: Mapped[uuid.UUID] = mapped_column()
    skill_id: Mapped[uuid.UUID] = mapped_column()


class ProjectAgentMCP(Base):
    __tablename__ = "project_agent_mcps"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_id", "server_id", name="uq_project_agent_mcp"),
        ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_mcp_agent", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["project_id", "server_id"], ["project_mcps.project_id", "project_mcps.server_id"],
            name="fk_project_agent_mcp_server", ondelete="RESTRICT",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column()
    agent_id: Mapped[uuid.UUID] = mapped_column()
    server_id: Mapped[uuid.UUID] = mapped_column()
    tools_json: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
