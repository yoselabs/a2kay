"""The verb CLI refuses cleanly on an owner conflict (serve-owner-conflict-error).

When another process holds the vault's DuckDB write lock, opening the stores raises
`OwnerConflictError`. The entrypoint must translate that into a clear stderr message
and a non-zero exit — not an unhandled traceback and not an opaque `-32000`.
Unrelated startup failures keep their real error.

Since the CLI migrated off `a2kit.run` (sunset Phase 6c), the boot path that opens
the stores is `a2kay.cli.verbs.main` via `build_components`; these patch it there.
"""

from __future__ import annotations

import pytest

from a2kay.cli import verbs
from a2kay.core.typed_errors import OwnerConflictError


def test_cli_refuses_on_owner_conflict(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def _raise(*_a: object, **_k: object) -> None:
        msg = "a2kay is already serving vault /v in another session."
        raise OwnerConflictError(
            msg,
            details={"reason": "owner_conflict", "vault": "/v"},
        )

    monkeypatch.setattr(verbs, "build_components", _raise)

    rc = verbs.main(["entity", "read", "--type", "project", "--id", "p1"])

    assert rc == 1  # refused cleanly, non-zero — never reached the verb parser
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
