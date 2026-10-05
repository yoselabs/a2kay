"""The verb CLI refuses cleanly on an owner conflict (serve-owner-conflict-error).

When another process holds the vault's owner lock, opening the stores raises
`OwnerConflictError`. For a write verb the entrypoint must translate that into a clear
stderr message and a non-zero exit — not an unhandled traceback and not an opaque
`-32000` (a read verb runs beside the owner: `test_cli_reads_beside_owner.py`).
Unrelated startup failures keep their real error.

Since the CLI migrated off `a2kit.run` (sunset Phase 6c), the boot path that opens
the stores is `a2kay.cli.verbs.main` via `build_components`; these patch it there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.cli import verbs
from a2kay.core.typed_errors import OwnerConflictError
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def test_cli_refuses_a_write_on_owner_conflict(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    vault, config = tmp_path / "vault", tmp_path / "config"
    init_and_build("kay-demo", vault_root=vault, config_root=config).close()
    real = verbs.build_components

    def _owned_elsewhere(*a: Any, reader: bool = False, **k: Any) -> Any:
        if reader:
            return real(*a, reader=True, **k)
        msg = "a2kay is already serving vault /v in another session."
        raise OwnerConflictError(msg, details={"reason": "owner_conflict", "vault": "/v"})

    monkeypatch.setattr(verbs, "build_components", _owned_elsewhere)

    rc = verbs.main(["--vault", str(vault), "--config", str(config), "--instance", "kay-demo", "entity", "delete", "--ref", "project/1"])

    assert rc == 1  # refused cleanly, non-zero — the verb never ran
    err = capsys.readouterr().err
    assert "already serving" in err
    assert "another session" in err


def test_cli_does_not_swallow_unrelated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-conflict startup failure keeps its real error, not a clean exit."""

    def _raise(*_a: object, **_k: object) -> None:
        msg = "some unrelated boot failure"
        raise RuntimeError(msg)

    monkeypatch.setattr(verbs, "build_components", _raise)

    with pytest.raises(RuntimeError, match="unrelated boot failure"):
        verbs.main(["entity", "read", "--type", "project", "--id", "p1"])
