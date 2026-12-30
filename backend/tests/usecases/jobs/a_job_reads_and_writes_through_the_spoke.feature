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

  # Every ctx verb a bundled job calls runs over the spoke in one scenario or another:
  # tests/services/jobs/test_bundled_jobs_spoke_coverage.py fails on a verb that has none.
  Scenario: Deleting over the spoke removes the entity and returns its ref
    Given the owner puts the file ".a2kay/jobs/sweeper.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "sweeper", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          created = ctx.create(type_="project", id_="40", title="Scratch", body="Scratch note.\n")
          gone = ctx.delete(ref=created.ref)
          return {"deleted": gone.ref}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "sweeper" field "result" matches:
      """
      {"deleted": "project/40"}
      """
    And "project/40" does not exist

  Scenario: The graph verbs over the spoke return what a job reads as objects and lists
    Given the owner puts the file ".a2kay/jobs/surveyor.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "surveyor", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          projects = ctx.graph.query(type_="project", limit=10).items
          walked = ctx.graph.walk(type_="project", id_="8", steps=1)
          page = ctx.graph.edges(edge_type="parent", limit=10)
          edges = page.items
          pending = ctx.graph.pending()
          return {
              "has_dock": "project/8" in [p.ref for p in projects],
              "walked": type(walked).__name__,
              "edges": type(edges).__name__,
              "cursor": page.next_cursor,
              "pending": type(pending).__name__,
          }
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    And a project "Dock repair" with id "8" and body:
      """
      Fix the pier.
      """
    When the scheduler ticks
    Then the last run of "surveyor" field "result" matches:
      """
      {"has_dock": true, "walked": "dict", "edges": "list", "cursor": null, "pending": "list"}
      """

  Scenario: A job fetches an attachment's bytes and writes its projection over the spoke
    Given a local file "pier-brief.txt" containing:
      """
      Berth four opens in May.
      """
    And the owner puts the file ".a2kay/jobs/projector.py" in the vault containing:
      """
      import hashlib

      __a2kay_job__ = {"name": "projector", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          source = ctx.attachment(ref="source/pier-brief", name="pier-brief.txt")
          sha = hashlib.sha256(source.bytes).hexdigest()
          done = ctx.write_projection(
              ref="source/pier-brief", name="pier-brief.txt", sha256=sha, status="done", text="Berth four opens in May.\n"
          )
          return {"bytes": len(source.bytes), "written": done.ref}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.txt"}}
      """
    And the scheduler ticks
    Then the last run of "projector" field "status" is "success"
    And the entity "source/pier-brief" field "meta.attachments.0.projection.status" is "done"

  Scenario: A job reaches the split verb over the spoke, and its refusal comes back as an error it can catch
    Given the owner puts the file ".a2kay/jobs/cutter.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "cutter", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          try:
              ctx.split(ref="conversation/1999-01-01_00-00-00Z", version="none", parts=[{"title": "A"}, {"at": "00:10:00", "title": "B"}])
          except Exception as exc:
              return {"refused": type(exc).__name__}
          return {"refused": None}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "cutter" field "status" is "success"
    And the last run of "cutter" field "result" matches:
      """
      {"refused": "NotFoundError"}
      """

  Scenario: A job learns over the spoke which kinds have a review queue
    Given the owner puts the file ".a2kay/jobs/triage.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "triage", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {"inbox": ctx.has_queue("inbox"), "project": ctx.has_queue("project")}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "triage" field "result" matches:
      """
      {"inbox": true, "project": false}
      """
