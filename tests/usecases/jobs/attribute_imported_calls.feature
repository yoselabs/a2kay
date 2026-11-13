@owner @spec:call-import
Feature: Link each imported call to the projects it is about, with the evidence
  The `attribute-calls` job reads a call's calendar title and what is said in it. A project the title names, or the
  call names three times in two turns, is linked with its evidence (status `auto`). A project named once or twice is
  an ask for the owner, never a link. An answer is remembered: a rejected link is not proposed again.

  Background:
    Given a fresh vault served over MCP
    And a calls folder is set
    And a project "Acme harbor" with id "acme" and body:
      """
      ## Plan
      Berth the cranes.
      """
    And a project "Fabrikam berth" with:
      """
      {"id": "fabrikam", "fields": {"aliases": ["Fabrikam"]}, "body": "## Plan\nConfirm the berth.\n"}
      """
    And the owner puts the file "call.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-06T10:00:00Z'
      status: ok
      audio:
        duration_sec: 1800
      calendar:
        - title: 'Acme harbor sync'
          scheduled_start_sec: 0
          scheduled_end_sec: 1800
      ---
      [00:04] others: Sam here, the cranes are booked for Friday.

      [00:09] me: Good, Fabrikam confirmed the berth.
      """
    And the job "import-calls" runs with:
      """
      {}
      """

  Scenario: A title that names a project links it with its evidence, and a name said once is only asked about
    When the job "attribute-calls" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"attributed": 1, "linked": 1, "asked": 1}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {
        "fields": {
          "projects": [{"ref": "project/acme"}],
          "attributions": [
            {"target": {"ref": "project/acme"}, "method": "title", "status": "auto"},
            {"target": {"ref": "project/fabrikam"}, "method": "mentions", "count": 1, "status": "proposed"}
          ]
        }
      }
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.attribution" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.projects" has 1 items

  Scenario: An owner's no is remembered, so the project is not proposed again
    Given the job "attribute-calls" runs with:
      """
      {}
      """
    When the owner answers the ask "Is Acme harbor sync, 2026-10-06 10:00:00Z about Fabrikam berth?" with "no"
    And the job "attribute-calls" runs with:
      """
      {}
      """
    Then the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"attributions": [{"target": {"ref": "project/acme"}, "status": "auto"}, {"target": {"ref": "project/fabrikam"}, "status": "rejected"}]}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.projects" has 1 items
    When the job "attribute-calls" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"attributed": 0, "linked": 0, "asked": 0}
      """

  Scenario: An owner's yes links the proposed project and confirms its row
    Given the job "attribute-calls" runs with:
      """
      {}
      """
    When the owner answers the ask "Is Acme harbor sync, 2026-10-06 10:00:00Z about Fabrikam berth?" with "yes"
    And the job "attribute-calls" runs with:
      """
      {}
      """
    Then the result field "answered" is "1"
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {
        "fields": {
          "projects": [{"ref": "project/acme"}, {"ref": "project/fabrikam"}],
          "attributions": [{"target": {"ref": "project/acme"}, "status": "auto"}, {"target": {"ref": "project/fabrikam"}, "status": "confirmed"}]
        }
      }
      """
