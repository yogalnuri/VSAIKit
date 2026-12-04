import argparse
import asyncio

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.domain.authorization import UserRole
from app.db.seed import DEMO_EMAIL
from app.identity.accounts import create_account, issue_activation, normalize_email
from app.identity.api import IDENTITY_AUTH_LOCK
from app.identity.models import IdentityUser
from app.identity.session import create_identity_engine

BOOTSTRAP_LOCK = IDENTITY_AUTH_LOCK


async def bootstrap(email: str, full_name: str | None, reissue: bool) -> str:
    email = normalize_email(email)
    if email == DEMO_EMAIL:
        raise ValueError("The demo account cannot be the initial administrator")
    engine = create_identity_engine()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions.begin() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BOOTSTRAP_LOCK})
            administrator = await session.scalar(
                select(IdentityUser).where(
                    IdentityUser.role == UserRole.ADMINISTRATOR.value,
                    func.lower(IdentityUser.email) != DEMO_EMAIL,
                )
            )
            if administrator is not None:
                if not reissue or administrator.email != email:
                    raise RuntimeError("An administrator already exists")
                token = await issue_activation(session, administrator)
            elif reissue:
                raise RuntimeError("No administrator exists to reissue")
            else:
                _, token = await create_account(session, email, full_name, UserRole.ADMINISTRATOR)
        return token
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or reissue the first administrator activation")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name")
    parser.add_argument("--reissue", action="store_true")
    args = parser.parse_args()
    token = asyncio.run(bootstrap(args.email, args.name, args.reissue))
    print("Single-use administrator activation token (expires in 24 hours):")
    print(token)


if __name__ == "__main__":
    main()
