from enum import StrEnum
from typing import Mapping


class SkillFormat(StrEnum):
    AGENT_SKILL = "agent_skill"
    COPILOT_INSTRUCTIONS = "copilot_instructions"
    GENERIC_INSTRUCTIONS = "generic_instructions"


MAX_FILES = 64
MAX_FILE_BYTES = 256 * 1024
MAX_PACKAGE_BYTES = 1024 * 1024


def validate_skill_package(
    skill_format: SkillFormat, entrypoint: str, files: Mapping[str, str],
    *, allow_empty_entrypoint: bool = False,
) -> None:
    if not isinstance(skill_format, SkillFormat):
        raise ValueError("Unsupported skill format")
    if not files or len(files) > MAX_FILES:
        raise ValueError("Skill package must contain between 1 and 64 files")
    seen: set[str] = set()
    total = 0
    for path, content in files.items():
        if (
            not path or len(path) > 512 or "\\" in path or ":" in path
            or any(part in ("", ".", "..") for part in path.split("/"))
            or any(ord(char) < 32 or ord(char) == 127 for char in path)
        ):
            raise ValueError("Skill paths must be relative and cannot contain traversal")
        key = path.casefold()
        if key in seen:
            raise ValueError("Skill paths must be unique regardless of case")
        seen.add(key)
        if "\x00" in content:
            raise ValueError("Skill contents cannot contain null characters")
        try:
            path.encode("utf-8")
            size = len(content.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ValueError("Skill paths and contents must be valid UTF-8") from exc
        if size > MAX_FILE_BYTES:
            raise ValueError("Skill file exceeds the maximum size")
        total += size
        if total > MAX_PACKAGE_BYTES:
            raise ValueError("Skill package exceeds the maximum size")
    if entrypoint not in files or (not allow_empty_entrypoint and not files[entrypoint].strip()):
        raise ValueError("Skill entrypoint must be a non-empty package file")
    if skill_format == SkillFormat.AGENT_SKILL and entrypoint != "SKILL.md":
        raise ValueError("Agent Skills require a root SKILL.md entrypoint")
    if skill_format == SkillFormat.COPILOT_INSTRUCTIONS and not (
        entrypoint.endswith(".instructions.md") or entrypoint.split("/")[-1] == "copilot-instructions.md"
    ):
        raise ValueError("Copilot instructions must use a supported Markdown entrypoint")
    if skill_format == SkillFormat.GENERIC_INSTRUCTIONS and not entrypoint.endswith(".md"):
        raise ValueError("Generic instructions must use a Markdown entrypoint")
