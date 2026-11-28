@agent @spec:optimistic-concurrency @spec:self-correcting-errors @spec:entity-crud
Feature: Fix a stale write
  An agent whose write lost a race with another session gets the entity as it is now, and
  re-applies its change on top instead of overwriting the other session's work.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """

  Scenario: A stale update is refused with the current entity and succeeds when re-applied onto it
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "fields": {"horizon": "ongoing"}}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$refusal_version", "fields": {"horizon": "ongoing"}}
      """
    Then the entity "project/7" field "title" is "Harbor move"
    And the entity "project/7" matches:
      """
      {"fields": {"horizon": "ongoing"}}
      """

  @bug:a2kay-ba8o.25
  Scenario: A stale update never returns the body, only its digest and what to re-read
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "fields": {"horizon": "ongoing"}}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"
    And the refusal carries the current digest but not the body

  @bug:a2kay-trxm
  Scenario Outline: A stale update is a version conflict whatever else it would be refused for
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "fields": <fields>}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"

    Examples:
      | fields                     |
      | {"horizon": "someday"}     |
      | {"budget": 5}              |
      | {"part_of": "project/99"}  |
      | {"tags": ["harbor"]}       |

  Scenario: A forced write overwrites the other session's change knowingly
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "title": "Harbor rollout", "force": true}
      """
    Then the entity "project/7" field "title" is "Harbor rollout"

  @bug:a2kay-p0h0.21
  Scenario: A stale delete is refused like a stale update, with the current entity
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent calls "delete" with:
      """
      {"ref": "project/7", "version": "$version_read"}
      """
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"
    And the refusal carries the current digest but not the body
    And the entity "project/7" field "title" is "Harbor move"

  @bug:a2kay-p0h0.83
  Scenario: A move by another session makes the version the agent read stale
    Given an option "Use tide gauges" with:
      """
      {"id": "9", "parent": "project/7"}
      """
    And the agent has read "option/9"
    And someone else calls "update" with:
      """
      {"ref": "option/9", "parent": "project/14"}
      """
    When the agent calls "update" with:
      """
      {"ref": "option/9", "version": "$version_read", "title": "Use buoys"}
      """
    Then the call is refused with "version_conflict"
    And the entity "option/9" field "title" is "Use tide gauges"
