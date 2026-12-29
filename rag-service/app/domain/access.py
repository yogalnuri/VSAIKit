from dataclasses import dataclass
from typing import Literal

AccessLevel = Literal["read", "write"]
ACCESS_LEVELS: tuple[AccessLevel, ...] = ("read", "write")


@dataclass(frozen=True)
class RagPrincipal:
    user_id: str
    project_id: str
    access_level: AccessLevel

    def allows(self, required: AccessLevel) -> bool:
        return required == "read" or self.access_level == "write"
