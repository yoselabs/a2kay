## 1. Tests first

- [x] 1.1 Plist runs `<python> -m a2kay.menubar.app` with an absolute interpreter, vault as working directory
- [x] 1.2 `PATH` puts the git / git-lfs folders before launchd's default; default alone when none found
- [x] 1.3 Round trip install → status → uninstall without `uv`

## 2. Implementation

- [x] 2.1 `login_item`: `program_arguments(python)`, `launch_path(which)`, `install(python=…)`; drop `uv`/`project`
- [x] 2.2 CLI verb and menu bar callers follow; `--uv` removed
- [x] 2.3 `make check` green

## 3. Owner machine

- [ ] 3.1 `uv tool install --editable "<checkout>[desktop]"`, reinstall the login item from it, restart; `lfs_missing` gone
