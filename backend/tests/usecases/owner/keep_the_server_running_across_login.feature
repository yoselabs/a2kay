@owner @subprocess @spec:owner-login-item @spec:owner-daemon-supervisor
Feature: Keep the server running across login and reboot
  The owner installs a login item so launchd starts the menu-bar supervisor at login and
  keeps it alive. launchd is a fake `launchctl` on the path.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"

  Scenario: Install writes a kept-alive login item, loads it, and uninstall removes it
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault ."
    Then the exit code is "0"
    And the output contains "login item installed and loaded"
    And the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "RunAtLoad"
    And the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "KeepAlive"
    And the fake "launchctl" log contains "bootstrap"
    When the owner runs "a2kay owner-login-item status"
    Then the output contains "installed=True loaded=True"
    When the owner runs "a2kay owner-login-item uninstall"
    Then the output contains "login item removed"
    And the fake "launchctl" log contains "bootout"
    When the owner runs "a2kay owner-login-item status"
    Then the output contains "installed=False"

  @bug:a2kay-2bf
  Scenario: A bootstrap launchd refuses is reported as a failure and leaves no login item
    Given a fake "launchctl" on the path that exits 5
    When the owner runs "a2kay owner-login-item install --vault ."
    Then the exit code is "1"
    And the output contains "launchctl bootstrap refused dev.a2kay.menubar"
    When the owner runs "a2kay owner-login-item status"
    Then the output contains "installed=False"

  Scenario: The inbox folder is passed to the login item
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault . --inbox ~/Drop/Inbox"
    Then the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "A2KAY_INBOX_DIR"
    And the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "Drop/Inbox"

  @bug:a2kay-esqi.7
  Scenario: Reinstall preserves the explicitly chosen merge setting
    Given a fake "launchctl" on the path that exits 0
    And the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    When the owner runs "a2kay owner-login-item install --vault ."
    Then the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "A2KAY_SYNC_MERGE"
    When the owner runs "a2kay owner-login-item install --vault ."
    Then the exit code is "0"
    And the fake "launchctl" log contains "bootout"

  Scenario: The login item's PATH reaches the client program
    Given a fake "launchctl" on the path that exits 0
    And a fake "claude" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault ."
    Then the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "$BIN"

  Scenario: Uninstall with nothing installed is a clean no-op
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item uninstall"
    Then the exit code is "0"
    And the output contains "no login item to remove"

  Scenario: A second instance gets a login item of its own
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault . --instance harbor"
    Then the home file "Library/LaunchAgents/dev.a2kay.menubar.harbor.plist" contains "dev.a2kay.menubar.harbor"

  @bug:a2kay-xssx
  Scenario: Stop pauses the supervised server and start resumes it
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault ."
    And the owner runs "a2kay owner-login-item stop"
    Then the exit code is "0"
    And the output contains "login item stopped"
    And the fake "launchctl" log contains "bootout"
    And the home file "Library/LaunchAgents/dev.a2kay.menubar.plist" contains "KeepAlive"
    When the owner runs "a2kay owner-login-item start"
    Then the exit code is "0"
    And the output contains "login item started"

  @bug:a2kay-xssx
  Scenario: Stop and start with no login item installed say so and fail
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item stop"
    Then the exit code is "1"
    And the output contains "no login item dev.a2kay.menubar installed"
    When the owner runs "a2kay owner-login-item start"
    Then the exit code is "1"
    And the output contains "no login item dev.a2kay.menubar installed"

  Scenario: The owner asks which vault the login item serves
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay owner-login-item install --vault /srv/harbor-vault"
    And the owner runs "a2kay owner-login-item vault"
    Then the exit code is "0"
    And the output contains "/srv/harbor-vault"
