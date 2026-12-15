"""Ground truth must never reach a model, a feature or an investigator screen (NFR-05).

This scans the source instead of running it, so a leak fails CI even when no test
calls the leaking code. It catches imports of mulegraph.truth and any mention of a
truth table in code or SQL. Comments and docstrings may name the tables.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# May read ground truth.
READERS = ("mulegraph/truth.py", "mulegraph/eval/", "api/app/routers/results.py")
# Carry it from the simulator to the results page, and show it to nobody.
LOADERS = ("api/app/loader.py", "api/app/models.py", "api/alembic/versions/")
# The simulator creates the truth. It may write it, never read it back.
WRITERS = ("mulegraph/sim/",)

TABLES = re.compile(r"\b(?:accounts_truth|payments_truth|taint_ledger)\b", re.IGNORECASE)


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            if isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def find_leaks(source: str, path: str) -> list[str]:
    if path.startswith(READERS + LOADERS):
        return []
    writer = path.startswith(WRITERS)
    tree = ast.parse(source, filename=path)
    skip = _docstrings(tree)
    leaks = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names if a.name.startswith("mulegraph.truth")]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            imported = [a.name for a in node.names]
            if module.split(".")[-1] == "truth":
                names = [n for n in imported if not (writer and n in {"Truth", "write_truth"})]
            elif module in {"", "mulegraph"} and "truth" in imported:
                names = ["truth"]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in skip:
                names = TABLES.findall(node.value)
                if "mulegraph.truth" in node.value:
                    names.append("mulegraph.truth")
        elif isinstance(node, ast.Name):
            names = TABLES.findall(node.id)
        elif isinstance(node, ast.Attribute):
            names = TABLES.findall(node.attr)
        leaks += [f"{path}:{node.lineno} uses {n}" for n in names]
    return leaks


def test_no_truth_leak():
    files = [p for folder in ("mulegraph", "api") for p in (ROOT / folder).rglob("*.py")]
    assert files, "found no source files to scan"
    leaks = []
    for p in files:
        leaks += find_leaks(p.read_text(encoding="utf-8"), p.relative_to(ROOT).as_posix())
    assert not leaks, "Ground truth is used where it must not be:\n" + "\n".join(leaks)


@pytest.mark.parametrize(
    "source",
    [
        "from mulegraph.truth import load_truth",
        "from mulegraph import truth",
        "import mulegraph.truth as t",
        "from ..truth import load_truth",
        "from .. import truth",
        "import importlib; importlib.import_module('mulegraph.truth')",
        "q = 'select role from accounts_truth'",
        "q = f'select * from taint_ledger where txn_id = {1}'",
        "from api.app import models; models.payments_truth",
    ],
)
def test_the_scan_catches_leaks(source):
    assert find_leaks(source, "mulegraph/features/build.py")
    assert find_leaks(source, "api/app/routers/alerts.py")


def test_the_simulator_may_write_truth_but_not_read_it():
    path = "mulegraph/sim/output.py"
    assert not find_leaks("from mulegraph.truth import Truth, write_truth", path)
    assert find_leaks("from mulegraph.truth import load_truth", path)


def test_naming_a_table_in_a_docstring_is_fine():
    assert not find_leaks('"""Never reads accounts_truth."""', "mulegraph/features/build.py")
