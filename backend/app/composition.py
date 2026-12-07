"""Construction of application use cases with their infrastructure adapters."""

from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge import KnowledgePolicy, KnowledgeService
from app.application.projects import Authorize, ProjectAssignmentService, ProjectService
from app.infrastructure.knowledge import FastEmbedAdapter, SqlAlchemyKnowledgeRepository, embed_texts
from app.infrastructure.project_assignments import SqlAlchemyProjectAssignmentRepository
from app.infrastructure.project_repository import SqlAlchemyProjectRepository


def sso_repository(session: AsyncSession):
    from app.infrastructure.sso_repository import SqlSsoRepository

    return SqlSsoRepository(session)


def sso_gateway():
    from app.infrastructure.oidc import OidcGateway

    return OidcGateway()


def knowledge_service(
    session: AsyncSession, embedder: Callable[..., list[list[float]]] = embed_texts
) -> KnowledgeService:
    return KnowledgeService(SqlAlchemyKnowledgeRepository(session), FastEmbedAdapter(embedder))


def knowledge_policy(session: AsyncSession) -> KnowledgePolicy:
    return KnowledgePolicy(SqlAlchemyProjectRepository(session), SqlAlchemyProjectAssignmentRepository(session))


def project_assignment_service(session: AsyncSession, authorize: Authorize) -> ProjectAssignmentService:
    from app.infrastructure.mcp_bindings import SqlAlchemyMCPBindingRepository

    return ProjectAssignmentService(
        SqlAlchemyProjectAssignmentRepository(session), authorize, SqlAlchemyMCPBindingRepository(session)
    )


def project_service(session: AsyncSession, authorize: Authorize) -> ProjectService:
    return ProjectService(SqlAlchemyProjectRepository(session), project_assignment_service(session, authorize))


def workflow_components(session: AsyncSession, gateway=None, rag=None, mcp=None):
    """Construct workflow adapters; imports are deferred to avoid compatibility cycles."""
    from app.infrastructure.workflow_graph import LangGraphWorkflowRunner, PydanticWorkflowOutputs
    from app.infrastructure.workflow_repository import SqlAlchemyWorkflowRepository
    from app.services.llm_gateway import LLMGateway
    from app.services.mcp_manager import MCPManager
    from app.services.rag_service import RAGService

    return (
        SqlAlchemyWorkflowRepository(session),
        gateway if gateway is not None else LLMGateway(),
        rag if rag is not None else RAGService(session),
        mcp if mcp is not None else MCPManager(),
        PydanticWorkflowOutputs(),
        LangGraphWorkflowRunner,
    )


def account_service(session: AsyncSession):
    from datetime import datetime, timezone
    from secrets import token_urlsafe

    from app.application.accounts import AccountService
    from app.infrastructure.account_repository import PasswordHashAdapter, SqlAlchemyAccountRepository

    repository = SqlAlchemyAccountRepository(session)
    return AccountService(repository, PasswordHashAdapter(), lambda: datetime.now(timezone.utc), lambda: token_urlsafe(32)), repository


def grant_service(session: AsyncSession):
    from app.application.grants import GrantService
    from app.infrastructure.grant_repository import SqlAlchemyGrantRepository

    return GrantService(SqlAlchemyGrantRepository(session))


def legacy_auth_service(session: AsyncSession):
    from app.application.legacy_auth import LegacyAuthService
    from app.infrastructure.legacy_auth import LegacySecurityAdapter, SqlAlchemyLegacyAuthRepository

    security = LegacySecurityAdapter()
    return LegacyAuthService(SqlAlchemyLegacyAuthRepository(session), security, security)


def database_probe(session: AsyncSession):
    from app.infrastructure.health import SqlAlchemyDatabaseProbe

    return SqlAlchemyDatabaseProbe(session)


def trash_service(session: AsyncSession):
    from datetime import datetime, timezone

    from app.application.trash import TrashService
    from app.infrastructure.trash_repository import SqlAlchemyTrashRepository

    return TrashService(SqlAlchemyTrashRepository(session), lambda: datetime.now(timezone.utc))


def model_service(session: AsyncSession):
    from app.application.models import ModelService
    from app.infrastructure.model_repository import SqlAlchemyModelRepository

    return ModelService(SqlAlchemyModelRepository(session))


