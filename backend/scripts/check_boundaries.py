"""Statically check imports in the backend's inner layers.

Run with ``python scripts/check_boundaries.py`` from backend. This checks imports,
not architectural correctness of code outside the checked directories.
"""

import ast
import importlib.util
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def allowed(module: str, layer: str) -> bool:
    if module == "app.domain" or module.startswith("app.domain."):
        return True
    if layer == "application" and (
        module == "app.application" or module.startswith("app.application.")
    ):
        return True
    return module.split(".", 1)[0] in sys.stdlib_module_names


def check_file(path: Path, layer: str) -> list[str]:
    relative = path.relative_to(APP).with_suffix("")
    package_parts = ["app", *relative.parts]
    if path.name != "__init__.py":
        package_parts.pop()
    package = ".".join(package_parts)
    violations = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                try:
                    module = importlib.util.resolve_name("." * node.level + module, package)
                except ImportError:
                    violations.append(f"{path}:{node.lineno}: invalid relative import")
                    continue
            names = [module]
            if module == "app":
                names = [f"app.{alias.name}" for alias in node.names]
        for name in names:
            if not allowed(name, layer):
                violations.append(f"{path}:{node.lineno}: {layer} cannot import {name}")
    return violations


def main() -> int:
    violations = [
        violation
        for layer in ("domain", "application")
        for path in (APP / layer).rglob("*.py")
        for violation in check_file(path, layer)
    ]
    if violations:
        print("\n".join(violations))
        return 1
    print("Domain and application import boundaries passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
