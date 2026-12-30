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

  @bug:a2kay-vr4s.2
  Scenario Outline: A manual shared-record job reports the other server without recording a run
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And the shared-record job "<job>" is claimed by another server
    When the coordinated job is requested through "<path>"
    Then the coordinated job reports its holder without recording a run

    Examples:
      | job                | path       |
      | read-the-call      | standalone |
      | write-call-minutes | standalone |
      | read-the-call      | loopback   |
      | write-call-minutes | loopback   |
      | adopt-inbox        | standalone |
      | adopt-inbox        | loopback   |
      | file-asks          | standalone |
      | file-asks          | loopback   |

  Scenario: The owner lists the jobs with their schedules and triggers
    When the owner runs "a2kay admin list_jobs"
    Then the exit code is "0"
    And the output contains "tally"
    And the output contains "1d"
    And the output contains "project.created"

  @subprocess @net @bug:a2kay-qm52
  Scenario Outline: Failure diagnostics stay local while asks and notices disclose only the failure code
    Given the owner puts the file ".a2kay/jobs/probe.py" in the vault containing:
      """
      from a2kay.core.typed_errors import RestrictedError, PrivateWithheldError, ValidationFailedError
      __a2kay_job__ = {"name": "probe"}
      def run(ctx):
          raise <error>("Zephyr confidential task project/zephyr", hint="Open Zephyr confidential task", details={"ref": "project/zephyr", "nested": {"title": "Zephyr confidential task"}})
      """
    And the owner runs "a2kay admin trust_vault"
    And <runtime>
    When the owner runs "a2kay admin run_job --name probe"
    Then the last run of "probe" field "error" contains "Zephyr confidential task"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "notices" contains "<code>"
    And the result field "notices" does not contain "Zephyr"
    When the agent reads "ask/1"
    Then the result field "title" contains "<code>"
    And the result field "title" does not contain "Zephyr"
    And the result field "body" does not contain "Zephyr"
    And the result field "fields.payload" does not contain "Zephyr"
    And the result field "fields.about" is not set
    When the owner runs "a2kay admin run_job --name probe"
    Then the entity "ask/1" field "meta.version" is "$version_read"
    When the owner runs "a2kay admin job_status --name probe"
    Then the output contains "Zephyr confidential task"

    Examples:
      | error                 | code              | runtime                                         |
      | RestrictedError       | restricted        | the owner runs "a2kay admin trust_vault"         |
      | ValidationFailedError | validation_failed | the owner runs "a2kay admin trust_vault"         |
      | RestrictedError       | restricted        | the vault is served with its job runtime        |
      | ValidationFailedError | validation_failed | the vault is served with its job runtime        |
      | PrivateWithheldError  | private_withheld  | the owner runs "a2kay admin trust_vault"         |
      | PrivateWithheldError  | private_withheld  | the vault is served with its job runtime        |

  @bug:a2kay-qm52
  Scenario: Touching a legacy failure ask removes every diagnostic and link once
    Given the owner puts the file ".a2kay/jobs/probe.py" in the vault containing:
      """
      from a2kay.core.typed_errors import RestrictedError
      from a2kay.services.jobs.failure_asks import ensure_failure_ask
      __a2kay_job__ = {"name": "probe"}
      def run(ctx):
          ensure_failure_ask(ctx, "probe", RestrictedError("Zephyr secret"), ref="project/zephyr")
          return {}
      """
    And a project "Zephyr secret" with:
      """
      {"id": "zephyr"}
      """
    When the agent calls "create" with:
      """
      {"type": "ask", "title": "Job probe failed: Zephyr secret", "body": "Zephyr secret", "fields": {"asked_by": "job-failure:probe", "about": ["project/zephyr"], "options": ["acknowledged"], "payload": {"job": "probe", "code": "restricted", "message": "Zephyr secret", "hint": "Zephyr secret", "details": {"ref": "project/zephyr"}, "extra": {"message": "Zephyr secret"}}}}
      """
    And the job "probe" runs through its SDK with:
      """
      {}
      """
    And the agent reads "ask/1"
    Then the result field "title" does not contain "Zephyr"
    And the result field "body" does not contain "Zephyr"
    And the result field "fields.payload" does not contain "Zephyr"
    And the result field "fields.about" is not set
    When the owner runs "a2kay admin job_status --name probe"
    Then the output contains "Zephyr secret"
    When the job "probe" runs through its SDK with:
      """
      {}
      """
    Then the entity "ask/1" field "meta.version" is "$version_read"

  @subprocess @net @bug:a2kay-qm52
  Scenario Outline: HTTP status withholds raw results even when a job returned item failures successfully
    Given the owner puts the file ".a2kay/jobs/probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "probe"}
      def run(ctx, args):
          if args.get("fail"):
              raise RuntimeError("Zephyr confidential task project/zephyr")
          return {"failed": 1, "results": [{"ref": "project/zephyr", "reason": "Zephyr confidential task", "error": {"hint": "Open Zephyr"}}]}
      """
    And the owner runs "a2kay admin trust_vault"
    And the owner runs "a2kay admin run_job --name probe --args '{"fail": <fail>}'"
    And the vault is served over HTTP
    When the owner's browser asks for "admin_job_status" over the server's API:
      """
      {"name": "probe"}
      """
    Then the result does not contain "Zephyr"
    And the result does not contain "project/zephyr"
    When the agent calls "<verb>" with:
      """
      <args>
      """
    Then the result does not contain "Zephyr"
    And the result does not contain "project/zephyr"
    When the owner runs "a2kay admin job_status --name probe"
    Then the output contains "Zephyr confidential task"

    Examples:
      | fail  | verb  | args                |
      | false | intro | {}                  |
      | false | intro | {"view": "stats"}   |
      | true  | intro | {}                  |
      | true  | intro | {"view": "stats"}   |

  @bug:a2kay-dqi8
  Scenario Outline: Only a full successful free run clears prior recoverable failures
    Given the owner puts the file ".a2kay/jobs/recover.py" in the vault containing:
      """
      from a2kay.core.typed_errors import JobFailedError, NoProviderError
      from a2kay.services.jobs.failure_asks import ensure_failure_ask
      __a2kay_job__ = {"name": "recover"}
      def run(ctx, args):
          if args.get("fail"):
              raise JobFailedError("Still broken")
          if args.get("seed"):
              ensure_failure_ask(ctx, "recover", RuntimeError("old failure"))
              ensure_failure_ask(ctx, "recover", NoProviderError("old provider failure"))
          if args.get("raise_again"):
              ensure_failure_ask(ctx, "recover", RuntimeError("old failure"))
          return {"ran": True}
      """
    When the job "recover" runs through its SDK with:
      """
      {"seed": true, "node_uris": ["kay://entity/note/demo"]}
      """
    And the job "recover" runs through its SDK with:
      """
      <args>
      """
    And the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:recover"}}
      """
    Then the result field "items" has <remaining> items

    Examples:
      | args                                            | remaining |
      | {}                                              | 0         |
      | {"node_uris": []}                               | 2         |
      | {"node_uris": ["kay://entity/note/demo"]}         | 2         |
      | {"raise_again": true}                           | 1         |
      | {"fail": true}                                  | 2         |

  @bug:a2kay-dqi8
  Scenario: Owner-dependent failures survive successful full free runs
    Given the owner puts the file ".a2kay/jobs/consent.py" in the vault containing:
      """
      from a2kay.core.typed_errors import RestrictedError, PrivateWithheldError, ConsentDeclinedError, ConsentUnavailableError, ConsentLimitError
      from a2kay.services.jobs.failure_asks import ensure_failure_ask
      __a2kay_job__ = {"name": "consent"}
      def run(ctx, args):
          if args.get("seed"):
              for error in (RestrictedError, PrivateWithheldError, ConsentDeclinedError, ConsentUnavailableError, ConsentLimitError):
                  ensure_failure_ask(ctx, "consent", error("Owner action required"))
          return {"ran": True}
      """
    When the job "consent" runs through its SDK with:
      """
      {"seed": true}
      """
    And the job "consent" runs through its SDK with:
      """
      {}
      """
    And the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:consent"}}
      """
    Then the result field "items" has 5 items

  @bug:a2kay-dqi8 @bug:a2kay-qm52
  Scenario: A legacy failure payload is repaired once and identical repeats leave its version alone
    Given the owner puts the file ".a2kay/jobs/repair.py" in the vault containing:
      """
      from anyio import ClosedResourceError
      from a2kay.core.typed_errors import JobFailedError
      from a2kay.services.jobs.failure_asks import ensure_failure_ask
      __a2kay_job__ = {"name": "repair"}
      def run(ctx):
          for error in (TimeoutError(), ClosedResourceError(), JobFailedError(""), JobFailedError("typed", details={"nested": {"keep": 1}})):
              ref = ensure_failure_ask(ctx, "repair", error)
              held = ctx.read(ref=ref)
              assert "job_failed" in held.title
              assert "typed" not in held.title
              expected = held.fields["payload"]
              ctx.update(ref=ref, version=held.meta.version, fields={"payload": {"occurrences": 9, "message": "stale", "hint": "stale", "details": {"legacy": {"count": 3}, "nested": {"legacy": 2}}}})
              before = ctx.read(ref=ref).meta.version
              ensure_failure_ask(ctx, "repair", error)
              repaired = ctx.read(ref=ref)
              assert repaired.meta.version != before
              assert repaired.fields["payload"] == expected, (repaired.fields["payload"], expected)
              update, writes = ctx.update, []
              def tracked(**kwargs):
                  writes.append(kwargs)
                  return update(**kwargs)
              ctx.update = tracked
              ensure_failure_ask(ctx, "repair", error)
              ctx.update = update
              assert not writes
              assert ctx.read(ref=ref).meta.version == repaired.meta.version
          return {"repaired": True}
      """
    When the job "repair" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"repaired": true}
      """

  @bug:a2kay-dqi8
  Scenario Outline: Evidence matching waits for the owner's answers after applying answered asks
    Given the owner puts the file ".a2kay/jobs/evidence_queue.py" in the vault containing:
      """
      from a2kay.bundled_jobs import match_evidence
      __a2kay_job__ = {"name": "evidence-queue"}
      def run(ctx, args):
          for i in range(25):
              ctx.create(type_="ask", title=f"Evidence question {i}", fields={"asked_by": "match-evidence"})
          ctx.create(type_="ask", title="Answered question", fields={"asked_by": "match-evidence", "answer": "unrelated"})
          return match_evidence.run(ctx, args)
      """
    When the job "evidence-queue" runs with:
      """
      <args>
      """
    Then the result matches:
      """
      {"applied": 1, "asked": 0, "reason": "waiting on the owner's answers"}
      """

    Examples:
      | args                                    |
      | {}                                      |
      | {"node_uris": ["kay://entity/doc/demo"]} |

  @real_git @subprocess @net @bug:a2kay-vr4s.1
  Scenario Outline: A direct run names the discovered job and one fresh run on every write
    Given the owner puts the file ".a2kay/jobs/harbor_log.py" in the vault containing:
      """
      __a2kay_job__ = <manifest>
      def run(ctx):
          created = ctx.create(type_="project", title="Harbor log", body="Opened.\n")
          read = ctx.read(ref=created.ref)
          ctx.update(ref=created.ref, version=read.meta.version, title="Harbor logbook")
      """
    And the owner runs "a2kay admin trust_vault"
    When the job runner runs "harbor_log" through direct
    Then the last 2 commits name job "<job>" and one fresh run
    When the job runner runs "harbor_log" through direct
    Then the last 2 commits name job "<job>" and one fresh run

    Examples:
      | manifest               | job        |
      | {"name": "harbor-log"} | harbor-log |
      | {}                     | harbor_log |

  @real_git @subprocess @net @bug:a2kay-vr4s.1
  Scenario Outline: A served run names the discovered job and one fresh run on every write
    Given the owner puts the file ".a2kay/jobs/harbor_log.py" in the vault containing:
      """
      __a2kay_job__ = <manifest>
      def run(ctx):
          created = ctx.create(type_="project", title="Harbor log", body="Opened.\n")
          read = ctx.read(ref=created.ref)
          ctx.update(ref=created.ref, version=read.meta.version, title="Harbor logbook")
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the job runner runs "harbor_log" through loopback
    Then the last 2 commits name job "<job>" and one fresh run
    When the job runner runs "harbor_log" through loopback
    Then the last 2 commits name job "<job>" and one fresh run

    Examples:
      | manifest               | job        |
      | {"name": "harbor-log"} | harbor-log |
      | {}                     | harbor_log |

  @subprocess @spec:llm-adapter
  Scenario: A model job without an explicit attempt limit never calls the provider
    Given the owner puts the file ".a2kay/jobs/model_probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "model-probe", "needs": ["llm"]}
      def run(ctx):
          return ctx.llm.complete("Summarize a fictional harbor meeting.")
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "A fictional summary."}
      """
    And the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "status" is "failed"
    And the output contains "ModelBudgetExceededError"
    And the fake "claude" log does not contain "Summarize"
    When the owner runs "a2kay doctor"
    Then the output contains "model_budget_exhausted"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 0, "exhausted": 1}}}
      """

  @subprocess @net @spec:llm-adapter
  Scenario Outline: Each completion attempt consumes the daily limit in both execution paths
    Given the owner puts the file ".a2kay/jobs/model_probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "model-probe", "needs": ["llm"]}
      def run(ctx, args):
          return ctx.llm.complete(args.get("prompt", "Summarize a fictional harbor meeting."))
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          model-probe: 1
      """
    And a fake "claude" on the path that exits <provider_exit>
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "A fictional summary."}
      """
    And the owner runs "a2kay admin trust_vault"
    And <runtime>
    When the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "status" is "<first_status>"
    When the owner runs "a2kay admin run_job --name model-probe --args '{"prompt": "Summarize a different fictional harbor meeting."}'"
    Then the last run of "model-probe" field "status" is "failed"
    And the output contains "ModelBudgetExceededError"

    When the owner runs "a2kay doctor"
    Then the output contains "model_budget_exhausted"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 1, "exhausted": 1}}}
      """

    Examples:
      | runtime                                         | provider_exit | first_status |
      | the owner runs "a2kay admin trust_vault"          | 0             | success      |
      | the owner runs "a2kay admin trust_vault"          | 1             | failed       |
      | the vault is served with its job runtime         | 0             | success      |
      | the vault is served with its job runtime         | 1             | failed       |

  @subprocess @net @spec:llm-adapter
  Scenario Outline: A run by hand may make more model calls than the daily ceiling, bounded and still counted
    Given the owner puts the file ".a2kay/jobs/model_probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "model-probe", "needs": ["llm"]}
      def run(ctx, args):
          made = 0
          label = args.get("label", "first")
          for index in range(3):
              try:
                  ctx.llm.complete(f"Summarize fictional harbor meeting {label} {index}.")
              except Exception:
                  break
              made += 1
          return made
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "A fictional summary."}
      """
    And the owner runs "a2kay admin trust_vault"
    And <runtime>
    When the owner runs "a2kay admin run_job --name model-probe --max-model-calls 2"
    Then the last run of "model-probe" field "result" is "2"
    When the owner runs "a2kay admin run_job --name model-probe --args '{"label": "second"}'"
    Then the last run of "model-probe" field "result" is "0"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 2, "exhausted": 1}}}
      """

    Examples:
      | runtime                                  |
      | the owner runs "a2kay admin trust_vault" |
      | the vault is served with its job runtime |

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

  @subprocess @net @spec:llm-adapter @spec:asks @bug:a2kay-ypd8
  Scenario: A provider setup failure is durable and announced with its fix after restart
    Given the owner puts the file ".a2kay/jobs/model_probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "model-probe", "needs": ["llm"]}
      def run(ctx):
          return ctx.llm.complete("Summarize a fictional harbor meeting.")
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        provider: made-up
        daily_attempt_limits:
          model-probe: 1
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "result" matches:
      """
      {"diagnostic": {"code": "no_provider", "retryable": false}}
      """
    And the last run of "model-probe" field "result.traceback" contains "NoProviderError"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item
    And the result field "notices" contains "model-probe"
    And the result field "notices" contains "claude-code-cli"
    When the agent reads "ask/1"
    And the owner runs "a2kay admin run_job --name model-probe"
    Then the entity "ask/1" field "meta.version" is "$version_read"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item
    And the result field "notices" has 0 items
    When the server stops
    And the server starts
    And the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "notices" contains "model-probe"
    And the result field "notices" contains "claude-code-cli"

    When the agent calls "update" with:
      """
      {"ref": "ask/1", "fields": {"answer": "acknowledged"}}
      """
    And the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "status" is "failed"
    And the entity "ask/1" field "fields.answer" is not set
    And the entity "ask/1" field "fields.payload.occurrences" is not set

  Scenario: A job that never ran has no outcome yet
    When the owner runs "a2kay admin job_status --name tally"
    Then the exit code is "0"
    And the job "tally" run count is "0"

  @subprocess @net @spec:llm-adapter @spec:asks
  Scenario: A real successful job resolves its previous setup question without enabling anything else
    Given the owner puts the file ".a2kay/jobs/model_probe.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "model-probe", "needs": ["llm"]}
      def run(ctx):
          return ctx.llm.complete("Summarize a fictional harbor meeting.")
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        provider: made-up
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime
    When the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "status" is "failed"
    When the agent calls "update" with:
      """
      {"ref": "ask/1", "fields": {"answer": "acknowledged"}}
      """
    Then the entity "ask/1" field "fields.answer" is "acknowledged"
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          model-probe: 1
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "A fictional summary."}
      """
    When the owner runs "a2kay admin run_job --name model-probe"
    Then the last run of "model-probe" field "status" is "success"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "total" is "0"
    And the job "tally" run count is "0"
