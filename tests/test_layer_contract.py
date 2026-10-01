"""The architecture contracts are only as honest as their exception lists.

`lint-imports` proves the contracts hold. It cannot prove that an entry in an
`ignore_imports` list still corresponds to a real import — a stale exception reads as a
known crossing and is really a leftover, which is the same failure `unused-ignore = "error"`
exists to catch for pyrefly.

That matters most for the `frontmatter_io` allowlist, because that list IS the migration
plan for `a2kay-641`: each change deletes its own entries. An entry left behind after its
module stopped importing markdown I/O would quietly widen the contract for the next change.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
TARGET = "a2kay.core.frontmatter_io"
GUARDED = ("a2kay.routers", "a2kay.services", "a2kay.bootstrap")


def _contracts() -> list[dict[str, Any]]:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    contracts: list[dict[str, Any]] = data["tool"]["importlinter"]["contracts"]
    return contracts


def _contract(fragment: str) -> dict[str, Any]:
    matches = [c for c in _contracts() if fragment in c["name"]]
    assert len(matches) == 1, f"expected exactly one contract naming {fragment!r}, found {len(matches)}"
    return matches[0]


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports_frontmatter_io(path: Path) -> bool:
    """Direct imports only — a module calling a service that reads a file is not a reader."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module == TARGET:
                return True
            if node.module == "a2kay.core" and any(a.name == "frontmatter_io" for a in node.names):
                return True
        elif isinstance(node, ast.Import) and any(a.name == TARGET for a in node.names):
            return True
    return False


def _direct_readers() -> set[str]:
    found = set()
    for path in SRC.rglob("*.py"):
        name = _module_name(path)
        if name.startswith(GUARDED) and _imports_frontmatter_io(path):
            found.add(name)
    return found


def _allowlist() -> set[str]:
    contract = _contract("frontmatter_io is not a general import")
    return {entry.split(" -> ")[0] for entry in contract["ignore_imports"]}


def test_the_stack_is_declared() -> None:
    contract = _contract("the stack")
    assert contract["type"] == "layers"
    assert contract["layers"][1:] == [
        "a2kay.app",
        "a2kay.routers",
        "a2kay.services",
        "a2kay.wire | a2kay.transport",
        "a2kay.core",
    ]
    entrypoints = set(contract["layers"][0].split(" : "))
    assert {"a2kay.serve", "a2kay.cli", "a2kay.jobsdk", "a2kay.mcp", "a2kay.owner"} <= entrypoints


def test_the_stack_names_no_exceptions() -> None:
    """Every crossing the stack used to name is gone (architecture review candidate 3)."""
    assert "ignore_imports" not in _contract("the stack")


def test_allowlist_has_no_stale_entry() -> None:
    """Every exemption names a module that really does import markdown I/O."""
    stale = _allowlist() - _direct_readers()
    assert not stale, f"allowlist entries whose module no longer imports frontmatter_io: {sorted(stale)}"


def test_allowlist_covers_every_reader() -> None:
    """And nothing reads markdown I/O without an exemption. The contract enforces this
    too, but it fails as an import graph; here it fails as a list of module names."""
    missing = _direct_readers() - _allowlist()
    assert not missing, f"modules importing frontmatter_io with no allowlist entry: {sorted(missing)}"


def test_wire_layer_imports_no_a2kay_module() -> None:
    """The wire models sit below `services` only because they depend on nothing. A single
    import from `core` upward would make the layer a lie."""
    for path in (SRC / "a2kay" / "wire").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            module = node.module if isinstance(node, ast.ImportFrom) else None
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            assert not (module or "").startswith(("a2kay.routers", "a2kay.services", "a2kay.app")), (
                f"{_module_name(path)} imports {module} — the wire layer sits below both"
            )
            assert not any(n.startswith(("a2kay.routers", "a2kay.services", "a2kay.app")) for n in names)


def test_every_module_a_contract_names_exists() -> None:
    """A contract over a module that was renamed away holds vacuously. import-linter
    reports a stale ignore; it does not report a stale source or forbidden module."""
    named: set[str] = set()
    for contract in _contracts():
        for key in ("source_modules", "forbidden_modules"):
            named.update(contract.get(key, ()))
    missing = {m for m in named if not (SRC / m.replace(".", "/")).is_dir() and not (SRC / f"{m.replace('.', '/')}.py").is_file()}
    assert not missing, f"contracts name modules that do not exist: {sorted(missing)}"


def test_the_entity_contract_names_only_modules_that_exist() -> None:
    """A contract over a module that was renamed guards nothing, silently."""
    contract = _contract("the entity names no document")
    for name in [*contract["source_modules"], *contract["forbidden_modules"]]:
        path = SRC / name.replace(".", "/")
        assert path.is_dir() or path.with_suffix(".py").is_file(), f"{name} does not exist"
