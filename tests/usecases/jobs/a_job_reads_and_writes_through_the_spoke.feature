@scheduler @net @subprocess @spec:job-spoke @spec:job-runtime @spec:change-events
Feature: A job reads and writes the vault through the spoke
  A trusted job started by the server holds a lease for its run and reaches the vault only
  through the server, so its writes land in the one store an agent reads.

  Background:
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/harbor_log.py" in the vault containing:
      """
      import os

      __a2kay_job__ = {"name": "harbor-log", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          created = ctx.create(type_="project", id_="31", title="Harbor log", body="Opened by a job.\n")
          read = ctx.read(ref=created.ref)
          ctx.update(ref=created.ref, version=read.meta.version, title="Harbor logbook")
          return {"ref": created.ref, "lease": os.environ["A2KAY_SPOKE_TOKEN"]}
      """

  Scenario: A job's writes land in the server's store while the server holds it
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "harbor-log" field "status" is "success"
    When the agent reads "project/31"
    Then the section text contains "Opened by a job."
    And the entity "project/31" field "title" is "Harbor logbook"

  @bug:a2kay-d6n
  Scenario: Listing over the spoke returns the same page a job gets in process
    Given the owner puts the file ".a2kay/jobs/census.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "census", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          page = ctx.list(type_="project")
          return {"has_dock": "Dock repair" in [item.title for item in page.items]}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    And a project "Dock repair" with id "8" and body:
      """
      Fix the pier.
      """
    When the scheduler ticks
    Then the last run of "census" field "result" matches:
      """
      {"has_dock": true}
      """

  # match-evidence read `hit.ref` on a search hit and got a dict over the spoke (2026-11-10).
  Scenario: Searching over the spoke returns hits a job reads as objects
    Given the owner puts the file ".a2kay/jobs/finder.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "finder", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          hits = ctx.search("pier", kinds=["project"], mode="lex", limit=5).items
          return {"refs": [hit.ref for hit in hits]}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    And a project "Dock repair" with id "9" and body:
      """
      Fix the pier.
      """
    When the scheduler ticks
    Then the last run of "finder" field "result" matches:
      """
      {"refs": ["project/9"]}
      """

  Scenario: The lease of a finished run is refused by the spoke
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    And a caller reaches the spoke with the lease the last run of "harbor-log" returned
    Then the spoke status is "401"

  Scenario: A lease the server never gave out is refused by the spoke
    Given the vault is served with its job runtime
    When a caller reaches the spoke with lease "made-up-lease"
    Then the spoke status is "401"
