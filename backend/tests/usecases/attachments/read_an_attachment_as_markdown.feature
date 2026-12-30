@scheduler @agent @spec:attachment-projection @spec:attachment-pipeline @spec:vault-search @bundled_jobs
Feature: Read an attachment as Markdown
  Every attachment a converter reads, on any kind, gets a Markdown projection written beside it by
  the server, so an agent reads a deck or a PDF in windows and search finds what it says (ADR 0054).

  Background:
    Given a fresh vault served over MCP, with sensitivity on
    And a local file "pier-brief.html" containing:
      """
      <html><body><h1>Pier brief</h1><p>Berth four opens in May.</p></body></html>
      """

  Scenario: An attachment waits for its projection, then the agent reads it as Markdown and finds it
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    Then the entity "source/pier-brief" field "meta.attachments.0.projection.status" is "pending"
    When the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/source/pier-brief"]}
      """
    Then the entity "source/pier-brief" matches:
      """
      {"meta": {"attachments": [{"name": "pier-brief.html", "projection": {"status": "done", "file": "pier-brief.html.md"}}]}}
      """
    When the agent reads attachment "pier-brief.html" of "source/pier-brief" as text
    Then the result field "text" contains "Berth four opens in May."
    And the result field "projection" is "pier-brief.html.md"
    When the agent reads "source/pier-brief"
    Then the section text does not contain "Berth four opens in May."
    When the agent finds "berth"
    Then the first result is "source/pier-brief"
    And the result field "items.0.passages.0.attachment" is "pier-brief.html"

  @bug:a2kay-ba8o.42
  Scenario Outline: The version an agent holds from before the projection job ran is still accepted after it
    Given a local file "harbor-notes.txt" containing:
      """
      Berth five is closed.
      """
    And the agent calls "create" with:
      """
      {"type": "source", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    Given the agent has read "source/pier-brief"
    When the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/source/pier-brief"]}
      """
    And the agent calls "<verb>" with:
      """
      <arguments>
      """
    Then the result field "ref" is "source/pier-brief"

    Examples:
      | verb   | arguments                                                                                    |
      | update | {"ref": "source/pier-brief", "version": "$version_read", "title": "Pier brief, May"}   |
      | update | {"ref": "source/pier-brief", "version": "$version_read", "attach": "harbor-notes.txt"}       |
      | delete | {"ref": "source/pier-brief", "version": "$version_read"}                                     |

  Scenario: Before the job has run, reading the attachment as text says its projection is pending
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the agent calls "attachment" with:
      """
      {"ref": "doc/pier-brief", "name": "pier-brief.html", "format": "text"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.projection" is "pending"

  @bug:a2kay-qm52
  Scenario Outline: A failed conversion exposes a code instead of the converter's diagnostic
    Given a local file "zephyr-secret.pdf" containing:
      """
      This fictional file is not a PDF.
      """
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Fictional scan", "id": "fictional-scan", "attach": {"local_file": "zephyr-secret.pdf"}}
      """
    And the job "project-attachment" runs with:
      """
      <args>
      """
    And the agent reads "source/fictional-scan"
    Then the result field "meta.attachments.0.projection.reason" is "conversion_failed"
    And the result field "meta.attachments.0.projection.reason" does not contain "zephyr-secret"

    Examples:
      | args                                                    |
      | {}                                                      |
      | {"node_uris": ["kay://entity/source/fictional-scan"]}     |

  Scenario: A file no converter reads says so, and the job leaves it alone
    Given a local file "foghorn.mp3" of 1 MiB of random bytes
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Foghorn recording", "attach": {"local_file": "foghorn.mp3"}}
      """
    Then the result field "ref" starts with "inbox/"
    And the entity "inbox/1" matches:
      """
      {"meta": {"attachments": [{"name": "foghorn.mp3", "projection": {"status": "none", "reason": "no_converter"}}]}}
      """
    When the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/inbox/1"]}
      """
    Then the result field "results" has 0 items

  Scenario: A text attachment reads as itself and has no projection
    Given a local file "berth-notes.md" containing:
      """
      Berth four needs new fenders.
      """
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Berth notes", "id": "berth-notes", "attach": {"local_file": "berth-notes.md"}}
      """
    Then the entity "source/berth-notes" field "meta.attachments.0.projection" is not set
    When the agent reads attachment "berth-notes.md" of "source/berth-notes" as text
    Then the result field "text" contains "new fenders"
    And the result field "projection" is not set
    When the agent finds "fenders"
    Then the first result is "source/berth-notes"

  Scenario: An attachment whose stored bytes are not the recorded ones is not projected
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the attachment file "doc/pier-brief/pier-brief.html" is a git-lfs pointer
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/doc/pier-brief"]}
      """
    Then the entity "doc/pier-brief" matches:
      """
      {"meta": {"attachments": [{"projection": {"status": "failed", "reason": "attachment_unverified"}}]}}
      """
    When the agent finds "berth"
    Then nothing is found

  Scenario: A projected attachment is left alone when the job runs for it again
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/doc/pier-brief"]}
      """
    And the agent reads "doc/pier-brief"
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/doc/pier-brief"]}
      """
    Then the result field "results" has 0 items
    And the entity "doc/pier-brief" field "meta.version" is "$version_read"

  Scenario: The backstop sweep projects every attachment still pending, whatever holds it
    Given a local file "dock-memo.html" containing:
      """
      <html><body><p>Dock lighting is due in June.</p></body></html>
      """
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the agent calls "create" with:
      """
      {"type": "source", "title": "Dock memo", "id": "dock-memo", "attach": {"local_file": "dock-memo.html"}}
      """
    And the job "project-attachment" runs with:
      """
      {}
      """
    Then the entity "doc/pier-brief" field "meta.attachments.0.projection.status" is "done"
    And the entity "source/dock-memo" field "meta.attachments.0.projection.status" is "done"

  Scenario: An attachment cannot take the name of another one's projection
    Given a local file "pier-brief.html.md" containing:
      """
      Not the projection.
      """
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "doc/pier-brief", "attach": {"local_file": "pier-brief.html.md"}}
      """
    Then the call is refused with "attachment_name_collision"
    And "doc/pier-brief" has 1 attachment

  @bug:a2kay-dqi8
  Scenario: A deleted entity in a reactive batch does not prevent the next projection
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/ask/deleted", "kay://entity/source/pier-brief"]}
      """
    Then the entity "source/pier-brief" field "meta.attachments.0.projection.status" is "done"

  @bug:a2kay-dqi8
  Scenario Outline: Withheld content leaves an owner question and the public attachment is still projected
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Private brief", "id": "private-brief", "fields": {"sensitivity": "<level>"}}
      """
    And the agent calls "create" with:
      """
      {"type": "source", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html"}}
      """
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/source/private-brief", "kay://entity/source/pier-brief"]}
      """
    Then the entity "source/pier-brief" field "meta.attachments.0.projection.status" is "done"
    And the entity "ask/1" field "fields.payload.code" is "<code>"
    And the entity "ask/1" field "fields.about" is not set

    Examples:
      | level      | code             |
      | private    | private_withheld |
      | restricted | restricted       |
