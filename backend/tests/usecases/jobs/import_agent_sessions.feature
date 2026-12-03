@owner @scheduler @spec:job-runtime
Feature: The owner reads the agent sessions they started as conversations
  After the archive job has stored a session, the bundled `import-agent-sessions` job files one conversation for it when a
  person started it. A session a program drove is archived and files nothing. A session that grew updates the same
  conversation. Sessions of a working folder no project claims are listed in the job's output.

  Background:
    Given a vault with no jobs
    And the owner puts the file "a2kay/jobs/archive-agent-sessions.toml" in the config home containing:
      """
      [store]
      kind = "local"
      path = "~/archive-store"

      [projects]
      "/work/acme" = "project/acme"
      """

  # slow: real time it cannot fake: each run starts a job child interpreter (a fresh python importing a2kay) that talks to the
  # server over its spoke, and the process boundary is what the scenario proves (4 s alone); `tests/packs` covers the same logic in-process
  @bundled_jobs @subprocess @slow
  Scenario: A session a person started becomes one conversation
    Given the owner puts the file ".claude/projects/-work-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "entrypoint": "cli", "cwd": "/work/acme", "gitBranch": "main", "timestamp": "2026-11-20T03:03:48.287Z", "message": {"role": "user", "content": "Fix the build"}}
      {"type": "assistant", "timestamp": "2026-11-20T03:04:10.000Z", "message": {"role": "assistant", "content": [{"type": "text", "text": "Looking at the failing step."}]}}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner runs "a2kay admin run_job --name import-agent-sessions"
    Then the last run of "import-agent-sessions" field "result.imported" is "1"
    And the entity "conversation/2026-11-20_03-03-48Z" field "fields.thread" is "s-1"
    And the entity "conversation/2026-11-20_03-03-48Z" field "fields.medium" is "chat"
    And the entity "conversation/2026-11-20_03-03-48Z" field "fields.channel" is "Claude Code"
    And the entity "conversation/2026-11-20_03-03-48Z" field "body" contains "Looking at the failing step."

  @bundled_jobs @subprocess
  Scenario: A session a program drove files nothing
    Given the owner puts the file ".claude/projects/-work-acme/batch-1.jsonl" in the home containing:
      """
      {"type": "user", "entrypoint": "sdk-py", "cwd": "/work/acme", "timestamp": "2026-11-20T03:03:48.287Z", "message": {"role": "user", "content": "Encode this fragment"}}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner runs "a2kay admin run_job --name import-agent-sessions"
    Then the last run of "import-agent-sessions" field "result.imported" is "0"
    And the last run of "import-agent-sessions" field "result.machine" is "1"

  # slow: four job child interpreters in a row (6.5 s alone), as above
  @bundled_jobs @subprocess @slow
  Scenario: A session that was resumed updates the same conversation
    Given the owner puts the file ".claude/projects/-work-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "entrypoint": "cli", "cwd": "/work/acme", "timestamp": "2026-11-20T03:03:48.287Z", "message": {"role": "user", "content": "Fix the build"}}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner runs "a2kay admin run_job --name import-agent-sessions"
    When the owner puts the file ".claude/projects/-work-acme/s-1.jsonl" in the home containing:
      """
      {"type": "user", "entrypoint": "cli", "cwd": "/work/acme", "timestamp": "2026-11-20T03:03:48.287Z", "message": {"role": "user", "content": "Fix the build"}}
      {"type": "user", "entrypoint": "cli", "cwd": "/work/acme", "timestamp": "2026-11-21T09:00:00.000Z", "message": {"role": "user", "content": "Now the release notes"}}
      """
    And the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner runs "a2kay admin run_job --name import-agent-sessions"
    Then the last run of "import-agent-sessions" field "result.updated" is "1"
    And the entity "conversation/2026-11-20_03-03-48Z" field "fields.ended_at" is "2026-11-21T09:00:00Z"
    And the entity "conversation/2026-11-20_03-03-48Z" field "body" contains "Now the release notes"

  @bundled_jobs @subprocess
  Scenario: Sessions of a folder no project claims are listed in the output
    Given the owner puts the file ".claude/projects/-work-other/s-9.jsonl" in the home containing:
      """
      {"type": "user", "entrypoint": "cli", "cwd": "/work/other", "timestamp": "2026-11-22T10:00:00.000Z", "message": {"role": "user", "content": "Tidy up"}}
      """
    When the owner runs "a2kay admin run_job --name archive-agent-sessions"
    And the owner runs "a2kay admin run_job --name import-agent-sessions"
    Then the last run of "import-agent-sessions" field "result.unmapped" matches:
      """
      {"/work/other": 1}
      """
