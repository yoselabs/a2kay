## MODIFIED Requirements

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

## ADDED Requirements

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
