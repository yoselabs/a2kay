@owner @spec:call-import @bundled_jobs
Feature: Import recorded calls from the recorder's folder
  The call recorder publishes one transcript per recording (Transcript format v2) under a calls folder,
  a day folder each. The `import-calls` job files each recording as one conversation keyed by its start,
  with the transcript attached, the audio only referenced, no project guessed, and everything marked
  `trust: low`. It never writes into the recorder's folder. Run again it imports nothing; a recording
  whose transcript changed is reported, not overwritten.

  Background:
    Given a fresh vault served over MCP, with sensitivity on
    And a calls folder is set
    And the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-10-06_10-00-00Z
      recorded_at: '2026-10-06T10:00:00Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-10-06_10-00-00Z_mic.wav
        system: 2026-10-06_10-00-00Z_system.wav
        duration_sec: 3600
      speakers:
        me: microphone
        others: system
      calendar:
        - title: 'Acme harbor sync'
          scheduled_start_sec: -60
          scheduled_end_sec: 1800
        - title: 'Contoso crane review'
          scheduled_start_sec: 1800
          scheduled_end_sec: 3600
      people: [Robin Vale]
      transcribed_at: '2026-10-06T11:05:00Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---

      [00:04] others: Sam here, the cranes are booked for Friday.

      [00:09] me: Good, Fabrikam confirmed the berth.

      --- scheduled: Contoso crane review at [30:00] (calendar; actual transition not detected) ---

      [30:12] others: Moving on to the crane review.

      ---
      Times are relative to the start of the recording. Recording timezone: UTC.
      """

  @scheduler @net @subprocess @bug:a2kay-ypd8
  Scenario: Five-minute scans catch missed intervals and reuse durable progress after restart
    When the server stops
    Given only the bundled jobs "import-calls" run
    When the owner runs "a2kay admin trust_vault"
    Given the vault is served with its job runtime
    When the scheduler ticks
    Then the job "import-calls" run count is "1"
    And the last run of "import-calls" field "result" matches:
      """
      {"imported": 1, "unchanged": 0}
      """
    When the scheduler ticks
    Then the job "import-calls" run count is "1"
    Given the owner puts the file "later.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: ok
      ---
      [00:04] me: Catch this call on the next scan.
      """
    When the clock moves on "2m"
    And the scheduler ticks
    Then the job "import-calls" run count is "1"
    When the clock moves on "3m"
    And the scheduler ticks
    Then the job "import-calls" run count is "2"
    And the last run of "import-calls" field "result" matches:
      """
      {"imported": 1, "unchanged": 1}
      """
    When the server stops
    And the server starts
    And the job "import-calls" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"imported": 0, "unchanged": 2}
      """
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment
    And "conversation/2026-10-07_10-00-00Z" has 1 attachment

  Scenario: An explicit import bound leaves a completed call waiting until the next allowed scan
    Given the owner puts the file "later.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: ok
      ---
      [00:04] me: A second call waits for the next batch.
      """
    When the job "import-calls" runs with:
      """
      {"max_imports": 0}
      """
    Then the result field "imported" is "0"
    And the result field "waiting" is "2"
    When the job "import-calls" runs with:
      """
      {"max_imports": 1}
      """
    Then the result field "imported" is "1"
    And the result field "waiting" is "1"
    When the job "import-calls" runs with:
      """
      {"max_imports": 0}
      """
    Then the result field "unchanged" is "1"
    And the result field "waiting" is "1"
    When the job "import-calls" runs with:
      """
      {"max_imports": 1}
      """
    Then the result field "imported" is "1"
    And the result field "unchanged" is "1"
    And the result field "waiting" is "0"

  Scenario: Recorder failures and unfinished transcripts are visible separately from vault failures
    Given the owner puts the file "pending.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: pending
      ---
      """
    And the owner puts the file "failed.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-08T10:00:00Z'
      status: failed
      failure_reason: model_unavailable
      ---
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "1"
    And the result field "waiting" is "1"
    And the result field "transcription_failed" is "1"
    And the result field "failed" is "0"

  @bug:a2kay-ww3h.9
  Scenario: Repeated revisions of one format preserve authored minutes and the confirmed task
    Given the job "import-calls" runs with:
      """
      {}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"minutes": null}, "body": "## Summary\nHarbor planning.\n\n## Action items\n- [ ] (me) Send the tide report\n"}
      """
    Then the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is not set
    Given the agent has read "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    And the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-06T10:00:00Z'
      status: ok
      ---
      [00:04] S1: First revised transcript.
      """
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result field "retranscribed" is "1"
    Given the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-06T10:00:00Z'
      status: ok
      ---
      [00:04] S1: Second revised transcript.
      """
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result field "retranscribed" is "1"
    And "conversation/2026-10-06_10-00-00Z" has 3 attachments
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.v3.md" contains "First revised transcript"
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"actions_reviewed": {"4c6ba9044bef": "confirmed"}}, "body": "## Summary\nHarbor planning.\n\n## Action items\n- [ ] (me) Send the tide report\n"}
      """
    When the server stops
    And the server starts
    And the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result field "unchanged" is "1"
    And "conversation/2026-10-06_10-00-00Z" has 3 attachments
    When the agent reads "conversation/2026-10-06_10-00-00Z"
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "version": "$version_read", "review": {"line_key": "4c6ba9044bef", "decision": "confirmed"}}
      """
    Then the result matches:
      """
      {"changed": false, "task": {"ref": "task/1"}}
      """

  Scenario: A recording becomes one conversation, marked low trust, with the audio referenced and nothing guessed
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "1"
    And the result matches:
      """
      {"results": [{"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "imported", "ref": "conversation/2026-10-06_10-00-00Z"}]}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {
        "title": "Acme harbor sync, 2026-10-06 10:00:00Z",
        "fields": {
          "medium": "call",
          "trust": "low",
          "minutes": "pending",
          "attribution": "pending",
          "event_title": "Acme harbor sync",
          "duration_sec": 3600,
          "records": [
            {"file": "2026-10-06_10-00-00Z_mic.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z_system.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z.md", "kind": "transcript", "produced_by": "parakeet-tdt-0.6b-v3 (fluidaudio-0.15.6)"}
          ],
          "speakers": [{"label": "me", "basis": "microphone"}, {"label": "others", "basis": "system audio"}]
        },
        "meta": {"attachments": [{"name": "2026-10-06_10-00-00Z.md", "role": "transcript"}]}
      }
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.projects" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.people" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "Contoso crane review"
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment
    And the calls folder holds "2026-10-06/2026-10-06_10-00-00Z.md"

  Scenario: The call it filed is found by what was said in it
    When the job "import-calls" runs with:
      """
      {}
      """
    And the agent finds "berth"
    Then the first result is "conversation/2026-10-06_10-00-00Z"

  Scenario: Run again, the job imports nothing and files nothing twice
    Given the job "import-calls" runs with:
      """
      {}
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "0"
    And the result field "unchanged" is "1"
    And the result field "results.*.outcome" is "unchanged"
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z"

  Scenario: The same recording with a different transcript is reported as changed and the one on file stays as it was
    Given the job "import-calls" runs with:
      """
      {}
      """
    And the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-10-06_10-00-00Z
      recorded_at: '2026-10-06T10:00:00Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-10-06_10-00-00Z_mic.wav
        system: null
        duration_sec: 3600
      speakers:
        me: microphone
        others: system
      calendar: []
      transcribed_at: '2026-10-07T08:00:00Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---

      [00:04] others: A better transcription of the same recording.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "0"
    And the result field "changed" is "1"
    And the result matches:
      """
      {"results": [{"outcome": "changed", "ref": "conversation/2026-10-06_10-00-00Z"}]}
      """
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.md" contains "the cranes are booked for Friday"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.md" does not contain "A better transcription"

  Scenario: Two recordings in one day folder are two conversations, and a repeating meeting title does not collide
    Given the owner puts the file "2026-10-06/2026-10-06_15-30-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-10-06_15-30-00Z
      recorded_at: '2026-10-06T15:30:00Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-10-06_15-30-00Z_mic.wav
        system: 2026-10-06_15-30-00Z_system.wav
        duration_sec: 900
      speakers:
        me: microphone
        others: system
      calendar:
        - title: 'Acme harbor sync'
          scheduled_start_sec: 0
          scheduled_end_sec: 900
      transcribed_at: '2026-10-06T16:00:00Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---

      [00:03] others: Sam asks whether the lift passed inspection.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "2"
    When the agent calls "find" with:
      """
      {"type": "conversation", "order": "when"}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z, conversation/2026-10-06_15-30-00Z"

  Scenario: A recording whose transcription failed is skipped and named, and the others still import
    Given the owner puts the file "2026-10-07/2026-10-07_09-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-10-07_09-00-00Z
      recorded_at: '2026-10-07T09:00:00Z'
      tz: UTC
      status: failed
      failure_reason: model_unavailable
      audio:
        mic: 2026-10-07_09-00-00Z_mic.wav
        system: null
        duration_sec: 120
      speakers:
        me: microphone
        others: system
      calendar: []
      transcribed_at: '2026-10-07T09:10:00Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "1"
    And the result field "skipped" is "1"
    And the result matches:
      """
      {"results": [
        {"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "imported"},
        {"file": "2026-10-07/2026-10-07_09-00-00Z.md", "outcome": "skipped", "reason": "status failed (model_unavailable)"}
      ]}
      """
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z"

  Scenario: A file the job cannot read is named and the rest of the folder still imports
    Given the owner puts the file "2026-10-05/2026-10-05_08-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      recorded_at: [unclosed
      ---

      [00:01] me: half a file
      """
    And the owner puts the file "2026-10-05/notes.md" in the calls folder containing:
      """
      Just a note somebody left in the folder.
      """
    And the owner puts the file "2026-10-05/2026-10-05_07-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-10-05_07-00-00Z
      recorded_at: 'yesterday morning'
      status: ok
      ---
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "1"
    And the result field "failed" is "3"
    And the result matches:
      """
      {"results": [
        {"file": "2026-10-05/2026-10-05_07-00-00Z.md", "outcome": "failed"},
        {"file": "2026-10-05/2026-10-05_08-00-00Z.md", "outcome": "failed"},
        {"file": "2026-10-05/notes.md", "outcome": "failed"},
        {"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "imported"}
      ]}
      """

  Scenario: A calls folder that is not there is a clear error; none configured is a quiet skip, as for the inbox
    Given the owner sets "A2KAY_CALLS_DIR" to "/nonexistent/Calls" in the environment
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the refusal field "message" contains "calls folder /nonexistent/Calls does not exist"
    Given no calls folder is set
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "not_configured" contains "A2KAY_CALLS_DIR"
    And the result field "imported" is "0"
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then nothing is found

  Scenario: A recording in the recorder's third format is read too, its diarized tracks kept as tracks of the others and no one named
    Given the owner puts the file "2026-11-05/2026-11-05_09-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      session_id: 2026-11-05_09-00-00Z
      recorded_at: '2026-11-05T09:00:00Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-11-05_09-00-00Z_mic.wav
        system: 2026-11-05_09-00-00Z_system.wav
        duration_sec: 900
      speakers:
        me: microphone
        others: system
        S1: system
        S2: system
      calendar: []
      diarizer: fake-diarizer
      transcribed_at: '2026-11-05T09:20:00Z'
      transcriber: fake-transcriber
      transcriber_runtime: fake-runtime
      ---

      [00:03] S1: The berth is free on Monday.

      [00:08] S2: Then we book it.

      [00:11] me: Agreed.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "imported" is "2"
    And the entity "conversation/2026-11-05_09-00-00Z" matches:
      """
      {
        "fields": {
          "medium": "call",
          "trust": "low",
          "duration_sec": 900,
          "speakers": [
            {"label": "me", "basis": "microphone"},
            {"label": "others", "basis": "system audio"},
            {"label": "S1", "basis": "system audio, a diarized track of others"},
            {"label": "S2", "basis": "system audio, a diarized track of others"}
          ]
        },
        "meta": {"attachments": [{"name": "2026-11-05_09-00-00Z.md", "role": "transcript"}]}
      }
      """
    And the entity "conversation/2026-11-05_09-00-00Z" field "fields.people" is not set
    And the entity "conversation/2026-11-05_09-00-00Z" field "fields.participants" is not set

  Scenario: A re-transcription is attached beside the old transcript on request, and the conversation's own words stay as they are
    Given the job "import-calls" runs with:
      """
      {}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Minutes\nThe berth is booked.\n"}
      """
    And the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      session_id: 2026-10-06_10-00-00Z
      recorded_at: '2026-10-06T10:00:00Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-10-06_10-00-00Z_mic.wav
        system: 2026-10-06_10-00-00Z_system.wav
        duration_sec: 3600
      speakers:
        me: microphone
        others: system
        S1: system
        S2: system
      calendar: []
      diarizer: fake-diarizer
      transcribed_at: '2026-11-05T09:20:00Z'
      transcriber: fake-transcriber
      transcriber_runtime: fake-runtime
      ---

      [00:03] S1: The berth is free on Monday.

      [00:08] S2: Then we book it.
      """
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result field "retranscribed" is "1"
    And the result field "changed" is "0"
    And the result matches:
      """
      {"results": [{"outcome": "retranscribed", "ref": "conversation/2026-10-06_10-00-00Z"}]}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {
        "title": "Acme harbor sync, 2026-10-06 10:00:00Z",
        "fields": {
          "records": [
            {"file": "2026-10-06_10-00-00Z_mic.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z_system.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z.md", "kind": "transcript", "produced_by": "parakeet-tdt-0.6b-v3 (fluidaudio-0.15.6)"},
            {"file": "2026-10-06_10-00-00Z.v3.md", "kind": "transcript", "produced_by": "fake-transcriber (fake-runtime)", "produced_at": "2026-11-05T09:20:00Z"}
          ],
          "speakers": [
            {"label": "me", "basis": "microphone"},
            {"label": "others", "basis": "system audio"},
            {"label": "S1", "basis": "system audio, a diarized track of others"},
            {"label": "S2", "basis": "system audio, a diarized track of others"}
          ]
        },
        "meta": {"attachments": [
          {"name": "2026-10-06_10-00-00Z.md", "role": "transcript"},
          {"name": "2026-10-06_10-00-00Z.v3.md", "role": "transcript"}
        ]}
      }
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "The berth is booked."
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.md" contains "the cranes are booked for Friday"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.v3.md" contains "Then we book it."
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result field "unchanged" is "1"
    And the result field "retranscribed" is "0"

  Scenario: Without the argument a re-transcription is still only reported, and a limit stops the attaching after that many
    Given the job "import-calls" runs with:
      """
      {}
      """
    And the owner puts the file "2026-10-06/2026-10-06_10-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      session_id: 2026-10-06_10-00-00Z
      recorded_at: '2026-10-06T10:00:00Z'
      tz: UTC
      status: ok
      audio:
        mic: null
        system: null
        duration_sec: 3600
      speakers:
        me: microphone
        S1: system
      calendar: []
      transcribed_at: '2026-11-05T09:20:00Z'
      transcriber: fake-transcriber
      ---

      [00:03] S1: A newer text.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "changed" is "1"
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach", "limit": 0}
      """
    Then the result field "retranscribed" is "0"
    And the result field "changed" is "1"
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment

  Scenario: The microphone track is the owner: me names the owner's person, taken from the profile and nothing else
    Given a profile "Robin Vale" with id "me" and body:
      """
      Runs the ops team.
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "robin-vale", "title": "Robin Vale"}
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "owner" is "person/robin-vale"
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"speakers": [{"label": "me", "basis": "microphone", "person": {"ref": "person/robin-vale"}}, {"label": "others", "basis": "system audio"}]}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.speakers.1.person" is not set
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "unchanged" is "1"

  Scenario: With no profile or no one person of the owner's name, me keeps no person and the result says there was no owner
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "owner" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.speakers.0.person" is not set

  Scenario: A calendar title with link markup is filed as plain text and the recorder's own words stay in the body
    Given the owner puts the file "2026-07-27/2026-07-27_13-32-22Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-07-27_13-32-22Z
      recorded_at: '2026-07-27T13:32:22Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-07-27_13-32-22Z_mic.wav
        system: null
        duration_sec: 600
      speakers:
        me: microphone
        others: system
      calendar:
        - title: 'Catch-up: w|s for DATA'
          scheduled_start_sec: -60
          scheduled_end_sec: 600
      transcribed_at: '2026-07-27T13:32:22Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---

      [00:04] others: Hello there.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "0"
    And the entity "conversation/2026-07-27_13-32-22Z" matches:
      """
      {"title": "Catch-up: w s for DATA, 2026-07-27 13:32:22Z", "fields": {"event_title": "Catch-up: w s for DATA"}}
      """
    And the entity "conversation/2026-07-27_13-32-22Z" field "body" contains "`Catch-up: w|s for DATA`"

  Scenario: A recording whose id the owner deleted is skipped and named, never filed again
    Given a conversation "Catch-up" with:
      """
      {"id": "2026-04-29_14-00-59Z", "fields": {"started_at": "2026-04-29T14:00:59Z"}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "conversation/2026-04-29_14-00-59Z"}
      """
    And the owner puts the file "2026-04-29/2026-04-29_14-00-59.md" in the calls folder containing:
      """
      ---
      transcript_version: 2
      kind: call
      session_id: 2026-04-29_14-00-59
      recorded_at: '2026-04-29T14:00:59Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-04-29_14-00-59_mic.wav
        system: null
        duration_sec: 600
      speakers:
        me: microphone
        others: system
calendar: []
      transcribed_at: '2026-04-29T14:00:59Z'
      transcriber: parakeet-tdt-0.6b-v3
      transcriber_runtime: fluidaudio-0.15.6
      ---

      [00:04] others: Hello there.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "0"
    And the result matches:
      """
      {"results": [
        {"file": "2026-04-29/2026-04-29_14-00-59.md", "outcome": "skipped", "reason": "id was deleted by the owner"},
        {"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "imported"}
      ]}
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "skipped" is "1"
    And the result field "failed" is "0"

  Scenario: A recording whose conversation is private or restricted is skipped and named, not failed
    Given a conversation "Private call" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "sensitivity": "private"}}
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "0"
    And the result matches:
      """
      {"results": [{"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "skipped", "reason": "private or restricted, needs the owner"}]}
      """

  @bug:a2kay-w9am
  Scenario: A version 4 recording imports, its people map names a person, and every other P track stays an unmatched track
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "dana-reyes", "title": "Dana Reyes"}
      """
    And the owner puts the file "2026-11-23/2026-11-23_17-33-03Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 4
      kind: call
      session_id: 2026-11-23_17-33-03Z
      recorded_at: '2026-11-23T17:33:03Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-11-23_17-33-03Z_mic.wav
        system: 2026-11-23_17-33-03Z_system.wav
        duration_sec: 1429
      speakers:
        me: microphone
        others: system
        P20: system
        P41: system
        S1: system
      calendar:
        - title: 'Fabrikam berth review'
          scheduled_start_sec: -60
          scheduled_end_sec: 1500
      people:
        P20: Dana Reyes
        P41: Unknown Visitor
      diarizer: example-diarization
      identifier: example-identifier-v1
      transcribed_at: '2026-11-23T17:58:17Z'
      transcriber: parakeet-ultra
      transcriber_runtime: fluidaudio-0.17.5
      ---

      [00:04] P20: The berth is booked.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "0"
    And the result field "imported" is "2"
    And the entity "conversation/2026-11-23_17-33-03Z" matches:
      """
      {
        "fields": {
          "speakers": [
            {"label": "me", "basis": "microphone"},
            {"label": "others", "basis": "system audio"},
            {"label": "P20", "person": {"ref": "person/dana-reyes"}},
            {"label": "P41"},
            {"label": "S1"}
          ]
        }
      }
      """
    And the entity "conversation/2026-11-23_17-33-03Z" field "fields.speakers.3.person" is not set
    And the entity "conversation/2026-11-23_17-33-03Z" field "fields.speakers.4.person" is not set
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "unchanged" is "2"

  @bug:a2kay-qw0w
  Scenario: A version 5 recording imports, a calendar name gets its person, and a hint name never matches or creates one
    Given the agent calls "create" with:
      """
      {"type": "person", "id": "dana-reyes", "title": "Dana Reyes"}
      """
    And the agent calls "create" with:
      """
      {"type": "person", "id": "im", "title": "Im"}
      """
    And the owner puts the file "2026-11-24/2026-11-24_13-11-23Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 5
      kind: call
      session_id: 2026-11-24_13-11-23Z
      recorded_at: '2026-11-24T13:11:23Z'
      tz: UTC
      status: ok
      audio:
        mic: 2026-11-24_13-11-23Z_mic.wav
        system: 2026-11-24_13-11-23Z_system.wav
        duration_sec: 2993
      speakers:
        me: microphone
        P20: system
        P39: system
        P123: system
      people:
        P20: Dana Reyes
        P39: Im
        P123: "I'm"
      people_source:
        P20: calendar
        P39: hint
        P123: hint
      attendees:
        - name: Dana Reyes
          email: dana.reyes@example.com
      transcribed_at: '2026-11-24T13:58:17Z'
      transcriber: parakeet-ultra
      transcriber_runtime: fluidaudio-0.17.5
      ---

      [00:04] P20: The berth is booked.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "0"
    And the result field "imported" is "2"
    And the entity "conversation/2026-11-24_13-11-23Z" matches:
      """
      {
        "fields": {
          "speakers": [
            {"label": "me", "basis": "microphone"},
            {"label": "P20", "person": {"ref": "person/dana-reyes"}},
            {"label": "P39"},
            {"label": "P123"}
          ]
        }
      }
      """
    And the entity "conversation/2026-11-24_13-11-23Z" field "fields.speakers.2.person" is not set
    And the entity "conversation/2026-11-24_13-11-23Z" field "fields.speakers.3.person" is not set

  @bug:a2kay-qw0w
  Scenario: A version 6 recording is refused by name, with its version as the reason, and the others still import
    Given the owner puts the file "2026-11-24/2026-11-24_09-00-00Z.md" in the calls folder containing:
      """
      ---
      transcript_version: 6
      kind: call
      session_id: 2026-11-24_09-00-00Z
      recorded_at: '2026-11-24T09:00:00Z'
      status: ok
      ---
      [00:04] me: A format this importer does not know.
      """
    When the job "import-calls" runs with:
      """
      {}
      """
    Then the result field "failed" is "1"
    And the result field "imported" is "1"
    And the result matches:
      """
      {"results": [
        {"file": "2026-10-06/2026-10-06_10-00-00Z.md", "outcome": "imported"},
        {"file": "2026-11-24/2026-11-24_09-00-00Z.md", "outcome": "failed", "cause": "unsupported_transcript_version", "transcript_version": 6, "reason": "transcript_version is 6; only 2, 3, 4 and 5 are read"}
      ]}
      """
