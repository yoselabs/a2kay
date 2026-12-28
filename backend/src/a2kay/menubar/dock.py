from __future__ import annotations

import importlib


def hide_dock_icon() -> None:
    try:
        appkit = importlib.import_module("AppKit")
    except ImportError:
        return
    appkit.NSApplication.sharedApplication().setActivationPolicy_(appkit.NSApplicationActivationPolicyAccessory)
