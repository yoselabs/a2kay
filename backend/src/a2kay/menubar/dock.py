"""Keep the menu-bar app out of the Dock and the app switcher.

macOS treats a bare ``python -m a2kay.menubar.app`` as a regular app and shows a Python tile in the
Dock; clicking Quit on that tile also quit the status item. The accessory policy keeps only the status item.
"""

from __future__ import annotations

import importlib


def hide_dock_icon() -> None:
    """Set the accessory activation policy; a no-op where AppKit is absent (tests, a headless host)."""
    try:
        appkit = importlib.import_module("AppKit")  # by name: the optional desktop extra, not a static import
    except ImportError:
        return
    appkit.NSApplication.sharedApplication().setActivationPolicy_(appkit.NSApplicationActivationPolicyAccessory)
