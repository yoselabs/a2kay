@owner @net @subprocess @spec:serve-single-owner @spec:owner-web-ui
Feature: Read the vault over the server's owner API
  The owner's web UI (ADR 0078) reads through one local HTTP/JSON surface that calls the same
  read verbs an agent does. It takes no token and never writes: v1 is read-only.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "7", "body": "Notes on Harbor migration.\n"}
      """

  Scenario: The owner's browser reads an entity and finds it
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "project/7"}
      """
    Then the server status is "200"
    And the result field "title" is "Harbor migration"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "project"}
      """
    Then the server status is "200"
    And the result field "items.0.ref" is "project/7"

  Scenario: The owner's browser reads a long body whole; an agent keeps the budgeted read
    Given a doc "Harbor call transcript" with id "20" and a long body:
      """
      <filler 40000> the anchor is rusty
      """
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "doc/20"}
      """
    Then the server status is "200"
    And the result field "meta.truncated" is "true"
    And the result field "body" does not contain "the anchor is rusty"
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "doc/20", "full": true}
      """
    Then the server status is "200"
    And the result field "meta.truncated" is not set
    And the result field "body" contains "the anchor is rusty"
    When the agent calls "read" with:
      """
      {"ref": "doc/20", "full": true}
      """
    Then the call is refused with "unknown_argument"

  Scenario: A private entity is a typed refusal that names the ref and nothing else, and a find lists it as a stub
    Given the vault's config turns sensitivity on
    When the HTTP server restarts
    And the agent calls "create" with:
      """
      {"type": "person", "title": "Ada Quill", "id": "ada-quill", "fields": {"sensitivity": "private"}, "body": "Keeps a ledger.\n"}
      """
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "person/ada-quill"}
      """
    Then the server status is "403"
    And the page is served as "application/problem+json"
    And the result field "code" is "private_withheld"
    And the result field "details.ref" is "person/ada-quill"
    And the result field "fields" is not set
    And the result field "body" is not set
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "person", "text": "Ada Quill"}
      """
    Then the server status is "200"
    And the result field "items.0.ref" is "person/ada-quill"
    And the result field "items.0.withheld" is "true"
    And the result field "items.0.fields" is not set

  Scenario: A verb that writes is not on the API
    When the owner's browser asks for "entity_create" over the server's API:
      """
      {"type": "project", "title": "Not allowed", "id": "8"}
      """
    Then the server status is "404"
    And "project/8" does not exist

  Scenario: A flat read is answered 304 until the vault changes, then fresh
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "project/7"}
      """
    Then the server status is "200"
    When the owner's browser asks for "entity_read" again with the ETag it kept until it is answered 304:
      """
      {"ref": "project/7"}
      """
    Then the server status is "304"
    Given the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor extension", "id": "8"}
      """
    When the owner's browser asks for "entity_read" again with the ETag it kept:
      """
      {"ref": "project/7"}
      """
    Then the server status is "200"

  Scenario: What the running server says is never answered 304
    When the owner's browser asks for "admin_health" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    When the owner's browser asks for "admin_health" again with the ETag it kept:
      """
      {}
      """
    Then the server status is "200"

  Scenario: A failed read is a typed problem with the status its error declares
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "project/nope"}
      """
    Then the server status is "404"
    And the page is served as "application/problem+json"
    And the result field "code" is "not_found"

  @bug:a2kay-qh19
  Scenario Outline: A page from elsewhere can neither read the vault nor load the UI: <who>
    When the owner's browser asks for "entity_read" over the server's API <who>:
      """
      {"ref": "project/7"}
      """
    Then the server status is "<status>"
    When the owner's browser asks for "graph_query" over the server's API <who>:
      """
      {"type": "project"}
      """
    Then the server status is "<status>"
    When the owner's browser opens "/ui/" <who>
    Then the server status is "<status>"
    When the owner's browser opens "/ui/app.js" <who>
    Then the server status is "<status>"

    Examples:
      | who                                     | status |
      | as host "evil.example:$PORT"            | 421    |
      | from origin "http://evil.example"       | 403    |
      | from origin "http://127.0.0.1.evil.example:$PORT" | 403 |
      | from a page on another site             | 403    |

  @bug:a2kay-qh19
  Scenario: The UI's own page, on the server's address, reads the vault and loads the UI
    When the owner's browser asks for "entity_read" over the server's API from the UI's own page:
      """
      {"ref": "project/7"}
      """
    Then the server status is "200"
    And the result field "title" is "Harbor migration"
    When the owner's browser opens "/ui/" from the UI's own page
    Then the server status is "200"
    When the owner's browser opens "/ui/" as host "localhost:$PORT"
    Then the server status is "200"

  Scenario: The owner's browser lists the proposed tasks of calls, soonest due first
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "Owed.", "fields": {"status": "proposed", "owed_by": "me", "due": "2026-10-10", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Chase the buoys", "body": "Owed.", "fields": {"status": "proposed", "owed_by": "others", "due": "2026-10-12", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "where": {"status": "@live"}, "order": "when", "fields": ["owed_by", "status"]}
      """
    Then the server status is "200"
    And the result field "total" is "2"
    And the result field "items.*.title" is "Send the tide report, Chase the buoys"
    And the result field "items.0.fields.status" is "proposed"

  Scenario Outline: The problems dashboard reads <verb> over the API
    When the owner's browser asks for "<verb>" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "<field>" is "<value>"

    Examples:
      | verb                 | field            | value     |
      | admin_health         | vault_writable   | true      |
      | admin_instance_info  | node_count       | 1         |
      | admin_history_status | history.state    | untracked |
      | graph_validate_vault | summary.broken_ref | 0       |
      | graph_doctor         | summary.broken_ref | 0       |

  @bundled_jobs @bug:a2kay-lsdg.37
  Scenario: The problems digest counts what the lists hold, each count with when it was taken
    Given the owner puts the file "Stray/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      aliases: [Harbor migration]
      ---
      The crew said \"the pier is done\" on Friday.
      """
    When the owner's browser asks for "admin_problems" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "findings.warn" is "1"
    And the result field "broken_refs.count" is "0"
    And the result field "broken_refs.checked_at" ends with "Z"
    And the result field "findings.checked_at" ends with "Z"
    And the result field "pending.count" is "0"
    And the result field "embedding.checked_at" ends with "Z"

  @bundled_jobs
  Scenario Outline: The problems dashboard reads the pipeline: <verb>
    When the owner's browser asks for "<verb>" over the server's API:
      """
      <arguments>
      """
    Then the server status is "200"
    And the result field "<field>" is "<value>"

    Examples:
      | verb             | arguments               | field         | value        |
      | admin_list_jobs  | {}                      | 0.name        | adopt-inbox  |
      | admin_job_status | {"name": "never-run"}   | found         | false        |

  Scenario: The problems dashboard reads the projection queue, empty when nothing waits
    When the owner's browser asks for "graph_pending" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result has 0 items

  Scenario: The owner opens the UI and its pages load
    When the owner's browser opens "/ui/"
    Then the server status is "200"
    And the page is served as "text/html"
    And the page says "a2kay"
    And the page does not say "Delete"
    When the owner's browser opens "/ui/app.js"
    Then the server status is "200"
    And the page is served as "text/javascript"
    When the owner's browser opens "/"
    Then the server status is "307"
    And the browser is sent to "/ui/"
    When the owner's browser opens "/e/doc/q3-notes"
    Then the server status is "307"
    And the browser is sent to "/ui/e/doc/q3-notes"
    When the owner's browser opens "/ui/e/doc/q3-notes"
    Then the server status is "200"
    And the page is served as "text/html"
    And the page says "a2kay"

  Scenario: The UI answers 404 for a file it does not have
    When the owner's browser opens "/ui/nothing.js"
    Then the server status is "404"
    When the owner's browser opens "/ui/app.js"
    Then the server status is "200"

  Scenario: The owner's browser reads the open asks and the tasks of a board
    Given the agent calls "create" with:
      """
      {"type": "task", "title": "Survey the berths", "parent": "project/7", "body": "Walk the quay.\n", "fields": {"status": "doing", "urgency": "today", "owed_by": "me"}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Book the pilot boat", "parent": "project/7", "body": "Call.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "ask", "title": "Archive the Harbor migration?", "fields": {"asked_by": "housekeeping", "options": ["yes", "no"], "about": ["project/7"]}}
      """
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "fields": ["status", "urgency", "owed_by"], "limit": 200}
      """
    Then the server status is "200"
    And the result field "total" is "2"
    And the result field "items.*.fields.status" is "doing, open"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "ask", "limit": 200}
      """
    Then the result field "items.0.title" is "Archive the Harbor migration?"
    When the owner's browser asks for "entity_read" over the server's API:
      """
      {"ref": "ask/1"}
      """
    Then the result field "fields.asked_by" is "housekeeping"
    And the result field "fields.options" is "yes, no"

  @bug:a2kay-lsdg.23 @spec:time-and-order
  Scenario: A task's due date is no write: the year's activity counts what was written, on UTC days, never after today
    Given the agent calls "create" with:
      """
      {"type": "task", "title": "Survey the berths", "parent": "project/7", "body": "Walk the quay for [[project/7]].\n", "fields": {"due": "2099-03-04"}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "File the old permit", "parent": "project/7", "body": "Overdue.\n", "fields": {"due": "2000-01-02"}}
      """
    When the owner's browser asks for "graph_activity" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result matches:
      """
      {"kinds": {"task": 2, "project": 1}}
      """
    And the result field "days" contains "task"
    And the result field "days" does not contain "2099"
    And the result field "days" does not contain "2000"
    And the result field "months" does not contain "2099"
    And the result field "months" does not contain "2000"
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"since": "2099-01-01"}
      """
    Then the result field "items.*.ref" is ""
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"since": "2000-01-01", "type": "task"}
      """
    Then the result field "items" has 2 items
    When the owner's browser asks for "graph_overview" over the server's API:
      """
      {"min_degree": 1}
      """
    Then the server status is "200"
    And the result field "dates" contains "2099-03-04"

  Scenario: The owner's browser reads what a container holds and where an entity sits
    Given the agent calls "create" with:
      """
      {"type": "task", "title": "Survey the berths", "parent": "project/7", "body": "Walk the quay.\n"}
      """
    When the owner's browser asks for "graph_contains" over the server's API:
      """
      {"type": "project", "id": "7", "transitive": false}
      """
    Then the server status is "200"
    And the result field "0.title" is "Survey the berths"
    When the owner's browser asks for "graph_contained_in" over the server's API:
      """
      {"type": "task", "id": "1"}
      """
    Then the result field "0.target_uri" is "kay://entity/project/7"

  Scenario: The owner's browser walks the catalog of kinds by plugin and group
    When the owner's browser asks for "meta_intro" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "catalog.items.*.name" is "core, kernel, owner"
    When the owner's browser asks for "meta_intro" over the server's API:
      """
      {"plugin": "kernel", "group": "work"}
      """
    Then the result field "catalog.items.*.name" is "list, list_item, project, research, stage, task"

  Scenario: The owner's browser reads the tasks of calls, done ones too, to place them in time
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "Owed.", "fields": {"status": "proposed", "owed_by": "me", "due": "2026-10-10", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Book the pilot boat", "body": "Owed.", "fields": {"status": "done", "owed_by": "others", "due": "2026-10-08", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "order": "when", "fields": ["status", "owed_by"], "limit": 200}
      """
    Then the server status is "200"
    And the result field "total" is "2"
    And the result field "items.*.fields.status" is "done, proposed"
    And the result field "items.0.when" is "2026-10-08"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "where": {"status": "@done"}, "fields": ["status"]}
      """
    Then the result field "items.*.title" is "Book the pilot boat"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "conversation", "limit": 200}
      """
    Then the result field "items.0.title" is "Harbor weekly"

  Scenario: The owner's browser reads the due date of a task on its row
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "Owed.", "fields": {"status": "proposed", "due": "2026-10-10", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Chase the buoys", "body": "Owed.", "fields": {"status": "proposed", "due": "2026-10-12", "due_approximate": true, "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "order": "when", "fields": ["due", "due_approximate"], "limit": 200}
      """
    Then the server status is "200"
    And the result field "items.*.fields.due" is "2026-10-10, 2026-10-12"

  Scenario: The owner's browser orders a queue soonest due first with the undated last, and counts what is overdue
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Chase the buoys", "body": "Owed.", "fields": {"status": "proposed", "due": "2026-10-12", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "Owed.", "fields": {"status": "proposed", "due": "2026-10-10", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Tidy the quay", "body": "Owed.", "fields": {"status": "proposed", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Book the pilot boat", "body": "Owed.", "fields": {"status": "done", "due": "2026-10-05", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "where": {"status": "@live"}, "order": "when", "fields": ["due"]}
      """
    Then the server status is "200"
    And the result field "items.*.title" is "Send the tide report, Chase the buoys, Tidy the quay"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "task", "where": {"status": "@live", "due<": "2026-10-11"}, "counts": ["status"], "limit": 0}
      """
    Then the server status is "200"
    And the result field "total" is "1"
    And the result matches:
      """
      {"counts": [{"field": "status", "values": [{"value": "proposed", "count": 1}]}]}
      """

  Scenario: The owner's browser learns which kinds can hold others
    When the owner's browser asks for "ontology_list_types" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "0.name" is "ask"
    And the result field "0.shape" is "leaf"

  Scenario: The owner's browser reads the whole ontology as the UI needs it
    When the owner's browser asks for "ontology_ui" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "kinds.*.name" contains "conversation"
    And the result field "kinds.*.name" contains "person"

  Scenario: An open ask is a Triage queue item placed on its day, and it is answered out of the queue
    Given the agent calls "create" with:
      """
      {"type": "ask", "title": "Was this one call?", "fields": {"asked_by": "housekeeping", "options": ["yes", "no"], "on": "2026-10-26T17:05:23Z"}}
      """
    When the owner's browser asks for "ontology_ui" over the server's API:
      """
      {}
      """
    Then the server status is "200"
    And the result field "kinds.0.name" is "ask"
    And the result field "kinds.0.ui.queue.empty" is "answer"
    And the result field "kinds.0.time" is "on"
    When the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "ask", "fields": ["answer"], "order": "when"}
      """
    Then the result field "items.0.title" is "Was this one call?"
    And the result field "items.0.when" is "2026-10-26T17:05:23Z"
    When the owner answers the ask "Was this one call?" with "yes"
    And the owner's browser asks for "graph_query" over the server's API:
      """
      {"type": "ask", "fields": ["answer"], "order": "when"}
      """
    Then the result field "items.0.fields.answer" is "yes"
