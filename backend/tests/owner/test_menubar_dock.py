from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING

from a2kay.menubar.dock import hide_dock_icon

if TYPE_CHECKING:
    import pytest


def test_hiding_the_dock_icon_sets_the_accessory_activation_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    class _App:
        def setActivationPolicy_(self, policy: int) -> bool:  # noqa: N802
            seen.append(policy)
            return True

    appkit = ModuleType("AppKit")
    app = _App()
    appkit.NSApplication = SimpleNamespace(sharedApplication=lambda: app)  # type: ignore[attr-defined]
    appkit.NSApplicationActivationPolicyAccessory = 1  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "AppKit", appkit)

    hide_dock_icon()

    assert seen == [1]


def test_hiding_the_dock_icon_is_a_no_op_without_appkit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "AppKit", None)
    hide_dock_icon()
