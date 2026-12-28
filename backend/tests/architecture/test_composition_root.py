from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src" / "a2kay"

_SIDECAR_STORES = {"GraphStore", "AuditStore", "SearchStore"}

_ROOTS = {("app.py", "_open_owned_stores"), ("app.py", "_open_reader_stores"), ("app.py", "_first_light")}


def _is_sidecar_open(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "open"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in _SIDECAR_STORES
    )


def _enclosing_function(parents: dict[ast.AST, ast.AST], node: ast.AST) -> str | None:
    cur = parents.get(node)
    while cur is not None:
        if isinstance(cur, ast.FunctionDef | ast.AsyncFunctionDef):
            return cur.name
        cur = parents.get(cur)
    return None


def test_only_build_components_opens_the_sidecar_stores() -> None:
    sites: set[tuple[str, str | None]] = set()
    for path in _SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for node in ast.walk(tree):
            if _is_sidecar_open(node):
                sites.add((path.name, _enclosing_function(parents, node)))

    assert sites, "the guard found no open at all: its matcher is stale"
    assert sites <= _ROOTS, (
        f"sidecar stores must be opened ONLY by app.build_components' helpers {sorted(_ROOTS)} "
        f"(the single composition root); found opens at: {sorted(sites)}"
    )
