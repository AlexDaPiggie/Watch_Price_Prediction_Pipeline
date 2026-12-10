"""Keeps the folders from getting tangled. See AGENTS.md for what each one does."""

import ast
import re
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]

# folder (or root file) -> the others it may import from
MAY_IMPORT = {
    "config": set(),
    "web_links": set(),
    "database": {"config"},
    "watch_matching": {"config", "web_links", "database"},
    "price_sources": {"config", "web_links", "database", "watch_matching"},
    "price_history": {"config", "web_links", "database", "watch_matching"},
    "collection": {"config", "database", "price_sources", "watch_matching"},
    "api": {"config", "database", "watch_matching", "price_history", "collection"},
}


def python_files(name):
    folder = PROJECT / name
    return list(folder.rglob("*.py")) if folder.is_dir() else [PROJECT / f"{name}.py"]


def imported_modules(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.parametrize("name", MAY_IMPORT)
def test_folder_only_imports_what_it_may(name):
    wrong = [
        f"{path.relative_to(PROJECT)} imports {module}"
        for path in python_files(name)
        for module in imported_modules(path)
        if (top := module.split(".")[0]) in MAY_IMPORT and top != name and top not in MAY_IMPORT[name]
    ]
    assert not wrong


def test_sql_lives_only_in_the_database_folder():
    sql = re.compile(r"\bSELECT\b.+\bFROM\b|\bINSERT (OR \w+ )?INTO\b|\bCREATE (TABLE|VIEW)\b", re.S)
    wrong = []
    for name in set(MAY_IMPORT) - {"database"}:
        for path in python_files(name):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and sql.search(node.value):
                    wrong.append(f"{path.relative_to(PROJECT)}:{node.lineno}")
    assert not wrong
