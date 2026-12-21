"""SQL-backed trash lookup and restoration."""

from uuid import UUID

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.trash import (
    BlockedTrashItem, LockedTrashResource, TrashConflict, TrashEmptyResult, TrashItem, TrashKind,
)
from app.models import AgentConfig, AgentSkill, KnowledgeChunk, Project, PromptTemplate, SkillPackage
from app.models.project import ProjectAgent, ProjectAgentParent, ProjectPrompt, ProjectSkill
from app.models.publication import PublicationState, PublishedSnapshot

MODELS = {"agents": AgentConfig, "prompts": PromptTemplate, "skills": SkillPackage}


class SqlAlchemyTrashRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._locked = {}

    @staticmethod
    def _item(kind: TrashKind, item) -> TrashItem:
        name = item.slug if isinstance(item, PromptTemplate) else item.name
        if item.deleted_at is None:
            raise RuntimeError("Recent trash resource has no deletion timestamp")
        return TrashItem(item.id, kind, name, item.deleted_at)

    async def all(self) -> list[TrashItem]:
        result = []
        for kind, model in MODELS.items():
            rows = (await self._session.scalars(select(model).where(model.deleted_at.is_not(None)))).all()
            result.extend(self._item(kind, row) for row in rows)
        return result

    async def lock(self, kind: TrashKind, item_id: UUID) -> LockedTrashResource | None:
        item = await self._session.get(MODELS[kind], item_id, with_for_update=True)
        if item is None:
            return None
        self._locked[(kind, item_id)] = item
        return LockedTrashResource(item.deleted_at)

    async def restore(self, kind: TrashKind, item_id: UUID) -> None:
        self._locked[(kind, item_id)].deleted_at = None

    async def empty(self, kind: TrashKind) -> TrashEmptyResult:
        model = MODELS[kind]
        items = (await self._session.scalars(
            select(model).where(model.deleted_at.is_not(None)).order_by(model.id).with_for_update()
        )).all()
        project_drafts = (await self._session.scalars(
            select(PublicationState.draft_snapshot).join(Project, Project.id == PublicationState.resource_id)
            .where(PublicationState.kind == "projects", PublicationState.draft_snapshot.is_not(None))
            .with_for_update(of=PublicationState)
        )).all()
        agent_drafts = (await self._session.scalars(
            select(PublicationState.draft_snapshot).join(AgentConfig, AgentConfig.id == PublicationState.resource_id)
            .where(PublicationState.kind == "agents", PublicationState.draft_snapshot.is_not(None))
            .with_for_update(of=PublicationState)
        )).all()
        knowledge_drafts = (await self._session.scalars(
            select(PublicationState.draft_snapshot).where(
                PublicationState.kind == "knowledge", PublicationState.draft_snapshot.is_not(None)
            ).with_for_update(of=PublicationState)
        )).all() if kind == "agents" else []

        deleted: list[UUID] = []
        blocked: list[BlockedTrashItem] = []
        for item in items:
            reason = await self._reference_reason(kind, item.id)
            if not reason and self._draft_references(kind, item.id, project_drafts, agent_drafts, knowledge_drafts):
                reason = "Está referenciado en un borrador."
            if reason:
                blocked.append(BlockedTrashItem(item.id, self._item(kind, item).name, reason))
            else:
                deleted.append(item.id)
                await self._session.delete(item)

        if deleted:
            await self._session.execute(delete(PublicationState).where(
                PublicationState.kind == kind, PublicationState.resource_id.in_(deleted)
            ))
            await self._session.execute(delete(PublishedSnapshot).where(
                PublishedSnapshot.kind == kind, PublishedSnapshot.resource_id.in_(deleted)
            ))
        return TrashEmptyResult(deleted, blocked)

    async def _reference_reason(self, kind: TrashKind, item_id: UUID) -> str:
        if kind == "agents":
            references = (
                (or_(exists().where(ProjectAgent.agent_id == item_id),
                     exists().where(or_(ProjectAgentParent.agent_id == item_id,
                                        ProjectAgentParent.parent_agent_id == item_id))), "Está asignado a un proyecto."),
                (exists().where(KnowledgeChunk.agent_id == item_id), "Tiene conocimiento asociado."),
            )
        elif kind == "prompts":
            references = (
                (exists().where(AgentConfig.prompt_id == item_id), "Está asignado a un agente."),
                (or_(exists().where(ProjectPrompt.prompt_id == item_id),
                     exists().where(Project.system_prompt_id == item_id)), "Está asignado a un proyecto."),
            )
        else:
            references = (
                (exists().where(AgentSkill.skill_id == item_id), "Está asignado a un agente."),
                (exists().where(ProjectSkill.skill_id == item_id), "Está asignado a un proyecto."),
            )
        for condition, reason in references:
            if await self._session.scalar(select(condition)):
                return reason
        return ""

    @staticmethod
    def _draft_references(kind, item_id, project_drafts, agent_drafts, knowledge_drafts) -> bool:
        target = str(item_id)
        for draft in project_drafts:
            if not isinstance(draft, dict):
                continue
            agents = draft.get("agents") or []
            if kind == "agents" and any(item.get("agent_id") == target or target in (item.get("parent_agent_ids") or [])
                                        for item in agents):
                return True
            if kind == "prompts" and (
                draft.get("system_prompt_id") == target or target in (draft.get("prompt_ids") or []) or
                any(item.get("prompt_id") == target for item in agents)
            ):
                return True
            if kind == "skills" and (
                target in (draft.get("skill_ids") or []) or
                any(target in (item.get("skill_ids") or []) for item in agents)
            ):
                return True
        if kind in ("prompts", "skills"):
            for draft in agent_drafts:
                if isinstance(draft, dict) and (
                    (kind == "prompts" and draft.get("prompt_id") == target) or
                    (kind == "skills" and target in (draft.get("skill_ids") or []))
                ):
                    return True
        return kind == "agents" and any(
            isinstance(draft, dict) and any(document.get("agent_id") == target for document in draft.get("documents") or [])
            for draft in knowledge_drafts
        )

    async def commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise TrashConflict("Resource conflicts with existing data or is still referenced") from exc
