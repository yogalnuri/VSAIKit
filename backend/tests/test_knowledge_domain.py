import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

from app.application.knowledge import KnowledgePolicy, KnowledgeService
from app.domain.authorization import AccessContext, UserRole
from app.domain.knowledge import KnowledgeForbidden, KnowledgeNotFound, KnowledgeScope, split_document


class KnowledgeDomainTests(unittest.TestCase):
    def test_agent_scope_requires_project(self):
        with self.assertRaises(ValueError):
            KnowledgeScope(agent_id=uuid4())

    def test_overlap_and_exact_boundary(self):
        self.assertEqual(split_document("source", "abcdefghij", 4, 1), ["abcd", "defg", "ghij"])
        self.assertEqual(split_document("source", "abcd", 4, 1), ["abcd"])

    def test_invalid_input_is_rejected(self):
        for source, content, size, overlap in [
            (" ", "text", 4, 1),
            ("x" * 256, "text", 4, 1),
            ("source", " ", 4, 1),
            ("source", "text", 0, 0),
            ("source", "text", 4, -1),
            ("source", "text", 4, 4),
        ]:
            with self.subTest(source=source, size=size, overlap=overlap):
                with self.assertRaises(ValueError):
                    split_document(source, content, size, overlap)


class ScopedKnowledgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_revocation_after_embedding_prevents_storage(self):
        repository, embeddings = AsyncMock(), AsyncMock()
        embeddings.embed.return_value = [[1.0]]
        authorize = AsyncMock(side_effect=[None, KnowledgeForbidden("revoked")])
        with self.assertRaises(KnowledgeForbidden):
            await KnowledgeService(repository, embeddings).ingest_document(
                "one.txt", "content", scope=KnowledgeScope(uuid4()), authorize=authorize,
            )
        repository.add_chunks.assert_not_awaited()
        repository.commit.assert_not_awaited()

    async def test_search_rechecks_before_returning_documents(self):
        repository, embeddings = AsyncMock(), AsyncMock()
        embeddings.embed.return_value = [[1.0]]
        repository.search.return_value = []
        authorize = AsyncMock(side_effect=[None, None, KnowledgeForbidden("revoked")])
        with self.assertRaises(KnowledgeForbidden):
            await KnowledgeService(repository, embeddings).search_similar(
                "query", scope=KnowledgeScope(uuid4()), authorize=authorize,
            )

    async def test_project_scope_cannot_bypass_authorization(self):
        repository, embeddings = AsyncMock(), AsyncMock()
        with self.assertRaises(KnowledgeForbidden):
            await KnowledgeService(repository, embeddings).search_similar("query", scope=KnowledgeScope(uuid4()))
        embeddings.embed.assert_not_awaited()

    async def test_unassigned_agent_denied_before_resource_lookup(self):
        from app.application.projects import Project, ProjectAssignments
        from datetime import datetime, timezone
        owner, project_id, agent_id = uuid4(), uuid4(), uuid4()
        projects, resources, authorize = AsyncMock(), AsyncMock(), AsyncMock()
        now = datetime.now(timezone.utc)
        projects.get_project.return_value = Project(
            project_id, owner, "project", "", now, now, ProjectAssignments([], [], [], {}, []),
        )
        with self.assertRaises(KnowledgeNotFound):
            await KnowledgePolicy(projects, resources).require(
                AccessContext(owner, UserRole.MANAGER), KnowledgeScope(project_id, agent_id), authorize,
            )
        resources.resource.assert_not_awaited()
        authorize.assert_not_awaited()

    async def test_developer_project_access_depends_on_project_grant(self):
        from app.application.projects import Project, ProjectAssignments
        from app.domain.authorization import ResourceType
        from datetime import datetime, timezone
        owner, developer, project_id = uuid4(), uuid4(), uuid4()
        projects, resources, authorize = AsyncMock(), AsyncMock(), AsyncMock()
        now = datetime.now(timezone.utc)
        projects.get_project.return_value = Project(
            project_id, owner, "project", "", now, now, ProjectAssignments([], [], [], {}, []),
        )
        await KnowledgePolicy(projects, resources).require(
            AccessContext(developer, UserRole.DEVELOPER), KnowledgeScope(project_id), authorize,
        )
        authorize.assert_awaited_once_with(ResourceType.PROJECT, project_id)
        authorize.reset_mock()
        authorize.side_effect = KnowledgeNotFound("denied")
        with self.assertRaises(KnowledgeNotFound):
            await KnowledgePolicy(projects, resources).require(
                AccessContext(developer, UserRole.DEVELOPER), KnowledgeScope(project_id), authorize,
            )
