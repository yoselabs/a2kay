"""The owner's CLI replaces the constitution (constitution-set, a2kay-p0h0.92)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.writes.write_scope import Change, WriteScope
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path


class _Recorder:
    def __init__(self) -> None:
        self.changes: list[Change] = []

    def record(self, change: Change) -> str | None:
        self.changes.append(change)
        return "sha"


def _router(tmp_path: Path, path: Path | None, recorder: _Recorder | None = None) -> OntologyRouter:
    store = OntologyStore(dir_=tmp_path / "ontology", vault=tmp_path)
    scope = WriteScope(history=recorder) if recorder is not None else None
    return OntologyRouter(store=store, validation=ValidationService(schemas=store), constitution_path=path, write_scope=scope)


def test_a_new_rule_is_written_and_the_same_text_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / ".a2kay" / "constitution.md"
    path.parent.mkdir()
    path.write_text("## global\n\n- old rule\n", encoding="utf-8")
    recorder = _Recorder()
    router = _router(tmp_path, path, recorder)

    first = run(router.constitution_set(body="## global\n\n- new rule\n"))
    again = run(router.constitution_set(body="## global\n\n- new rule\n"))

    assert path.read_text(encoding="utf-8") == "## global\n\n- new rule\n"
    assert (first.changed, again.changed) == (True, False)
    assert [c.paths for c in recorder.changes] == [(str(path),)]


def test_a_vault_without_a_constitution_path_refuses(tmp_path: Path) -> None:
    with pytest.raises(InvalidArgumentError, match="constitution"):
        run(_router(tmp_path, None).constitution_set(body="x"))
