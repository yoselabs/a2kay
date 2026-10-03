## Why

The adopt-inbox job copies files from a drop folder into the vault, but only when the server's
environment carries `A2KAY_INBOX_DIR`. The server is started by the login item, whose plist sets
only `A2KAY_VAULT` and `PATH`, so the inbox can never be switched on without hand-editing the
plist, which the next install overwrites.

## What Changes

- The login item's `PATH` also adds the folder holding `claude`: launchd's `PATH` hid
  `~/.local/bin`, so profile-regen and intro-regen failed with `NoProviderError` on every run.

- `a2kay owner-login-item install --inbox <folder>` writes `A2KAY_INBOX_DIR` into the plist;
  without `--inbox` the plist carries none and the inbox stays off, as today.
- The menu bar's "Start at login" keeps the inbox folder the server already runs with.

## Capabilities

### New Capabilities

### Modified Capabilities
- `owner-login-item`: the install verb takes an optional inbox folder; `PATH` adds `claude`'s folder.

## Impact

- `owner/login_item.py`, the `owner-login-item` CLI verb, the menu bar's "Start at login".
