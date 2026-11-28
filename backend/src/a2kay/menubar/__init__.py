"""The macOS menu-bar shell for the owner-daemon supervisor (desktop-only extra).

`state_view` is the pure, rumps-free state↔UI mapping (unit-tested). `app` is the
thin rumps `App` face over it and is imported only when the desktop extra is present
— nothing in the serve spine reaches into this package.
"""
