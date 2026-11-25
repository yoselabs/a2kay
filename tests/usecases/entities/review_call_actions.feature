@agent @spec:task-kind @spec:optimistic-concurrency
Feature: Review a call's action items into commitments
  The owner confirms an item through chat before the agent files it. A transcript is evidence,
  never permission to create a commitment. The source survives task edits and repeated review.

  Background:
    Given a fresh vault served over MCP
    And a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "trust": "low"}, "body": "## Summary\nHarbor planning.\n\n## Action items\n- [ ] (me) Send the tide report\n"}
      """
    And the agent has read "conversation/2026-10-06_10-00-00Z"

  Scenario: Confirming an item creates one task with its original evidence and trust
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the result matches:
      """
      {"decision": "confirmed", "task": {"ref": "task/1"}}
      """
    And the entity "task/1" matches:
      """
      {"title": "Send the tide report", "fields": {"owed_by": "me", "status": "open", "trust": "low", "derived_from": [{"ref": "conversation/2026-10-06_10-00-00Z"}], "excerpts": [{"record": {"ref": "conversation/2026-10-06_10-00-00Z"}, "at": "L5", "quote": "- [ ] (me) Send the tide report"}]}}
      """
    And the entity "task/1" field "fields.source_action" is not set
    And the entity "task/1" field "fields.sources" is not set

  Scenario: Repeating confirmation after editing the task returns that task
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "task/1", "title": "Send the final report", "fields": {"status": "doing"}}
      """
    And the server stops
    And the server starts
    And the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the result matches:
      """
      {"decision": "confirmed", "changed": false, "task": {"ref": "task/1"}}
      """
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "items" has 1 item

  Scenario: A stale review creates no task
    Given someone else retitles "conversation/2026-10-06_10-00-00Z" to "Harbor planning"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the call is refused with "version_conflict"
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "total" is "0"

  Scenario Outline: A decision without a task survives unrelated edits and restart
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "<decision>"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nAn amended summary.\n\n## Action items\n- [ ] (me) Send the tide report\n"}
      """
    And the server stops
    And the server starts
    Then the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"actions_reviewed": {"4c6ba9044bef": "<decision>"}}}
      """
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"conversation": "conversation/2026-10-06_10-00-00Z", "status": "@live"}}
      """
    Then the result field "total" is "0"
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "total" is "0"

    Examples:
      | decision  |
      | dismissed |
      | not_mine  |
      | done      |

  Scenario: Removing the source line preserves the task and marks the source as gone
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nHarbor planning.\n\n## Action items\n_(none)_\n"}
      """
    Then the entity "task/1" matches:
      """
      {"source_line_gone": true, "fields": {"status": "open", "excerpts": [{"quote": "- [ ] (me) Send the tide report"}]}}
      """

  Scenario Outline: Review-only fields cannot be forged through ordinary writes
    When the agent calls "<tool>" with:
      """
      <args>
      """
    Then the call is refused with "invalid_argument"

    Examples:
      | tool   | args                                                                                                                           |
      | create | {"type": "task", "title": "Forged commitment", "body": "An invented promise.", "fields": {"source_action": {}}}                  |
      | update | {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"actions_reviewed": {"4c6ba9044bef": "confirmed"}}}                       |

  Scenario Outline: Retrying an interrupted confirmation recovers its task
    Given the next action review fails at "<stage>"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the call is refused with "internal_error"
    When the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the result matches:
      """
      {"decision": "confirmed", "task": {"ref": "task/1"}}
      """
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "items" has 1 item

    Examples:
      | stage           |
      | task index      |
      | review decision |

  Scenario: Waiting creates a sourced task without completing it
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "waiting"}}
      """
    Then the entity "task/1" matches:
      """
      {"fields": {"status": "open", "waiting_on": "me", "excerpts": [{"at": "L5"}]}}
      """

  Scenario: An agent cannot remove the low-trust mark from a confirmed task
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "task/1", "fields": {"trust": null}}
      """
    Then the call is refused with "trust_raise"

  Scenario Outline: Concurrent reviewers recover the same sourced task
    When two reviewers submit this action decision concurrently:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "<decision>"}}
      """
    Then the result matches:
      """
      {"tasks": ["task/1", "task/1"]}
      """
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "items" has 1 item

    Examples:
      | decision  |
      | confirmed |
      | waiting   |

  Scenario: A quoted example in a code fence is not an action candidate
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nA formatting example.\n\n## Action items\n```text\n- [ ] (me) Send the tide report\n```\n"}
      """
    And the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the call is refused with "invalid_argument"
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "total" is "0"

  Scenario Outline: Relabeling an item keeps its review and never completes its task
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nHarbor planning.\n\n## Action items\n<line>\n"}
      """
    Then the entity "task/1" matches:
      """
      {"source_line_gone": false, "fields": {"status": "open", "excerpts": [{"quote": "- [ ] (me) Send the tide report"}]}}
      """
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"status": "@live"}}
      """
    Then the result field "total" is "0"

    Examples:
      | line                                                       |
      | - [x] (me) Send the tide report                             |
      | - [ ] (others) Send the tide report 📅 2026-10-10             |
      | - [ ] (me) send the TIDE report.                            |

  Scenario: A task retains its source sensitivity
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"sensitivity": "private"}}
      """
    And the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the vault file "Tasks/0001-send-the-tide-report.md" contains "sensitivity: private"
