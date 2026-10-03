## MODIFIED Requirements

### Requirement: A login item keeps the supervisor running across login and reboot

a2kay SHALL be able to install a per-user macOS LaunchAgent that starts the menu-bar
supervisor at login and relaunches it if it dies. The rendered
`~/Library/LaunchAgents/<label>.plist` SHALL run the menu-bar entry point with the absolute
path of the Python interpreter a2kay is installed in (`<python> -m a2kay.menubar.app`), so a
`uv tool install` and a checkout's venv both work and nothing else must be on `PATH` to start
it. It SHALL enable `RunAtLoad` and `KeepAlive`, carry the target vault in
`EnvironmentVariables` (`A2KAY_VAULT`), and carry a `PATH` that puts the folders holding
`git` and `git-lfs`, as found when the login item is installed, in front of launchd's
default `/usr/bin:/bin:/usr/sbin:/sbin` (launchd's own `PATH` hides Homebrew's `git-lfs`, and
the server then refuses binary attachments). The vault SHALL be the `WorkingDirectory`, and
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
