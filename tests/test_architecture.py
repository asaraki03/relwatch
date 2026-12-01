"""Автоматична перевірка напряму залежностей між шарами."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "relwatch"

# Доменний шар не може залежати від бібліотек доступу до даних і сусідніх шарів.
FORBIDDEN_IN_DOMAIN = (
    "sqlalchemy",
    "alembic",
    "psycopg",
    "httpx",
    "fastapi",
    "pydantic",
    "relwatch.storage",
    "relwatch.sources",
    "relwatch.services",
    "relwatch.api",
    "relwatch.cli",
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("path", sorted((SRC / "domain").rglob("*.py")), ids=lambda p: p.name)
def test_domain_has_no_forbidden_imports(path: Path) -> None:
    bad = {
        name
        for name in _imports(path)
        for prefix in FORBIDDEN_IN_DOMAIN
        if name == prefix or name.startswith(prefix + ".")
    }
    assert not bad, f"{path.name} imports {sorted(bad)}"
