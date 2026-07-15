"""Single composition root: only `build_components` opens the DuckDB sidecars.

Phase 3.3 of `sunset-a2kit-dependency`. The strangler's correctness rests on a
single wiring root: both the App path (`app_from_components`) and the FastMCP path
(`fastmcp_server_from_components`) compose the SAME wired `Components`. If a second
site opened `GraphStore`/`AuditStore`/`SearchStore`, the two serve paths could
diverge and — because each DuckDB sidecar holds a *process-exclusive* lock — a
stray second handle would also deadlock the owner (and break Invariant D's ordered
teardown, which assumes one owner of each handle).

So this guard asserts the three lock-holding sidecar stores are opened in exactly
one place: `a2kay.app.build_components`. (`OntologyStore` is deliberately excluded:
it is a stateless file-backed loader with no lock, legitimately built standalone by
`cli/precommit.py`. This guard is about the *lock-holding* stores.)
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src" / "a2kay"

# The stores whose `.open(...)` acquires a process-exclusive DuckDB lock.
_SIDECAR_STORES = {"GraphStore", "AuditStore", "SearchStore"}

# The one function allowed to open them.
_ROOT = ("app.py", "build_components")


def _is_sidecar_open(node: ast.AST) -> bool:
    """True for `GraphStore.open(...)` / `AuditStore.open(...)` / `SearchStore.open(...)`."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "open"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in _SIDECAR_STORES
    )


def _enclosing_function(parents: dict[ast.AST, ast.AST], node: ast.AST) -> str | None:
    """Name of the nearest FunctionDef ancestor, or None if at module scope."""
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

    assert sites == {_ROOT}, (
        f"DuckDB sidecar stores must be opened ONLY in {_ROOT[0]}::{_ROOT[1]} "
        f"(the single composition root); found opens at: {sorted(sites)}"
    )
