"""Health check contract for a configured database."""

from typing import Protocol


class DatabaseUnavailable(Exception):
    pass


class DatabaseProbe(Protocol):
    async def check(self) -> None: ...


async def check_database(probe: DatabaseProbe) -> dict[str, str]:
    await probe.check()
    return {"status": "ok", "database": "ok"}
