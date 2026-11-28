# owner_install: how the owner's a2kay gets onto the Mac

One flow, three entry points, all at the versions `backend/uv.lock` pins (a bare `uv tool install` resolves afresh and ignores the lock: a2kay-spf5).

| entry | what it does | when |
|---|---|---|
| `owner_install.py install` (`just install-owner`) | `uv export` the lock's pins, then `uv tool install --editable ./backend[desktop]` on the interpreter in `backend/.python-version`, pins as constraints | after each `git pull`; first install |
| `update.sh` | the whole Mac update: refuse unless on a clean `main` with no local commits, fast-forward to `origin/main`, run `install`, restart the login item (`launchctl kickstart`), wait for the server, then check the running build is this checkout's commit, its environment matches `uv.lock` and the vault format is the one this a2kay reads (ADR 0051 item 6) | the owner's routine update (macOS only) |
| `owner_install.py verify` (`just archive-verify`) | `git archive` HEAD, reinstall it from the lock into a disposable venv, compare with `a2kay.core.lock_drift` (what `a2kay doctor` uses) | release lane; never touches the owner's tool, vault or config |
| `owner_install.py vault` | print the owner's vault: `$A2KAY_VAULT`, else `A2KAY_VAULT` from the login item's launchd plist; exit 1 naming what is missing. `update.sh` passes it to every `a2kay status`, since a bare `status` reads the current folder (the repo) |

`update.sh` is the only part that touches git, launchd and the running server; `install` is the only part that touches the uv tool; `verify` touches neither. `install` and `verify` share one command builder (`export_pins`).
