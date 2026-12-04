import unittest

from app.domain.skill_package import (
    MAX_FILE_BYTES,
    MAX_PACKAGE_BYTES,
    SkillFormat,
    validate_skill_package,
)


class SkillPackageTests(unittest.TestCase):
    def test_formats_preserve_reference_files_without_executing_them(self):
        validate_skill_package(
            SkillFormat.AGENT_SKILL, "SKILL.md",
            {"SKILL.md": "# Workflow", "references/guide.md": "details", "scripts/example.py": "raise Exception()"},
        )
        validate_skill_package(
            SkillFormat.COPILOT_INSTRUCTIONS, "api.instructions.md",
            {"api.instructions.md": "---\napplyTo: '**/*.py'\n---\nInstructions"},
        )
        validate_skill_package(
            SkillFormat.COPILOT_INSTRUCTIONS, ".github/copilot-instructions.md",
            {".github/copilot-instructions.md": "Project instructions"},
        )
        validate_skill_package(SkillFormat.GENERIC_INSTRUCTIONS, "guide.md", {"guide.md": "Instructions"})

    def test_rejects_traversal_duplicates_and_wrong_entrypoint(self):
        invalid = (
            {"SKILL.md": "ok", "../secrets": "no"},
            {"SKILL.md": "ok", "references\\file.md": "no"},
            {"SKILL.md": "ok", "skill.md": "duplicate"},
            {"SKILL.md": " "},
        )
        for files in invalid:
            with self.subTest(files=files), self.assertRaises(ValueError):
                validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", files)
        with self.assertRaises(ValueError):
            validate_skill_package(SkillFormat.COPILOT_INSTRUCTIONS, "SKILL.md", {"SKILL.md": "x"})
        with self.assertRaises(ValueError):
            validate_skill_package("unsupported", "SKILL.md", {"SKILL.md": "x"})

    def test_enforces_exact_file_and_package_size_limits(self):
        validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", {"SKILL.md": "x" * MAX_FILE_BYTES})
        with self.assertRaises(ValueError):
            validate_skill_package(
                SkillFormat.AGENT_SKILL, "SKILL.md", {"SKILL.md": "x" * (MAX_FILE_BYTES + 1)}
            )
        files = {f"file{i}.md": "x" * MAX_FILE_BYTES for i in range(3)}
        files["SKILL.md"] = "x" * (MAX_PACKAGE_BYTES - 3 * MAX_FILE_BYTES)
        validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", files)
        files["extra.md"] = "x"
        with self.assertRaises(ValueError):
            validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", files)

    def test_rejects_invalid_unicode_in_paths_and_contents(self):
        for files in ({"SKILL.md": "\ud800"}, {"SKILL.md": "ok", "\ud800.md": "content"}):
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, "valid UTF-8"):
                validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", files)
        with self.assertRaisesRegex(ValueError, "null characters"):
            validate_skill_package(SkillFormat.AGENT_SKILL, "SKILL.md", {"SKILL.md": "x\0y"})


if __name__ == "__main__":
    unittest.main()
