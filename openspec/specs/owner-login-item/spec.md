# owner-login-item Specification

## Purpose
A login item keeps the supervisor running across login and reboot, so the always-on server is genuinely always on rather than surviving only until the next restart. It is installed and removed by a first-party CLI verb, not by hand-editing system configuration.

## Requirements

### Requirement: A login item keeps the supervisor running across login and reboot

a2kay SHALL be able to install a per-user macOS LaunchAgent that starts the menu-bar
supervisor at login and relaunches it if it dies. The rendered
`~/Library/LaunchAgents/<label>.plist` SHALL run the menu-bar entry point with the absolute
path of the Python interpreter a2kay is installed in (`<python> -m a2kay.menubar.app`), so a
`uv tool install` and a checkout's venv both work and nothing else must be on `PATH` to start
it. It SHALL enable `RunAtLoad` and `KeepAlive`, carry the target vault in
`EnvironmentVariables` (`A2KAY_VAULT`), and carry a `PATH` that puts the folders holding
`git`, `git-lfs` and `claude`, as found when the login item is installed, in front of launchd's
default `/usr/bin:/bin:/usr/sbin:/sbin` (launchd's own `PATH` hides Homebrew's `git-lfs`, and
the server then refuses binary attachments; it hides `~/.local/bin/claude`, and the LLM jobs
then fail with `NoProviderError`). The vault SHALL be the `WorkingDirectory`, and
the child's stdout/stderr SHALL be redirected to a log under the instance's config root. The
label SHALL be unique per instance so multiple instances can each have a login item.

#### Scenario: Rendered plist starts and keeps the supervisor alive

- **WHEN** the login-item plist is rendered for an instance whose vault is known
- **THEN** it declares `RunAtLoad=true` and `KeepAlive=true`, its `ProgramArguments` are an
  absolute interpreter path followed by `-m a2kay.menubar.app`, and `EnvironmentVariables`
  carries `A2KAY_VAULT` for that vault
- **AND** the two layers compose: launchd keeps the *supervisor* alive while the
  supervisor keeps the *serve child* alive

#### Scenario: The login item finds git-lfs where the installing shell found it

- **GIVEN** `git-lfs` is in a folder outside launchd's default `PATH` (Homebrew's `/opt/homebrew/bin`)
- **WHEN** the login item is installed
- **THEN** the plist's `PATH` starts with that folder and ends with `/usr/bin:/bin:/usr/sbin:/sbin`

#### Scenario: Without git-lfs installed the PATH is launchd's default

- **GIVEN** neither `git` nor `git-lfs` is found outside launchd's default folders
- **WHEN** the login item is installed
- **THEN** the plist's `PATH` is `/usr/bin:/bin:/usr/sbin:/sbin`

#### Scenario: The login item finds the claude command

- **GIVEN** `claude` is in `~/.local/bin`
- **WHEN** the login item is installed
- **THEN** the plist's `PATH` includes `~/.local/bin` before launchd's default

### Requirement: The login item is installed and removed by a first-party CLI verb

a2kay SHALL expose a GUI-free CLI verb (`a2kay owner-login-item
install|uninstall|status`) that writes/loads, removes/unloads, and reports the login
item via `launchctl`, so a headless environment can manage autostart without the
desktop shell. The install/uninstall/status logic SHALL be testable against an
injected LaunchAgents directory and an injected `launchctl` runner, never mutating
the real user launchd during tests. This module SHALL remain core (importable without
`rumps`); it shells out to the menu-bar entry point as a subprocess string rather
than importing `a2kay.menubar`, preserving the "desktop shell stays optional"
boundary.

#### Scenario: Install then uninstall round-trips without touching real launchd

- **GIVEN** an injected LaunchAgents directory and a fake `launchctl` runner
- **WHEN** `install` runs, then `status`, then `uninstall`
- **THEN** `install` writes the plist and loads it, `status` reports it present and
  loaded, and `uninstall` unloads and removes it — all against the injected
  directory/runner, with the real `~/Library/LaunchAgents` untouched

#### Scenario: The login-item module imports without the desktop extra

- **GIVEN** a plain install of a2kay without the `desktop` extra
- **WHEN** `a2kay owner-login-item status` is run
- **THEN** it runs with no `rumps`/PyObjC import (the module references the menu-bar
  app only as a subprocess command string)

### Requirement: The login item can carry the inbox folder

`a2kay owner-login-item install` SHALL accept `--inbox <folder>` and write it to the plist's
`EnvironmentVariables` as `A2KAY_INBOX_DIR`, as an absolute path, so the server started at
login runs the adopt-inbox sweep on that folder. Without `--inbox` the plist SHALL carry no
`A2KAY_INBOX_DIR`. The menu bar's "Start at login" SHALL pass the inbox folder of the process
it runs in, so turning start-at-login off and on keeps it.

#### Scenario: Install with an inbox folder

- **WHEN** the login item is installed with an inbox folder
- **THEN** the plist's `EnvironmentVariables` carry `A2KAY_INBOX_DIR` set to that folder's absolute path

#### Scenario: Install without an inbox folder

- **WHEN** the login item is installed without an inbox folder
- **THEN** the plist's `EnvironmentVariables` carry no `A2KAY_INBOX_DIR`
