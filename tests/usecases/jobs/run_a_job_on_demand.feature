@owner @spec:job-runtime @spec:job-spoke
Feature: Run a job on demand and see its outcome
  The owner reviews the vault's jobs without running any of them, asks for a run by name,
  and reads how its last run went.

  Background:
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/tally.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "tally", "schedule": "1d", "triggers": ["project.created"], "timeout_seconds": 30}

      def run(ctx):
          return {"counted": 0}
      """

  Scenario: The owner lists the jobs with their schedules and triggers
    When the owner runs "a2kay admin list_jobs"
    Then the exit code is "0"
    And the output contains "tally"
    And the output contains "1d"
    And the output contains "project.created"

  Scenario: Running a job in an untrusted vault is refused with the fix
    When the owner runs "a2kay admin run_job --name tally"
    Then the exit code is "77"
    And the output contains "trust_required"
    And the output contains "review the jobs, then run `a2kay admin trust_vault`"

  @subprocess @net @bug:a2kay-1tga @bug:a2kay-eabf
  Scenario: Once the vault is trusted, the owner runs a job by hand and sees its outcome
    Given the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name tally"
    Then the exit code is "0"
    And the output contains "success"
    And the output does not contain "Traceback"
    And the job "tally" run count is "1"
    And the last run of "tally" field "result" matches:
      """
      {"counted": 0}
      """

  @subprocess @net @bug:a2kay-1tga
  Scenario: While the server runs, a run by hand goes through it
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the owner runs "a2kay admin run_job --name tally"
    Then the exit code is "0"
    And the output contains "success"
    And the job "tally" run count is "1"

  @bug:a2kay-6r2
  Scenario: One job with an unreadable timeout does not hide the others
    Given the owner puts the file ".a2kay/jobs/slowpoke.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "slowpoke", "timeout_seconds": "5m"}

      def run(ctx):
          return {}
      """
    When the owner runs "a2kay admin list_jobs"
    Then the output contains "tally"
    And the output contains "slowpoke"

  Scenario: Listing reads a job's metadata without running its code
    Given the owner puts the file ".a2kay/jobs/tripwire.py" in the vault containing:
      """
      import pathlib
      pathlib.Path("tripped.txt").write_text("ran")

      __a2kay_job__ = {"name": "tripwire"}

      def run(ctx):
          return {}
      """
    When the owner runs "a2kay admin list_jobs"
    Then the output contains "tripwire"
    And the vault holds no "tripped.txt"

  Scenario: A job that never ran has no outcome yet
    When the owner runs "a2kay admin job_status --name tally"
    Then the exit code is "0"
    And the job "tally" run count is "0"
