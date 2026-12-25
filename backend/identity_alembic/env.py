import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from app.identity.models import IdentityBase
from app.identity.session import create_identity_engine

config = context.config
target_metadata = IdentityBase.metadata


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async() -> None:
    engine = create_identity_engine()
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Identity migrations require an online database")
connection = config.attributes.get("connection")
if connection is not None:
    migrate(connection)
else:
    asyncio.run(run_async())
