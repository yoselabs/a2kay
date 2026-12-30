@owner @spec:serve-single-owner @spec:validation-service @spec:graph-index @spec:vault-history
Feature: Check vault health
  The owner lints every file with the rules a write applies and lists broken links, and
  asks the running server how it and its history are doing. A starting server says on
  /healthz, and in its log, which readiness stage it waits for (ADR 0066); `a2kay health`
  prints that for a container's healthcheck. A server whose search models are missing from
  the Hugging Face cache pulls them first, as the `models` stage; `a2kay models pull` does it
  ahead of time.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the owner runs "a2kay entity create --type project --id 8 --title 'Dock repair' --body 'Fix the pier.'"
    And the owner runs "a2kay entity create --type project --id 7 --title 'Harbor migration' --body 'Needs [[project/8]].'"

  Scenario: A healthy vault passes doctor, and status reports the server and its history
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  @bug:a2kay-p0h0.1
  Scenario: Doctor reports an installed dependency that differs from the lock, and passes when they agree
    Given the lock pins "pydantic" at "0.0.1"
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "pydantic: installed"
    And the output contains "uv.lock pins 0.0.1"

  @bug:a2kay-p0h0.1
  Scenario: A lock that matches the installed dependencies leaves doctor passing
    Given the lock pins "pydantic" at "the installed version"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  @bug:a2kay-6x01.28
  Scenario: A vault whose findings are only work-down lists passes doctor, each counted
    Given the owner puts the file "Projects/8/docs/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      aliases: [Harbor migration]
      ---
      The crew said \"the pier is done\" on Friday.
      """
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output field "summary.shadowed_name" is "1"

  @bug:a2kay-6x01.28
  Scenario: A call without a thread is a counted work-down row, and a warn whose tier is still open keeps doctor failing
    Given the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly
      started_at: 2026-10-06T10:00:00Z
      ---
      ## Summary
      The pier ships on Friday.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.thread_missing" is "1"
    And the exit code is "0"
    Given the owner puts the file "Conversations/2026/10/2026-10-08_08-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Dock chat
      medium: chat
      thread: Unknown
      started_at: 2026-10-08T08:00:00Z
      ended_at: 2026-10-08T09:00:00Z
      ---
      ## Summary
      The dock opens at six.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.thread_missing" is "2"
    And the exit code is "0"
    Given the owner puts the file "Conversations/2026/10/2026-10-09_08-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Old dock chat
      medium: chat
      started_at: 2026-10-09T08:00:00Z
      ended_at: 2026-10-09T09:00:00Z
      ---
      ## Summary
      The dock closes at nine.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.thread_missing" is "2"
    And the output field "summary.required_field" is "1"
    Given the owner puts the file "Stray/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      ---
      The pier is done.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.unplaced_file" is "1"
    And the exit code is "1"

  @bug:a2kay-6x01.28
  Scenario: A shadowed name the entity says it means is no finding, and a finding that blocks fails doctor
    Given the owner puts the file "Projects/8/docs/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      aliases: [Harbor migration]
      shadows: [Harbor migration]
      ---
      The pier is done.
      """
    And the owner puts the file "Projects/8/docs/quay.md" in the vault containing:
      """
      ---
      type: doc
      title: Quay notes
      aliases: [T12]
      ---
      The quay is done.
      """
    And the owner puts the file "Projects/8/docs/berth.md" in the vault containing:
      """
      ---
      type: doc
      title: Berth notes
      aliases: [T12]
      ---
      The berth is done.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.shadowed_name" is not set
    And the output field "summary.duplicate_alias" is "1"
    And the exit code is "1"

  @spec:ontology-engine
  Scenario: A page dated outside its stage is a counted advice row and a page naming another project's stage is a finding
    Given the owner puts the file "Projects/7/stages/0001-survey.md" in the vault containing:
      """
      ---
      type: stage
      title: Survey
      starts_on: 2026-09-01
      ends_on: 2026-09-30
      ---
      """
    And the owner puts the file "Projects/7/docs/chart.md" in the vault containing:
      """
      ---
      type: doc
      title: Seabed chart
      date: 2026-11-02
      stage: stage/1
      ---
      The chart.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.outside_stage_range" is "1"
    And the exit code is "0"
    Given the owner puts the file "Projects/8/docs/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      stage: stage/1
      ---
      The pier.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.stage_not_of_project" is "1"
    And the exit code is "1"

  # Process boundary: a real a2kay server child on a real port, started and stopped within the scenario (5 s alone); the process boundary is what it proves
  @net @subprocess
  Scenario: Beside a running server, doctor still runs and status reports the server and its history
    Given the vault is served over HTTP
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "0"
    And the output contains "server up"
    And the output contains "a2kay: history"
    And the output contains "a2kay: environment"
    And the server log contains "a2kay: ready"

  @net
  Scenario: A starting server tells each stage in its log, and health says when it is ready
    Given the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "ready" is "true"
    And the output field "stage" is "ready"
    And the server log contains "a2kay: version "
    And the server log contains "a2kay: environment "
    And the server log contains "a2kay: imports: done in"
    And the server log contains "a2kay: opening: done in"
    And the server log contains "a2kay: recovering: done in"
    And the server log contains "a2kay: indexing: done in"
    And the server log contains "a2kay: ready"

  @net
  Scenario: While the server indexes a cold vault, health names the stage and its count, then ready
    Given the vault is served over HTTP from this process, paused at its "indexing" stage
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "1"
    And the output field "ready" is "false"
    And the output field "stage" is "indexing"
    And the output field "progress.done" is "1"
    And the output field "progress.total" is more than "1"
    When the server resumes
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the server log contains "a2kay: indexing: building the search index"

  @net @bug:a2kay-6x01.43
  Scenario: Health says the rerankers are warming after ready, and the log tells each model's load
    Given the search warm-up runs at once, and its rerankers wait until released
    And the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the output field "rerank.state" is "warming"
    And the output field "search.state" is "warming"
    And the output field "rerank.models" contains "mmarco-mminilm"
    And the output field "rerank.models" contains "bge-reranker-v2-m3"
    When the rerank warm-up finishes
    And the owner runs "a2kay health --port $PORT"
    Then the output field "rerank.state" is "ready"
    And the output field "search.state" is "ready"
    And the output field "search.embedder" is "ready"
    And the server log contains "a2kay: warm-up: embedder loading"
    And the server log contains "a2kay: warm-up: embedder ready in"
    And the server log contains "a2kay: warm-up: reranker mmarco-mminilm loading"
    And the server log contains "a2kay: warm-up: reranker mmarco-mminilm ready in"
    And the server log contains "a2kay: warm-up: reranker bge-reranker-v2-m3 ready in"

  @net @spec:search-cold-start
  Scenario: Health counts the embedded chunks while the background pass runs, then none pending
    Given the search warm-up runs at once, and its embedder holds after 1 batch
    And the vault is served over HTTP from this process
    When the embedder is held
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "search.coverage.embedded" is "2"
    And the output field "search.coverage.pending" is more than "0"
    And the output field "search.coverage.skipped" is "0"
    And the output field "search.coverage.percent" is more than "0"
    And the output field "search.coverage.pass" is "embedding"
    And the output field "search.coverage.batch_in_flight" is "true"
    And the output field "search.coverage.last_batch_at" contains "+00:00"
    When the embedder is released
    And the owner runs "a2kay health --port $PORT"
    Then the output field "search.coverage.pending" is "0"
    And the output field "search.coverage.percent" is "100"
    And the output field "search.coverage.pass" is "idle"
    And the output field "search.coverage.batch_in_flight" is "false"

  @net @spec:search-cold-start
  Scenario: Health counts a kind the vault never embeds apart from the pending chunks
    Given the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      embed_skip: [doc]
      """
    And the owner puts the file "Projects/8/docs/pier.md" in the vault containing:
      """
      ---
      type: doc
      title: Pier notes
      ---
      The pier is done.
      """
    And the search warm-up runs at once, and its embedder holds after 0 batches
    And the vault is served over HTTP from this process
    When the embedder is held
    And the owner runs "a2kay health --port $PORT"
    Then the output field "search.coverage.embedded" is "0"
    And the output field "search.coverage.skipped" is more than "0"
    And the output field "search.coverage.percent" is "0"
    When the embedder is released
    And the owner runs "a2kay health --port $PORT"
    Then the output field "search.coverage.skipped" is more than "0"
    And the output field "search.coverage.pending" is "0"

  @net @bug:a2kay-6x01.43
  Scenario: A reranker that cannot load is logged and health says the rerank failed
    Given the search warm-up runs at once, and its rerankers fail to load
    And the vault is served over HTTP from this process
    When the rerank warm-up finishes
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "rerank.state" is "failed"
    And the output field "search.state" is "failed"
    And the server log contains "a2kay: warm-up: reranker mmarco-mminilm failed after"
    And the server log contains "a2kay: warm-up: reranker bge-reranker-v2-m3 failed after"

  @net @bug:a2kay-8mnq
  Scenario: Under a conflict lock health counts the files and names unrestricted ones
    Given the owner runs "git init -q -b main"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm start"
    And the owner runs "git checkout -q -b dock"
    And the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier in May.
      """
    And the owner runs "git commit -qam may"
    And the owner runs "git checkout -q main"
    And the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier in June.
      """
    And the owner runs "git commit -qam june"
    And the owner runs "git merge -q dock"
    And the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "1"
    And the output field "stage" is "conflict_lock"
    And the output field "message" contains "1 file(s) affected"
    And the output field "files" is "Projects/8/README.md"

  @net @bug:a2kay-ww3h.11
  Scenario: A server whose models are missing pulls them as a stage, logging each file, then is ready
    Given the model cache is empty
    And the model hub serves the pinned models
    And the first HTTP health probe sees a closed listener
    And the vault is served over HTTP from this process, paused at its "models" stage
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "1"
    And the output field "stage" is "models"
    And the output field "message" contains "pulling 5 model file(s)"
    And the output field "progress.total" is more than "1"
    When the server resumes
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the server log contains "a2kay: models: pulling ggml-org/embeddinggemma-300M-GGUF/embeddinggemma-300M-Q8_0.gguf@0f741b5a6585"
    And the server log contains "a2kay: models: onnx-community/bge-reranker-v2-m3-ONNX/onnx/model_int8.onnx@6f5ff6529851 verified"
    And the server log contains "a2kay: models: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/onnx/model_qint8_"
    And the server log contains "a2kay: models: done in"
    And the server log contains "a2kay: ready"

  @net @bug:a2kay-ww3h.11
  Scenario: A server whose models are present downloads nothing and says they are present
    Given the model cache holds the pinned models
    And the model hub fails with "the hub is unreachable"
    And the first HTTP health probe sees a closed listener
    And the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the server log contains "a2kay: models: present at their pinned revisions"
    And the server log does not contain "pulling"

  @net
  Scenario: A failed model download refuses the start with its reason, and the next start pulls again
    Given the model cache is empty
    And the model hub fails with "connection reset by peer"
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "a2kay: refused: pulling ggml-org/embeddinggemma-300M-GGUF/embeddinggemma-300M-Q8_0.gguf@0f741b5a6585 failed: connection reset by peer"
    And the server log does not contain "a2kay: ready"
    When the model hub serves the pinned models
    And the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the server log contains "a2kay: models: done in"
    And the server log contains "a2kay: ready"

  Scenario: The owner pulls the models ahead of time, and a second pull finds them present
    Given the model cache is empty
    And the model hub serves the pinned models
    When the owner runs "a2kay models pull"
    Then the exit code is "0"
    And the output contains "pulling onnx-community/bge-reranker-v2-m3-ONNX/tokenizer.json@6f5ff6529851"
    And the output contains "ggml-org/embeddinggemma-300M-GGUF/embeddinggemma-300M-Q8_0.gguf@0f741b5a6585 verified"
    And the output contains "pulling cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tokenizer.json@1427fd652930"
    And the output contains "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/onnx/model_qint8_"
    And the output contains "models: present at their pinned revisions"
    When the model hub fails with "the hub is unreachable"
    And the owner runs "a2kay models pull"
    Then the exit code is "0"
    And the output does not contain "pulling"
    And the output contains "models: present at their pinned revisions"

  Scenario: With no server health says nothing answers and fails
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "1"
    And the output contains "no server answers"

  @bug:a2kay-0xf
  Scenario: After a deletion and a reindex, doctor still reports links to the deleted entity
    When the vault file "Projects/8/README.md" is deleted
    And the owner runs "a2kay admin reindex"
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "project/8"

  @bug:a2kay-wtj
  Scenario: A file whose frontmatter does not parse is reported, not a crash
    When the owner puts the file "Projects/9/README.md" in the vault containing:
      """
      ---
      title: [unclosed
      type: project
      ---
      Draft.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "Projects/9/README.md: frontmatter does not parse"

  @bug:a2kay-b8i1
  Scenario: A set holding the same member twice is reported
    When the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      tags: [pier, pier]
      ---
      Fix the pier.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "'pier' is in the set twice"

  @spec:observation-kind
  Scenario: An observation that says its source is lost is listed as information and does not fail doctor
    When the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      source_lost: Archive research fact; the gauge log was never recorded
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output contains "source_lost"
    And the output contains "observation/gauge-high: source lost: Archive research fact"
    And the output contains "info"

  @spec:observation-kind @bug:a2kay-6x01.30
  Scenario: A source_lost that names candidate records is listed apart as a source to pick, on every kind that takes it
    When the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      source_lost: Either [[conversation/2026-10-09_10-00-00Z]] or conversation/2026-10-09_15-00-00Z held it
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output contains "source_unpicked"
    And the output contains "observation/gauge-high: source unpicked: could be conversation/2026-10-09_10-00-00Z, conversation/2026-10-09_15-00-00Z"
    And the output does not contain "source lost"

  Scenario: A decision that names no record and does not say it is lost is reported, as it is refused on write
    When the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier.
      """
    And the owner puts the file "Projects/8/decisions/0001-use-oak.md" in the vault containing:
      """
      ---
      type: decision
      title: Use oak
      decided_by: person/robin
      ---
      Notes.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "missing:one of derived_from or source_lost"


  @spec:observation-kind
  Scenario: The doctor finds an excerpt of a record the entity does not cite, and a position that reads as no form
    When the owner puts the file "Sources/tide-log.md" in the vault containing:
      """
      ---
      type: source
      title: Tide log
      ---
      A log.
      """
    And the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      derived_from: [source/tide-log]
      excerpts:
        - record: source/berth-log
          quote: gauge 3
        - record: source/tide-log
          at: page three
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "source/berth-log"
    And the output contains "derived_from"
    And the output contains "page three"
    And the output contains "p.n"

  @spec:observation-kind
  Scenario: The doctor advises an excerpt for a cited transcript or written projection, and a quote the text lacks
    When the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Gauge call
      started_at: 2026-10-09T09:00:00Z
      attachments:
        - name: call.transcript.md
          media_type: text/markdown
          size: 52
          role: transcript
      ---
      ## Summary
      Gauge 3 is high.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.attachments/call.transcript.md" in the vault containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And the owner puts the file "Sources/survey.md" in the vault containing:
      """
      ---
      type: source
      title: Survey
      attachments:
        - name: survey.html
          media_type: text/html
          size: 30
          role: supporting
          projection:
            status: done
            file: survey.html.md
      ---
      A survey.
      """
    And the owner puts the file "Sources/survey.attachments/survey.html.md" in the vault containing:
      """
      The berth is twelve metres wide.
      """
    And the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      derived_from: [conversation/2026-10-09_09-00-00Z, source/survey]
      excerpts:
        - record: conversation/2026-10-09_09-00-00Z
          at: "0:04"
          quote: gauge 3 reads fifty centimetres high
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "quote_not_found"
    And the output contains "gauge 3 reads fifty centimetres high"
    And the output contains "excerpt_missing"
    And the output contains "source/survey"

  @bug:a2kay-6x01.28
  Scenario: An old judgement citing a conversation without an excerpt is a counted work-down row, and a reason from the closed set clears it
    When the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Gauge call
      started_at: 2026-10-09T09:00:00Z
      attachments:
        - name: call.transcript.md
          media_type: text/markdown
          size: 52
          role: transcript
      ---
      ## Summary
      Gauge 3 is high.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.attachments/call.transcript.md" in the vault containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      derived_from: [conversation/2026-10-09_09-00-00Z]
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the output field "summary.excerpt_missing" is "1"
    And the exit code is "0"
    When the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      derived_from: [conversation/2026-10-09_09-00-00Z]
      no_excerpt: paraphrased
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the output field "summary.excerpt_missing" is ""
    And the exit code is "0"

  @bug:a2kay-6x01.28
  Scenario: An old observation whose title leans on its context is a counted work-down row, not a failure
    When the owner puts the file "Observations/2026/10/dredging-moved.md" in the vault containing:
      """
      ---
      type: observation
      title: "Robin: they moved the dredging to next week"
      date: 2026-10-09
      source_lost: fixture
      ---
      ## Observed
      The dredging moved.
      """
    And the owner runs "a2kay doctor"
    Then the output field "summary.unresolved_deictic" is "1"
    And the exit code is "0"

  @spec:gap-check
  Scenario: Doctor lists a statement that stands on nothing it can quote, as a counted work-down row
    Given the owner puts the file "Observations/2026/10/berth-length.md" in the vault containing:
      """
      ---
      type: observation
      title: "Robin: berth 4 is 80 m long"
      date: 2026-10-09
      strength: measured
      source_lost: fixture
      ---
      ## Observed
      Berth 4 is 80 m.
      """
    And the owner puts the file "Assessments/1-berth-fits.md" in the vault containing:
      """
      ---
      type: assessment
      title: The new crane fits berth 4
      status: supported
      source_lost: fixture
      ---
      ## Assessment
      It fits.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.gap_unsupported" is "2"
    And the output contains "observation/berth-length"
    And the output contains "assessment/1"
    And the exit code is "0"

  @spec:gap-check
  Scenario: Doctor lists a statement whose cited record changed after the statement was last written
    Given the owner puts the file "Observations/2026/10/berth-length.md" in the vault containing:
      """
      ---
      type: observation
      title: "Robin: berth 4 is 80 m long"
      date: 2026-10-09
      source_lost: fixture
      updated: 2026-10-20T00:00:00Z
      ---
      ## Observed
      Berth 4 is 80 m.
      """
    And the owner puts the file "Assessments/1-berth-fits.md" in the vault containing:
      """
      ---
      type: assessment
      title: The new crane fits berth 4
      status: supported
      evidence: [observation/berth-length]
      updated: 2026-10-01T00:00:00Z
      ---
      ## Assessment
      It fits.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.gap_stale_evidence" is "1"
    And the output contains "assessment/1: evidence observation/berth-length changed"
    And the exit code is "0"

  @spec:gap-check
  Scenario: Doctor lists two live assessments one of which contradicts the other, and not once either is done
    Given the owner puts the file "Assessments/1-berth-fits.md" in the vault containing:
      """
      ---
      type: assessment
      title: The new crane fits berth 4
      status: supported
      source_lost: fixture
      contradicts: [assessment/2]
      ---
      ## Assessment
      It fits.
      """
    And the owner puts the file "Assessments/2-berth-too-short.md" in the vault containing:
      """
      ---
      type: assessment
      title: Berth 4 is too short for the new crane
      status: open
      source_lost: fixture
      ---
      ## Assessment
      It does not fit.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.gap_conflict" is "1"
    And the output contains "assessment/1, assessment/2"
    And the exit code is "0"
    When the owner puts the file "Assessments/2-berth-too-short.md" in the vault containing:
      """
      ---
      type: assessment
      title: Berth 4 is too short for the new crane
      status: refuted
      source_lost: fixture
      counter_evidence: [source/tide-report]
      ---
      ## Assessment
      It does not fit.
      """
    And the owner runs "a2kay doctor"
    Then the output field "summary.gap_conflict" is ""

  @spec:gap-check @bug:a2kay-wkex
  Scenario: Doctor lists a claim that contradicts a live decision, and what rests on a retired assessment
    Given the owner puts the file "Assessments/1-berth-fits.md" in the vault containing:
      """
      ---
      type: assessment
      title: Berth 4 needs no dredging
      status: supported
      source_lost: fixture
      contradicts: [decision/1]
      ---
      ## Assessment
      It needs none.
      """
    And the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier.
      """
    And the owner puts the file "Projects/8/decisions/0001-dredge-berth-4.md" in the vault containing:
      """
      ---
      type: decision
      title: Dredge berth 4
      status: accepted
      decided_by: person/robin
      source_lost: fixture
      ---
      ## Decision
      Dredge.
      """
    And the owner puts the file "Assessments/2-old-claim.md" in the vault containing:
      """
      ---
      type: assessment
      title: Berth 4 is too short
      status: retired
      source_lost: fixture
      ---
      ## Assessment
      Taken back.
      """
    And the owner puts the file "Assessments/3-rests-on-old.md" in the vault containing:
      """
      ---
      type: assessment
      title: Berth 4 needs a longer crane
      status: open
      source_lost: fixture
      depends_on: [assessment/2]
      ---
      ## Assessment
      Rests on the old one.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.gap_conflict" is "1"
    And the output field "summary.gap_cites_done" is "1"
    And the output contains "assessment/3: depends_on assessment/2 is retired"
    And the exit code is "0"

  @bug:a2kay-ba8o.35
  Scenario: The doctor counts each call tagged with a project its title, transcript and people never name
    Given the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Call 2026-10-09 09:00 · Dock repair
      event_title: Pier crane sync
      started_at: 2026-10-09T09:00:00Z
      projects: [project/8]
      attachments:
        - name: call.transcript.md
          media_type: text/markdown
          size: 40
          role: transcript
      ---
      ## Summary
      The crane is booked.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-09_09-00-00Z.attachments/call.transcript.md" in the vault containing:
      """
      [00:04] S2: The crane is booked for Friday.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-10_09-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Call 2026-10-10 09:00
      event_title: Weekly sync
      started_at: 2026-10-10T09:00:00Z
      projects: [project/8]
      attachments:
        - name: call.transcript.md
          media_type: text/markdown
          size: 40
          role: transcript
      ---
      ## Summary
      The dock repair starts.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-10_09-00-00Z.attachments/call.transcript.md" in the vault containing:
      """
      [00:04] S2: The dock repair starts on Monday.
      """
    When the owner runs "a2kay doctor"
    Then the output field "summary.project_without_evidence" is "1"
    And the output contains "conversation/2026-10-09_09-00-00Z"
    # Advice to work down, not a failure: the rule reads names only, and a call may name its project in words it cannot know.
    And the exit code is "0"
