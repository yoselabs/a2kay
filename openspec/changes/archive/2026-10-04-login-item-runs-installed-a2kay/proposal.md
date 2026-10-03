## Why

The login item starts the menu bar with `uv run --project <checkout>`, so a2kay runs only from a
repo checkout, and launchd's minimal `PATH` (`/usr/bin:/bin:/usr/sbin:/sbin`) hides Homebrew's
`git-lfs` from the server. On the owner's Mac the server reports `lfs_missing` although
`git-lfs` is installed, and the menu-bar icon shows the alert. A user who installs a2kay with
`uv tool install` has no checkout at all.

## What Changes

- The login item runs the menu bar with the Python interpreter a2kay is installed in
  (`<python> -m a2kay.menubar.app`): a `uv tool install` (editable or not) or a checkout's venv
  both work, and `uv` is no longer needed at login.
- The login item's `EnvironmentVariables` carry a `PATH` that adds the folders holding `git`
  and `git-lfs` (found when the login item is installed) in front of launchd's default.
- The working directory is the vault, not the checkout.
- `a2kay owner-login-item install` drops `--uv`.

## Capabilities

### New Capabilities

### Modified Capabilities
- `owner-login-item`: the command the plist runs, its `PATH`, its working directory.

## Impact

- `owner/login_item.py`, the `owner-login-item` CLI verb, the menu bar's "Start at login".
- `packaging/macos/build_app.sh` is unchanged; it no longer has to match the login item.
