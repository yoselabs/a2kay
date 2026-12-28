"""The architecture contracts are only as honest as their exception lists.

`lint-imports` proves the contracts hold. It cannot prove that an entry in an
`ignore_imports` list still corresponds to a real import — a stale exception reads as a
known crossing and is really a leftover, which is the same failure `unused-ignore = "error"`
exists to catch for pyrefly.

That matters most for the markdown-format contract (layer-contract, mcp-wire-v2 D12.3):
outside `core`, only the file storage (`a2kay.services.files`) and five named modules of the format
(`a2kay.vaultfiles`) may import `frontmatter_io`, `document` or `file_pattern`. Another entry would
quietly widen the contract.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import tomllib
from pathlib import Path
from typing import TypedDict

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"  # REPO is backend/ here: pyproject.toml and src/ live there
#: The markdown format's modules; outside `core`, only the file storage imports them.
TARGETS = ("a2kay.core.files.frontmatter_io", "a2kay.core.files.document", "a2kay.core.files.file_pattern")
OWNER = "a2kay.services.files"
#: The format's modules that read a file, each named: the rest of `vaultfiles` may not.
FORMAT_READERS = {f"a2kay.vaultfiles.{m}" for m in ("attachments", "body_file", "documents", "parse", "walk")}


class _Contract(TypedDict, total=False):
    """The keys of an import-linter contract these tests read."""

    name: str
    type: str
    layers: list[str]
    ignore_imports: list[str]
    source_modules: list[str]
    forbidden_modules: list[str]


def _contracts() -> list[_Contract]:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    contracts: list[_Contract] = data["tool"]["importlinter"]["contracts"]
    return contracts


def _contract(fragment: str) -> _Contract:
    matches = [c for c in _contracts() if fragment in c["name"]]
    assert len(matches) == 1, f"expected exactly one contract naming {fragment!r}, found {len(matches)}"
    return matches[0]


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports_the_format(path: Path) -> bool:
    """Direct imports only — a module calling a service that reads a file is not a reader."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    leaves = {t.rsplit(".", 1)[1] for t in TARGETS}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module in TARGETS:
                return True
            if node.module == "a2kay.core.files" and any(a.name in leaves for a in node.names):
                return True
        elif isinstance(node, ast.Import) and any(a.name in TARGETS for a in node.names):
            return True
    return False


def _direct_readers() -> set[str]:
    """Every module outside `core` that imports the markdown format."""
    return {name for path in SRC.rglob("*.py") if not (name := _module_name(path)).startswith("a2kay.core") and _imports_the_format(path)}


def _allowlist() -> set[str]:
    contract = _contract("the markdown format has two owners")
    return {entry.split(" -> ")[0] for entry in contract["ignore_imports"]}


def test_the_stack_is_declared() -> None:
    contract = _contract("the stack")
    assert contract["type"] == "layers"
    assert contract["layers"][1:] == [
        "a2kay.verb_surface",
        "a2kay.mcp",
        "a2kay.app",
        "a2kay.routers",
        "a2kay.services",
        "a2kay.vaultfiles",
        "a2kay.wire | a2kay.transport",
        "a2kay.core",
    ]
    entrypoints = set(contract["layers"][0].split(" : "))
    assert {"a2kay.serve", "a2kay.cli", "a2kay.jobsdk", "a2kay.owner"} <= entrypoints


def test_the_stack_names_no_exceptions() -> None:
    """Every crossing the stack used to name is gone (architecture review candidate 3)."""
    assert "ignore_imports" not in _contract("the stack")


def test_the_allowlist_is_the_file_storage_alone() -> None:
    """The ignore list names `a2kay.services.files` and the format's reading modules, nothing else (D12.3)."""
    assert _allowlist() == {f"{OWNER}.*", f"{OWNER}.reid.place", *FORMAT_READERS}
    contract = _contract("the markdown format has two owners")
    assert set(contract["forbidden_modules"]) == set(TARGETS)


def test_only_the_file_storage_reads_the_format() -> None:
    """The contract enforces this too, but it fails as an import graph; here it fails as a
    list of module names."""
    readers = _direct_readers()
    outside = sorted(name for name in readers - FORMAT_READERS if not name.startswith(f"{OWNER}."))
    assert outside == [], f"modules outside {OWNER} importing the markdown format: {outside}"
    assert readers >= FORMAT_READERS, f"an allowed module no longer reads the format: {sorted(FORMAT_READERS - readers)}"
    assert any(name.startswith(f"{OWNER}.") for name in readers), "the file storage itself imports it — the scan must see that"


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
        named.update(contract.get("source_modules", ()))
        named.update(contract.get("forbidden_modules", ()))
    # A third-party name exists when it is installed: a contract over a dropped
    # dependency is as stale as one over a renamed module.
    missing = {
        m
        for m in named
        if not (SRC / m.replace(".", "/")).is_dir()
        and not (SRC / f"{m.replace('.', '/')}.py").is_file()
        and (m.startswith("a2kay") or importlib.util.find_spec(m) is None)
    }
    assert not missing, f"contracts name modules that do not exist: {sorted(missing)}"


def test_the_entity_contract_names_only_modules_that_exist() -> None:
    """A contract over a module that was renamed guards nothing, silently."""
    contract = _contract("the entity names no document")
    for name in [*contract["source_modules"], *contract["forbidden_modules"]]:
        path = SRC / name.replace(".", "/")
        assert path.is_dir() or path.with_suffix(".py").is_file(), f"{name} does not exist"


#: This repo's own vault jobs. The job runtime runs them by path, so no contract, linter or type check follows their imports.
VAULT_JOBS = sorted((REPO.parent / ".a2kay" / "jobs").glob("*.py"))


def _runtime_imports(node: ast.AST) -> list[ast.ImportFrom]:
    """Every `from a2kay... import` that executes: module level and inside functions, never under `TYPE_CHECKING`."""
    if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
        return []
    if isinstance(node, ast.ImportFrom):
        return [node] if (node.module or "").startswith("a2kay") else []
    return [found for child in ast.iter_child_nodes(node) for found in _runtime_imports(child)]


def test_every_import_of_the_repos_vault_jobs_resolves() -> None:
    assert VAULT_JOBS, "no vault job found; the scan would pass vacuously"
    broken: list[str] = []
    for job in VAULT_JOBS:
        for node in _runtime_imports(ast.parse(job.read_text(encoding="utf-8"))):
            module = importlib.import_module(node.module or "")
            broken += [f"{job.name}: {node.module}.{a.name}" for a in node.names if not hasattr(module, a.name)]
    assert broken == []
