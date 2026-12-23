"""The verb CLI fails cleanly when the vault's owner cannot take its call (serve-owner-conflict-error).

When another process holds the vault's owner lock, opening the stores raises
`OwnerConflictError` and the CLI calls that server (cli-through-the-server,
`test_cli_cli_endpoint.py`). An owner with no CLI endpoint open is a clear stderr message
and a non-zero exit — not an unhandled traceback. Unrelated startup failures keep their real
error.

Since the CLI migrated off `a2kit.run` (sunset Phase 6c), the boot path that opens
the stores is `a2kay.cli.verbs.main` via `build_components`; these patch it there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.cli import verbs
from a2kay.cli.render import BUG_EXIT
from a2kay.core.typed_errors import OwnerConflictError
from a2kay.transport import cli_endpoint
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_an_owner_with_no_cli_endpoint_is_a_clean_refusal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    vault, config = tmp_path / "vault", tmp_path / "config"
    init_and_build("kay-demo", vault_root=vault, config_root=config).close()

    def _owned_elsewhere(*_a: object, **_k: object) -> object:
        msg = "a2kay is already serving vault /v in another session."
        raise OwnerConflictError(msg, details={"reason": "owner_conflict", "vault": "/v"})

    monkeypatch.setattr(verbs, "build_components", _owned_elsewhere)
    monkeypatch.setattr(cli_endpoint, "WAIT_FOR_ENDPOINT", 0.2)

    rc = verbs.main(["--vault", str(vault), "--config", str(config), "--instance", "kay-demo", "entity", "delete", "--ref", "project/1"])

    assert rc == 1  # refused cleanly, non-zero — the verb never ran
    assert "retry" in capsys.readouterr().err


def test_cli_does_not_swallow_unrelated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-conflict startup failure keeps its real error, not a clean exit."""

    def _raise(*_a: object, **_k: object) -> None:
        msg = "some unrelated boot failure"
        raise RuntimeError(msg)

    monkeypatch.setattr(verbs, "build_components", _raise)

    # The shelf's CLI answers an untyped failure as a defect: logged with a trace id, exit 70, the text withheld.
    assert verbs.main(["entity", "read", "--ref", "project/p1"]) == BUG_EXIT
