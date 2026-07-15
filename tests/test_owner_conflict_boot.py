"""serve boot refuses cleanly on an owner conflict (serve-owner-conflict-error).

The entrypoint must translate an OwnerConflictError from ``build_app`` into a clear
stderr message and a non-zero exit — not an unhandled traceback and not an opaque
`-32000`. Unrelated startup failures keep their real error.
"""

from __future__ import annotations

import pytest

import a2kay.__main__ as entry
from a2kay.core.typed_errors import OwnerConflictError


def test_main_refuses_on_owner_conflict(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def _raise() -> None:
        raise OwnerConflictError(
            "a2kay is already serving vault /v in another session.",
            details={"reason": "owner_conflict", "vault": "/v"},
        )

    monkeypatch.setattr(entry, "build_app", _raise)
    ran = False

    def _run(_app: object) -> None:
        nonlocal ran
        ran = True

    monkeypatch.setattr(entry.a2kit, "run", _run)

    with pytest.raises(SystemExit) as ei:
        entry.main()

    assert ei.value.code == 1
    assert ran is False  # the server never started
    err = capsys.readouterr().err
    assert "already serving" in err
    assert "another session" in err


def test_main_does_not_swallow_unrelated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-conflict startup failure keeps its real error, not a clean exit."""

    def _raise() -> None:
        raise RuntimeError("some unrelated boot failure")

    monkeypatch.setattr(entry, "build_app", _raise)
    monkeypatch.setattr(entry.a2kit, "run", lambda _app: None)

    with pytest.raises(RuntimeError, match="unrelated boot failure"):
        entry.main()
