"""No code spells where an entity lives — it asks the ontology (a2kay-641.4).

`bootstrap/packs/k/ontology/profile.yml` has declared `file_pattern: Profile/me.md` all
along. Seven code sites carried their own copy of that string anyway, which meant the
declaration was decoration: editing it moved nothing.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from a2kay.services.files.placement import (
    PROFILE_KERNEL_FALLBACK,
    declared_path,
    inbox_dir_path,
    profile_kernel_path,
)
from tests.conftest import build_vault

SRC = Path(__file__).resolve().parents[2] / "src" / "a2kay"

#: Modules that may name the default, because they ARE the default's one home.
_SPELLING_OWNERS = {"services/files/placement.py", "core/inbox.py"}


def test_the_kernel_location_comes_from_the_ontology(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    assert profile_kernel_path(v.ontology.schemas) == "Profile/me.md"

    # Move it in the ontology, and the resolved location moves with it.
    profile = v.ontology.get("profile")
    v.ontology.upsert(profile.model_copy(update={"file_pattern": "Identity/{id}.md"}))
    assert profile_kernel_path(v.ontology.schemas) == "Identity/me.md"


def test_an_unregistered_profile_kind_falls_back(tmp_path: Path) -> None:
    """A `kernel`-pack vault has an identity kernel and no `profile` kind. That is a real
    state, not an error — so the fallback exists, in exactly one place."""
    v = build_vault(tmp_path, pack="kernel")
    assert "profile" not in v.ontology.schemas
    assert profile_kernel_path(v.ontology.schemas) == PROFILE_KERNEL_FALLBACK


def test_the_inbox_directory_comes_from_its_kind(tmp_path: Path) -> None:
    v = build_vault(tmp_path, pack="kernel")
    assert inbox_dir_path(v.ontology.schemas) == "Inbox/files"


def test_declared_path_is_none_for_an_unregistered_type(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    assert declared_path(v.ontology.schemas, "not_a_type", id_="x") is None


def _code_strings(path: Path) -> list[str]:
    """Every string LITERAL in a module, docstrings excluded.

    Docstrings are excluded deliberately. Naming `Profile/me.md` while explaining what a
    `file_pattern` is (`core/schema.py`) or what a job regenerates (`profile_regen.py`) is
    the prose doing its job; the rule is about what the code DOES.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    docstrings = {
        ast.get_docstring(node, clean=False)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in docstrings
    ]


def test_no_module_spells_a_declared_location() -> None:
    """The enforcement, not just the fix.

    Without it the seven copies come back one at a time, each of them locally reasonable,
    and the ontology's own `file_pattern` goes back to being decoration.
    """
    pattern = re.compile(r"Profile/me\.md|Inbox/files")
    offenders = sorted(
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if str(path.relative_to(SRC)) not in _SPELLING_OWNERS and any(pattern.search(literal) for literal in _code_strings(path))
    )
    assert not offenders, f"these modules spell a declared location instead of asking for it: {offenders}"
