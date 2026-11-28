@scheduler @net @subprocess @spec:change-events @spec:job-scheduler
Feature: React to a committed change
  A committed write is published to the server's change bus; every job whose trigger
  matches the entity's kind and operation runs, and is told which entities changed.

  Background:
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/pier_watch.py" in the vault containing:
      """
      import os, pathlib, time

      __a2kay_job__ = {"name": "pier-watch", "triggers": ["project.created"], "timeout_seconds": 60}

      HOLD = pathlib.Path(os.environ.get("A2KAY_VAULT", ".")) / ".a2kay" / "jobs" / "hold"

      def run(ctx, args):
          # A run waits while the owner's hold file says "wait", so writes can land during it.
          deadline = time.monotonic() + 30
          while HOLD.exists() and HOLD.read_text().strip() == "wait" and time.monotonic() < deadline:
              time.sleep(0.05)
          return {"changed": len(args["node_uris"])}
      """
    And the owner puts the file ".a2kay/jobs/any_update.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "any-update", "triggers": ["*.updated"], "timeout_seconds": 60}

      def run(ctx, args):
          return {"changed": args["node_uris"]}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime

  Scenario: Creating an entity runs the job that watches that kind
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "7", "body": "Notes on Harbor migration.\n"}
      """
    And the scheduler finishes its runs
    Then the job "pier-watch" run count is "1"
    And the last run of "pier-watch" field "result" matches:
      """
      {"changed": 1}
      """
    And the job "any-update" run count is "0"

  Scenario: A wildcard trigger matches an update to any kind
    Given a project "Harbor migration" with id "7" and body:
      """
      Move the harbor.
      """
    When the agent calls "update" with:
      """
      {"ref": "project/7", "title": "Harbor move"}
      """
    And the scheduler finishes its runs
    Then the last run of "any-update" field "result" matches:
      """
      {"changed": ["kay://entity/project/7"]}
      """

  Scenario: A burst of writes during a run is folded into one more run
    Given the owner puts the file ".a2kay/jobs/hold" in the vault containing:
      """
      wait
      """
    When the agent creates 6 project entities with:
      """
      {"title": "Pier {i}", "body": "Notes.\n"}
      """
    And the owner puts the file ".a2kay/jobs/hold" in the vault containing:
      """
      go
      """
    And the scheduler finishes its runs
    Then the job "pier-watch" run count is "2"
    And the last run of "pier-watch" field "result" matches:
      """
      {"changed": 5}
      """

  Scenario: A write no trigger matches runs nothing
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Ada Quill", "id": "ada"}
      """
    And the scheduler finishes its runs
    Then the job "pier-watch" run count is "0"
    And the job "any-update" run count is "0"
