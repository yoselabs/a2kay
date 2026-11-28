@owner @net @subprocess @spec:vault-trust @spec:job-runtime @spec:job-scheduler
Feature: Trust the vault so its jobs run
  A vault's jobs are inert until the owner trusts it on this machine. The grant lives
  outside the vault and covers the job files as they were when it was given.

  Background:
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/stamp.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "stamp", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {"stamped": True}
      """

  Scenario: Once the owner trusts the vault, its scheduled jobs run
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "stamp" run count is "1"
    And the last run of "stamp" field "status" is "success"
    And the config home holds "a2kay/trust.yml"
    And the vault holds no "**/trust.yml"

  @bug:a2kay-w9bm
  Scenario: A scheduled run leaves no bytecode in the vault, and a restart commits none
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "stamp" field "status" is "success"
    And the vault holds no ".a2kay/jobs/__pycache__/*"
    When the server stops
    And the server starts
    And the owner runs "git log --name-only --format="
    Then the output does not contain ".pyc"

  @bug:a2kay-w9bm
  Scenario: A run by hand leaves no bytecode in the vault
    Given the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name stamp"
    Then the exit code is "0"
    And the vault holds no ".a2kay/jobs/__pycache__/*"

  Scenario: Before the owner trusts the vault, the scheduler runs nothing
    Given the vault is served with its job runtime
    When the scheduler ticks
    Then the job "stamp" run count is "0"

  Scenario: Before the owner trusts the vault, a run by hand is refused with the fix
    When the owner runs "a2kay admin run_job --name stamp"
    Then the exit code is "77"
    And the output contains "trust_required"
    And the output contains "a2kay admin trust_vault"

  # ADR 0080: a2kay's own jobs run from the installed package, so a pull needs no copy and no new grant.
  @bundled_jobs
  Scenario: A bundled job runs by hand with no copy in the vault and no grant
    When the owner runs "a2kay admin run_job --name adopt-inbox"
    Then the exit code is "0"
    And the last run of "adopt-inbox" field "status" is "success"
    And the vault holds no ".a2kay/jobs/adopt_inbox.py"

  @bundled_jobs
  Scenario: The scheduler runs a bundled job before the owner trusts the vault
    Given only the bundled jobs "adopt-inbox" run
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "adopt-inbox" run count is "1"
    And the job "stamp" run count is "0"

  Scenario: Editing a job voids the grant until the owner trusts again
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the owner puts the file ".a2kay/jobs/stamp.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "stamp", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {"stamped": "twice"}
      """
    And the scheduler ticks
    Then the job "stamp" run count is "0"

  Scenario: Adding a job voids the grant for every job
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the owner puts the file ".a2kay/jobs/sweep.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "sweep", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {}
      """
    And the scheduler ticks
    Then the job "stamp" run count is "0"
    And the job "sweep" run count is "0"

  Scenario: Revoking trust stops the jobs
    Given the owner runs "a2kay admin trust_vault"
    And the owner runs "a2kay admin untrust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "stamp" run count is "0"

  Scenario: A trust file inside the vault grants nothing
    Given the owner puts the file ".a2kay/trust.yml" in the vault containing:
      """
      trusted: true
      """
    When the owner runs "a2kay admin run_job --name stamp"
    Then the exit code is "77"
    And the output contains "trust_required"
