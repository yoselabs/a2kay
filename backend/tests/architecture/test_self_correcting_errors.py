from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import require_type
from a2kay.core.typed_errors import A2KayError, UnknownTypeError
from a2kay.wire.models import Attach
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def test_require_type_raises_unknown_type_with_registered_set(vault: Vault) -> None:
    _router, ontology = vault.entity_router(), vault.ontology
    with pytest.raises(UnknownTypeError) as exc:
        require_type(ontology.schemas, "no_such_type")
    details = exc.value.details
    assert exc.value.code == "unknown_type"
    assert "reason" not in details
    assert details["type"] == "no_such_type"
    assert details["registered"] == sorted(ontology.schemas)


def test_require_type_returns_schema_for_known_type(vault: Vault) -> None:
    _router, ontology = vault.entity_router(), vault.ontology
    schema = require_type(ontology.schemas, "project")
    assert schema.name == "project"


def test_attachment_unknown_format_lists_allowed(tmp_path: Path, vault: Vault) -> None:
    router, _ontology = vault.entity_router(), vault.ontology
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    version = run(router.read(ref="project/136")).meta.version
    run(router.update(ref="project/136", version=version, attach=Attach(local_file=_drop(tmp_path, "only.png", b"ONE"))))
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/136", name="only.png", format_="gzip"))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["allowed"] == ["bytes", "link", "text"]
