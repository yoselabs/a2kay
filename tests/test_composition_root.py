"""Single composition root: only `build_components` opens the sidecar stores.

Phase 3.3 of `sunset-a2kit-dependency`. The strangler's correctness rests on a
single wiring root: both the App path (`app_from_components`) and the FastMCP path
(`fastmcp_server_from_components`) compose the SAME wired `Components`. If a second
site opened `GraphStore`/`AuditStore`/`SearchStore`, the two serve paths could
diverge, a store could be opened without the owner lock held first
(serve-single-owner), and Invariant D's ordered teardown, which assumes one owner of
each handle, would break.

So this guard asserts the three sidecar stores are opened in exactly one place:
`a2kay.app.build_components` and the private helpers it opens them through.
(`OntologyStore` is deliberately excluded: it is a stateless file-backed loader,
legitimately built standalone by a standalone CLI.)
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src" / "a2kay"

# The stores the composition root owns.
_SIDECAR_STORES = {"GraphStore", "AuditStore", "SearchStore"}

# The composition root, and the private helpers it opens the stores through.
_ROOTS = {("app.py", "build_components"), ("app.py", "_open_owned_stores"), ("app.py", "_open_reader_stores")}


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

    assert sites, "the guard found no open at all: its matcher is stale"
    assert sites <= _ROOTS, (
        f"sidecar stores must be opened ONLY by app.build_components' helpers {sorted(_ROOTS)} "
        f"(the single composition root); found opens at: {sorted(sites)}"
    )
