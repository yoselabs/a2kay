"""Ratchet baseline + sync-gate evaluation (two-gate-validation).

The gate is the second validation boundary (D8): it reads dirty nodes FROM DISK,
runs validate_entity, keeps only block-severity results, and drops any pair
``(path, check)`` grandfathered by ``.a2kay/validation-baseline.yml``. Warn-severity
is never returned; the baseline is read-only during evaluation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.validation import (
    GateViolation,
    ValidationService,
    load_baseline,
    write_baseline,
)

if TYPE_CHECKING:
    from pathlib import Path


def _note_schema() -> EntityType:
    # `title` is required and block-escalated so a missing-title note is a hard
    # block-severity violation the gate must surface.
    return EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(
            FieldSpec(name="title", type="string", required=True),
            FieldSpec(name="tags", type="string", required=False),
        ),
        validation_overrides={"required_field": "block"},
    )


def _svc(baseline_path: Path | None = None) -> ValidationService:
    return ValidationService(schemas={"note": _note_schema()}, baseline_path=baseline_path)


# --- Group 1: ratchet baseline ------------------------------------------------


def test_baseline_missing_file_grandfathers_nothing(tmp_path: Path) -> None:
    svc = _svc(baseline_path=tmp_path / ".a2kay" / "validation-baseline.yml")
    assert svc.is_grandfathered("Notes/x.md", "required_field") is False


def test_baseline_pair_present_is_grandfathered(tmp_path: Path) -> None:
    bl = tmp_path / ".a2kay" / "validation-baseline.yml"
    write_baseline(bl, {"Notes/x.md": ["required_field"]})
    svc = _svc(baseline_path=bl)
    assert svc.is_grandfathered("Notes/x.md", "required_field") is True
    # A different check on the same path is NOT grandfathered.
    assert svc.is_grandfathered("Notes/x.md", "frontmatter_parse") is False
    # Same check on a different path is NOT grandfathered.
    assert svc.is_grandfathered("Notes/y.md", "required_field") is False


def test_baseline_load_is_read_only(tmp_path: Path) -> None:
    bl = tmp_path / ".a2kay" / "validation-baseline.yml"
    write_baseline(bl, {"Notes/x.md": ["required_field"]})
    before = bl.read_bytes()
    loaded = load_baseline(bl)
    assert loaded == {"Notes/x.md": ("required_field",)}
    # Evaluation must never mutate the file on disk.
    svc = _svc(baseline_path=bl)
    svc.is_grandfathered("Notes/x.md", "required_field")
    assert bl.read_bytes() == before


def test_load_baseline_absent_returns_empty(tmp_path: Path) -> None:
    assert load_baseline(tmp_path / "nope.yml") == {}


# --- Group 2: gate evaluation over dirty nodes --------------------------------


def _write_note(vault: Path, rel: str, *, title: str | None) -> None:
    fm = "" if title is None else f"title: {title}\n"
    (vault / rel).parent.mkdir(parents=True, exist_ok=True)
    (vault / rel).write_text(f"---\ntype: note\n{fm}---\nbody\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("rel", "title", "expected"),
    [
        # missing required title → block
        ("Notes/broken.md", None, [GateViolation(path="Notes/broken.md", check="required_field")]),
        # A valid note (title present) has no block violation → gate returns nothing.
        ("Notes/ok.md", "Fine", []),
    ],
    ids=["returns-only-new-block-violations", "drops-warn-only-node"],
)
def test_gate_returns_only_new_block_violations(tmp_path: Path, rel: str, title: str | None, expected: list[GateViolation]) -> None:
    vault = tmp_path / "vault"
    _write_note(vault, rel, title=title)
    svc = _svc(baseline_path=vault / ".a2kay" / "validation-baseline.yml")
    assert svc.gate([rel], vault_root=vault) == expected


def test_gate_warn_severity_never_returned(tmp_path: Path) -> None:
    # A note type that RELAXES required_field to warn (the default is block since
    # 2026-08-31): a missing title is warn-only, so the gate must return nothing
    # even though validate_entity reports a warning.
    vault = tmp_path / "vault"
    _write_note(vault, "Notes/warn.md", title=None)
    relaxed = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="title", type="string", required=True),),
        validation_overrides={"required_field": "warn"},
    )
    svc = ValidationService(schemas={"note": relaxed}, baseline_path=vault / ".a2kay" / "validation-baseline.yml")
    assert svc.gate(["Notes/warn.md"], vault_root=vault) == []


def test_gate_grandfathered_violation_not_returned(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _write_note(vault, "Notes/legacy.md", title=None)  # block violation
    bl = vault / ".a2kay" / "validation-baseline.yml"
    write_baseline(bl, {"Notes/legacy.md": ["required_field"]})
    svc = _svc(baseline_path=bl)
    assert svc.gate(["Notes/legacy.md"], vault_root=vault) == []


def test_gate_reads_disk_not_cached_index(tmp_path: Path) -> None:
    # Out-of-band edit: a file that was fine is broken on disk after the fact; the
    # gate must see the CURRENT on-disk content, not a cached view.
    vault = tmp_path / "vault"
    _write_note(vault, "Notes/edit.md", title="Fine")
    svc = _svc(baseline_path=vault / ".a2kay" / "validation-baseline.yml")
    assert svc.gate(["Notes/edit.md"], vault_root=vault) == []
    _write_note(vault, "Notes/edit.md", title=None)  # break it out-of-band
    assert svc.gate(["Notes/edit.md"], vault_root=vault) == [GateViolation(path="Notes/edit.md", check="required_field")]


def test_gate_corrupt_frontmatter_is_block(tmp_path: Path) -> None:
    # An unparseable YAML frontmatter is frontmatter_parse (ALWAYS_BLOCK); the gate
    # catches the read failure and reports it (grandfatherable like any other).
    vault = tmp_path / "vault"
    p = vault / "Notes" / "corrupt.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("---\ntype: note\nunclosed: [1, 2\n", encoding="utf-8")  # no closing fence
    svc = _svc(baseline_path=vault / ".a2kay" / "validation-baseline.yml")
    assert svc.gate(["Notes/corrupt.md"], vault_root=vault) == [GateViolation(path="Notes/corrupt.md", check="frontmatter_parse")]
