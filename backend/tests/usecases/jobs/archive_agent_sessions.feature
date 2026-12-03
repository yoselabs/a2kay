@owner @scheduler @spec:job-runtime
Feature: The owner archives local agent sessions into an object store
  The bundled `archive-agent-sessions` job (an opt-in pack) bundles every Claude Code and Claude Desktop session on the
  machine into one immutable archive per session state and puts it into the store its config names. It does nothing until
  that config exists, uploads each state once, and never touches the sessions it reads.

  Background:
    Given a vault with no jobs

  @bundled_jobs @subprocess
  Scenario: Without a store configured the job does nothing
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "status" is "success"
    And the last run of "archive-agent-sessions" field "result.skipped" is "no store configured"

  @bundled_jobs @subprocess
  Scenario: Each session state is uploaded once
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-2.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "result.uploaded" is "2"
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "result.uploaded" is "0"

  @bundled_jobs @subprocess
  Scenario: A session that grew adds one object
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    When the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      {"type": "user", "n": 1}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "result.uploaded" is "1"
