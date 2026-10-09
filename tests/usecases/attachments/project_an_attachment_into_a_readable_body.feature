@scheduler @agent @spec:attachment-projection @spec:attachment-pipeline @spec:managed-region
Feature: Project an attachment into a readable body
  An artifact's source file is converted into the managed part of its body, so it can be read and found.

  Background:
    Given a fresh vault served over MCP
    And a local file "pier-brief.html" containing:
      """
      <html><body><h1>Pier brief</h1><p>Berth four opens in May.</p></body></html>
      """

  @known_bug:a2kay-tbln
  Scenario: A new artifact waits for projection, then the job fills its body
    When the agent calls "create" with:
      """
      {"type": "artifact", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html", "role": "source"}}
      """
    Then the entity "artifact/pier-brief" field "meta.projection.status" is "pending"
    When the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/artifact/pier-brief"]}
      """
    Then the entity "artifact/pier-brief" field "meta.projection.status" is "done"
    When the agent reads "artifact/pier-brief"
    Then the section text contains "Berth four opens in May."
    When the agent finds "berth"
    Then the first result is "artifact/pier-brief"

  Scenario: A source the converter cannot read is marked failed and the artifact is kept
    Given a local file "foghorn.mp3" of 1 MiB of random bytes
    When the agent calls "create" with:
      """
      {"type": "artifact", "title": "Foghorn recording", "id": "foghorn", "attach": {"local_file": "foghorn.mp3", "role": "source"}}
      """
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/artifact/foghorn"]}
      """
    Then the entity "artifact/foghorn" field "meta.projection.status" is "failed"
    And "artifact/foghorn" has attachment "foghorn.mp3" of type "audio/mpeg"

  Scenario: A source whose stored bytes are not the recorded ones is not projected
    When the agent calls "create" with:
      """
      {"type": "artifact", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html", "role": "source"}}
      """
    And the attachment file "artifact/pier-brief/pier-brief.html" is a git-lfs pointer
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/artifact/pier-brief"]}
      """
    Then the entity "artifact/pier-brief" matches:
      """
      {"meta": {"projection": {"status": "failed", "reason": "attachment_unverified"}}}
      """
    When the agent reads "artifact/pier-brief"
    Then the section text does not contain "Berth four opens in May."

  Scenario: A projected artifact is left alone when the job runs for it again
    When the agent calls "create" with:
      """
      {"type": "artifact", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html", "role": "source"}}
      """
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/artifact/pier-brief"]}
      """
    And the agent reads "artifact/pier-brief"
    And the job "project-attachment" runs with:
      """
      {"node_uris": ["kay://entity/artifact/pier-brief"]}
      """
    Then the entity "artifact/pier-brief" field "meta.version" is "$version_read"

  Scenario: The backstop sweep projects every artifact still pending
    Given a local file "dock-memo.html" containing:
      """
      <html><body><p>Dock lighting is due in June.</p></body></html>
      """
    When the agent calls "create" with:
      """
      {"type": "artifact", "title": "Pier brief", "id": "pier-brief", "attach": {"local_file": "pier-brief.html", "role": "source"}}
      """
    And the agent calls "create" with:
      """
      {"type": "artifact", "title": "Dock memo", "id": "dock-memo", "attach": {"local_file": "dock-memo.html", "role": "source"}}
      """
    And the job "project-attachment" runs with:
      """
      {}
      """
    Then the entity "artifact/pier-brief" field "meta.projection.status" is "done"
    And the entity "artifact/dock-memo" field "meta.projection.status" is "done"
