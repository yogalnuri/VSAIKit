import argparse
import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.bootstrap import IDENTITY_AUTH_LOCK, bootstrap_administrator
from app.composition import account_service
from app.identity.accounts import normalize_email
from app.infrastructure.bootstrap_repository import SqlAlchemyBootstrapRepository
from app.identity.session import create_identity_engine
from app.core.config import settings
from app.services.smtp_invitations import SmtpInvitationDelivery

BOOTSTRAP_LOCK = IDENTITY_AUTH_LOCK


async def bootstrap(email: str, full_name: str | None, reissue: bool) -> str:
    engine = create_identity_engine()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions.begin() as session:
            accounts, _ = account_service(session)
            token = await bootstrap_administrator(
                SqlAlchemyBootstrapRepository(session), accounts, email, full_name, reissue,
            )
        return token
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or reissue the first administrator activation")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name")
    parser.add_argument("--reissue", action="store_true")
    args = parser.parse_args()
    async def send_invitation() -> None:
        delivery = SmtpInvitationDelivery(settings)
        delivery.validate_configuration()
        token = await bootstrap(args.email, args.name, args.reissue)
        await delivery.send(normalize_email(args.email), token)

    asyncio.run(send_invitation())
    print("Administrator invitation accepted by the mail server.")


if __name__ == "__main__":
    main()
