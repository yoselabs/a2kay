@owner @spec:vault-sync @spec:vault-layout @bug:a2kay-sk1e
Feature: Fast-forward an older vault at start
  A vault whose recorded format is older than this a2kay's is brought up to its upstream before
  the format guard refuses it, when the upstream is already in this a2kay's format (another machine
  migrated it). The server fetches and fast-forwards, never merges, never pushes, never migrates.
  A vault that cannot be fast-forwarded is refused as before, and nothing is written.

  Background:
    Given a vault with no jobs

  Scenario: An older vault whose upstream is at this format is fast-forwarded and served
    Given the vault is at format 13 and its upstream is at format 15
    When the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"
    When the owner runs "git rev-list --merges --count HEAD"
    Then the output contains "0"
    When the owner runs "git log --format=%s"
    Then the output contains "the vault at format 15"
    And the output does not contain "migrate"

  Scenario: A diverged vault is refused and nothing is written
    Given the vault is at format 13 and its upstream is at format 15
    And the vault has a commit its upstream lacks
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the vault's files and commit are as they were noted
    And the vault file ".a2kay/vault-format.yml" contains "format: 13"

  Scenario: An unreachable upstream leaves the vault refused and untouched
    Given the vault is at format 13 and its upstream is at format 15
    And the vault's upstream is unreachable
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the vault's files and commit are as they were noted
    And the vault file ".a2kay/vault-format.yml" contains "format: 13"
