@owner @net @spec:serve-single-owner @spec:optimistic-concurrency @spec:audit-log
Feature: Two sessions share one server
  Two clients talk to the one running server. Each call is attributed to its own
  session, a write based on a stale read is refused, and the owner's CLI runs through the server.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the vault is served over HTTP from this process
    And the agent connects as client "harbor-desk" through "http"
    And someone else connects as client "dock-desk" through "http"
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: Both sessions write through one server, each under its own name
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent reads "project/7"
    Then the section text contains "Move the harbor."
    When the owner runs "a2kay admin audit_log --verb entity.update"
    Then the output contains "mcp:dock-desk"
    When the owner runs "a2kay admin audit_log --verb entity.create"
    Then the output contains "mcp:harbor-desk"

  @bug:a2kay-p0h0.21
  Scenario: An update based on a stale read is refused with the current entity
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "title": "Harbor relocation"}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"

  @bug:a2kay-p0h0.21
  Scenario: A delete based on a stale read is refused the same way
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "delete" with:
      """
      {"ref": "project/7", "version": "$version_read"}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"

  Scenario: The owner's CLI reads and writes through the server
    When the owner runs "a2kay entity read --ref project/7"
    Then the exit code is "0"
    And the output contains "Harbor migration"
    When the owner runs "a2kay entity create --type project --id 9 --title 'Pier survey' --body 'The pier survey.'"
    Then the exit code is "0"
    When the owner runs "a2kay entity read --ref project/9"
    Then the output contains "Pier survey"
    When the owner runs "a2kay admin audit_log --verb entity.create"
    Then the output field "0.principal" is "cli"
