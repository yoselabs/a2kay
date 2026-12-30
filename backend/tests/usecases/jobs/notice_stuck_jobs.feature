@agent @spec:job-scheduler @bug:a2kay-1xkr @bundled_jobs
Feature: Notice work that jobs have left waiting
  The owner and agents see one live warning per problem, without an ask or a vault write.

  Background:
    Given a fresh vault served over MCP
    And only the bundled jobs "write-call-minutes, read-the-call" run
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor planning", "body": "Fictional harbor planning notes.", "fields": {"medium": "call", "started_at": "2026-12-29T10:00:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-12-29_10-00-00Z"

  @bug:a2kay-seox @owner
  Scenario: A silent peer warns through the shared surfaces and clears after a heartbeat
    Given a menu bar watching job warnings
    When peer "island" last reported "37h" ago and status fetching is "available"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings.0.code" is "peer:island:silent"
    And the result field "warnings.0.message" contains "island has been silent since"
    And the result field "warnings.0.fix" contains "git push origin --delete refs/a2kay/status/island"
    And the result field "notices" contains "tell the owner"
    When someone else calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "notices" contains "island has been silent since"
    When the owner runs "a2kay doctor"
    Then the output contains "island has been silent since"
    When the menu bar checks job warnings
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "1"
    And the menu bar field "warning_lines" contains "island has been silent since"
    When the menu bar restarts its warning watcher
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "1"
    When peer "island" last reported "0h" ago and status fetching is "available"
    And the menu bar checks job warnings
    Then the menu bar field "warning_lines" does not contain "silent"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" is not set
    When the owner runs "a2kay doctor"
    Then the output does not contain "has been silent"

  @bug:a2kay-seox
  Scenario Outline: Overnight sleep and local outages do not blame a peer
    When peer "island" last reported "<age>" ago and status fetching is "<fetch>"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" is not set
    When the owner runs "a2kay doctor"
    Then the output does not contain "has been silent"

    Examples:
      | age | fetch       |
      | 12h | available   |
      | 48h | unavailable |

  @owner
  Scenario: The menu bar announces a problem once across restarts and again after recovery
    Given the scheduled model providers are ready
    And a menu bar watching job warnings
    When the clock moves on "3h"
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "2"
    And the menu bar field "warning_lines" contains "write-call-minutes"
    When the clock moves on "1h"
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "2"
    When the menu bar restarts its warning watcher
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "2"
    When the menu bar restarts its warning watcher
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "2"
    When someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "fields": {"minutes": null}}
      """
    And the clock moves on "31s"
    And the menu bar checks job warnings
    Then the menu bar field "warning_lines" does not contain "write-call-minutes"
    When someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "fields": {"minutes": "pending"}}
      """
    And the clock moves on "31s"
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "3"

  @owner
  Scenario: The menu bar stays quiet until work needs attention
    Given the scheduled model providers are ready
    And a menu bar watching job warnings
    When the menu bar checks job warnings
    Then the menu bar field "notification_count" is "0"
    When the clock moves on "3h"
    And the menu bar checks job warnings
    Then the menu bar field "notification_count" is "2"

  Scenario: A local refusal waits for a peer before warning once in each session
    Given the scheduled model providers are ready
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "notices" does not contain "Warning:"
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {"view": "overview"}
      """
    Then the result field "notices" contains "Warning:"
    And the result field "notices" contains "tell the owner"
    And the result field "warnings.0.subject" is "read-the-call"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings.1.subject" is "write-call-minutes"
    And the result field "notices" does not contain "Warning:"
    When someone else calls "intro" with:
      """
      {}
      """
    Then the result field "notices" contains "Warning:"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "total" is "0"

  Scenario: A peer writing the minutes clears the local refusal without a warning
    When the clock moves on "1h"
    And someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "fields": {"minutes": null}}
      """
    And the clock moves on "2h"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" does not contain "write-call-minutes"
    And the result field "notices" does not contain "write-call-minutes"

  Scenario: A refusal clears after another server writes the minutes
    Given the scheduled model providers are ready
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings" contains "write-call-minutes"
    When someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "fields": {"minutes": null}}
      """
    And the clock moves on "31s"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" does not contain "write-call-minutes"

  Scenario Outline: Repeated failures warn after the third attempt
    Given the scheduled model providers are ready
    And the job "write-call-minutes" has failed <count> consecutive times
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" <comparison> "consecutive failures"
    When the owner runs "a2kay doctor"
    Then the output <comparison> "consecutive failures"

    Examples:
      | count | comparison       |
      | 2     | does not contain |
      | 3     | contains         |

  @bug:a2kay-gk1x
  Scenario: Partial successes do not backdate a later network outage
    Given the scheduled model providers are ready
    And the job "write-call-minutes" has run history:
      """
      [{"at": "2026-12-30T09:35:00Z", "status": "success", "result": {"failed": 1}},
       {"at": "2026-12-30T10:36:00Z", "status": "success", "result": {"failed": 2}},
       {"at": "2026-12-30T11:37:59Z", "status": "failed", "result": {"network_outage": true}}]
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" does not contain "since 2026-12-30T09:35:00"
    When the owner runs "a2kay doctor"
    Then the output does not contain "since 2026-12-30T09:35:00"

  @bug:a2kay-gk1x
  Scenario: A clean success ends the previous failure streak
    Given the scheduled model providers are ready
    And the job "write-call-minutes" has run history:
      """
      [{"at": "2026-12-30T09:35:00Z", "status": "failed"},
       {"at": "2026-12-30T10:36:00Z", "status": "success", "result": {"failed": 0}},
       {"at": "2026-12-30T11:37:59Z", "status": "failed"}]
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" does not contain "consecutive failures"

  Scenario: Work still waiting with a ready provider is overdue after a day
    Given the scheduled model providers are ready
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
          write-call-minutes: 10
      """
    When the clock moves on "25h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings.0.code" is "overdue"
    And the result field "warnings.1.code" is "overdue"
    When the owner runs "a2kay doctor"
    Then the output contains "no server has completed it"

  Scenario: A provider refusal becomes visible with a positive daily limit
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
          write-call-minutes: 10
      """
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings" is not set
    When the clock moves on "22h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings.0.code" is "provider_refused"
    And the result field "warnings.1.code" is "provider_refused"
    And the result field "warnings.0.reason" contains "no server has completed it in a day"
    And the result field "warnings.0.reason" contains "this server cannot run it"
    When the owner runs "a2kay doctor"
    Then the output contains "server that runs model jobs"
    And the output contains "daily limit and login"
    And the output contains "or set up"

  Scenario Outline: Only a splitting question holds its job's work for that call
    Given the scheduled model providers are ready
    When the agent calls "create" with:
      """
      {"type": "ask", "title": "Fictional call question", "body": "Please clarify this call.", "fields": {"asked_by": "<asked_by>", "options": ["<first>", "<second>"], "about": ["conversation/2026-12-29_10-00-00Z"], "payload": {"key": "conversation/2026-12-29_10-00-00Z@00:00:04"}}}
      """
    And the clock moves on "25h"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" <comparison> "<held_job>"
    And the result field "warnings" contains "<other_job>"
    When the owner runs "a2kay doctor"
    Then the output <comparison> "<held_job> has waited"
    And the output contains "<other_job> has waited"

    Examples:
      | asked_by                | held_job           | other_job          | first    | second    | comparison       |
      | write-call-minutes:split | write-call-minutes | read-the-call      | one_call | split     | does not contain |
      | read-the-call:match      | read-the-call      | write-call-minutes | same     | different | contains         |

  Scenario Outline: A zero or invalid daily limit explains how to restore waiting work
    Given the scheduled model providers are ready
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: <limit>
          write-call-minutes: <limit>
      """
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings.0.code" is "budget_refused"
    And the result field "warnings.1.code" is "budget_refused"
    And the result field "warnings.0.fix" contains "llm.daily_attempt_limits.read-the-call"
    And the result field "warnings.1.fix" contains "llm.daily_attempt_limits.write-call-minutes"

    Examples:
      | limit    |
      | 0        |
      | -1       |
      | true     |
      | nonsense |

  Scenario: A ready server does not warn until waiting work is overdue
    Given the scheduled model providers are ready
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
          write-call-minutes: 10
      """
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" does not contain "Warning:"
    And the result field "warnings" is not set

  @bug:a2kay-8mnq
  Scenario Outline: Stopped sync is immediately actionable and clears on recovery
    Given sync reports "<state>"
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings.0.subject" is "sync"
    And the result field "warnings.0.message" does not contain "Projects/harbor/README.md"
    And the result field "warnings.0.message" contains "1 file"
    And the result field "warnings.0.message" contains "2 changes waiting to sync"
    And the result field "warnings.0.message" contains "since"
    And the result field "warnings.0.fix" contains "a2kay sync"
    And the result field "notices" contains "STOP"
    And the result field "notices" contains "2 changes waiting to sync"
    And the result field "notices" does not contain "Warning:"
    When the owner runs "a2kay doctor"
    Then the output contains "2 changes waiting to sync"
    Given sync reports "ok"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" is not set
    And the result field "notices" does not contain "STOP"

    Examples:
      | state    |
      | conflict |
      | auth     |
      | blocked  |
      | degraded |

  Scenario: A new refusal reason is announced once to an existing session
    Given the scheduled model providers are ready
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" contains "Warning:"
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
          write-call-minutes: 10
      """
    When the clock moves on "22h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings.0.code" is "overdue"
    And the result field "notices" contains "Warning:"
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" does not contain "Warning:"

  Scenario: New waiting work is announced even when the session missed the old work clearing
    Given the scheduled model providers are ready
    When the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" contains "write-call-minutes"
    When someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "fields": {"minutes": null}}
      """
    And the clock moves on "1h"
    And someone else calls "create" with:
      """
      {"type": "conversation", "title": "Fictional pier review", "body": "Pier review notes.", "fields": {"medium": "call", "started_at": "2026-12-29T11:00:00Z", "minutes": "pending"}}
      """
    And the clock moves on "3h"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" contains "Warning:"
    And the result field "notices" contains "write-call-minutes"
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "notices" does not contain "Warning:"

  Scenario: A job without a call workload reports its failure streak and clears after a good run
    Given the owner puts the file ".a2kay/jobs/match.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "match-evidence"}
      def run(ctx):
          return {}
      """
    And the job "match-evidence" has failed 3 consecutive times
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings" contains "match-evidence"
    And the result field "notices" contains "match-evidence"
    When the owner runs "a2kay doctor"
    Then the output contains "match-evidence"
    Given the job "match-evidence" last returned:
      """
      {}
      """
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "warnings" does not contain "match-evidence"

  Scenario: A skipped call without a transcript explains the missing input
    Given the scheduled model providers are ready
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
          write-call-minutes: 10
      """
    And the job "read-the-call" last returned:
      """
      {"read": 0, "remaining": 0, "failed": 0, "blocked": 0}
      """
    When the clock moves on "25h"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings.0.reason" contains "no transcript yet"
    When the owner runs "a2kay doctor"
    Then the output contains "no transcript yet"

  Scenario: A local read with no commitments clears a transcribed call without a task write
    When someone else calls "update" with:
      """
      {"ref": "conversation/2026-12-29_10-00-00Z", "transcript": "Fictional harbor chat with no commitments."}
      """
    And the clock moves on "1h"
    Given the job "read-the-call" last returned:
      """
      {"read": 1, "remaining": 0, "failed": 0, "blocked": 0}
      """
    When the clock moves on "25h"
    And the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings" does not contain "read-the-call"
