"""Check Python dependency direction without importing application modules."""

import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FRAMEWORKS = {
    "fastapi", "starlette", "sqlalchemy", "pydantic", "pydantic_settings", "asyncpg",
    "alembic", "httpx", "litellm", "langgraph", "langchain", "langchain_core",
    "langchain_community", "langfuse", "mcp", "fastembed", "pgvector", "jwt",
    "passlib", "bcrypt", "smtplib",
}
CORE_IO_MODULES = {"socket", "subprocess", "http", "urllib", "smtplib"}
SQL_FACTORIES = {"select", "delete", "update", "insert", "text"}


def module_imports(tree, module_name):
    dynamic_imports = {"__import__"}
    importlib_names = {"importlib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "importlib":
            dynamic_imports.update(
                name.asname or name.name for name in node.names if name.name == "import_module"
            )
        if isinstance(node, ast.Import):
            importlib_names.update(
                name.asname or name.name for name in node.names if name.name == "importlib"
            )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                yield node.lineno, name.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parent = module_name.split(".")[:-node.level]
                module = ".".join([*parent, *module.split(".")]) if module else ".".join(parent)
            if module == "app":
                for name in node.names:
                    yield node.lineno, f"app.{name.name}"
            else:
                yield node.lineno, module
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            imported_call = isinstance(node.func, ast.Name) and node.func.id in dynamic_imports
            module_call = (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in importlib_names
                and node.func.attr == "import_module"
            )
            if (imported_call or module_call) and isinstance(node.args[0].value, str):
                yield node.lineno, node.args[0].value


def check_source(path, source):
    relative = path.relative_to(ROOT / "backend")
    parts = relative.parts
    layer = parts[1] if len(parts) > 2 else ""
    module_name = ".".join(relative.with_suffix("").parts)
    tree = ast.parse(source, filename=str(path))
    errors = []
    for line, module in module_imports(tree, module_name):
        dependency = module.split(".")[0]
        if layer in ("domain", "application"):
            allowed = ("app.domain",) if layer == "domain" else ("app.domain", "app.application")
            if (
                dependency in CORE_IO_MODULES
                or (dependency != "app" and dependency not in sys.stdlib_module_names)
                or (
                    dependency == "app"
                    and not any(
                        module == prefix or module.startswith(prefix + ".")
                        for prefix in allowed
                    )
                )
            ):
                errors.append((line, f"{layer} depends on outer module {module}"))
        if layer == "infrastructure" and module.startswith(("app.api.", "app.composition", "app.main")):
            errors.append((line, f"infrastructure depends on transport/composition {module}"))
        session_type_only = module == "sqlalchemy.ext.asyncio" and any(
            isinstance(node, ast.ImportFrom)
            and node.lineno == line
            and all(name.name == "AsyncSession" for name in node.names)
            for node in ast.walk(tree)
        )
        if layer in ("services", "agents") and dependency in FRAMEWORKS and not session_type_only:
            errors.append((line, f"legacy {layer} contains framework implementation {module}"))
        if layer in ("api", "identity") and module == "sqlalchemy":
            imported = {
                item.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                and node.module == "sqlalchemy" for item in node.names
            }
            if imported & SQL_FACTORIES:
                errors.append((line, f"transport {layer} constructs SQL directly"))
    if layer in ("domain", "application"):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
                errors.append((node.lineno, f"{layer} performs filesystem IO directly"))
    return errors


def self_check():
    application = ROOT / "backend" / "app" / "application" / "fixture.py"
    domain = ROOT / "backend" / "app" / "domain" / "fixture.py"
    assert not check_source(application, "from app.domain.projects import ProjectAssignmentError")
    assert check_source(application, "from app.infrastructure.projects import Repository")
    assert check_source(application, "from sqlalchemy import select")
    assert check_source(application, "from ..models import AgentConfig")
    assert check_source(application, "from .. import models")
    assert check_source(application, "import app")
    assert check_source(domain, "from app.application.projects import UseCase")
    assert not check_source(domain, "from dataclasses import dataclass")
    assert check_source(application, 'import importlib\nsdk = importlib.import_module("httpx")')
    assert check_source(application, 'from importlib import import_module as load\nsdk = load("httpx")')
    assert check_source(application, '__import__("sqlalchemy")')
    assert check_source(application, 'open("settings.json")')
    compatibility = ROOT / "backend" / "app" / "services" / "fixture.py"
    assert not check_source(compatibility, "from sqlalchemy.ext.asyncio import AsyncSession")
    assert check_source(compatibility, "from sqlalchemy.ext.asyncio import create_async_engine")
    print("Python architecture checker self-check passed")


def main():
    if "--self-test" in sys.argv:
        self_check()
    files = sorted((ROOT / "backend" / "app").rglob("*.py"))
    errors = []
    for path in files:
        for line, reason in check_source(path, path.read_text(encoding="utf-8-sig")):
            errors.append(f"{path.relative_to(ROOT)}:{line}: {reason}")
    print(f"Python architecture: {len(files)} modules checked, {len(errors)} violations")
    for error in errors[:100]:
        print(error)
    if len(errors) > 100:
        print(f"{len(errors) - 100} additional violations; all were included in the failure count")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
