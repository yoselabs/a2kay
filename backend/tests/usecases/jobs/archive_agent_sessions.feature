@owner @scheduler @spec:job-runtime
Feature: The owner archives local agent sessions into an object store
  The bundled `archive-agent-sessions` job (an opt-in pack) bundles every Claude Code and Claude Desktop session on the
  machine into one immutable archive per session state and puts it into the store its config names. It does nothing until
  that config exists, uploads each state once, and never touches the sessions it reads.

  Background:
    Given a vault with no jobs

  @bundled_jobs @subprocess @bug:a2kay-gk1x
  Scenario: A successful scheduled archive clears its earlier failure ask without a claim
    Given only the bundled jobs "archive-agent-sessions" run
    And the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type":"user","message":{"role":"user","content":"Fictional planning notes."}}
      """
    And the vault is served with its job runtime
    When the agent calls "create" with:
      """
      {"type": "ask", "title": "Earlier archive failure", "fields": {"asked_by": "job-failure:archive-agent-sessions", "options": ["acknowledged"], "payload": {"job": "archive-agent-sessions", "code": "job_failed"}}}
      """
    And the scheduler ticks
    Then the last run of "archive-agent-sessions" field "status" is "success"
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:archive-agent-sessions"}}
      """
    Then the result field "total" is "0"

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

  # Other machines: a folder listed under `sources` (a mounted VM home, no a2kay on it) is read like this machine's own; what
  # it holds is recognised from its shape, and a source never goes unarchived without the job failing.

  @bundled_jobs @subprocess
  Scenario: A listed machine's sessions are archived beside this machine's, with the machine in their marker
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      sources = ["~/vm/home/robin"]

      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner puts the file "vm/home/robin/.claude/projects/-home-robin-acme/s-9.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "status" is "success"
    And the last run of "archive-agent-sessions" field "result.uploaded" is "2"
    And the last run of "archive-agent-sessions" field "result.sources.robin" is "1"
    And the last run of "archive-agent-sessions" field "result.sources.this machine" is "1"
    And the home holds "archive-store/sessions/robin/s-9/*.json"
    And the home holds "archive-store/sessions/s-1/*.json"

  @bundled_jobs @subprocess @bug:a2kay-8e0f
  Scenario: A source that is not there is reported after everything else is archived
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      sources = ["~/vm/home/robin"]

      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "status" is "failed"
    And the last run of "archive-agent-sessions" field "error" contains "vm/home/robin"
    And the home holds "archive-store/sessions/s-1/*.json"
    When the owner puts the file "vm/home/robin/.claude/projects/-home-robin-acme/s-9.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "status" is "success"
    And the last run of "archive-agent-sessions" field "result.uploaded" is "1"
    And the last run of "archive-agent-sessions" field "result.retrying" is "0"
    And the last run of "archive-agent-sessions" field "result.blocked" is "0"

  @bundled_jobs @subprocess
  Scenario: A source that is no session folder stops the run before any work
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      sources = ["~/notes"]

      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file "notes/todo.txt" in the home containing:
      """
      buy milk
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "status" is "failed"
    And the last run of "archive-agent-sessions" field "error" contains "holds no Claude Code"
    And the home holds no "archive-store/snapshots/*"

  @bundled_jobs @subprocess
  Scenario: One session id on two machines is two snapshots, never merged
    Given the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      sources = ["~/vm/home/robin"]

      [store]
      kind = "local"
      path = "~/archive-store"
      """
    And the owner puts the file ".claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    And the owner puts the file "vm/home/robin/.claude/projects/-Users-robin-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "n": 0}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    Then the last run of "archive-agent-sessions" field "result.uploaded" is "2"
    And the home holds "archive-store/sessions/s-1/*.json"
    And the home holds "archive-store/sessions/robin/s-1/*.json"
