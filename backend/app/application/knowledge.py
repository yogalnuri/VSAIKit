"""Knowledge use cases and the ports required by them."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypedDict
from uuid import UUID

from app.domain.errors import EmbeddingError
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.projects import can_access_project
from app.domain.knowledge import KnowledgeForbidden, KnowledgeNotFound, KnowledgeScope, split_document
from app.application.projects import AgentResource, Authorize, ProjectRepository, ProjectAssignmentRepository

CheckAccess = Callable[[], Awaitable[None]]


class KnowledgePolicy:
    def __init__(self, projects: ProjectRepository, resources: ProjectAssignmentRepository):
        self._projects, self._resources = projects, resources

    async def require(self, actor: AccessContext, scope: KnowledgeScope, authorize: Authorize) -> None:
        if scope.project_id is None:
            if actor.role != UserRole.ADMINISTRATOR:
                raise KnowledgeForbidden("Global knowledge access is not authorized")
            return
        project = await self._projects.get_project(scope.project_id)
        if project is None:
            raise KnowledgeNotFound("Proyecto no encontrado.")
        if not can_access_project(actor.role, actor.user_id, project.owner_id):
            await authorize(ResourceType.PROJECT, scope.project_id)
        if scope.agent_id is not None:
            if not any(item.agent_id == scope.agent_id for item in project.assignments.agents):
                raise KnowledgeNotFound("Agente no asignado al proyecto.")
            await authorize(ResourceType.AGENT, scope.agent_id)
            agent = await self._resources.resource(ResourceType.AGENT, scope.agent_id)
            if not isinstance(agent, AgentResource) or agent.resource.deleted_at or agent.resource.is_draft or not agent.resource.is_active:
                raise KnowledgeNotFound("Agente no disponible.")


class KnowledgeMatch(TypedDict):
    id: UUID
    source_name: str
    content: str
    metadata_json: dict[str, Any]
    score: float
    project_id: UUID | None
    agent_id: UUID | None


class KnowledgeSource(TypedDict):
    source_name: str
    project_id: UUID | None
    agent_id: UUID | None
    chunks: int
    pending: int


class Embeddings(Protocol):
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        """Return one vector per text, in input order."""
        ...


class KnowledgeRepository(Protocol):
    async def add_chunks(
        self, source_name: str, chunks: list[str], vectors: list[list[float]], scope: KnowledgeScope
    ) -> None:
        """Stage a complete document for persistence."""
        ...

    async def search(self, vector: list[float], limit: int, scope: KnowledgeScope) -> list[KnowledgeMatch]:
        """Return nearest chunks, ordered by distance and then identifier."""
        ...

    async def delete_source(self, source_name: str, scope: KnowledgeScope) -> int:
        """Stage removal of all chunks in a source and return their count."""
        ...

    async def commit(self) -> None:
        """Commit staged changes."""
        ...

    async def sources(self, scope: KnowledgeScope) -> list[KnowledgeSource]: ...
    async def pending_chunks(self, source_name: str, scope: KnowledgeScope) -> list[tuple[UUID, str]]: ...
    async def replace_vectors(self, ids: list[UUID], vectors: list[list[float]]) -> None: ...
    async def assign_source(self, source_name: str, scope: KnowledgeScope) -> int: ...


class KnowledgeService:
    def __init__(self, repository: KnowledgeRepository, embeddings: Embeddings):
        self._repository = repository
        self._embeddings = embeddings

    @staticmethod
    async def _check(scope: KnowledgeScope, authorize: CheckAccess | None) -> None:
        if authorize is not None:
            await authorize()
        elif scope.project_id is not None:
            raise KnowledgeForbidden("Project knowledge requires authorization")

    async def ingest_document(
        self, source_name: str, content: str, chunk_size: int = 800, overlap: int = 100,
        *, scope: KnowledgeScope = KnowledgeScope(), authorize: CheckAccess | None = None,
    ) -> int:
        await self._check(scope, authorize)
        chunks = split_document(source_name, content, chunk_size, overlap)
        vectors = await self._embeddings.embed(chunks)
        if len(vectors) != len(chunks):
            raise EmbeddingError("Embedding provider returned an incorrect number of vectors")
        await self._check(scope, authorize)
        await self._repository.add_chunks(source_name, chunks, vectors, scope)
        await self._check(scope, authorize)
        await self._repository.commit()
        return len(chunks)

    async def search_similar(
        self, query: str, top_k: int = 5, *, scope: KnowledgeScope = KnowledgeScope(),
        authorize: CheckAccess | None = None,
    ) -> list[KnowledgeMatch]:
        await self._check(scope, authorize)
        if not query.strip() or not 1 <= top_k <= 100:
            raise ValueError("Query must not be empty and top_k must be between 1 and 100")
        vectors = await self._embeddings.embed([query], query=True)
        if len(vectors) != 1:
            raise EmbeddingError("Embedding provider returned an incorrect number of vectors")
        await self._check(scope, authorize)
        matches = await self._repository.search(vectors[0], top_k, scope)
        await self._check(scope, authorize)
        return matches

    async def delete_source(
        self, source_name: str, *, scope: KnowledgeScope = KnowledgeScope(),
        authorize: CheckAccess | None = None,
    ) -> int:
        await self._check(scope, authorize)
        count = await self._repository.delete_source(source_name, scope)
        await self._check(scope, authorize)
        await self._repository.commit()
        return count

    async def sources(self, scope: KnowledgeScope, authorize: CheckAccess) -> list[KnowledgeSource]:
        await authorize()
        result = await self._repository.sources(scope)
        await authorize()
        return result

    async def reindex(self, source_name: str, scope: KnowledgeScope, authorize: CheckAccess) -> int:
        await authorize()
        chunks = await self._repository.pending_chunks(source_name, scope)
        if not chunks and not any(
            source["source_name"] == source_name and source["agent_id"] == scope.agent_id
            for source in await self._repository.sources(scope)
        ):
            raise KnowledgeNotFound("Documento no encontrado en este ámbito.")
        for start in range(0, len(chunks), 32):
            batch = chunks[start:start + 32]
            vectors = await self._embeddings.embed([content for _, content in batch])
            if len(vectors) != len(batch):
                raise EmbeddingError("Embedding provider returned an incorrect number of vectors")
            await authorize()
            await self._repository.replace_vectors([item_id for item_id, _ in batch], vectors)
        await authorize()
        await self._repository.commit()
        return len(chunks)

    async def assign_source(self, source_name: str, scope: KnowledgeScope,
                            global_access: CheckAccess, project_access: CheckAccess) -> int:
        if scope.project_id is None:
            raise ValueError("A destination project is required")
        await global_access()
        await project_access()
        count = await self._repository.assign_source(source_name, scope)
        if count == 0:
            raise KnowledgeNotFound("Documento global no encontrado.")
        await global_access()
        await project_access()
        await self._repository.commit()
        return count