def mcp_server_service(session: AsyncSession):
    from app.application.mcp_servers import MCPServerService
    from app.infrastructure.mcp_server_repository import PydanticMCPServerValidator, SqlAlchemyMCPServerRepository

    return MCPServerService(SqlAlchemyMCPServerRepository(session), PydanticMCPServerValidator())


def agent_service(session: AsyncSession):
    from app.application.agents import AgentService
    from app.infrastructure.agent_repository import SqlAlchemyAgentRepository
    from app.infrastructure.mcp_bindings import SqlAlchemyMCPBindingRepository
    from app.infrastructure.agent_templates import PydanticAgentSectionsValidator

    return AgentService(
        SqlAlchemyAgentRepository(session), SqlAlchemyMCPBindingRepository(session), PydanticAgentSectionsValidator()
    )


def prompt_service(session: AsyncSession):
    from app.application.prompts import PromptService
    from app.infrastructure.prompt_repository import PydanticPromptValidator, SqlAlchemyPromptRepository

    return PromptService(SqlAlchemyPromptRepository(session), PydanticPromptValidator())


def execution_service(session: AsyncSession):
    from app.application.executions import ExecutionService
    from app.infrastructure.execution_repository import SqlAlchemyExecutionRepository

    return ExecutionService(SqlAlchemyExecutionRepository(session))


def execution_repository(session: AsyncSession):
    from app.infrastructure.execution_repository import SqlAlchemyExecutionRepository

    return SqlAlchemyExecutionRepository(session)


def user_migration_repository(source: AsyncSession, identity: AsyncSession):
    from app.infrastructure.user_migration_repository import SqlAlchemyUserMigrationRepository

    return SqlAlchemyUserMigrationRepository(source, identity)


def cutover_repository(source: AsyncSession, identity: AsyncSession):
    from datetime import datetime, timezone

    from app.application.user_migration import copy_legacy_users
    from app.db.seed import DEMO_EMAIL
    from app.infrastructure.cutover_repository import SqlAlchemyCutoverRepository

    async def copy_users(administrator_email: str) -> int:
        return await copy_legacy_users(
            user_migration_repository(source, identity), administrator_email, DEMO_EMAIL,
            lambda: datetime.now(timezone.utc),
        )

    return SqlAlchemyCutoverRepository(source, identity, copy_users)


def skill_management_service(session: AsyncSession, authorize):
    from app.application.skill_management import SkillManagementService
    from app.infrastructure.mcp_bindings import SqlAlchemyMCPBindingRepository
    from app.infrastructure.skill_packages import PydanticStoredSkillValidator, SqlAlchemySkillManagementRepository

    repository = SqlAlchemySkillManagementRepository(session)
    return SkillManagementService(repository, SqlAlchemyMCPBindingRepository(session),
                                  PydanticStoredSkillValidator(), authorize), repository


def configuration_access(session: AsyncSession, authorize):
    from app.application.configuration_access import ConfigurationAccess
    from app.infrastructure.configuration_resource_repository import SqlAlchemyConfigurationResourceRepository

    return ConfigurationAccess(SqlAlchemyConfigurationResourceRepository(session), authorize)


def configuration_deletion(session: AsyncSession, identity: AsyncSession):
    from datetime import datetime, timezone
    from app.application.configuration_access import ConfigurationDeletion
    from app.infrastructure.configuration_resource_repository import SqlAlchemyConfigurationResourceRepository

    return ConfigurationDeletion(
        SqlAlchemyConfigurationResourceRepository(session), model_service(session), mcp_server_service(session),
        agent_service(session), prompt_service(session), grant_service(identity), lambda: datetime.now(timezone.utc),
    )


def identity_management(session: AsyncSession):
    from datetime import datetime, timezone
    from app.application.identity_management import IdentityManagement
    from app.db.seed import DEMO_EMAIL
    from app.infrastructure.account_repository import PasswordHashAdapter
    from app.infrastructure.identity_management_repository import SqlAlchemyIdentityManagementRepository

    repository = SqlAlchemyIdentityManagementRepository(session)
    return IdentityManagement(repository, PasswordHashAdapter(), lambda: datetime.now(timezone.utc), DEMO_EMAIL), repository


def invitation_service(session: AsyncSession, delivery):
    from app.application.invitations import InvitationService

    accounts, account_repository = account_service(session)
    identity, _ = identity_management(session)
    return InvitationService(accounts, identity, delivery, session.commit), account_repository
