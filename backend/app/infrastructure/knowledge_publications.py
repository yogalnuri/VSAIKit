"""Collection-level RAG staging; active vector rows change only on publication."""

from copy import deepcopy
from uuid import UUID, NAMESPACE_URL, uuid5

from sqlalchemy import delete, select

from app.domain.knowledge import KnowledgeScope
from app.infrastructure.publications import PublicationStore
from app.models import KnowledgeChunk
from app.models.publication import PublicationState


def scope_id(scope: KnowledgeScope) -> UUID:
    return uuid5(NAMESPACE_URL, f"argos:knowledge:{scope.project_id or 'global'}:{scope.agent_id or 'shared'}")


def scope_filter(scope):
    return (KnowledgeChunk.project_id == scope.project_id if scope.project_id else KnowledgeChunk.project_id.is_(None),
            KnowledgeChunk.agent_id == scope.agent_id if scope.agent_id else KnowledgeChunk.agent_id.is_(None))


class KnowledgePublicationStore:
    def __init__(self, session):
        self.session = session
        self.store = PublicationStore(session)

    async def active(self, scope) -> list[dict]:
        rows = (await self.session.scalars(select(KnowledgeChunk).where(*scope_filter(scope))
                                          .order_by(KnowledgeChunk.id))).all()
        return [{
            "id": str(row.id), "source_name": row.source_name, "content": row.content,
            "metadata_json": row.metadata_json, "embedding_model": row.embedding_model,
            "embedding": [float(value) for value in row.embedding] if row.embedding is not None else None,
            "project_id": str(scope.project_id) if scope.project_id else None,
            "agent_id": str(scope.agent_id) if scope.agent_id else None,
        } for row in rows]

    async def state(self, scope):
        state = await self.store.find("knowledge", scope_id(scope), lock=True)
        if state is None:
            documents = await self.active(scope)
            state = PublicationState(kind="knowledge", resource_id=scope_id(scope))
            self.session.add(state)
            if documents:
                self.store.publish_state(state, {"documents": documents}, 1)
            await self.session.flush()
        return state

    async def working(self, scope) -> tuple[PublicationState, list[dict]]:
        state = await self.state(scope)
        docs = (state.draft_snapshot or {}).get("documents")
        return state, deepcopy(docs) if docs is not None else await self.active(scope)

    def stage(self, state, documents):
        state.draft_snapshot = {"documents": documents}
        state.draft_version = state.draft_version or (state.published_version or 0) + 1
        state.draft_revision = (state.draft_revision or 0) + 1

    async def publish(self, scope, expected):
        state = await self.store.require_draft("knowledge", scope_id(scope), expected)
        documents = state.draft_snapshot["documents"]
        await self.session.execute(delete(KnowledgeChunk).where(*scope_filter(scope)))
        for document in documents:
            self.session.add(KnowledgeChunk(
                id=UUID(document["id"]), source_name=document["source_name"], content=document["content"],
                metadata_json=document["metadata_json"], embedding=document["embedding"],
                embedding_model=document["embedding_model"], project_id=scope.project_id, agent_id=scope.agent_id,
            ))
        self.store.publish_state(state, {"documents": documents}, state.draft_version)
        await self.session.commit()
        return await self.store.status("knowledge", scope_id(scope))
