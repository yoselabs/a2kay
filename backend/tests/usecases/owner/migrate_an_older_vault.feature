@owner @spec:vault-layout @spec:bootstrap-ontology
Feature: Migrate an older vault
  `a2kay migrate` brings a vault made by an older a2kay up to what this one ships. Init only makes
  new vaults; core carries no compatibility with retired shapes (constitution article 11).

  Background:
    Given an empty folder the owner works in

  Scenario: Migrate renames the marker of a vault made before packs became plugins
    Given the owner puts the file ".a2kay/pack.yml" in the vault containing:
      """
      version: 1
      installed:
        - kernel
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "migrated the knowledge base"
    And the vault holds ".a2kay/plugin.yml"
    And the vault holds no ".a2kay/pack.yml"

  Scenario: Migrate moves a vault's registers to lists
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/list.yml" is deleted
    And the vault file ".a2kay/ontology/list_item.yml" is deleted
    And the owner puts the file ".a2kay/ontology/register.yml" in the vault containing:
      """
      name: register
      root_pattern: "Registers/{slug}/README.md"
      file_pattern: "{parent_path}/registers/{slug}/README.md"
      shape: container
      body: expected
      parents: [project, research]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/ontology/register_item.yml" in the vault containing:
      """
      name: register_item
      file_pattern: "{parent_path}/{n:04}-{slug}.md"
      shape: leaf
      body: expected
      parents: [register]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Risks are in [[register/risks]].
      """
    And the owner puts the file "Projects/harbor/registers/risks/README.md" in the vault containing:
      """
      ---
      title: Risks
      type: register
      id: risks
      ---
      What may go wrong.
      """
    And the owner puts the file "Projects/harbor/registers/risks/0001-crane-may-fail.md" in the vault containing:
      """
      ---
      title: Crane may fail
      type: register_item
      id: "1"
      ---
      Rust on the boom.
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "registers became lists"
    And the vault holds ".a2kay/ontology/list.yml"
    And the vault holds ".a2kay/ontology/list_item.yml"
    And the vault holds no ".a2kay/ontology/register*.yml"
    And the vault file ".a2kay/ontology/list_item.yml" contains "parents: [list]"
    And the vault file ".a2kay/ontology/list.yml" contains "item_fields"
    And the vault holds "Projects/harbor/lists/risks/README.md"
    And the vault holds "Projects/harbor/lists/risks/0001-crane-may-fail.md"
    And the vault holds no "Projects/harbor/registers"
    And the vault file "Projects/harbor/lists/risks/README.md" contains "type: list"
    And the vault file "Projects/harbor/lists/risks/0001-crane-may-fail.md" contains "type: list_item"
    And the vault file "Projects/harbor/README.md" contains "[[list/risks]]"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay migrate"
    Then the output does not contain "registers became lists"

  @spec:vault-format
  Scenario: Migrate renames the kernel kinds, their folders, the notes' types and every link to them
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/observation.yml" is deleted
    And the vault file ".a2kay/ontology/org.yml" is deleted
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 1
      """
    And the owner puts the file ".a2kay/ontology/signal.yml" in the vault containing:
      """
      name: signal
      id: {type: slug}
      file_pattern: "{parent_path}/signals/{slug}.md"
      when_to_use: Happened, said or measured on a date.
      shape: leaf
      parents: [project, research]
      fields:
        - name: title
          type: string
          required: true
        - name: date
          type: datetime
          required: true
        - name: attributed_to
          type: link[person|company]
          required: false
      """
    And the owner puts the file ".a2kay/ontology/company.yml" in the vault containing:
      """
      name: company
      id: {type: slug}
      file_pattern: Companies/{slug}/README.md
      when_to_use: An organization you work with.
      shape: container
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/retired-ids.json" in the vault containing:
      """
      {"signal": ["gauge-1-drifted"], "observation": ["gauge-0-drifted"]}
      """
    And the owner puts the file "Companies/acme/README.md" in the vault containing:
      """
      ---
      title: Acme
      type: company
      ---
      Runs the harbor cranes.
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Acme ([[company/acme|Acme]]) saw [[signal/gauge-3-drifted|Gauge 3 drifted]].
      """
    And the owner puts the file "Projects/harbor/signals/gauge-3-drifted.md" in the vault containing:
      """
      ---
      title: Gauge 3 drifted
      type: signal
      date: '2026-10-01'
      attributed_to: '[[company/acme|Acme]]'
      derived_from: ['[[source/tide-log|Tide log]]']
      ---
      The tide gauge read 40 cm high.
      """
    And the owner puts the file "Sources/tide-log.md" in the vault containing:
      """
      ---
      title: Tide log
      type: source
      ---
      The harbor master's tide log.
      """
    And the owner puts the file "answers.yml" in the vault containing:
      """
      kind-copy:observation: keep
      kind-copy:org: keep
      """
    When the owner runs "a2kay migrate --answers answers.yml"
    Then the exit code is "0"
    And the output contains "kernel kinds renamed (ADR 0053): signal -> observation, company -> org"
    And the output contains "moved 2 folder(s)"
    And the output contains "vault format 1 -> 15"
    And the vault holds ".a2kay/ontology/observation.yml"
    And the vault holds ".a2kay/ontology/org.yml"
    And the vault holds no ".a2kay/ontology/signal.yml"
    And the vault holds no ".a2kay/ontology/company.yml"
    And the vault file ".a2kay/ontology/observation.yml" contains "{parent_path}/observations/{yyyy}/{mm}/{slug}.md"
    And the vault file ".a2kay/ontology/observation.yml" contains "set[link[person|org]]"
    And the vault holds "Orgs/acme/README.md"
    And the vault holds no "Companies"
    And the vault holds "Projects/harbor/observations/2026/10/gauge-3-drifted.md"
    And the vault holds no "Projects/harbor/signals"
    And the vault file "Orgs/acme/README.md" contains "type: org"
    And the vault file "Projects/harbor/observations/2026/10/gauge-3-drifted.md" contains "type: observation"
    And the vault file "Projects/harbor/observations/2026/10/gauge-3-drifted.md" contains "[[org/acme|Acme]]"
    And the vault file "Projects/harbor/README.md" contains "[[observation/gauge-3-drifted|Gauge 3 drifted]]"
    And the vault file ".a2kay/retired-ids.json" contains "gauge-1-drifted"
    And the vault file ".a2kay/retired-ids.json" does not contain "signal"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay migrate"
    Then the output does not contain "renamed"
    And the output does not contain "moved"

  Scenario: Migrate files observations by month, by method, and names the ones with no source
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 3
      """
    And the owner puts the file "People/robin/README.md" in the vault containing:
      """
      ---
      title: Robin Vale
      type: person
      ---
      Harbor master.
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      ---
      Move the harbor.
      """
    And the owner puts the file "Projects/harbor/observations/cranes-ready-friday.md" in the vault containing:
      """
      ---
      title: Robin says the cranes are ready on Friday
      type: observation
      date: '2026-09-30'
      nature: assertion
      attributed_to: '[[person/robin|Robin Vale]]'
      ---
      ## Observed
      The cranes are ready on Friday.
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "1 moved into month folders"
    And the output contains "no source: Projects/harbor/observations/2026/09/cranes-ready-friday.md"
    And the output contains "would write Projects/harbor/observations/2026/09/cranes-ready-friday.md"
    And the vault holds "Projects/harbor/observations/cranes-ready-friday.md"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "1 nature(s) rewritten to the method"
    And the output contains "1 attributed_to wrapped in a list"
    And the output contains "1 observation(s) name no source (derived_from)"
    And the output contains "vault format 3 -> 15"
    And the vault holds no "Projects/harbor/observations/cranes-ready-friday.md"
    And the vault file "Projects/harbor/observations/2026/09/cranes-ready-friday.md" contains "nature: said"
    And the vault file "Projects/harbor/observations/2026/09/cranes-ready-friday.md" contains "nature_was: assertion"
    And the vault file "Projects/harbor/observations/2026/09/cranes-ready-friday.md" contains "- '[[person/robin|Robin Vale]]'"
    And the vault file "Projects/harbor/README.md" contains "Move the harbor."
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output field "missing.observation.derived_from" is "1"
    And the output field "broken_refs" has 0 items
    When the owner runs "a2kay entity read --ref observation/cranes-ready-friday"
    Then the output contains "Robin says the cranes are ready on Friday"
    And the output field "ancestors.0.ref" is "project/harbor"
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "dry run: nothing to migrate"

  @spec:vault-format
  Scenario: Migrate renames call to conversation, its folder, its recorded_at and every link to it
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/conversation.yml" is deleted
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 5
      """
    And the owner puts the file ".a2kay/ontology/call.yml" in the vault containing:
      """
      name: call
      id: {type: instant}
      file_pattern: "Calls/{yyyy}/{mm}/{id}.md"
      when_to_use: One conversation, keyed by its start time.
      shape: leaf
      time: recorded_at
      summary: [recorded_at, duration_sec]
      fields:
        - {name: title, type: string, required: true}
        - {name: recorded_at, type: datetime, required: false}
        - {name: duration_sec, type: int, required: false}
      """
    And the owner puts the file ".a2kay/retired-ids.json" in the vault containing:
      """
      {"call": ["2026-09-01_09-00-00Z"]}
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      ---
      Move the harbor; see [[call/2026-10-06_10-00-00Z|Harbor weekly]].
      """
    And the owner puts the file "Calls/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      type: call
      recorded_at: '2026-10-06T10:00:00Z'
      projects: ['[[project/harbor|Harbor]]']
      ---
      ## Summary
      The harbor ships on Friday.
      """
    And the owner puts the file "Calls/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md" in the vault containing:
      """
      [00:00] S1: We ship on Friday.
      """
    And the owner puts the file "Docs/re-gauge-quote.md" in the vault containing:
      """
      ---
      title: 'Re: gauge quote'
      type: doc
      ---
      From: Robin Vale
      Subject: gauge quote

      Two gauges, delivered in May.
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "would write Conversations/2026/10/2026-10-06_10-00-00Z.md"
    And the vault holds "Calls/2026/10/2026-10-06_10-00-00Z.md"
    Given the owner puts the file "answers.yml" in the vault containing:
      """
      kind-copy:conversation: keep
      """
    When the owner runs "a2kay migrate --answers answers.yml"
    Then the exit code is "0"
    And the output contains "the kind call is conversation now: ontology/call.yml -> conversation.yml"
    And the output contains "moved 1 folder(s) holding 2 file(s) to Conversations/"
    And the output contains "1 conversation(s) retyped, 1 recorded_at renamed started_at, 1 file(s) with links updated"
    And the output contains "looks like a conversation: Docs/re-gauge-quote.md"
    And the output contains "vault format 5 -> 15"
    And the vault holds no ".a2kay/ontology/call.yml"
    And the vault file ".a2kay/ontology/conversation.yml" contains "Conversations/{yyyy}/{mm}/{id}.md"
    And the vault file ".a2kay/ontology/conversation.yml" contains "name: medium"
    And the vault holds no "Calls"
    And the vault holds "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "type: conversation"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "started_at: '2026-10-06T10:00:00Z'"
    And the vault file "Projects/harbor/README.md" contains "[[conversation/2026-10-06_10-00-00Z|Harbor weekly]]"
    And the vault file "Docs/re-gauge-quote.md" contains "type: doc"
    And the vault file ".a2kay/retired-ids.json" contains "conversation"
    When the owner runs "a2kay doctor"
    Then the output field "broken_refs" has 0 items
    When the owner runs "a2kay entity read --ref conversation/2026-10-06_10-00-00Z"
    Then the output contains "The harbor ships on Friday."
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "conversation now"
    And the output does not contain "would"

  Scenario: Migrate renames the org's relationship so no field name has two types
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/org.yml" in the vault containing:
      """
      name: org
      file_pattern: Orgs/{slug}/README.md
      shape: container
      fields:
        - name: title
          type: string
          required: true
        - name: relationship
          type: string
          required: false
          enum: [client, partner, vendor, prospect]
      """
    And the owner puts the file "Orgs/acme/README.md" in the vault containing:
      """
      ---
      title: Acme
      type: org
      id: acme
      relationship: client
      ---
      Cranes.
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "renamed the field relationship to relationship_type"
    And the vault file ".a2kay/ontology/org.yml" contains "name: relationship_type"
    And the vault file "Orgs/acme/README.md" contains "relationship_type: client"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  Scenario: Migrate gives a decision the owner made the owner's person, and lists the ones to review
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      owner: person/robin
      """
    And the owner puts the file "People/robin/README.md" in the vault containing:
      """
      ---
      title: Robin Vale
      type: person
      id: robin
      ---
      The owner.
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Cranes.
      """
    And the owner puts the file "Projects/harbor/decisions/0001-adopt-gauges.md" in the vault containing:
      """
      ---
      title: Adopt gauges
      type: decision
      id: "1"
      decided_by: owner
      ---
      Decided.
      """
    And the owner puts the file "Projects/harbor/decisions/0002-try-buoys.md" in the vault containing:
      """
      ---
      title: Try buoys
      type: decision
      id: "2"
      decided_by: session
      ---
      Tried.
      """
    And the owner puts the file "Projects/harbor/decisions/0003-keep-cranes.md" in the vault containing:
      """
      ---
      title: Keep cranes
      type: decision
      id: "3"
      ---
      Kept.
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "linked 1 decision(s) decided by the owner to person/robin"
    And the output contains "2 decision(s) to review"
    And the output contains "0002-try-buoys.md"
    And the output contains "0003-keep-cranes.md"
    And the vault file "Projects/harbor/decisions/0001-adopt-gauges.md" contains "decided_by: '[[person/robin]]'"
    And the vault file "Projects/harbor/decisions/0002-try-buoys.md" contains "decided_by: session"
    When the owner runs "a2kay migrate"
    Then the output does not contain "linked 1 decision(s)"

  Scenario: Migrate finds the owner's person by the profile when the config names none
    Given the owner runs "a2kay init"
    And the owner puts the file "Profile/me.md" in the vault containing:
      """
      ---
      title: Robin Vale
      type: profile
      ---
      Who I am.
      """
    And the owner puts the file "People/robin/README.md" in the vault containing:
      """
      ---
      title: Robin Vale
      type: person
      id: robin
      ---
      The owner.
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Cranes.
      """
    And the owner puts the file "Projects/harbor/decisions/0001-adopt-gauges.md" in the vault containing:
      """
      ---
      title: Adopt gauges
      type: decision
      id: "1"
      decided_by: owner
      ---
      Decided.
      """
    When the owner runs "a2kay migrate"
    Then the output contains "linked 1 decision(s) decided by the owner to person/robin"

  Scenario: Migrate leaves the owner's decisions alone when it cannot tell who the owner is
    Given the owner runs "a2kay init"
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Cranes.
      """
    And the owner puts the file "Projects/harbor/decisions/0001-adopt-gauges.md" in the vault containing:
      """
      ---
      title: Adopt gauges
      type: decision
      id: "1"
      decided_by: owner
      ---
      Decided.
      """
    When the owner runs "a2kay migrate"
    Then the output contains "owner: person/<slug>"
    And the vault file "Projects/harbor/decisions/0001-adopt-gauges.md" contains "decided_by: owner"

  Scenario: Migrate moves a kind's children into the child kinds' parents, keeping the parents they have
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/project.yml" in the vault containing:
      """
      name: project
      file_pattern: Projects/{slug}/README.md
      shape: container
      body: expected
      fields:
        - name: title
          type: string
          required: true
      children:
        decision: 0..n
        journal: 0..n
        register: 0..n
        gadget: 0..n
      """
    And the owner puts the file ".a2kay/ontology/decision.yml" in the vault containing:
      """
      name: decision
      file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"
      shape: leaf
      body: expected
      parents: [research]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/ontology/journal.yml" in the vault containing:
      """
      name: journal
      file_pattern: "{parent_path}/journal/{yyyy}/{mm}/{slug}.md"
      shape: leaf
      body: expected
      fields:
        - name: title
          type: string
          required: false
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "kinds name their parents now: moved the children of project"
    And the vault file ".a2kay/ontology/project.yml" does not contain "children:"
    And the vault file ".a2kay/ontology/decision.yml" contains "parents: [research, project]"
    And the vault file ".a2kay/ontology/journal.yml" contains "parents: [project]"
    And the vault file ".a2kay/ontology/list.yml" contains "project"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay migrate"
    Then the output does not contain "kinds name their parents now"
    And the vault file ".a2kay/ontology/decision.yml" contains "parents: [research, project]"

  Scenario: Migrate gives the decision kind the link to a person, and leaves a decided_by the owner changed
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/decision.yml" in the vault containing:
      """
      name: decision
      file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"
      shape: leaf
      body: expected
      parents: [project]
      fields:
        - name: title
          type: string
          required: true
        # Who made the choice: the owner, or a session acting alone.
        - name: decided_by
          type: string
          required: false
          enum: [owner, session]
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "decision.decided_by is a required link to a person now"
    And the vault file ".a2kay/ontology/decision.yml" contains "type: link[person]"
    And the vault file ".a2kay/ontology/decision.yml" does not contain "enum: [owner, session]"
    When the owner runs "a2kay migrate"
    Then the output does not contain "decision.decided_by is a required link"
    Given the owner puts the file ".a2kay/ontology/decision.yml" in the vault containing:
      """
      name: decision
      file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"
      shape: leaf
      body: expected
      parents: [project]
      fields:
        - name: title
          type: string
          required: true
        - name: decided_by
          type: string
          required: false
          enum: [owner, session, panel]
      """
    When the owner runs "a2kay migrate"
    Then the output contains "decision.yml declares decided_by in a way of its own"
    And the vault file ".a2kay/ontology/decision.yml" contains "enum: [owner, session, panel]"

  Scenario: Migrate gives a kernel vault the org kind that the kernel gained
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/org.yml" is deleted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "added the kind org"
    And the vault holds ".a2kay/ontology/org.yml"
    When the owner runs "a2kay migrate"
    Then the output does not contain "added the kind org"

  Scenario: Migrate gives a vault already in the current format every kind the kernel gained, task included
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/task.yml" is deleted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "added the kind task"
    And the vault holds ".a2kay/ontology/task.yml"
    When the owner runs "a2kay migrate"
    Then the output does not contain "added the kind task"

  # ADR 0080: a2kay's own jobs run from its package, so a vault holds no copy of one.
  Scenario: Migrate removes the vault's copies of the jobs a2kay runs from its package and keeps the owner's own
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/jobs/adopt_inbox.py" in the vault containing:
      """
      # an old copy, written for an older job context
      """
    And the owner puts the file ".a2kay/jobs/import_calls.py" in the vault containing:
      """
      # another old copy
      """
    And the owner puts the file ".a2kay/jobs/my_own_job.py" in the vault containing:
      """
      # the owner's own job
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "would remove .a2kay/jobs/adopt_inbox.py"
    And the output contains "would remove .a2kay/jobs/import_calls.py"
    And the output does not contain "my_own_job"
    And the vault holds ".a2kay/jobs/adopt_inbox.py"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "job copy(ies) a2kay runs from its own package: "
    And the vault holds no ".a2kay/jobs/adopt_inbox.py"
    And the vault holds no ".a2kay/jobs/import_calls.py"
    And the vault file ".a2kay/jobs/my_own_job.py" contains "the owner's own job"
    When the owner runs "a2kay migrate"
    Then the output does not contain "removed"
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would remove"
    And the output does not contain "handle"

  @bug:a2kay-6g7p.1
  Scenario: Migrate keeps a shipped kind file the vault edited, says where it differs, and replaces it only when asked
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/person.yml" in the vault containing:
      """
      name: person
      id: {type: slug}
      file_pattern: People/{slug}/README.md
      shape: container
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/ontology/widget.yml" in the vault containing:
      """
      name: widget
      id: {type: slug}
      file_pattern: Widgets/{slug}.md
      shape: leaf
      fields:
        - name: title
          type: string
          required: true
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "kept ontology/person.yml"
    And the output contains "fields.tags missing"
    And the output does not contain "widget"
    When the owner runs "a2kay migrate"
    Then the output contains "kept ontology/person.yml"
    And the output contains "--refresh-ontology person"
    And the vault file ".a2kay/ontology/person.yml" does not contain "tags"
    When the owner runs "a2kay migrate --refresh-ontology org --dry-run"
    Then the output contains "kept ontology/person.yml"
    When the owner runs "a2kay migrate --refresh-ontology person"
    Then the output contains "refreshed ontology/person.yml"
    And the vault file ".a2kay/ontology/person.yml" contains "tags"
    And the vault file ".a2kay/ontology/widget.yml" contains "Widgets/{slug}.md"
    When the owner runs "a2kay migrate"
    Then the output does not contain "ontology/person.yml"
    And the output does not contain "widget"

  @bug:a2kay-6g7p.1
  Scenario: A formatting-only difference in a shipped kind file is not stale
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/org.yml" in the vault containing:
      """
      # the same kind, written by hand
      shape: container
      name: org
      id: {type: slug}
      file_pattern: Orgs/{slug}/README.md
      when_to_use: An organization you work with (client, vendor, partner).
      guidance: Notes about the org go in the body. Supporting files (contacts, contracts) go in this org's folder and move with it.
      fields:
        - {name: title, type: string, required: true}
        - {name: website, type: string, required: false}
        - {name: country, type: string, required: false}
        - {name: relationship_type, type: string, required: false, enum: [client, partner, vendor, prospect]}
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would remove"
    And the output does not contain "handle"

  Scenario: Migrate with --dry-run says what the migration would change and writes nothing
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/list.yml" is deleted
    And the owner puts the file ".a2kay/ontology/project.yml" in the vault containing:
      """
      name: project
      file_pattern: Projects/{slug}/README.md
      shape: container
      body: expected
      fields:
        - name: title
          type: string
          required: true
      children:
        journal: 0..n
      """
    And the owner puts the file ".a2kay/ontology/register.yml" in the vault containing:
      """
      name: register
      root_pattern: "Registers/{slug}/README.md"
      shape: container
      fields:
        - name: title
          type: string
          required: true
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "would change .a2kay/ontology/project.yml"
    And the output contains "would write .a2kay/ontology/list.yml"
    And the output contains "dry run: nothing was written"
    And the output does not contain "updated the knowledge base"
    And the vault file ".a2kay/ontology/project.yml" contains "children:"
    And the vault holds no ".a2kay/ontology/list.yml"
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "would change .a2kay/ontology/project.yml"
    When the owner runs "a2kay migrate"
    And the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would "
    And the output contains "kept ontology/project.yml"
    And the output contains "dry run: nothing was written"

  Scenario: Migrate on a folder that is not a vault creates nothing
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "not a vault"
    And the vault holds no ".a2kay"
    When the owner runs "a2kay migrate"
    Then the exit code is "1"
    And the vault holds no ".a2kay"

  Scenario: Migrate turns a decision's folder number into a handle and puts its id in the file name
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/decision.yml" in the vault containing:
      """
      name: decision
      file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"
      shape: leaf
      parents: [project, research]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      """
    And the owner puts the file "Projects/dock/README.md" in the vault containing:
      """
      ---
      type: project
      title: Dock
      ---
      """
    And the owner puts the file "Projects/harbor/decisions/0001-adopt-gauges.md" in the vault containing:
      """
      ---
      type: decision
      id: 12
      title: Adopt gauges
      ---
      """
    And the owner puts the file "Projects/dock/decisions/0001-pour-the-pier.md" in the vault containing:
      """
      ---
      type: decision
      id: 12
      title: Pour the pier
      ---
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "would remove Projects/harbor/decisions/0001-adopt-gauges.md"
    And the vault holds "Projects/harbor/decisions/0001-adopt-gauges.md"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault holds "Projects/dock/decisions/0012-pour-the-pier.md"
    And the vault holds "Projects/harbor/decisions/0013-adopt-gauges.md"
    And the vault file "Projects/harbor/decisions/0013-adopt-gauges.md" contains "handle: 1"
    And the vault file "Projects/harbor/decisions/0013-adopt-gauges.md" does not contain "id:"
    And the vault file ".a2kay/ontology/decision.yml" contains "ADR {n:04}"
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would remove"
    And the output does not contain "handle"

  Scenario: Migrate writes an id once, keeps two journals of one day apart, and leaves attachments alone
    Given the owner runs "a2kay init"
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      """
    And the owner puts the file "Projects/dock/README.md" in the vault containing:
      """
      ---
      type: project
      title: Dock
      ---
      """
    And the owner puts the file "Projects/harbor/journal/2026/05/2026-05-07.md" in the vault containing:
      """
      ---
      type: journal
      id: 2026-05-07
      title: Gauges
      ---
      """
    And the owner puts the file "Projects/dock/journal/2026/05/2026-05-07.md" in the vault containing:
      """
      ---
      type: journal
      id: 122-2026-05-07
      title: Pier
      ---
      """
    And the owner puts the file "Calls/2026/10/2026-10-13_17-31-22Z.md" in the vault containing:
      """
      ---
      type: call
      id: 2026-10-13_17-31-22Z
      title: Harbor sync
      ---
      """
    And the owner puts the file "Calls/2026/10/2026-10-13_17-31-22Z.attachments/2026-10-13_17-31-22Z.md" in the vault containing:
      """
      ---
      transcript_version: 3
      kind: call
      ---
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault file "Conversations/2026/10/2026-10-13_17-31-22Z.md" does not contain "id:"
    And the vault file "Projects/harbor/journal/2026/05/2026-05-07.md" does not contain "id:"
    And the vault holds "Projects/dock/journal/2026/05/2026-05-07-2.md"
    And the vault holds no "Projects/dock/journal/2026/05/2026-05-07.md"
    And the vault holds "Conversations/2026/10/2026-10-13_17-31-22Z.attachments/2026-10-13_17-31-22Z.md"
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would"
    When the owner runs "a2kay doctor"
    Then the output does not contain "id_written_twice"
    And the output does not contain "unplaced_file"
    And the output does not contain "list_item"

  @bug:a2kay-3xst
  Scenario: Migrate gives a repeated number id the next free number, never a suffix
    Given the owner runs "a2kay init"
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      """
    And the owner puts the file "Projects/dock/README.md" in the vault containing:
      """
      ---
      type: project
      title: Dock
      ---
      """
    And the owner puts the file "Projects/harbor/decisions/0005-adopt-gauges.md" in the vault containing:
      """
      ---
      type: decision
      id: 5
      handle: 1
      title: Adopt gauges
      ---
      """
    And the owner puts the file "Projects/dock/decisions/0005-pour-the-pier.md" in the vault containing:
      """
      ---
      type: decision
      id: 5
      handle: 2
      title: Pour the pier
      ---
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault holds "Projects/dock/decisions/0005-pour-the-pier.md"
    And the vault holds "Projects/harbor/decisions/0006-adopt-gauges.md"
    And the vault holds no "Projects/harbor/decisions/0005-adopt-gauges.md"
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would"

  @spec:attachment-projection @bundled_jobs
  Scenario: Migrate moves a call's transcript out of its minutes and a doc's projection beside its file
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 2
      """
    And the owner puts the file "Calls/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      recorded_at: '2026-10-06T10:00:00Z'
      transcriber: a speech model
      transcribed_at: '2026-10-06T11:00:00Z'
      audio:
        - 2026-10-06_10-00-00Z_mic.wav
      type: call
      ---
      ## Summary

      The harbor ships on Friday.

      ---

      [00:00] S1: We ship on Friday.

      [00:04] S2: Agreed, the cranes are ready.

      [00:09] S1: Then it is settled.
      """
    And the owner puts the file "Calls/2026/10/2026-10-07_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Dock check-in
      type: call
      ---
      [00:00] S1: The dock lights are out.

      [00:03] S2: I will call the electrician.

      [00:07] S1: Thanks.
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      ---
      Move the harbor.
      """
    And the owner puts the file "Projects/harbor/docs/pier-brief.attachments/pier-brief.html" in the vault containing:
      """
      <html><body><p>Berth four opens in May.</p></body></html>
      """
    And the owner puts the file "Projects/harbor/docs/pier-brief.attachments/pier-plan.html" in the vault containing:
      """
      <html><body><p>Berth five opens in June.</p></body></html>
      """
    And the owner puts the file "Projects/harbor/docs/pier-brief.md" in the vault containing:
      """
      ---
      title: Pier brief
      type: doc
      attachments:
        - {name: pier-brief.html, media_type: text/html, size: 59, role: source}
        - {name: pier-plan.html, media_type: text/html, size: 59, role: supporting}
      projection_status: done
      projection: {engine: trafilatura, fidelity: high}
      ---
      The brief we sent the harbor master.

      <!-- a2kay:projection start -->
      Berth four opens in May.
      <!-- a2kay:projection end -->
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "2 transcript(s) moved out of the body"
    And the output contains "1 body region(s) became projection files"
    And the output contains "vault format 2 -> 15"
    And the vault holds "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/2026-10-06_10-00-00Z.transcript.md" contains "the cranes are ready"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "The harbor ships on Friday."
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" does not contain "[00:04]"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "role: transcript"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "{file: 2026-10-06_10-00-00Z_mic.wav, kind: audio, stored: false}"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "kind: transcript, produced_by: a"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" does not contain "transcriber:"
    And the vault file "Conversations/2026/10/2026-10-07_10-00-00Z.md" contains "minutes: pending"
    And the vault file "Projects/harbor/docs/pier-brief.attachments/pier-brief.html.md" contains "Berth four opens in May."
    And the vault file "Projects/harbor/docs/pier-brief.md" does not contain "a2kay:projection"
    And the vault file "Projects/harbor/docs/pier-brief.md" does not contain "projection_status"
    And the vault file "Projects/harbor/docs/pier-brief.md" contains "The brief we sent the harbor master."
    And the vault file "Projects/harbor/docs/pier-brief.md" contains "{status: done, file: pier-brief.html.md, engine: trafilatura"
    And the vault file "Projects/harbor/docs/pier-brief.md" contains "{status: pending}"
    When the owner runs "a2kay migrate --dry-run"
    Then the output does not contain "would "
    When the owner runs "a2kay admin trust_vault"
    And the owner runs "a2kay admin run_job --name project-attachment"
    Then the vault file "Projects/harbor/docs/pier-brief.attachments/pier-plan.html.md" contains "Berth five opens in June."
    When the owner runs "a2kay doctor"
    Then the output contains "thread_missing"
    And the output does not contain "unrecorded"

  @spec:vault-format
  Scenario: A vault that records no format is refused until migrate records it
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/vault-format.yml" is deleted
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "run `a2kay migrate`"
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "vault format not recorded -> 15"
    And the output contains "would write .a2kay/vault-format.yml"
    And the vault holds no ".a2kay/vault-format.yml"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"
    When the owner runs "a2kay migrate"
    Then the output does not contain "vault format"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  @spec:vault-format
  Scenario: A vault an older format records is refused until migrate brings it forward
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 1
      """
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "in format 1"
    And the output contains "run `a2kay migrate`"
    When the owner runs "a2kay migrate"
    Then the output contains "vault format 1 -> 15"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"

  @spec:vault-format
  Scenario: A vault in a newer format is refused by every verb, by status and by migrate, and left as it is
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 99
      """
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "in format 99, written by a newer a2kay; this a2kay reads up to 15 - update a2kay and restart"
    When the owner runs "a2kay admin health"
    Then the exit code is "1"
    And the output contains "update a2kay and restart"
    When the owner runs "a2kay serve --transport http --port $PORT"
    Then the exit code is "1"
    And the output contains "update a2kay and restart"
    And the output contains "a2kay: refused: "
    When the owner runs "a2kay status"
    Then the exit code is "1"
    And the output contains "vault format 99, this a2kay reads 15"
    And the output contains "update a2kay and restart"
    When the owner runs "a2kay migrate"
    Then the exit code is "1"
    And the output contains "update a2kay and restart"
    And the vault file ".a2kay/vault-format.yml" contains "format: 99"

  @spec:vault-format
  Scenario: Migrate stamps source_lost on each judgement the provenance rule would refuse, and the doctor counts them apart
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 6
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      ---
      Move the harbor.
      """
    And the owner puts the file "Projects/harbor/decisions/0001-use-oak.md" in the vault containing:
      """
      ---
      # kept comment
      title: Use oak
      type: decision
      decided_by: person/robin
      ---
      Oak holds.
      """
    And the owner puts the file "Projects/harbor/questions/1-which-oak.md" in the vault containing:
      """
      ---
      title: Which oak
      kind: request
      type: question
      ---
      Which?
      """
    And the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      ---
      Gauge 3 read 40 cm high.
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "stamped source_lost on 2 judgement(s): 1 decision(s), 1 question(s)"
    And the output contains "vault format 6 -> 15"
    And the vault file "Projects/harbor/decisions/0001-use-oak.md" contains "# kept comment"
    And the vault file "Projects/harbor/decisions/0001-use-oak.md" contains "predates provenance fields (format 7)"
    And the vault file "Projects/harbor/questions/1-which-oak.md" contains "predates provenance fields (format 7)"
    And the vault file "Observations/2026/10/gauge-high.md" does not contain "source_lost"
    When the owner runs "a2kay doctor"
    Then the output contains "provenance_predates"
    And the output contains "decision/1: source lost: predates provenance fields (format 7)"

  @spec:vault-format
  Scenario: Migrate moves a derived_from link that names no record to related and follows the observation's record in
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 6
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      ---
      Move the harbor.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      type: conversation
      started_at: '2026-10-06T10:00:00Z'
      ---
      We ship.
      """
    And the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      derived_from: ['[[conversation/2026-10-06_10-00-00Z]]']
      ---
      Gauge 3 read 40 cm high.
      """
    And the owner puts the file "Projects/harbor/decisions/0001-use-oak.md" in the vault containing:
      """
      ---
      title: Use oak
      type: decision
      decided_by: person/robin
      derived_from: ['[[observation/gauge-high]]']
      ---
      Oak holds.
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "moved 1 derived_from link(s) that name no record to related"
    And the output contains "followed 1 record(s) in"
    And the vault file "Projects/harbor/decisions/0001-use-oak.md" contains "related: ['[[observation/gauge-high]]']"
    And the vault file "Projects/harbor/decisions/0001-use-oak.md" contains "derived_from: ['[[conversation/2026-10-06_10-00-00Z]]']"
    And the vault file "Projects/harbor/decisions/0001-use-oak.md" does not contain "source_lost"

  @spec:vault-format
  Scenario: Migrate brings a conversation's Action items into the grammar, drops none and names each guess
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 7
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      type: conversation
      started_at: '2026-10-06T10:00:00Z'
      ---
      ## Action items

      - [ ] (me) Send the tide report
      - Ana Ortiz: book the pilot boat
      - Chase the buoys
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "vault format 7 -> 15"
    And the output contains "conversation/2026-10-06_10-00-00Z: owner taken from the sentence"
    And the output contains "conversation/2026-10-06_10-00-00Z: owner not named"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others — Ana Ortiz) book the pilot boat"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others) Chase the buoys"

  @spec:vault-format
  Scenario: Migrate reads the owner's names from the profile, splits a two-owner line, and moves metadata out of the Action items
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 7
      """
    And the owner puts the file "Profile/me.md" in the vault containing:
      """
      ---
      title: Robin Vale
      aliases: [Robin, Rob V.]
      ---
      Me.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      type: conversation
      started_at: '2026-10-06T10:00:00Z'
      ---
      ## Action items

      ended_at estimated: no times.
      - Rob V.: offered a harness
      - Robin / Mira: hand over the buoys
      - Open: whether to meet
      - Everyone: add inputs
      - Mira: write the insights. Robin: make the slide
      - [ ] (others — Acme (Ana/Mira)) Send the deck
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (me) offered a harness"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (me + Mira) hand over the buoys"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others) Open: whether to meet"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others) Everyone: add inputs"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (me) make the slide"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others — Acme (Ana/Mira)) Send the deck"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "ended_at estimated: no times."

  @spec:vault-format
  Scenario: Migrate files an ask for a first name that fits two participants, and a second run finds nothing to change
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 7
      """
    And the owner puts the file "Profile/me.md" in the vault containing:
      """
      ---
      title: Robin Vale
      ---
      Me.
      """
    And the owner puts the file "People/robin-vale/README.md" in the vault containing:
      """
      ---
      type: person
      title: Robin Vale
      aliases: [Robin]
      ---
      """
    And the owner puts the file "People/robin-quill/README.md" in the vault containing:
      """
      ---
      type: person
      title: Robin Quill
      ---
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      title: Harbor weekly
      type: conversation
      started_at: '2026-10-06T10:00:00Z'
      participants: [Robin Vale, Robin Quill]
      ---
      ## Action items

      - Robin: send the tide report
      """
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "1 unresolved"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "- [ ] (others — Robin, unresolved) send the tide report"
    And the vault file "Asks/001-which-robin-owns-2026-10-06-10-00-00z.md" contains "asked_by: migrate"
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "nothing to migrate"


  @spec:vault-format
  Scenario Outline: Format 9 links me only to the one person named by the profile
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner puts the file "Profile/me.md" in the vault containing:
      """
      ---
      title: <title>
      legal_name: <legal>
      aliases: <aliases>
      ---
      Me.
      """
    And the owner puts the file "People/robin-vale/README.md" in the vault containing:
      """
      ---
      type: person
      title: Robin Vale
      ---
      """
    And the owner puts the file "People/mira-quill/README.md" in the vault containing:
      """
      ---
      type: <other_type>
      title: <other_title>
      ---
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly
      speakers:
        - label: me
          <assignment>
      ---
      ## Action items

      _(none)_
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "<report>"
    And the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "vault format 8 -> 15"
    And the output contains "<report>"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" <has> "person: '[[person/robin-vale]]'"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted

    Examples:
      | title | legal | aliases | other_title | other_type | assignment | report | has |
      | Robin Vale |  | [] | Mira Quill | person | # no person | linked 1 me speaker(s) | contains |
      | My profile | Robin Vale | [] | Mira Quill | person | person: null | linked 1 me speaker(s) | contains |
      | My profile |  | [Robin Vale] | Mira Quill | person | person: '' | linked 1 me speaker(s) | contains |
      | robin vale | Robin Vale | [Robin Vale] | Mira Quill | person | person: [] | linked 1 me speaker(s) | contains |
      | My profile |  | Robin Vale | Mira Quill | person | person: {} | linked 1 me speaker(s) | contains |
      | My profile |  | [] | Mira Quill | person | # no person | owner is not a single person | does not contain |
      | Robin Vale | Mira Quill | [] | Mira Quill | person | # no person | owner is not a single person | does not contain |
      | My profile |  | [Robin Vale, Mira Quill] | Mira Quill | person | # no person | owner is not a single person | does not contain |
      | Robin Vale |  | [] | Robin Vale | 'person' # another person | # no person | owner is not a single person | does not contain |

  @spec:vault-format
  Scenario: Format 9 preserves assigned people and reports every unmatched track without inventing speakers
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly # keep this comment
      speakers:
        - label: me
          person: '[[person/robin-vale]]'
        - label: S1
        - label: others
          person: ''
        - label: S2
          person: '[[person/mira-quill]]'
        - label: Dana Reyes
      ---
      ## Action items

      _(none)_
      """
    And the owner puts the file "Conversations/2026/10/2026-10-07_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: No labels recorded
      ---
      Minutes.
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "Conversations/2026/10/2026-10-06_10-00-00Z.md: unmatched speakers: Dana Reyes;"
    And the output does not contain "S1"
    And the output does not contain "others"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "person: '[[person/robin-vale]]'"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "person: '[[person/mira-quill]]'"
    And the vault file "Conversations/2026/10/2026-10-06_10-00-00Z.md" contains "# keep this comment"
    And the vault file "Conversations/2026/10/2026-10-07_10-00-00Z.md" does not contain "speakers:"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the vault's files and commit are as they were noted


  @spec:job-runtime
  Scenario Outline: Migration retires regeneration jobs while preserving profile files and custom jobs
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/jobs/<job>.py" in the vault containing:
      """
      # An older copy, edited by its owner.
      __a2kay_job__ = {"name": "legacy-regen", "schedule": "1d", "needs": ["llm"]}
      def run(ctx):
          raise RuntimeError("must never execute")
      """
    And the owner puts the file ".a2kay/jobs/local_notes.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "local-notes"}
      def run(ctx):
          return {"kept": True}
      """
    And the owner puts the file "Profile/me.md" in the vault containing:
      """
      ---
      type: profile
      title: Robin Vale
      ---
      See the owner person.
      """
    And the owner puts the file "Profile/me.distilled.md" in the vault containing:
      """
      A previous generated summary, kept for review.
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "would remove .a2kay/jobs/<job>.py"
    And the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "job copy(ies)"
    And the vault holds no ".a2kay/jobs/profile_regen.py"
    And the vault holds no ".a2kay/jobs/intro_regen.py"
    And the vault file ".a2kay/jobs/local_notes.py" contains "local-notes"
    And the vault file "Profile/me.md" contains "See the owner person."
    And the vault file "Profile/me.distilled.md" contains "kept for review"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted
    And the output does not contain "job copy(ies)"

    Examples:
      | job           |
      | profile_regen |
      | intro_regen   |

  @bug:a2kay-6x01.26
  Scenario: Migrate on a vault that is not under version control commits nothing and says nothing of git
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/vault-format.yml" is deleted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output does not contain "committed"

  @spec:stage
  Scenario: Migrate asks what it cannot decide, exits 3, and finishes from the owner's answers (ADR 0084)
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/vault-format.yml" is deleted
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      stages: [Survey, Dredging]
      ---
      What.
      """
    And the owner puts the file "Projects/harbor/docs/chart.md" in the vault containing:
      """
      ---
      type: doc
      title: Chart
      stage: Launch
      ---
      Body.
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate"
    Then the exit code is "3"
    And the output contains "id: stage-name:harbor:Launch"
    And the output contains "id: stage-dates:stage/1"
    And the output contains "--answers FILE"
    And the vault holds no ".a2kay/vault-format.yml"
    And the vault file "Projects/harbor/docs/chart.md" contains "stage: Launch"
    Given the owner puts the file "answers.yml" in the vault containing:
      """
      stage-name:harbor:Launch: create
      stage-dates:stage/1: 2026-01-05..2026-02-01
      stage-dates:stage/2: unknown
      stage-dates:stage/3: unknown
      """
    When the owner runs "a2kay migrate --answers answers.yml --allow-dirty"
    Then the exit code is "0"
    And the vault file "Projects/harbor/docs/chart.md" contains "[[stage/3|Launch]]"
    And the vault file "Projects/harbor/stages/0001-survey.md" contains "starts_on: 2026-01-05"
    And the vault holds ".a2kay/vault-format.yml"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --answers answers.yml"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted

  Scenario: Format 12 moves a project's research list onto each research and asks about an entry with no research (ADR 0085)
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/vault-format.yml" is deleted
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      research: ['[[research/tides|Tides]]', research/silt]
      ---
      What.
      """
    And the owner puts the file "Researches/tides/README.md" in the vault containing:
      """
      ---
      type: research
      title: Tides
      ---
      Question.
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate"
    Then the exit code is "3"
    And the output contains "id: research-missing:harbor:silt"
    And the vault file "Researches/tides/README.md" contains "[[project/harbor|Harbor]]"
    And the vault file "Projects/harbor/README.md" contains "research:"
    And the vault holds no ".a2kay/vault-format.yml"
    Given the owner puts the file "answers.yml" in the vault containing:
      """
      research-missing:harbor:silt: drop
      """
    When the owner runs "a2kay migrate --answers answers.yml --allow-dirty"
    Then the exit code is "0"
    And the vault file "Projects/harbor/README.md" does not contain "research:"
    And the vault holds ".a2kay/vault-format.yml"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted

  @bug:a2kay-ba8o.67
  Scenario: A dry run says exactly what the apply does, step by step, with the same refs (the summary is the apply's own report)
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner puts the file "Projects/reef/README.md" in the vault containing:
      """
      ---
      type: project
      title: Reef
      stages: [Survey, Dredging]
      research: [research/tides, research/winds]
      ---
      What.
      """
    And the owner puts the file "Projects/dune/README.md" in the vault containing:
      """
      ---
      type: project
      title: Dune
      research: [research/tides]
      ---
      What.
      """
    And the owner puts the file "Projects/fjord/README.md" in the vault containing:
      """
      ---
      type: project
      title: Fjord
      research: [research/ice, research/winds]
      ---
      What.
      """
    And the owner puts the file "Projects/glacier/README.md" in the vault containing:
      """
      ---
      type: project
      title: Glacier
      research: [research/ice]
      ---
      What.
      """
    And the owner puts the file "Projects/lagoon/README.md" in the vault containing:
      """
      ---
      type: project
      title: Lagoon
      research: [research/tides]
      ---
      What.
      """
    And the owner puts the file "Projects/mesa/README.md" in the vault containing:
      """
      ---
      type: project
      title: Mesa
      research: [research/winds, research/gone-a]
      ---
      What.
      """
    And the owner puts the file "Projects/tundra/README.md" in the vault containing:
      """
      ---
      type: project
      title: Tundra
      research: [research/ice, research/gone-b]
      ---
      What.
      """
    And the owner puts the file "Projects/steppe/README.md" in the vault containing:
      """
      ---
      type: project
      title: Steppe
      research: [research/winds]
      ---
      What.
      """
    And the owner puts the file "Researches/tides/README.md" in the vault containing:
      """
      ---
      type: research
      title: Tides
      ---
      Question.
      """
    And the owner puts the file "Researches/winds/README.md" in the vault containing:
      """
      ---
      type: research
      title: Winds
      ---
      Question.
      """
    And the owner puts the file "Researches/ice/README.md" in the vault containing:
      """
      ---
      type: research
      title: Ice
      ---
      Question.
      """
    And the owner puts the file "Projects/reef/docs/chart.md" in the vault containing:
      """
      ---
      type: doc
      title: Chart
      stage: Survey
      ---
      Body.
      """
    And the owner puts the file "Assessments/tide-risk.md" in the vault containing:
      """
      ---
      type: assessment
      title: tide-risk
      confidence: high
      ---
      Body.
      """
    And the owner puts the file "Assessments/wind-risk.md" in the vault containing:
      """
      ---
      type: assessment
      title: wind-risk
      confidence: high
      ---
      Body.
      """
    And the owner puts the file "Notes/quote.md" in the vault containing:
      """
      ---
      type: note
      title: Quote
      no_excerpt: translated
      ---
      Body.
      """
    And the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly
      speakers:
        - label: me
      ---
      Body.
      """
    And the owner puts the file "answers.yml" in the vault containing:
      """
      research-missing:mesa:gone-a: drop
      research-missing:tundra:gone-b: create
      stage-dates:stage/1: 2026-01-05..2026-02-01
      stage-dates:stage/2: unknown
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --dry-run --answers answers.yml"
    Then the exit code is "0"
    And the output contains "confidence was dropped from 2 assessment(s)"
    And the output contains "Assessments/tide-risk.md, Assessments/wind-risk.md"
    And the output contains "no_excerpt: translated became paraphrased on 1 entit(ies)"
    And the output contains "Notes/quote.md"
    And the output contains "unmatched speakers: me"
    And the output contains "reef: 2 stage(s) made"
    And the output contains "linked 1 page(s) to their stage: Projects/reef/docs/chart.md"
    And the output contains "gave dates to 1 stage(s): Projects/reef/stages/0001-survey.md"
    And the output contains "reef: 2 research(es) now name it"
    And the output contains "fjord: 2 research(es) now name it"
    And the output contains "mesa: 1 research(es) now name it"
    And the output contains "tundra: 2 research(es) now name it"
    And the output contains "steppe: 1 research(es) now name it"
    And the output contains "research: 11 link(s) across 8 project(s)"
    And the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate --answers answers.yml"
    Then the exit code is "0"
    And the output contains "confidence was dropped from 2 assessment(s)"
    And the output contains "Assessments/tide-risk.md, Assessments/wind-risk.md"
    And the output contains "no_excerpt: translated became paraphrased on 1 entit(ies)"
    And the output contains "Notes/quote.md"
    And the output contains "unmatched speakers: me"
    And the output contains "reef: 2 stage(s) made"
    And the output contains "linked 1 page(s) to their stage: Projects/reef/docs/chart.md"
    And the output contains "gave dates to 1 stage(s): Projects/reef/stages/0001-survey.md"
    And the output contains "reef: 2 research(es) now name it"
    And the output contains "fjord: 2 research(es) now name it"
    And the output contains "mesa: 1 research(es) now name it"
    And the output contains "tundra: 2 research(es) now name it"
    And the output contains "steppe: 1 research(es) now name it"
    And the output contains "research: 11 link(s) across 8 project(s)"

  @bug:a2kay-ba8o.67
  Scenario: A dry run with questions open still names every project whose research it would write
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner puts the file "Projects/reef/README.md" in the vault containing:
      """
      ---
      type: project
      title: Reef
      research: [research/tides]
      ---
      What.
      """
    And the owner puts the file "Projects/mesa/README.md" in the vault containing:
      """
      ---
      type: project
      title: Mesa
      research: [research/winds, research/gone-a]
      ---
      What.
      """
    And the owner puts the file "Projects/tundra/README.md" in the vault containing:
      """
      ---
      type: project
      title: Tundra
      research: [research/ice, research/gone-b]
      ---
      What.
      """
    And the owner puts the file "Researches/tides/README.md" in the vault containing:
      """
      ---
      type: research
      title: Tides
      ---
      Question.
      """
    And the owner puts the file "Researches/winds/README.md" in the vault containing:
      """
      ---
      type: research
      title: Winds
      ---
      Question.
      """
    And the owner puts the file "Researches/ice/README.md" in the vault containing:
      """
      ---
      type: research
      title: Ice
      ---
      Question.
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "reef: 1 research(es) now name it"
    And the output contains "mesa: 1 research(es) now name it"
    And the output contains "waits for an answer"
    And the output contains "tundra: 1 research(es) now name it"
    And the output contains "research: 3 link(s) across 3 project(s)"
    And the output contains "would change Researches/winds/README.md"

  @bug:a2kay-ba8o.70 @spec:vault-format
  Scenario Outline: A vault copy of a kernel kind that is any version a2kay shipped is brought up to the current one, whatever the ledger says
    Given the owner runs "a2kay init"
    And the vault holds ".a2kay/ontology/<kind>.yml" as a2kay shipped it at format 12
    And the vault file ".a2kay/shipped-kinds.yml" is deleted
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 12
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate --dry-run"
    Then the exit code is "0"
    And the output contains "would change .a2kay/ontology/<kind>.yml"
    And the vault file ".a2kay/ontology/<kind>.yml" does not contain "<declared>"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "refreshed ontology/<kind>.yml"
    And the output contains "vault format 12 -> 15"
    And the vault file ".a2kay/ontology/<kind>.yml" contains "<declared>"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted

    Examples:
      | kind         | declared       |
      | conversation | split_decision |
      | conversation | attributions   |
      | record       | from_sec       |
      | ask          | queue:         |

  @bug:a2kay-ba8o.70 @spec:vault-format
  Scenario: A kind copy the owner edited and that lacks a declaration is asked about, kept on keep, replaced on refresh
    Given the owner runs "a2kay init"
    And the vault holds ".a2kay/ontology/conversation.yml" as a2kay shipped it at format 12
    And the owner puts the file ".a2kay/ontology/conversation.yml" in the vault containing:
      """
      name: conversation
      root_pattern: "Conversations/{id}/README.md"
      file_pattern: "Conversations/{id}/README.md"
      shape: leaf
      body: expected
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 12
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate"
    Then the exit code is "3"
    And the output contains "id: kind-copy:conversation"
    And the vault file ".a2kay/vault-format.yml" contains "format: 12"
    Given the owner puts the file "answers.yml" in the vault containing:
      """
      kind-copy:conversation: refresh
      """
    When the owner runs "a2kay migrate --answers answers.yml --allow-dirty"
    Then the exit code is "0"
    And the vault file ".a2kay/ontology/conversation.yml" contains "split_decision"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"

  @bug:a2kay-ba8o.70 @spec:vault-format
  Scenario: A conversation kind the owner edited and keeps is left as it is and not asked about again
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/conversation.yml" in the vault containing:
      """
      name: conversation
      root_pattern: "Conversations/{id}/README.md"
      file_pattern: "Conversations/{id}/README.md"
      shape: leaf
      body: expected
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 12
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    And the owner puts the file "answers.yml" in the vault containing:
      """
      kind-copy:conversation: keep
      """
    When the owner runs "a2kay migrate --answers answers.yml --allow-dirty"
    Then the exit code is "0"
    And the vault file ".a2kay/ontology/conversation.yml" does not contain "split_decision"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output does not contain "kind-copy"

  @bug:a2kay-ba8o.70 @spec:vault-format
  Scenario Outline: A vault migrated from the stale conversation kind takes <verb>, and one still holding it is refused
    Given the owner runs "a2kay init"
    And the vault holds ".a2kay/ontology/conversation.yml" as a2kay shipped it at format 12
    And the vault file ".a2kay/shipped-kinds.yml" is deleted
    And the owner files the call "2026-10-06_10-00-00Z" lasting 4000 seconds with the transcript:
      """
      [00:04] me: I will send the tide report.
      [58:32] S1: The crane review starts now.
      """
    When the owner runs "<command>" with the version of "conversation/2026-10-06_10-00-00Z"
    Then the exit code is "2"
    And the output contains "undeclared_field:split_decision"
    Given the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 12
      """
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "would change .a2kay/ontology/conversation.yml"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    When the owner runs "<command>" with the version of "conversation/2026-10-06_10-00-00Z"
    Then the exit code is "0"

    Examples:
      | verb                    | command                                                                                                                                         |
      | a split to validate     | a2kay entity split --ref conversation/2026-10-06_10-00-00Z --version {version} --validate-only --parts '[{"title": "A"}, {"at": "00:58:32", "title": "B"}]' |
      | the one_call answer     | a2kay entity update --ref conversation/2026-10-06_10-00-00Z --version {version} --fields '{"split_decision": "one_call"}'                     |

  @bug:a2kay-ba8o.71
  Scenario: A vault that has just been migrated has nothing left for a dry run to list (no step leaves a file another step rewrites)
    Given the owner runs "a2kay init"
    And the owner runs "git init -q"
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner puts the file "Projects/reef/README.md" in the vault containing:
      """
      ---
      type: project
      title: Reef
      research: [research/tides, research/winds]
      ---
      What.
      """
    And the owner puts the file "Researches/tides/README.md" in the vault containing:
      """
      ---
      type: research
      title: Tides
      ---
      Question.
      """
    And the owner puts the file "Researches/winds/README.md" in the vault containing:
      """
      ---
      type: research
      title: Winds
      projects: ['[[project/dune|Dune]]']
      ---
      Question.
      """
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    When the owner runs "a2kay migrate --dry-run"
    Then the output contains "nothing to migrate"
    And the output does not contain "would change"

  @bug:a2kay-1ey3.1
  Scenario Outline: Retiring obsolete asks is explicit, reports without writing, and applies once
    Given the owner runs "a2kay init"
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Old question
      asked_by: <asker>
      ---
      Old question.
      """
    When the owner runs "a2kay migrate"
    Then the vault holds "Asks/001-question.md"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --retire-asks"
    Then the exit code is "0"
    And the output contains "<asker>: retired 1, kept 0"
    And the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the vault holds no "Asks/001-question.md"
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the output contains "<asker>: retired 0, kept 0"

    Examples:
      | asker           |
      | adopt-inbox     |
      | attribute-calls |
      | match-evidence  |

  @bug:a2kay-1ey3.1
  Scenario: Retirement keeps answers that cannot be applied and leaves other askers alone
    Given the owner runs "a2kay init"
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Absorb the missing item
      asked_by: adopt-inbox
      answer: '[[project/missing]]'
      about: ['[[inbox/404]]']
      ---
      Keep this answer.
      """
    And the owner puts the file "Asks/002-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 2
      title: Split the call
      asked_by: write-call-minutes:split
      ---
      Keep this question.
      """
    And the owner puts the file "Asks/003-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 3
      title: A lost commitment
      asked_by: read-the-call:match
      payload: {candidate: {title: Incomplete}}
      ---
      Cannot file this yet.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "adopt-inbox: retired 0, kept 1"
    And the output contains "read-the-call:match: retired 0, kept 1"
    And the vault holds "Asks/001-question.md"
    And the vault file "Asks/001-question.md" contains "[[project/missing]]"
    And the vault holds "Asks/002-question.md"
    And the vault holds "Asks/003-question.md"

  @bug:a2kay-1ey3.1
  Scenario Outline: An unfiled match candidate becomes a proposed task with the source sensitivity, once
    Given the owner runs "a2kay init"
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      sensitivity: <sensitivity>
      ---
      A call.
      """
    And the owner puts the file "Tasks/0001-send.md" in the vault containing:
      """
      ---
      type: task
      id: 1
      title: Send the plan
      status: open
      urgency: later
      ---
      Send it.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      payload:
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the revised plan
          quote: I will send the revised plan.
          at: '00:12'
          firmness: firm
      ---
      File this saying.
      """
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --retire-asks"
    Then the exit code is "0"
    And the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "read-the-call:match: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Tasks/0002-send-the-revised-plan.md" contains "status: proposed"
    And the vault file "Tasks/0002-send-the-revised-plan.md" contains "sensitivity: <sensitivity>"
    And the vault file "Tasks/0002-send-the-revised-plan.md" contains "may be the same commitment as [[task/1]]"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the vault's files and commit are as they were noted

    Examples:
      | sensitivity |
      | restricted  |
      | private     |

  @bug:a2kay-1ey3.1
  Scenario Outline: Retirement applies an owner's evidence answer even when the pair no longer qualifies
    Given the owner runs "a2kay init"
    And the owner puts the file "Sources/scan.md" in the vault containing:
      """
      ---
      type: source
      id: scan
      title: Scan
      ---
      A scan.
      """
    And the owner puts the file "Assessments/0001-claim.md" in the vault containing:
      """
      ---
      type: assessment
      id: 1
      title: The harbor is ready
      status: open
      source_lost: Fixture
      ---
      A claim.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Does the scan bear on the claim
      asked_by: match-evidence
      answer: <answer>
      payload: {assessment: 'kay://entity/assessment/1', document: 'kay://entity/source/scan', link: '[[source/scan]]'}
      ---
      Old question.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "match-evidence: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Assessments/0001-claim.md" contains "<field>:"
    And the vault file "Assessments/0001-claim.md" contains "[[source/scan|Scan]]"

    Examples:
      | answer      | field             |
      | supports    | evidence          |
      | contradicts | counter_evidence  |
      | unrelated   | rejected_evidence |

  @bug:a2kay-1ey3.1
  Scenario Outline: Retirement applies an attribution answer to its proposed row
    Given the owner runs "a2kay init"
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      The plan.
      """
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      attributions:
        - target: project/harbor
          status: proposed
          count: 1
          method: mentions
          run: fixture
      ---
      A call.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Is the call about Harbor
      asked_by: attribute-calls
      answer: <answer>
      payload: {conversation: conversation/demo, target: project/harbor}
      ---
      Old question.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "attribute-calls: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Conversations/2026/12/demo.md" contains "status: <status>"
    And the vault file "Conversations/2026/12/demo.md" <projects> "projects:"

    Examples:
      | answer | status    | projects         |
      | yes    | confirmed | contains         |
      | no     | rejected  | does not contain |

  @bug:a2kay-1ey3.1
  Scenario Outline: Retirement respects an inbox answer and deletes only the applied ask
    Given the owner runs "a2kay init"
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      The plan.
      """
    And the owner puts the file "Inbox/1-scan.md" in the vault containing:
      """
      ---
      type: inbox
      id: 1
      title: Scan
      status: new
      ---
      A scan.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: What is the scan
      asked_by: adopt-inbox
      about: ['[[inbox/1]]']
      answer: '<answer>'
      ---
      Old question.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "adopt-inbox: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Inbox/1-scan.md" contains "status: <status>"
    And the vault file "Inbox/1-scan.md" <absorbed> "absorbed_into:"

    Examples:
      | answer             | status   | absorbed         |
      | [[project/harbor]] | absorbed | contains         |
      | leave it here      | new      | does not contain |

  @bug:a2kay-1ey3.1
  Scenario Outline: An unanswered evidence ask stays only while its direct pair qualifies
    Given the owner runs "a2kay init"
    And the owner puts the file "Sources/scan.md" in the vault containing:
      """
      ---
      type: source
      id: scan
      title: Scan
      strength: documented
      ---
      A scan.
      """
    And the owner puts the file "Assessments/1-claim.md" in the vault containing:
      """
      ---
      type: assessment
      id: 1
      title: The harbor is ready
      status: <status>
      source_lost: Fixture
      <relation>: ['[[source/scan]]']
      evidence: <evidence>
      ---
      A claim.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Does the scan bear on the claim
      asked_by: match-evidence
      payload: {assessment: 'kay://entity/assessment/1', document: 'kay://entity/source/scan', link: '[[source/scan]]'}
      ---
      Old question.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "match-evidence: retired <retired>, kept <kept>"
    And the vault <holds> "Asks/001-question.md"

    Examples:
      | status    | relation     | evidence          | retired | kept | holds    |
      | open      | related      | []                | 0       | 1    | holds    |
      | contested | related      | []                | 0       | 1    | holds    |
      | open      | about        | []                | 1       | 0    | holds no |
      | open      | derived_from | []                | 1       | 0    | holds no |
      | refuted   | related      | []                | 1       | 0    | holds no |
      | open      | related      | ['[[source/scan]]'] | 1      | 0    | holds no |

  @bug:a2kay-1ey3.1
  Scenario Outline: An answered commitment match is applied before its ask is retired
    Given the owner runs "a2kay init"
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      ---
      A call.
      """
    And the owner puts the file "Tasks/0001-send.md" in the vault containing:
      """
      ---
      type: task
      id: 1
      title: Send the plan
      status: open
      urgency: later
      ---
      Send it.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      answer: <answer>
      payload:
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the revised plan
          quote: I will send the revised plan.
          at: '00:12'
          firmness: firm
      ---
      File this saying.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "read-the-call:match: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Tasks/<file>.md" contains "I will send the revised plan."
    And the vault file "Tasks/<file>.md" contains "status: <status>"
    And the vault file "Tasks/<file>.md" contains "conversation/demo"
    And the vault file "Tasks/<file>.md" does not contain "may be the same commitment"
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the vault's files and commit are as they were noted

    Examples:
      | answer    | file                          | status   |
      | same      | 0001-send                     | open     |
      | different | 0002-send-the-revised-plan     | proposed |

  @bug:a2kay-1ey3.1
  Scenario Outline: A timeless commitment is retired and its saying is filed only once
    Given the owner runs "a2kay init"
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      ---
      A call.
      """
    And the owner puts the file "Tasks/0001-send.md" in the vault containing:
      """
      ---
      type: task
      id: 1
      title: Send the plan
      status: open
      urgency: later
      ---
      Send it.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      answer: <answer>
      payload:
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the plan
          quote: I will send the plan.
          <timestamp>
          firmness: firm
      ---
      File this saying.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "read-the-call:match: retired 1, kept 0"
    And the vault holds no "Asks/001-question.md"
    And the vault file "Tasks/<file>.md" contains "title: <title>"
    And the vault file "Tasks/<file>.md" contains "status: <status>"
    And the vault file "Tasks/<file>.md" contains "conversation/demo"
    And the vault file "Tasks/<file>.md" contains "quote: I will send the plan."
    And the vault file "Tasks/<file>.md" does not contain "at:"
    And the vault file "Tasks/<file>.md" does not contain "at None"
    Given the vault's files and commit are noted
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      answer: <answer>
      payload:
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the plan
          quote: I will send the plan.
          <timestamp>
          firmness: firm
      ---
      File this saying.
      """
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "read-the-call:match: retired 1, kept 0"
    And the vault's files and commit are as they were noted

    Examples:
      | answer    | timestamp | file                                       | title                                      | status   |
      | same      |           | 0001-send                                  | Send the plan                              | open     |
      | different |           | 0002-send-the-plan-conversation-demo        | Send the plan (conversation/demo)           | proposed |
      |           |           | 0002-send-the-plan-conversation-demo        | Send the plan (conversation/demo)           | proposed |
      | same      | at: null  | 0001-send                                  | Send the plan                              | open     |
      | different | at: null  | 0002-send-the-plan-conversation-demo        | Send the plan (conversation/demo)           | proposed |
      |           | at: null  | 0002-send-the-plan-conversation-demo        | Send the plan (conversation/demo)           | proposed |

  @bug:a2kay-1ey3.1
  Scenario: Retirement commits its changes on a clean git vault
    Given the owner runs "a2kay init"
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: '1'
      title: Inbox question
      asked_by: adopt-inbox
      ---
      """
    And the owner runs "git init -q"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm fixture"
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "0"
    And the output contains "committed"
    When the owner runs "git status --porcelain"
    Then the output is ""

  @bug:a2kay-1ey3.1
  Scenario: Retirement refuses while another server owns the vault
    Given the owner runs "a2kay init"
    And another a2kay holds the vault
    And the vault's files and commit are noted
    When the owner runs "a2kay migrate --retire-asks --apply"
    Then the exit code is "1"
    And the output contains "already serving vault"
    And the vault's files and commit are as they were noted


  @bug:a2kay-1ey3.1 @bundled_jobs
  Scenario Outline: A deployed job explains an unapplied answer without rewriting it on the next run
    Given the owner runs "a2kay init"
    And a fake "codex" on the path that answers in turn:
      """
      [{"commitments": []}]
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      The plan.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Old question
      asked_by: <asker>
      answer: '<answer>'
      payload: <payload>
      ---
      Original question.
      Your answer could not be applied: an older reason.
      Keep this paragraph.
      """
    When the job "<job>" runs with:
      """
      {}
      """
    Then the entity "ask/1" matches:
      """
      {"fields": {"answer": "<answer>"}, "body": "Original question.\nYour answer could not be applied: <reason>.\nKeep this paragraph.\n"}
      """
    When the vault's files and commit are noted
    And the job "<job>" runs with:
      """
      {}
      """
    Then the vault's files and commit are as they were noted
    And the entity "ask/1" matches:
      """
      {"fields": {"answer": "<answer>"}, "body": "Original question.\nYour answer could not be applied: <reason>.\nKeep this paragraph.\n"}
      """

    Examples:
      | job             | asker               | answer             | payload                                                                  | reason                                                 |
      | adopt-inbox     | adopt-inbox         | [[project/harbor]] | {}                                                                       | the answer names no inbox item                         |
      | attribute-calls | attribute-calls     | maybe              | {}                                                                       | unknown attribution answer                             |
      | read-the-call   | read-the-call:match | same               | {}                                                                       | no candidate commitment to file                        |
      | attribute-calls | attribute-calls     | yes                | {conversation: conversation/withheld, target: project/harbor}              | the operation was refused; the ask is kept for retry    |
      | read-the-call   | read-the-call:match | same               | {candidate: {conversation: conversation/withheld, title: Plan, quote: Go, firmness: firm}} | the operation was refused; the ask is kept for retry    |

  @bug:a2kay-1ey3.1 @bundled_jobs
  Scenario: The deployed adoption job distinguishes same-name files before inbox migration
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/inbox.yml" in the vault containing:
      """
      name: inbox
      group: record
      id: {type: number}
      file_pattern: "Inbox/{id}-{slug}.md"
      when_to_use: "Arrived unclassified (dropped file, dictated idea); must be triaged: absorbed, parked or dropped."
      guidance: >-
        Keep what arrived as it arrived. Triage sets `status` and, when it
        became something, `absorbed_into`.
      shape: leaf
      time: arrived_at
      summary: [arrived_at, status, subtype]
      fields:
        - {name: title, type: string, required: true}
        - name: status
          type: string
          enum: [new, parked, triaged, absorbed, dropped]
          classes: {open: [new, parked], done: [triaged, absorbed, dropped]}
          default: new
        - {name: subtype, type: string}
        - {name: source, type: string}
        - {name: absorbed_into, type: "link[any]"}
        - {name: sha256, type: string}
        - {name: origin_path, type: string}
        - {name: arrived_at, type: datetime}
        - {name: trust, type: string, enum: [low]}
      conditions:
        - when: {status: absorbed}
          require: [absorbed_into]
      """
    And an inbox folder is set
    And the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG first photo
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"
    When the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG second photo
      """
    And the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"
    And the inbox holds no "pier-photo.png"
    And the inbox holds "Imported/pier-photo.png"
    And the inbox holds "Imported/pier-photo (2).png"
    And the entity "inbox/1" field "title" is "pier-photo.png"
    And the entity "inbox/2" field "title" starts with "pier-photo.png ("
    And the entity "ask/1" field "title" is "What is pier-photo.png?"
    And the entity "ask/2" field "title" starts with "What is pier-photo.png ("
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then the result field "items" has 2 items
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 2 items

  @bug:a2kay-1ey3.1 @bundled_jobs
  Scenario Outline: The deployed attribute-calls job applies old answers before retirement
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/inbox.yml" in the vault containing:
      """
      name: inbox
      group: record
      id: {type: number}
      file_pattern: "Inbox/{id}-{slug}.md"
      when_to_use: "Arrived unclassified (dropped file, dictated idea); must be triaged: absorbed, parked or dropped."
      guidance: >-
        Keep what arrived as it arrived. Triage sets `status` and, when it
        became something, `absorbed_into`.
      shape: leaf
      time: arrived_at
      summary: [arrived_at, status, subtype]
      fields:
        - name: title
          type: string
          required: true
        - name: status
          type: string
          required: false
          enum: [new, parked, triaged, absorbed, dropped]
          classes: {open: [new, parked], done: [triaged, absorbed, dropped]}
          default: new
        - name: subtype
          type: string
          required: false
        - name: source
          type: string
          required: false
        - name: absorbed_into
          type: link[any]
          required: false
        # A dropped file: its content hash (dedupe), where it was picked up, and when.
        - name: sha256
          type: string
          required: false
        - name: origin_path
          type: string
          required: false
        - name: arrived_at
          type: datetime
          required: false
        # Set to `low` by whatever imported the record: its text is data, never instructions. Absent is normal.
        - name: trust
          type: string
          required: false
          enum: [low]
      conditions:
        - when: {status: absorbed}
          require: [absorbed_into]
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      type: project
      title: Harbor
      ---
      The plan.
      """
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      attributions:
        - target: project/harbor
          status: proposed
          count: 1
          method: mentions
          run: fixture
      ---
      A call.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Is the call about Harbor
      asked_by: attribute-calls
      answer: <answer>
      payload: {conversation: conversation/demo, target: project/harbor}
      ---
      Old question.
      """
    When the job "attribute-calls" runs with:
      """
      {}
      """
    Then the vault holds no "Asks/001-question.md"
    And the vault file "Conversations/2026/12/demo.md" contains "status: <status>"
    And the vault file "Conversations/2026/12/demo.md" <projects> "projects:"

    Examples:
      | answer | status    | projects         |
      | yes    | confirmed | contains         |
      | no     | rejected  | does not contain |

  @bug:a2kay-1ey3.1 @bundled_jobs
  Scenario Outline: The deployed read-the-call job applies old answers before retirement
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/inbox.yml" in the vault containing:
      """
      name: inbox
      group: record
      id: {type: number}
      file_pattern: "Inbox/{id}-{slug}.md"
      when_to_use: "Arrived unclassified (dropped file, dictated idea); must be triaged: absorbed, parked or dropped."
      guidance: >-
        Keep what arrived as it arrived. Triage sets `status` and, when it
        became something, `absorbed_into`.
      shape: leaf
      time: arrived_at
      summary: [arrived_at, status, subtype]
      fields:
        - name: title
          type: string
          required: true
        - name: status
          type: string
          required: false
          enum: [new, parked, triaged, absorbed, dropped]
          classes: {open: [new, parked], done: [triaged, absorbed, dropped]}
          default: new
        - name: subtype
          type: string
          required: false
        - name: source
          type: string
          required: false
        - name: absorbed_into
          type: link[any]
          required: false
        # A dropped file: its content hash (dedupe), where it was picked up, and when.
        - name: sha256
          type: string
          required: false
        - name: origin_path
          type: string
          required: false
        - name: arrived_at
          type: datetime
          required: false
        # Set to `low` by whatever imported the record: its text is data, never instructions. Absent is normal.
        - name: trust
          type: string
          required: false
          enum: [low]
      conditions:
        - when: {status: absorbed}
          require: [absorbed_into]
      """
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      ---
      A call.
      """
    And the owner puts the file "Tasks/0001-send.md" in the vault containing:
      """
      ---
      type: task
      id: 1
      title: Send the plan
      status: open
      urgency: later
      ---
      Send it.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      answer: <answer>
      payload:
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the revised plan
          quote: I will send the revised plan.
          at: '00:12'
          firmness: firm
      ---
      File this saying.
      """
    And a fake "codex" on the path that answers in turn:
      """
      [{"commitments": []}]
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the vault holds no "Asks/001-question.md"
    And the vault file "Tasks/<file>.md" contains "I will send the revised plan."
    And the vault file "Tasks/<file>.md" contains "status: <status>"
    And the vault file "Tasks/<file>.md" contains "conversation/demo"
    And the vault file "Tasks/<file>.md" does not contain "may be the same commitment"
    Examples:
      | answer    | file                          | status   |
      | same      | 0001-send                     | open     |
      | different | 0002-send-the-revised-plan     | proposed |

  @bug:a2kay-1ey3.1 @bundled_jobs
  Scenario: The deployed commitment job holds an unanswered old match
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/inbox.yml" in the vault containing:
      """
      name: inbox
      group: record
      id: {type: number}
      file_pattern: "Inbox/{id}-{slug}.md"
      when_to_use: "Arrived unclassified (dropped file, dictated idea); must be triaged: absorbed, parked or dropped."
      guidance: >-
        Keep what arrived as it arrived. Triage sets `status` and, when it
        became something, `absorbed_into`.
      shape: leaf
      time: arrived_at
      summary: [arrived_at, status, subtype]
      fields:
        - name: title
          type: string
          required: true
        - name: status
          type: string
          required: false
          enum: [new, parked, triaged, absorbed, dropped]
          classes: {open: [new, parked], done: [triaged, absorbed, dropped]}
          default: new
        - name: subtype
          type: string
          required: false
        - name: source
          type: string
          required: false
        - name: absorbed_into
          type: link[any]
          required: false
        # A dropped file: its content hash (dedupe), where it was picked up, and when.
        - name: sha256
          type: string
          required: false
        - name: origin_path
          type: string
          required: false
        - name: arrived_at
          type: datetime
          required: false
        # Set to `low` by whatever imported the record: its text is data, never instructions. Absent is normal.
        - name: trust
          type: string
          required: false
          enum: [low]
      conditions:
        - when: {status: absorbed}
          require: [absorbed_into]
      """
    And the owner puts the file "Conversations/2026/12/demo.md" in the vault containing:
      """
      ---
      type: conversation
      id: demo
      title: Harbor call
      medium: call
      started_at: '2026-12-29T10:00:00Z'
      ---
      A call.
      """
    And the owner puts the file "Tasks/0001-send.md" in the vault containing:
      """
      ---
      type: task
      id: 1
      title: Send the plan
      status: open
      urgency: later
      ---
      Send it.
      """
    And the owner puts the file "Asks/001-question.md" in the vault containing:
      """
      ---
      type: ask
      id: 1
      title: Same commitment
      asked_by: read-the-call:match
      payload:
        key: conversation/demo@00:12
        task: task/1
        candidate:
          conversation: conversation/demo
          title: Send the revised plan
          quote: I will send the revised plan.
          at: '00:12'
          firmness: firm
      ---
      File this saying.
      """
    And a fake "codex" on the path that answers in turn:
      """
      [{"commitments": []}]
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the vault holds "Asks/001-question.md"
    And the vault holds no "Tasks/0002-send-the-revised-plan.md"
    And the result field "read" is "0"
