@owner @scheduler @spec:job-runtime
Feature: The owner is told when the session archive cannot be read back
  The bundled `verify-agent-sessions` job (an opt-in pack, weekly) downloads a random sample of the archive, decompresses it
  and compares it with the sources. A clean sample is a successful run with its counts; an object that does not read back
  whole fails the run, which opens the owner's failure ask naming it.

  Background:
    Given a vault with no jobs
    And the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """

  @bundled_jobs @subprocess
  Scenario: Without a store configured the job does nothing
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      batch = 5
      """
    When the owner runs "a2kay admin run_job --name verify-agent-sessions"
    Then the last run of "verify-agent-sessions" field "result.skipped" is "no store configured"

  @bundled_jobs @subprocess
  Scenario: A clean sample records success
    Given the owner runs "a2kay admin run_job --name archive-agent-sessions"
    When the owner runs "a2kay admin run_job --name verify-agent-sessions"
    Then the last run of "verify-agent-sessions" field "status" is "success"
    And the last run of "verify-agent-sessions" field "result.sampled" is "1"
    And the last run of "verify-agent-sessions" field "result.ok" is "1"

  # Process boundary: two job child interpreters in a row (4 s alone), and the failure ask is written over the spoke; `tests/packs` covers
  # the checks in-process
  @bundled_jobs @subprocess
  @bug:a2kay-qm52
  Scenario: A corrupted object fails with a safe ask and owner-only diagnostics
    Given the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner puts the file "archive-store/snapshots/0000000000000000000000000000000000000000000000000000000000000000.tar.zst" in the home containing:
      """
      not an archive
      """
    And the owner puts the file "archive-store/snapshots/0000000000000000000000000000000000000000000000000000000000000000.tar.zst.sha256" in the home containing:
      """
      0000000000000000000000000000000000000000000000000000000000000000
      """
    When the owner runs "a2kay admin run_job --name verify-agent-sessions"
    Then the last run of "verify-agent-sessions" field "status" is "failed"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item
    And the result field "notices" contains "job_failed"
    And the result field "notices" does not contain "do not read back whole"
    When the owner runs "a2kay admin job_status --name verify-agent-sessions"
    Then the output contains "do not read back whole"

  @bundled_jobs @subprocess
  Scenario: A listed machine's snapshot is checked against that machine's own file
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      sources = ["~/vm/home/robin"]

      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file "vm/home/robin/.claude/projects/-home-robin-acme/s-9.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    When the owner runs "a2kay admin run_job --name verify-agent-sessions"
    Then the last run of "verify-agent-sessions" field "status" is "success"
    And the last run of "verify-agent-sessions" field "result.sampled" is "2"
    And the last run of "verify-agent-sessions" field "result.ok" is "2"
