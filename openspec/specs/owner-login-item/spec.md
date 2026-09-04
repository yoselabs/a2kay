# owner-login-item Specification

## Purpose
A login item keeps the supervisor running across login and reboot, so the always-on server is genuinely always on rather than surviving only until the next restart. It is installed and removed by a first-party CLI verb, not by hand-editing system configuration.

## Requirements
### Requirement: A login item keeps the supervisor running across login and reboot

a2kay SHALL be able to install a per-user macOS LaunchAgent that starts the menu-bar
supervisor at login and relaunches it if it dies. The rendered
`~/Library/LaunchAgents/<label>.plist` SHALL launch the same command the `.app`
launcher runs (`uv run --project <checkout> --extra desktop python -m
a2kay.menubar.app`) with `RunAtLoad` and `KeepAlive` enabled, an absolute `uv` path
(launchd runs with a minimal `PATH`), the target vault carried in
`EnvironmentVariables` (`A2KAY_VAULT`), the checkout as `WorkingDirectory`, and the
child's stdout/stderr redirected to a log under the instance's config root. The label
SHALL be unique per instance so multiple instances can each have a login item.

#### Scenario: Rendered plist starts and keeps the supervisor alive

- **WHEN** the login-item plist is rendered for an instance whose vault is known
- **THEN** it declares `RunAtLoad=true` and `KeepAlive=true`, its `ProgramArguments`
  invoke the menu-bar entry point under `uv` with an absolute interpreter/uv path,
  and `EnvironmentVariables` carries `A2KAY_VAULT` for that vault
- **AND** the two layers compose: launchd keeps the *supervisor* alive while the
  supervisor keeps the *serve child* alive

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

