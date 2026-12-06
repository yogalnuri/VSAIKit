"""Compatibility entry points for the model catalog adapter."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.model_catalogs import refresh_catalog
from app.domain.model_catalog import CatalogSource, ModelCatalogReader
from app.infrastructure.model_catalog_repository import SqlAlchemyModelCatalogRepository


async def sync_catalog(session: AsyncSession, source: CatalogSource, reader: ModelCatalogReader) -> int:
    return await refresh_catalog(SqlAlchemyModelCatalogRepository(session), source, reader)


async def record_catalog_error(session: AsyncSession, source: CatalogSource, error: str) -> None:
    await SqlAlchemyModelCatalogRepository(session).record_error(source, error)
