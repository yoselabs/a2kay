@agent @spec:entity-crud @spec:entity-attachments @spec:id-links
Feature: File a conversation and link the project it was about
  An agent keeps people talking (a call, a meeting, a chat thread, an email thread) as one
  conversation linked to the project it was about: the body is our minutes, the transcript or
  export a record attachment, so the project shows every conversation that touched it.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "transcript.jsonl" containing:
      """
      {"speaker": "Ana Ortiz", "text": "We ship on Friday."}
      {"speaker": "Ben Ruiz", "text": "Agreed."}
      """
    And a local file "2026-10-06_10-00-00Z.transcript.md" containing:
      """
      [00:00] S1: We ship on Friday.
      [00:04] S2: Agreed, the cranes are ready.
      """

  Scenario: The agent files a recorded call with its minutes and transcript, and the project shows it
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z",
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": ["project/7"],
          "records": [
            {"file": "2026-10-06_10-00-00Z_mic.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z.transcript.md", "kind": "transcript", "produced_by": "a speech model"}
          ],
          "speakers": [{"label": "S1", "basis": "named herself at 00:00"}]
        },
        "body": "## Summary\nThe harbor ships on Friday.\n\n## Decisions & agreements\n- Ship on Friday.\n",
        "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}
      }
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {
        "fields": {
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": [{"ref": "project/7", "title": "Harbor migration"}]
        },
        "meta": {"attachments": [{"name": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}]}
      }
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.records.1.kind" is "transcript"
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment
    And the entity "project/7" matches:
      """
      {"links": [{"dir": "in", "ref": "conversation/2026-10-06_10-00-00Z", "edge": "projects"}]}
      """
    When the agent finds "cranes"
    Then the first result is "conversation/2026-10-06_10-00-00Z"

  Scenario: A chat thread and an email thread are conversations too, and one find spans every medium
    Given a local file "2026-10-01_08-15-00Z.chat.md" containing:
      """
      [2026-10-01 08:15] @robin_v: Are the cranes booked?
      [2026-10-02 17:40] @sam: Booked for Friday.
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread",
        "fields": {
          "medium": "chat",
          "channel": "Telegram",
          "thread": "Harbor crew",
          "started_at": "2026-10-01T08:15:00Z",
          "ended_at": "2026-10-02T17:40:00Z",
          "projects": ["project/7"],
          "records": [{"file": "2026-10-01_08-15-00Z.chat.md", "kind": "chat"}],
          "speakers": [{"label": "@robin_v", "basis": "sender"}],
          "minutes": "pending"
        },
        "attach": {"local_file": "2026-10-01_08-15-00Z.chat.md", "role": "transcript"}
      }
      """
    Then the result field "ref" is "conversation/2026-10-01_08-15-00Z"
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Tide gauge quote",
        "fields": {"medium": "email", "channel": "Gmail", "thread": "Tide gauge quote", "started_at": "2026-10-03T09:00:00Z", "ended_at": "2026-10-03T09:30:00Z", "records": [{"file": "quote.eml", "kind": "email", "stored": false}]},
        "body": "## Summary\nThe vendor quoted the gauges.\n"
      }
      """
    Then the result field "ref" is "conversation/2026-10-03_09-00-00Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the entity "conversation/2026-10-06_10-00-00Z" field "fields.medium" is "call"
    When the agent calls "find" with:
      """
      {"type": "conversation", "order": "when"}
      """
    Then the results are "conversation/2026-10-01_08-15-00Z, conversation/2026-10-03_09-00-00Z, conversation/2026-10-06_10-00-00Z"
    When the agent calls "find" with:
      """
      {"type": "conversation", "where": {"medium": "chat"}}
      """
    Then the results are "conversation/2026-10-01_08-15-00Z"

  @bug:a2kay-wl94.17
  Scenario: A conversation filed again is told of the one already on file, by its transcript or by its start and participants
    Given the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Ana Ortiz", "Ben Ruiz"]},
        "body": "## Summary\nWe ship on Friday.\n",
        "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}
      }
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly, second filing",
        "id": "2026-10-07_09-00-00Z",
        "fields": {"started_at": "2026-10-07T09:00:00Z"},
        "body": "## Summary\nThe same call, filed again.\n",
        "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}
      }
      """
    Then the result field "ref" is "conversation/2026-10-07_09-00-00Z"
    And the result field "warnings" contains "near_duplicate: conversation/2026-10-06_10-00-00Z"
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly, from the calendar",
        "id": "2026-10-06_10-00-01Z",
        "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["ben ruiz", "Cleo Park"]},
        "body": "## Summary\nThe same call, from the invite.\n"
      }
      """
    Then the result field "warnings" contains "near_duplicate: conversation/2026-10-06_10-00-00Z"
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Same hour, other people",
        "id": "2026-10-06_10-00-02Z",
        "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Dev Rao"]},
        "body": "## Summary\nAnother call at the same instant.\n"
      }
      """
    Then the result field "warnings" does not contain "near_duplicate"

  @bug:a2kay-s9ix.1
  Scenario: intro tells the agent to file a pasted conversation at once
    When the agent calls "intro" with:
      """
      {"kinds": ["conversation"], "purpose": "write"}
      """
    Then the result field "kinds.0.guidance" contains "without asking"
    And the result is under 5700 bytes

  @bug:a2kay-s9ix.3
  Scenario: A later chunk of a chat on file is told of the earlier one, and unrelated chats are not
    Given the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread",
        "fields": {
          "medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "participants": ["Dana Reyes"],
          "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T17:00:00Z", "minutes": "pending"
        },
        "transcript": "[08:15:00] dana: Are the cranes booked?\n[17:00:00] sam: Booked for Friday."
      }
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread, later",
        "fields": {
          "medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "participants": ["Dana Reyes"],
          "started_at": "2026-10-05T09:00:00Z", "ended_at": "2026-10-05T10:00:00Z", "minutes": "pending"
        },
        "transcript": "[09:00:00] dana: Friday is moved to Monday."
      }
      """
    Then the result field "warnings" contains "later_chunk"
    And the result field "warnings" contains "conversation/2026-10-01_08-15-00Z"
    And the result field "warnings" contains "[gap: nothing held between 2026-10-01T17:00:00Z and 2026-10-05T09:00:00Z]"
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "title": "Another channel",
        "fields": {
          "medium": "chat", "channel": "Slack", "thread": "Harbor crew", "participants": ["Dana Reyes"],
          "started_at": "2026-10-06T09:00:00Z", "ended_at": "2026-10-06T10:00:00Z", "minutes": "pending"
        }
      }
      """
    Then the result field "warnings" does not contain "later_chunk"
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "title": "A call with the same person",
        "fields": {"medium": "call", "participants": ["Dana Reyes"], "started_at": "2026-10-06T12:00:00Z", "minutes": "pending"}
      }
      """
    Then the result field "warnings" does not contain "later_chunk"
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "title": "Another person",
        "fields": {
          "medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "participants": ["Ana Ortiz"],
          "started_at": "2026-10-07T09:00:00Z", "ended_at": "2026-10-07T10:00:00Z", "minutes": "pending"
        }
      }
      """
    Then the result field "warnings" does not contain "later_chunk"
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "title": "Weeks later",
        "fields": {
          "medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "participants": ["Dana Reyes"],
          "started_at": "2026-10-25T09:00:00Z", "ended_at": "2026-10-25T10:00:00Z", "minutes": "pending"
        }
      }
      """
    Then the result field "warnings" does not contain "later_chunk"

  Scenario: A chat goes in finished with its thread and its text, and a fuller export replaces the text
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread",
        "fields": {
          "medium": "chat",
          "channel": "Telegram",
          "thread": "Harbor crew",
          "started_at": "2026-10-01T08:15:00Z",
          "ended_at": "2026-10-01T17:00:00Z",
          "projects": ["project/7"],
          "minutes": "pending"
        },
        "transcript": "[08:15:00] robin: Are the cranes booked?\n[17:00:00] sam: Booked for Friday."
      }
      """
    Then the result field "ref" is "conversation/2026-10-01_08-15-00Z"
    And "conversation/2026-10-01_08-15-00Z" has attachment "2026-10-01_08-15-00Z.transcript.md" of type "text/markdown"
    And the entity "conversation/2026-10-01_08-15-00Z" matches:
      """
      {"meta": {"attachments": [{"name": "2026-10-01_08-15-00Z.transcript.md", "role": "transcript"}]}}
      """
    When the agent calls "update" with:
      """
      {
        "ref": "conversation/2026-10-01_08-15-00Z",
        "fields": {"ended_at": "2026-10-03T09:00:00Z"},
        "transcript": "[08:15:00] robin: Are the cranes booked?\n[17:00:00] sam: Booked for Friday.\n[09:00:00] robin: Thanks."
      }
      """
    Then the result field "changed" is "true"
    When the agent reads attachment "2026-10-01_08-15-00Z.transcript.md" of "conversation/2026-10-01_08-15-00Z" as text
    Then the text is:
      """
      [08:15:00] robin: Are the cranes booked?
      [17:00:00] sam: Booked for Friday.
      [09:00:00] robin: Thanks.
      """
    And "conversation/2026-10-01_08-15-00Z" has 1 attachment
    And the entity "project/7" matches:
      """
      {"links": [{"dir": "in", "ref": "conversation/2026-10-01_08-15-00Z", "edge": "projects"}]}
      """

  Scenario: A transcript is only for a conversation, and not blank
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "A thought", "transcript": "[09:00:12] owner: hm"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "transcript"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending"}, "transcript": "   "}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "transcript"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "transcript": "[09:00:12] owner: hm"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "transcript"

  @bug:a2kay-6x01.51
  Scenario: A chat or an email names its thread or writes unknown, and a call or meeting needs neither
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread", "fields": {"medium": "chat", "channel": "Telegram", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T09:00:00Z", "minutes": "pending"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "thread"}]}}
      """
    And the refusal field "message" contains "if the export carries none, write unknown"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Tide gauge quote", "fields": {"medium": "email", "channel": "Gmail", "started_at": "2026-10-03T09:00:00Z", "ended_at": "2026-10-03T09:30:00Z", "minutes": "pending", "thread": "  "}}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Tide gauge quote", "fields": {"medium": "email", "channel": "Gmail", "started_at": "2026-10-03T09:00:00Z", "ended_at": "2026-10-03T09:30:00Z", "minutes": "pending", "thread": " UNKNOWN "}}
      """
    Then the result field "ref" is "conversation/2026-10-03_09-00-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-03_09-00-00Z", "fields": {"thread": " UNKNOWN "}}
      """
    Then the result field "changed" is "false"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Dock chat", "fields": {"medium": "chat", "started_at": "2026-10-04T08:00:00Z", "ended_at": "2026-10-04T08:30:00Z", "minutes": "pending", "thread": "unknown"}}
      """
    Then the result field "ref" is "conversation/2026-10-04_08-00-00Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"
    And the result field "warnings" does not contain "thread_missing"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Dock walk", "fields": {"medium": "meeting", "started_at": "2026-10-07T10:00:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-07_10-00-00Z"
    And the result field "warnings" does not contain "thread_missing"

  @bug:a2kay-6x01.51
  Scenario: A batch of conversations refuses only the chat or email that names no thread
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "fields": {"channel": "Telegram", "minutes": "pending"},
        "items": [
          {"title": "Crane booking thread", "fields": {"medium": "chat", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T09:00:00Z"}},
          {"title": "Berth chat", "fields": {"medium": "chat", "started_at": "2026-10-02T08:15:00Z", "ended_at": "2026-10-02T09:00:00Z", "thread": "berths"}},
          {"title": "Quay chat", "fields": {"medium": "chat", "started_at": "2026-10-04T08:15:00Z", "ended_at": "2026-10-04T09:00:00Z", "thread": "unknown"}},
          {"title": "Pier call", "fields": {"started_at": "2026-10-05T08:15:00Z"}}
        ]
      }
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "conversation/2026-10-02_08-15-00Z"
    And the result field "results.2.ref" is "conversation/2026-10-04_08-15-00Z"
    And the result field "results.3.ref" is "conversation/2026-10-05_08-15-00Z"

  @bug:a2kay-6x01.51
  Scenario: Turning a call into a chat or an email, or clearing the thread of one, is refused unless a thread or unknown stays, in update and in a batch of updates
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending"}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread", "fields": {"medium": "chat", "thread": "cranes", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T09:00:00Z", "minutes": "pending"}}
      """
    When the background file watcher runs once
    And the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "fields": {"medium": "email", "ended_at": "2026-10-06T11:00:00Z"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "write unknown"
    When the agent calls "update" with:
      """
      {"items": [
        {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"thread": null}},
        {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"medium": "email", "ended_at": "2026-10-06T11:00:00Z", "thread": "Unknown"}}
      ]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "conversation/2026-10-06_10-00-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"thread": null}}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"thread": "unknown"}}
      """
    Then the result field "changed" is "true"

  @bug:a2kay-6x01.51
  Scenario: Conversations whose thread is unknown are not one chat: they never clash with each other
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Dock chat", "fields": {"medium": "chat", "channel": "Telegram", "thread": "unknown", "started_at": "2026-10-01T08:00:00Z", "ended_at": "2026-10-01T17:00:00Z", "minutes": "pending"}}
      """
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Quay chat", "fields": {"medium": "chat", "channel": "Telegram", "thread": " Unknown", "started_at": "2026-10-01T09:00:00Z", "ended_at": "2026-10-01T10:00:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-01_09-00-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_09-00-00Z", "fields": {"started_at": "2026-10-01T12:00:00Z", "ended_at": "2026-10-01T13:00:00Z"}}
      """
    Then the result field "changed" is "true"

  @bug:a2kay-6x01.51
  Scenario: An update to an old chat with no thread is refused until it names a thread or unknown
    Given the owner puts the file "Conversations/2026/10/2026-10-02_08-15-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Old berth chat
      medium: chat
      started_at: 2026-10-02T08:15:00Z
      ended_at: 2026-10-02T09:00:00Z
      ---
      ## Summary
      Berths were swapped.
      """
    When the background file watcher runs once
    Given the agent has read "conversation/2026-10-02_08-15-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-02_08-15-00Z", "version": "$version_read", "fields": {"channel": "Telegram"}}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-02_08-15-00Z", "version": "$version_read", "fields": {"channel": "Telegram", "thread": "unknown"}}
      """
    Then the result field "changed" is "true"

  @bug:a2kay-6x01.51
  Scenario: The retired field thread_unknown is an undeclared field, not a way round the thread
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread", "fields": {"medium": "chat", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T09:00:00Z", "minutes": "pending", "thread_unknown": "no export name"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "undeclared_field", "field": "thread_unknown"}]}}
      """

  Scenario: A conversation overlapping one of the same chat is refused, naming it, and a fuller one is an update
    Given the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread",
        "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T17:00:00Z", "minutes": "pending"}
      }
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread, a shorter export",
        "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-01T10:00:00Z", "ended_at": "2026-10-01T12:00:00Z", "minutes": "pending"}
      }
      """
    Then the call is refused with "conflict"
    And the refusal field "message" contains "conversation/2026-10-01_08-15-00Z"
    And the refusal field "hint" contains "update"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Another crew", "fields": {"medium": "chat", "channel": "Telegram", "thread": "Pier crew", "started_at": "2026-10-01T10:00:00Z", "ended_at": "2026-10-01T10:30:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-01_10-00-00Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Same name, other app", "fields": {"medium": "chat", "channel": "Signal", "thread": "Harbor crew", "started_at": "2026-10-01T10:00:01Z", "ended_at": "2026-10-01T10:30:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-01_10-00-01Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread, next week", "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-08T08:15:00Z", "ended_at": "2026-10-08T09:00:00Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-08_08-15-00Z"

  Scenario: A conversation with only a start is a point: inside a span or on its end is a clash, past it is not
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"channel": "Zoom", "thread": "weekly", "started_at": "2026-10-06T10:00:00Z", "ended_at": "2026-10-06T11:00:00Z", "minutes": "pending"}}
      """
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly, a note", "fields": {"channel": "Zoom", "thread": "weekly", "started_at": "2026-10-06T10:30:00Z", "minutes": "pending"}}
      """
    Then the call is refused with "conflict"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly, at the end", "fields": {"channel": "Zoom", "thread": "weekly", "started_at": "2026-10-06T11:00:00Z", "minutes": "pending"}}
      """
    Then the call is refused with "conflict"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly, after", "fields": {"channel": "Zoom", "thread": "weekly", "started_at": "2026-10-06T11:00:01Z", "minutes": "pending"}}
      """
    Then the result field "ref" is "conversation/2026-10-06_11-00-01Z"

  Scenario: A fuller version must contain the span it replaces, and may not move into another conversation
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread", "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T17:00:00Z", "minutes": "pending"}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Crane booking thread, later", "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-05T08:15:00Z", "ended_at": "2026-10-05T09:00:00Z", "minutes": "pending"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"ended_at": "2026-10-01T12:00:00Z"}}
      """
    Then the call is refused with "conflict"
    And the refusal field "message" contains "2026-10-01T17:00:00Z"
    And the refusal field "message" contains "2026-10-01T12:00:00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"ended_at": null}}
      """
    Then the call is refused with "conflict"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-05_08-15-00Z", "fields": {"started_at": "2026-10-01T09:00:00Z", "ended_at": "2026-10-06T08:15:00Z"}}
      """
    Then the call is refused with "conflict"
    And the refusal field "message" contains "conversation/2026-10-01_08-15-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"started_at": "2026-10-01T07:00:00Z", "ended_at": "2026-10-02T17:00:00Z"}}
      """
    Then the result field "changed" is "true"

  Scenario: A conversation with no minutes is refused, unless its minutes are marked pending
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "minutes: pending"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"

  Scenario: A project named by its title resolves to its ref
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z",
          "projects": [
            "Harbor migration"
          ]
        },
        "body": "Notes on Harbor weekly.\n"
      }
      """
    Then the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"projects": [{"ref": "project/7", "title": "Harbor migration"}]}}
      """

  Scenario: A project name nothing answers to is kept as text with a warning
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z",
          "projects": [
            "Harbor rollout"
          ]
        },
        "body": "Notes on Harbor weekly.\n"
      }
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"
    And the result field "warnings" contains "unbound_link"

  @bug:a2kay-ywik
  Scenario: A JSON-lines transcript is stored as text and reads back as text
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z"
        },
        "attach": {
          "local_file": "transcript.jsonl"
        },
        "body": "Notes on Harbor weekly.\n"
      }
      """
    Then "conversation/2026-10-06_10-00-00Z" has attachment "transcript.jsonl" of type "application/x-ndjson"
    When the agent reads attachment "transcript.jsonl" of "conversation/2026-10-06_10-00-00Z" as text
    Then the text is:
      """
      {"speaker": "Ana Ortiz", "text": "We ship on Friday."}
      {"speaker": "Ben Ruiz", "text": "Agreed."}
      """

  Scenario: A conversation filed as a child of the project is refused with the kinds a project holds
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "parent": "project/7",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z"
        },
        "body": "Notes on Harbor weekly.\n"
      }
      """
    Then the call is refused with "child_type_not_permitted"
    And the refusal matches:
      """
      {"details": {"parent_type": "project", "child_type": "conversation", "linked_by": ["projects"]}}
      """
    And the refusal field "message" contains "set its projects field"

    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then nothing is found

  @bug:a2kay-ba8o.2
  Scenario: A conversation moved or batched under a project is refused naming the field that links it, as a create is
    Given a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"medium": "call"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "parent": "project/7"}
      """
    Then the call is refused with "child_type_not_permitted"
    And the refusal field "message" contains "set its projects field"
    When the agent calls "create" with:
      """
      {"items": [{"type": "conversation", "title": "Harbor sync", "parent": "project/7", "fields": {"started_at": "2026-10-06T11:00:00Z"}, "body": "Notes.\n"}]}
      """
    Then the result field "results.0.code" is "child_type_not_permitted"
    And the result field "results.0.message" contains "set its projects field"

  Scenario: A transcript outside the attach folders is refused and no conversation is written
    Given a local file "secret.txt" outside the attach folders containing:
      """
      Not for the vault.
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "started_at": "2026-10-06T10:00:00Z"
        },
        "attach": {
          "local_file": "secret.txt"
        },
        "body": "Notes on Harbor weekly.\n"
      }
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "attach.local_file"}}
      """
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then nothing is found

  @bug:a2kay-6x01.10
  Scenario: A conversation named by anything but its start instant is refused; without an id it is named by started_at
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-09-30_15-30-00Z.gmeet", "fields": {"started_at": "2026-09-30T15:30:00Z"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_id", "field": "id"}]}}
      """
    And the refusal field "message" contains "YYYY-MM-DD_HH-MM-SSZ"
    And the refusal field "message" contains "minted from started_at"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-09-30T15:30:00Z"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the result field "ref" is "conversation/2026-09-30_15-30-00Z"

  @bug:a2kay-ba8o.12
  Scenario Outline: A conversation with no time, a date only, or a local time and no zone is refused with what to supply, in create and in a batch
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": <fields>, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "<says>"
    And the refusal field "hint" contains "<hint>"
    When the agent calls "create" with:
      """
      {
        "type": "conversation", "fields": {"minutes": "pending"},
        "items": [
          {"title": "Pier call", "fields": {"started_at": "2026-10-05T08:15:00Z"}},
          {"title": "Harbor weekly", "fields": <fields>}
        ]
      }
      """
    Then the result field "results.0.ref" is "conversation/2026-10-05_08-15-00Z"
    And the result field "results.1.code" is "invalid_argument"
    And the result field "results.1.hint" contains "<hint>"

    Examples:
      | fields                                         | says                      | hint                |
      | {}                                             | no start time             | time_approximate    |
      | {"started_at": "2026-09-30"}                   | no time of day            | with tz             |
      | {"started_at": "2026-09-30T15:30:00"}          | no time zone is known     | IANA name           |
      | {"started_at": "2026-09-30T15:30:00", "tz": "Mars/Olympus"} | not a time zone name | IANA name |

  @bug:a2kay-ba8o.12
  Scenario: A local time with its zone is written as the UTC instant, and an estimate carries a visible marker
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-14T18:01:00", "tz": "Europe/Moscow"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the result field "ref" is "conversation/2026-10-14_15-01-00Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Berth call", "fields": {"started_at": "2026-10-15T11:00:00+00:00", "time_approximate": true}, "body": "## Summary\nIn the morning.\n"}
      """
    Then the result field "ref" is "conversation/2026-10-15_11-00-00Z"
    And the entity "conversation/2026-10-15_11-00-00Z" field "fields.time_approximate" is "true"

  Scenario: Notes that link a file path instead of an entity are refused with the link to write
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "See [the plan](../Projects/7/README.md).\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "path_link", "field": "body"}]}}
      """
    And the refusal field "message" contains "[[type/id|label]]"

  @bug:a2kay-6x01.9.7
  Scenario Outline: The same chat filed again is a clash however its thread or channel is spelled
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Team chat", "fields": {"medium": "chat", "channel": "Telegram", "thread": "Team Alpha", "started_at": "2026-09-28T08:00:00Z", "ended_at": "2026-10-02T17:00:00Z", "minutes": "pending"}}
      """
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Team chat, exported again", "fields": {"medium": "<medium>", "channel": "<channel>", "thread": "<thread>", "started_at": "2026-10-01T08:00:00Z", "ended_at": "2026-10-03T17:00:00Z", "minutes": "pending"}}
      """
    Then the call is refused with "conflict"
    And the refusal field "message" contains "conversation/2026-09-28_08-00-00Z"

    Examples:
      | medium | channel    | thread       |
      | chat   | Telegram   | team alpha   |
      | chat   | Telegram   | Team Alpha   |
      | chat   | Telegram   | Team   Alpha |
      | chat   |   telegram | TEAM ALPHA   |

  @bug:a2kay-6x01.9.7
  Scenario Outline: A chat or an email without an end is refused, so a later export is a real span
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Team chat, exported later", "fields": {"medium": "<medium>", "channel": "<channel>", "thread": "Team Alpha", "started_at": "2026-10-02T08:00:00Z", "minutes": "pending"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "ended_at"}]}}
      """

    Examples:
      | medium | channel          |
      | chat   | Telegram         |
      | chat   | Telegram Desktop |
      | email  | Gmail            |

  @bug:a2kay-6x01.9.8
  Scenario: A replacement transcript shorter than the one on file is refused with both lengths, 
    Given the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Crane booking thread",
        "fields": {"medium": "chat", "channel": "Telegram", "thread": "Harbor crew", "started_at": "2026-10-01T08:15:00Z", "ended_at": "2026-10-01T17:00:00Z", "minutes": "pending"},
        "transcript": "[08:15:00] robin: Are the cranes booked?\n[12:00:00] sam: Booked for Friday.\n[17:00:00] robin: Thanks."
      }
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "transcript": "x"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "transcript"}]}}
      """
    And the refusal field "message" contains "3 lines"
    And the refusal field "message" contains "1 line"
    And the refusal field "message" contains "feedback"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "fields": {"minutes": "pending"}, "transcript": "[08:15:00] robin: ok"}
      """
    Then the call is refused with "validation_failed"
    When the agent reads attachment "2026-10-01_08-15-00Z.transcript.md" of "conversation/2026-10-01_08-15-00Z" as text
    Then the text is:
      """
      [08:15:00] robin: Are the cranes booked?
      [12:00:00] sam: Booked for Friday.
      [17:00:00] robin: Thanks.
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-01_08-15-00Z", "transcript": "[08:15:00] robin: Are the cranes booked?\n[12:00:00] sam: Booked for Friday.\n[17:00:00] robin: Thanks.\n[17:05:00] sam: Welcome."}
      """
    Then the result field "changed" is "true"

  @spec:low-trust
  Scenario: A record an importer files is marked low-trust, and only the owner takes the mark off
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Forwarded vendor mail", "fields": {"trust": "low", "origin": "mail import"}}
      """
    Then the entity "source/forwarded-vendor-mail" matches:
      """
      {"fields": {"trust": "low"}}
      """
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Imported voice note", "fields": {"trust": "low"}}
      """
    Then the entity "inbox/1" matches:
      """
      {"fields": {"trust": "low"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "inbox/1", "fields": {"trust": null}, "force": true, "version": "x"}
      """
    Then the call is refused with "trust_raise"
    And the refusal field "hint" contains "owner"
    When the agent calls "update" with:
      """
      {"ref": "inbox/1", "fields": {"trust": "low"}, "force": true, "version": "x"}
      """
    Then the result field "changed" is "false"

  Scenario: Minutes with action items in the format are filed, and so are minutes with none
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n\n## Action items\n- [ ] (me) Send the tide report 📅 2026-10-09\n- [x] (others — Ana Ortiz) Book the pilot boat\n"}
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor sync", "id": "2026-10-07_10-00-00Z", "fields": {"started_at": "2026-10-07T10:00:00Z"}, "body": "## Summary\nNothing to do.\n\n## Action items\n_(none)_\n"}
      """
    Then the result field "ref" is "conversation/2026-10-07_10-00-00Z"

  Scenario Outline: An action item line outside the format is refused, naming the line and the format that is good
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n\n## Action items\n<line>\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "action_item_line", "field": "body"}]}}
      """
    And the refusal field "message" contains "- [ ] (owner) text"

    Examples:
      | line                             |
      | - Dario sends the deck           |
      | - [ ] Send the tide report       |
      | - [ ] (me) Send it 📅 tomorrow   |

  Scenario Outline: A participant named by a first name that more than one person answers to is refused, naming who it could be
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-harlow", "title": "Quinn Harlow"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-marsh", "title": "Quinn Marsh"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "gregg-holloway", "title": "Gregg Holloway"}
      """
    When the agent calls "<verb>" with:
      """
      <args>
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "ambiguous_name", "field": "participants"}]}}
      """
    And the refusal field "message" contains "Quinn Harlow"
    And the refusal field "message" contains "Quinn Marsh"

    Examples:
      | verb   | args |
      | create | {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Quinn", "Ana Ortiz"]}} |

  Scenario: A participant named in full, by a first name only one person has, or by no one in the vault is filed
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-harlow", "title": "Quinn Harlow"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-marsh", "title": "Quinn Marsh"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "gregg-holloway", "title": "Gregg Holloway"}
      """
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Quinn Harlow", "Gregg", "Sam Nobody"]}}
      """
    Then the result field "ref" is "conversation/2026-10-06_10-00-00Z"

  Scenario: A first name already in the participants does not block an unrelated change, but adding one that is ambiguous is refused
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Quinn"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-harlow", "title": "Quinn Harlow"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "quinn-marsh", "title": "Quinn Marsh"}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"event_title": "Harbor weekly"}}
      """
    Then the result field "changed" is "true"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "add": {"participants": ["Quinn"]}, "fields": {"event_title": "Harbor"}}
      """
    Then the result field "changed" is "true"
    When the agent calls "create" with:
      """
      {"type": "person", "id": "sam-ames", "title": "Sam Ames"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "sam-bell", "title": "Sam Bell"}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"participants": ["Quinn", "Sam"]}, "replace": ["participants"]}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "ambiguous_name", "field": "participants"}]}}
      """

  Scenario: Tracks nobody has matched to a person are filed with a warning that says how to assign them, and matched ones are not warned about
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "ana-ortiz", "title": "Ana Ortiz"}
      """
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "speakers": [{"label": "me", "basis": "microphone"}, {"label": "S1", "basis": "system audio, a diarized track of others"}, {"label": "Dana Reyes"}, {"label": "Ana", "person": "[[person/ana-ortiz]]"}]}}
      """
    Then the result field "warnings" contains "unmatched_speaker"
    And the result field "warnings" contains "me, Dana Reyes"
    And the result field "warnings" contains "create the person"
    And the result field "warnings" does not contain "S1"
    And the result field "warnings" contains "speakers"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor sync", "id": "2026-10-07_10-00-00Z", "fields": {"started_at": "2026-10-07T10:00:00Z", "minutes": "pending", "speakers": [{"label": "Ana", "person": "[[person/ana-ortiz]]"}]}}
      """
    Then the result field "warnings" does not contain "unmatched_speaker"

  @bug:a2kay-p8er
  Scenario: A person matched to a speaker track can drop or replace an alias, on update and in a batch
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "ana-ortiz", "title": "Ana Ortiz", "fields": {"aliases": ["Ana", "Annie", "Anita"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "speakers": [{"label": "S1", "person": "[[person/ana-ortiz]]"}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "person/ana-ortiz", "remove": {"aliases": ["Ana"]}}
      """
    Then the result field "ref" is "person/ana-ortiz"
    When the agent calls "update" with:
      """
      {"ref": "person/ana-ortiz", "fields": {"aliases": ["Annie", "Anita", "Ani"]}, "replace": ["aliases"]}
      """
    Then the result field "ref" is "person/ana-ortiz"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "person/ana-ortiz", "remove": {"aliases": ["Anita"]}}]}
      """
    Then the result field "results.0.ref" is "person/ana-ortiz"
    And the entity "person/ana-ortiz" matches:
      """
      {"fields": {"aliases": ["Annie", "Ani"]}}
      """

  Scenario: Minutes already filed with a bad line cannot be changed until the line is mended
    Given the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly
      started_at: 2026-10-06T10:00:00Z
      ---
      ## Summary
      Ship on Friday.

      ## Action items
      - Send the tide report
      """
    When the background file watcher runs once
    And the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nShip on Saturday.\n\n## Action items\n- Send the tide report\n"}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nShip on Friday.\n\n## Action items\n- [x] (me) Send the tide report\n"}
      """
    Then the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"title": "Harbor weekly"}
      """

  Scenario: A call names the people it mentions apart from who spoke, and keeps the evidence for each link, a rejected one included
    Given a person "Robin Vale" with id "robin-vale" and body:
      """
      Harbor pilot.
      """
    And a project "Quay lights" with id "8" and body:
      """
      ## Plan
      Light the quay.
      """
    When the agent calls "create" with:
      """
      {
        "type": "conversation",
        "title": "Harbor weekly",
        "id": "2026-10-07_10-00-00Z",
        "fields": {
          "started_at": "2026-10-07T10:00:00Z",
          "participants": ["Ana Ortiz"],
          "projects": ["project/7"],
          "mentions": ["person/robin-vale"],
          "attributions": [
            {"target": "project/7", "count": 4, "first_at": 12, "method": "mentions", "status": "auto", "run": "run-1"},
            {"target": "person/robin-vale", "count": 2, "first_at": 95, "method": "mentions", "status": "proposed", "run": "run-1"},
            {"target": "project/8", "count": 1, "first_at": 300, "method": "mentions", "status": "rejected", "run": "run-1"}
          ]
        },
        "body": "## Summary\nThe harbor ships.\n"
      }
      """
    Then the result field "ref" is "conversation/2026-10-07_10-00-00Z"
    And the entity "conversation/2026-10-07_10-00-00Z" matches:
      """
      {
        "fields": {
          "mentions": [{"ref": "person/robin-vale", "title": "Robin Vale"}],
          "attributions": [
            {"target": "project/7", "status": "auto"},
            {"target": "person/robin-vale", "status": "proposed"},
            {"target": "project/8", "status": "rejected"}
          ]
        }
      }
      """
    And the entity "person/robin-vale" matches:
      """
      {"links": [{"dir": "in", "ref": "conversation/2026-10-07_10-00-00Z", "edge": "mentions"}]}
      """
    And the entity "project/8" field "links" is not set

  @bug:a2kay-ba8o.35
  Scenario Outline: A call tagged with a project it gives no evidence for is warned, and the project its calendar title names is not
    Given the agent calls "create" with:
      """
      {"type": "project", "id": "8", "title": "<wrong>", "body": "## What\nThe work.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "id": "9", "title": "<right>", "body": "## What\nThe work.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Call 2026-10-06 10:00", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "event_title": "<event>"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "add": {"projects": ["project/8"]}}
      """
    Then the result field "warnings" contains "project_without_evidence"
    And the result field "warnings" contains "project/8"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"projects": ["project/9"]}, "replace": ["projects"]}
      """
    Then the result field "warnings" does not contain "project_without_evidence"

    Examples:
      | wrong                      | right               | event                             |
      | Contoso garden apartment   | Fabrikam — metering | Sync-up - Pre kick off - Fabrikam |
      | Acme rail booking          | Zephyr search       | Zephyr search: weekly             |
      | Tailspin clinic scheduling | Northwind care      | Northwind care onboarding review  |

  @bug:a2kay-ba8o.35
  Scenario Outline: A call names its project by the client it is about, or by the head of its title before a bracket
    Given the agent calls "create" with:
      """
      {"type": "org", "id": "<org>", "title": "<org title>", "body": "## What\nA client.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "id": "9", "title": "<project>", "body": "## What\nThe work.\n", "fields": {"about": ["org/<org>"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Call 2026-10-06 10:00", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "event_title": "<event>"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "add": {"projects": ["project/9"]}}
      """
    Then the result field "warnings" does not contain "project_without_evidence"

    Examples:
      | org         | org title   | project                                       | event                                   |
      | fabrikam    | Fabrikam    | Fabrikam Infra TPM                            | Fabrikam preparation                    |
      | zephyrworks | ZephyrWorks | Contoso Presale — ZephyrWorks Billing         | Zephyr Works - Definitions pre-Kick off |
      | wingtip     | Wingtip     | Northwind Factory (internal) — Rapid Delivery | Northwind Factory Capability: Sync      |
  @bug:a2kay-ba8o.35
  Scenario: A project is backed by a stakeholder who took part, a name the transcript says, or the owner's word, in a batch too
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "ana-ortiz", "title": "Ana Ortiz"}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "id": "8", "title": "Contoso garden apartment", "body": "## What\nThe work.\n", "fields": {"stakeholders": [{"person": "[[person/ana-ortiz]]"}]}}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "id": "9", "title": "Cranes", "body": "## What\nThe work.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "id": "10", "title": "Tailspin clinic scheduling", "body": "## What\nThe work.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Call 2026-10-06 10:00", "id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "speakers": [{"label": "S1", "person": "[[person/ana-ortiz]]"}]}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    When the agent calls "update" with:
      """
      {"items": [{"ref": "conversation/2026-10-06_10-00-00Z", "add": {"projects": ["project/8", "project/10"]}}]}
      """
    Then the result field "results.0.warnings" contains "project/10"
    And the result field "results.0.warnings" does not contain "project/8"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "add": {"projects": ["project/9"]}}
      """
    Then the result field "warnings" does not contain "project_without_evidence"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"projects": ["project/10"], "attributions": [{"target": "project/10", "method": "owner", "status": "confirmed"}]}, "replace": ["projects"]}
      """
    Then the result field "warnings" does not contain "project_without_evidence"
