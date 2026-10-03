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
