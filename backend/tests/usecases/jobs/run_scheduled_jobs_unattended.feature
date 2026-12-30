@scheduler @net @subprocess @spec:job-scheduler @spec:job-runtime @spec:vault-trust
Feature: Run scheduled jobs unattended
  While the server runs, the scheduler starts every job whose interval has passed, off the
  server's loop, and records each run. The clock is the scheduler's own, moved by hand.

  Background:
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/nightly_digest.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "nightly-digest", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {"digest": "done"}
      """

  Scenario: A due job runs once per interval and every run is recorded
    Given the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "nightly-digest" run count is "1"
    And the last run of "nightly-digest" field "result" matches:
      """
      {"digest": "done"}
      """
    When the scheduler ticks
    Then the job "nightly-digest" run count is "1"
    When the clock moves on "1h"
    And the scheduler ticks
    Then the job "nightly-digest" run count is "2"

  @bug:a2kay-1xkr
  Scenario Outline: A server leaves an unavailable pinned model job unclaimed without a failure ask
    Given the owner sets "A2KAY_SYNC_MERGE" to "<setting>" in the environment
    And the owner puts the file ".a2kay/jobs/unavailable.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "unavailable", "schedule": "30s", "needs": ["llm"], "llm_provider": "fictional-provider", "triggers": ["project.created"]}
      def run(ctx):
          raise RuntimeError("Must not start")
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    And the agent calls "create" with:
      """
      {"type": "project", "id": "harbor", "title": "Fictional harbor", "body": "Harbor notes."}
      """
    And the scheduler finishes its runs
    Then the job "unavailable" run count is "0"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "total" is "0"

    Examples:
      | setting |
      | off     |
      | records |

  # Process boundary: two real child interpreters exercise the scheduled process boundary; the fake spawner lane covers the same hold in process.
  @bug:a2kay-dqi8
  Scenario Outline: A failed scheduled job waits a minute before trying again
    Given the owner sets "A2KAY_SYNC_MERGE" to "<setting>" in the environment
    And the owner puts the file ".a2kay/jobs/unstable.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "unstable", "schedule": "30s", "claim": False}
      def run(ctx):
          raise RuntimeError("Fictional input unavailable")
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "unstable" run count is "1"
    When the clock moves on "59s"
    And the scheduler ticks
    Then the job "unstable" run count is "1"
    When the clock moves on "1s"
    And the scheduler ticks
    Then the job "unstable" run count is "2"

    Examples:
      | setting |
      | off     |
      | records |

  @bug:a2kay-vr4s.2
  Scenario Outline: A scheduled shared-record job leaves the interval available when another server holds it
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And the shared-record job "<job>" is claimed by another server
    When the coordinated job is requested through "scheduled"
    Then the coordinated job reports its holder without recording a run

    Examples:
      | job                |
      | read-the-call      |
      | write-call-minutes |
      | adopt-inbox        |
      | file-asks          |

  Scenario: A job without a schedule is never started by the clock
    Given the owner puts the file ".a2kay/jobs/by_hand.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "by-hand", "timeout_seconds": 60}

      def run(ctx):
          return {}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "by-hand" run count is "0"
    And the job "nightly-digest" run count is "1"

  @bug:a2kay-vr4s
  Scenario Outline: Record merging lets scheduled agent jobs save locally after ten minutes offline
    When a scheduled "<provider>" job retries during a record-merge outage at "<source>"
    Then the owner sees the waiting reason until the retained inputs run

    Examples:
      | provider        | source |
      | claude-code-cli | sync   |
      | codex-cli       | sync   |
      | claude-code-cli | claims |
      | codex-cli       | claims |

  @bug:a2kay-vr4s
  Scenario Outline: A sync remembers another server's untried job through an outage until its claim is stale
    When a scheduled "<provider>" job retries during a record-merge outage at "known-claim"
    Then the owner sees the waiting reason until the retained inputs run

    Examples:
      | provider        |
      | claude-code-cli |
      | codex-cli       |

  @bug:a2kay-vr4s.4
  Scenario Outline: A skipped trigger keeps its inputs until an allowed tick and reports why it waits
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    When a triggered job blocked by "<blocker>" retries with "<schedule>" scheduling
    Then the owner sees the waiting reason until the retained inputs run

    Examples:
      | blocker     | schedule |
      | holder      | none     |
      | holder      | 7d       |
      | unreachable | none     |
      | unreachable | 7d       |

  @bug:a2kay-gk1x @subprocess
  Scenario: A scheduled unclaimed network failure retries early without asking the owner
    Given the owner puts the file ".a2kay/jobs/probe.py" in the vault containing:
      """
      import socket
      __a2kay_job__ = {"name": "probe", "schedule": "6h", "claim": False}
      def run(ctx):
          raise socket.gaierror(-2, "Zephyr private endpoint")
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "probe" field "status" is "failed"
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:probe"}}
      """
    Then the result field "total" is "0"
    When the clock moves on "59s"
    And the scheduler ticks
    Then the job "probe" run count is "1"
    When the clock moves on "1s"
    And the scheduler ticks
    Then the job "probe" run count is "2"

  @bug:a2kay-gk1x @subprocess
  Scenario: A scheduled unclaimed job resolves its failure ask after recovery
    Given the owner puts the file ".a2kay/jobs/probe.py" in the vault containing:
      """
      from pathlib import Path
      __a2kay_job__ = {"name": "probe", "schedule": "1h", "claim": False}
      def run(ctx):
          if not Path(__file__).with_suffix(".ready").exists():
              raise ValueError("Zephyr private failure")
          return {"failed": 0}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    And the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:probe"}}
      """
    Then the result field "items" has 1 items
    And the result field "items" does not contain "Zephyr"
    Given the owner puts the file ".a2kay/jobs/probe.ready" in the vault containing:
      """
      ready
      """
    And the owner runs "a2kay admin trust_vault"
    When the clock moves on "1h"
    And the scheduler ticks
    Then the last run of "probe" field "status" is "success"
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:probe"}}
      """
    Then the result field "total" is "0"

  Scenario: An untrusted vault runs nothing on schedule
    Given the vault is served with its job runtime
    When the scheduler ticks
    Then the job "nightly-digest" run count is "0"

  @bug:a2kay-kjd
  Scenario: A job that runs past its timeout is stopped and recorded as timed out
    Given the owner puts the file ".a2kay/jobs/stuck.py" in the vault containing:
      """
      import time

      __a2kay_job__ = {"name": "stuck", "schedule": "1h", "timeout_seconds": 1}

      def run(ctx):
          time.sleep(30)
          return {}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "stuck" field "status" is "timed-out"

  Scenario: A job that needs a kind the vault lacks is skipped
    Given the owner puts the file ".a2kay/jobs/ledger.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "ledger", "schedule": "1h", "kinds": ["invoice"], "timeout_seconds": 60}

      def run(ctx):
          return {}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "ledger" run count is "0"
    And the job "nightly-digest" run count is "1"

  @bug:a2kay-atf
  Scenario: Many due jobs never run more than two at once
    Given the owner puts the file ".a2kay/jobs/tide_a.py" in the vault containing:
      """
      import time

      __a2kay_job__ = {"name": "tide-a", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          start = time.time()
          time.sleep(0.75)
          return {"start": start, "end": time.time()}
      """
    And the owner puts the file ".a2kay/jobs/tide_b.py" in the vault containing:
      """
      import time

      __a2kay_job__ = {"name": "tide-b", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          start = time.time()
          time.sleep(0.75)
          return {"start": start, "end": time.time()}
      """
    And the owner puts the file ".a2kay/jobs/tide_c.py" in the vault containing:
      """
      import time

      __a2kay_job__ = {"name": "tide-c", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          start = time.time()
          time.sleep(0.75)
          return {"start": start, "end": time.time()}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the scheduler ticks
    Then the job "tide-a" run count is "1"
    And the job "tide-b" run count is "1"
    And the job "tide-c" run count is "1"
    And at most 2 of the jobs "tide-a, tide-b, tide-c" ran at the same time
