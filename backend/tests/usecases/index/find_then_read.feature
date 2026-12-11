@agent @spec:vault-search @spec:resource-retrieval @spec:entity-sensitivity
Feature: Find, then read
  An agent looks for something it half remembers, then reads only the part that matters.

  Background:
    Given a fresh vault served over MCP, with sensitivity on
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.

      ## Risks
      Tide tables are wrong.
      """

  Scenario: The agent follows a find hit into the section it came from
    When the agent finds "tide"
    Then the first result is "project/7"
    When the agent reads the section the first result points at
    Then the section text contains "Tide tables are wrong."
    And the section text does not contain "Move the harbor."

  @bug:a2kay-6cwt.18
  Scenario: A text row names a linked entity only when that entity is a hit too
    Given a decision "Cache the tide tables" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"decided_by": "person/robin", "source_lost": "fixture"}, "body": "We cache them for one day.\n"}
      """
    When the agent finds "cache"
    Then the first result is "decision/1"
    And the result field "items.0.related" is not set
    And the result field "items.0.related_more" is not set
    When the agent finds "tide"
    Then the result matches:
      """
      {"items": [{"ref": "decision/1", "related": [{"ref": "project/7", "edge": "contained_in"}]}]}
      """

  @bug:a2kay-6cwt.11
  Scenario: A page says its total only where it shows fewer rows than there are
    Given a project "Quay plan" with id "12" and body:
      """
      Quay budget.
      """
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "items" has 2 items
    And the result field "total" is not set
    When the agent calls "find" with:
      """
      {"type": "project", "limit": 1}
      """
    Then the result field "items" has 1 item
    And the result field "total" is "2"
    And the result field "next_cursor" is set
    When the agent calls "find" with:
      """
      {"type": "project", "text": "volcano"}
      """
    Then the result field "total" is "0"
    When the agent calls "find" with:
      """
      {"queries": [{"type": "project"}, {"type": "project", "limit": 1}]}
      """
    Then the result field "results.0.total" is not set
    And the result field "results.1.total" is "2"

  @bug:a2kay-6cwt.21
  Scenario: A read's links are one TSV string, and a mention row does not repeat the wikilink its body holds
    Given a project "Quay plan" with id "12" and body:
      """
      Staffed by [[person/robin|Robin]], inside [[project/7|Harbor]].
      """
    When the agent reads "project/12"
    Then the result field "links.*.ref" is "person/robin, project/7"
    And the result field "links.0.title" is "Robin Vale"
    And the result field "links.0.text" is not set
    And the result field "body" contains "[[person/robin|Robin]]"

  @bug:a2kay-6cwt.16
  Scenario: The command line prints a find's rows as TSV, and --json pins the objects
    When the owner runs "a2kay find type=project"
    Then the exit code is "0"
    And the output contains "_items_format"
    And the output field "items.0.ref" is "project/7"
    When the owner runs "a2kay --json find type=project"
    Then the exit code is "0"
    And the output does not contain "_items_format"
    And the output field "items.0.ref" is "project/7"

  @bug:a2kay-rded
  Scenario: A read leaves out the kind and id its ref says, and the fields it defaulted
    When the agent reads "project/7"
    Then the result field "ref" is "project/7"
    And the result field "type" is not set
    And the result field "id" is not set
    And the result field "meta.defaulted" is not set
    And the result field "fields.status" is "scoping"

  @bug:a2kay-ba8o.57
  Scenario Outline: A section asked for by its heading text, or in any case, is the section
    When the agent reads section "<asked>" of "project/7"
    Then the section text contains "Tide tables are wrong."

    Examples:
      | asked |
      | risks |
      | Risks |
      | RISKS |

  @bug:a2kay-6cwt.19
  Scenario: An outline names a section by its heading, and a repeated heading's later section by its id
    Given a project "Quay plan" with id "12" and body:
      """
      ## Plan
      Raise the quay.

      ## Notes
      First notes.

      ## Notes
      Second notes.
      """
    When the agent calls "read" with:
      """
      {"ref": "project/12", "outline": true}
      """
    Then the result matches:
      """
      {"outline": [{"id": "plan", "heading": "Plan"}, {"id": "notes", "heading": "Notes"}, {"id": "notes-2", "heading": "Notes"}]}
      """
    When the agent reads section "Notes" of "project/12"
    Then the section text contains "First notes."
    When the agent reads section "notes-2" of "project/12"
    Then the section text contains "Second notes."

  Scenario: A section no heading names is refused with the ids to use
    When the agent reads section "Costs" of "project/7"
    Then the call is refused with "unknown_section"
    And the refusal allows "plan, risks"

  Scenario: A word no entity holds finds nothing
    When the agent finds "volcano"
    Then nothing is found

  @pending
  Scenario: A question in the agent's words, with another wording, leads to the decision and its evidence
    Given an assessment "Tide tables lag a week" with:
      """
      {"id": "5", "parent": "project/7", "body": "## Assessment\nThe tide tables lag by a week.\n"}
      """
    And a decision "Cache tide tables for a day" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"evidence": ["assessment/5"], "decided_by": "person/robin"}, "body": "## Context\nLookups are slow.\n\n## Decision\nWe cache the tide tables for one day.\n"}
      """
    When the agent calls "find" with:
      """
      {"text": ["what did we decide about caching tide tables", "tide cache TTL"]}
      """
    Then the first result is "decision/1"
    And the result matches:
      """
      {"items": [{"ref": "decision/1", "related": [{"ref": "assessment/5", "edge": "evidence"}]}]}
      """
    When the agent reads the section the first result points at
    Then the section text contains "We cache the tide tables for one day."
    And the section text does not contain "Lookups are slow."

  @pending @bug:a2kay-ge5f
  Scenario: Rows only close in meaning are counted as related, never in the total
    Given a decision "Cache tide tables for a day" with:
      """
      {"id": "1", "parent": "project/7", "body": "## Context\nLookups are slow.\n\n## Decision\nWe cache the tide tables for one day.\n", "fields": {"decided_by": "person/robin"}}
      """
    When the agent finds "how long do we keep sea level lookups"
    Then the first result is "decision/1"
    And the result field "items.*.match" is "related"
    And the result field "total" is "0"
    And the result field "related" is "1"

  @bug:a2kay-p0h0.93
  Scenario: A word finds its forms, a quoted phrase finds only itself
    Given a project "Budget" with id "8" and body:
      """
      ## Notes
      The total budget is fixed.
      """
    And a project "Quay notes" with id "9" and body:
      """
      ## Notes
      A totally different signal.
      """
    When the agent finds "totally"
    Then "project/8" is among the results
    And "project/9" is among the results
    When the agent calls "find" with:
      """
      {"text": "\"totally different\""}
      """
    Then the results are "project/9"

  @bug:a2kay-p0h0.73
  Scenario: A transcript on one long line is read part by part without looping
    Given a doc "Harbor call transcript" with id "20" and a long body:
      """
      <filler 90000> the anchor is rusty
      """
    When the agent finds "rusty"
    Then the first result is "doc/20"
    When the agent reads the section the first result points at
    Then the section text contains "the anchor is rusty"
    When the agent reads "doc/20"
    Then the result field "meta.version" ends with "~part"
    And every part in the outline reads back the whole body, none repeated

  Scenario: A private entity is left out and counted until the agent opts in
    Given a project "Salaries" with:
      """
      {"id": "11", "fields": {"sensitivity": "private"}, "body": "## Notes\nThe tide of salaries rises.\n"}
      """
    When the agent finds "tide"
    Then "project/11" is not among the results
    And the result field "withheld" is "1"
    And the result field "withheld_kinds.project" is "1"
    When the agent calls "find" with:
      """
      {"text": "tide", "sensitive": {"level": "private", "reason": "the owner asked about salaries"}}
      """
    Then "project/11" is among the results

  @bug:a2kay-ba8o.44
  Scenario: A withheld private person found by name is offered by ref and title, never its body, so the agent links instead of filing a second one
    Given a person "Ada Quill" with:
      """
      {"id": "ada-quill", "fields": {"sensitivity": "private"}, "body": "## Notes\nAda met the harbor board on the quay.\n"}
      """
    When the agent finds "Ada Quill"
    Then the first result is "person/ada-quill"
    And the result field "items.0.title" is "Ada Quill"
    And the result field "items.0.withheld" is "true"
    And the result field "items.0.sensitivity" is "private"
    And the result field "items.0.passages" is not set
    And the result field "items.0.fields" is not set
    And the result field "items" has 1 item
    And the result field "withheld" is not set
    When the agent reads "person/ada-quill"
    Then the call is refused with "private_withheld"
    When the agent calls "create" with:
      """
      {"type": "note", "title": "Weekly review", "body": "Spoke with [[person/ada-quill|Ada Quill]] today.\n"}
      """
    Then the result field "ref" is "note/weekly-review"
    When the agent finds "board on the quay"
    Then "person/ada-quill" is not among the results
    And the result field "withheld" is "1"

  Scenario: A link column names a private person by ref only, never by title, until the call opts in
    Given a person "Ada Quill" with:
      """
      {"id": "ada-quill", "fields": {"sensitivity": "private"}}
      """
    And a task "Send the rota" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"assignee": "person/ada-quill", "owed_to": ["person/robin", "person/ada-quill"]}}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "fields": ["assignee", "owed_to"]}
      """
    Then the result matches:
      """
      {"items": [{"ref": "task/1", "titles": {"person/robin": "Robin Vale"}}]}
      """
    And the result field "items.0.titles" does not contain "Ada"
    When the agent calls "find" with:
      """
      {"type": "task", "fields": ["assignee"], "sensitive": {"level": "private", "reason": "the owner asked about the rota"}}
      """
    Then the result field "items.0.titles.person/ada-quill" is "Ada Quill"

  @bug:a2kay-ba8o.44
  Scenario: A restricted entity found by name is still not offered, only counted as nothing
    Given a project "Wellness plan" with:
      """
      {"id": "12", "fields": {"sensitivity": "restricted"}, "body": "## Notes\nThe lab panel is normal.\n"}
      """
    When the agent finds "Wellness plan"
    Then "project/12" is not among the results
    And the result field "total" is "0"

  @bug:a2kay-ba8o.44
  Scenario: A link to a near name of a withheld private person offers it by ref and title
    Given a person "Ada Quill" with:
      """
      {"id": "ada-quill", "fields": {"sensitivity": "private"}, "body": "## Notes\nAda met the harbor board.\n"}
      """
    When the agent calls "create" with:
      """
      {"type": "note", "title": "Weekly review", "body": "Spoke with [[Ada Quil]] today.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "details.findings.0.candidates.0.ref" is "person/ada-quill"
    And the refusal field "details.findings.0.candidates.0.title" is "Ada Quill"

  @bug:a2kay-6x01.5
  Scenario: The agent sees a body's shape by its outline without reading it
    When the agent calls "read" with:
      """
      {"ref": "project/7", "outline": true}
      """
    Then the result field "size.lines" is "5"
    And the result field "size.chars" is set
    And the result field "outline.*.id" is "plan, risks"
    And the result field "body" is not set
    And the result field "fields" is not set
    And the result field "meta.version" ends with "~part"
    And the result is under 400 bytes
    When the agent calls "read" with:
      """
      {"ref": "project/7", "outline": true, "section": "plan"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "outline"

  @bug:a2kay-6x01.5
  Scenario: Paging a question carries a short cursor
    Given the agent creates 30 project entities with:
      """
      {"title": "Pier survey {i}", "body": "## Notes\nThe pier survey {i} found loose planks near the tide gauge.\n"}
      """
    When the agent calls "find" with:
      """
      {"text": "where did the pier survey find loose planks", "limit": 2}
      """
    Then the result field "next_cursor" is under 300 bytes
    When the agent calls "find" with:
      """
      {"text": "where did the pier survey find loose planks", "limit": 2, "cursor": "$next_cursor"}
      """
    Then the result field "items" has 2 items
    And the result field "next_cursor" is under 300 bytes
  @bug:a2kay-6x01.8
  Scenario: A question no entity holds whole ranks first the entities holding most of its words, naming the word each lacks
    Given a project "Quay repairs" with id "9" and body:
      """
      ## Plan
      Fix the budget for the quay.
      """
    When the agent finds "harbor tide budget"
    Then the first result is "project/7"
    And the result field "items.0.match" is "partial"
    And the result field "items.0.missing" is "budget"
    And the result field "total" is "0"
    When the agent finds "harbor tide"
    Then the first result is "project/7"
    And the result field "items.0.match" is not set
    And the result field "items.0.missing" is not set

  @bug:a2kay-6x01.32
  Scenario: A text find on an index still being built is refused at once, and structured finds keep working
    Given the search index is not built
    When the agent calls "find" with:
      """
      {"text": "tide"}
      """
    Then the call is refused with "index_building"
    And the refusal field "message" contains "structured find works now"
    And the refusal field "details.stage" is "indexing"
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then "project/7" is among the results
    When the search index finishes building
    And the agent finds "tide"
    Then the first result is "project/7"

  @bug:a2kay-6x01.32
  Scenario: Every spelling of a text find is refused while the index builds
    Given the search index is not built
    When the agent calls "find" with:
      """
      {"text": ["tide tables", "tide lag"], "type": "project"}
      """
    Then the call is refused with "index_building"
    When the agent calls "find" with:
      """
      {"text": "tide", "backlinks_of": "person/robin"}
      """
    Then the call is refused with "index_building"
    When the agent calls "find" with:
      """
      {"parent": "/", "limit": 5}
      """
    Then "project/7" is among the results

  @bug:a2kay-6x01.38
  Scenario: A server stopped while the index builds closes its stores only once the build is done
    Given the search index is not built
    When the agent calls "find" with:
      """
      {"text": "tide"}
      """
    Then the call is refused with "index_building"
    When the server stops while the search index builds
    And the server starts
    And the agent calls "find" with:
      """
      {"text": "tide"}
      """
    Then the first result is "project/7"
    When the search index finishes building
    And the agent calls "find" with:
      """
      {"text": ["tide tables", "tide lag"], "type": "project"}
      """
    Then the first result is "project/7"

  @bug:a2kay-6x01.32
  Scenario: A reply says when the semantic leg is off or partial, and says nothing once it is whole
    When the agent finds "harbor"
    Then the result field "semantic" is "off"
    When the search index embeds one chunk
    And the agent finds "harbor"
    Then the result field "semantic" is "partial"
    When the search index embeds every chunk
    And the agent finds "harbor"
    Then the result field "semantic" is not set
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "semantic" is not set

  @bug:a2kay-6x01.32
  Scenario: Compact rows of a text query say how a weaker row matched and the words it lacks, and no more
    Given a project "Quay repairs" with id "9" and body:
      """
      ## Plan
      Fix the budget for the quay.
      """
    When the agent calls "find" with:
      """
      {"text": "harbor tide budget", "rows": "compact"}
      """
    Then the result field "items.0.ref" is "project/7"
    And the result field "items.0.type" is not set
    And the result field "items.0.match" is "partial"
    And the result field "items.0.missing" is "budget"
    And the result field "items.0.passages" is not set
    When the agent calls "find" with:
      """
      {"text": "Harbor migration", "rows": "compact"}
      """
    Then the result field "items.0.ref" is "project/7"
    And the result field "items.0.match" is not set
    And the result field "items.0.type" is not set
    When the agent calls "find" with:
      """
      {"type": "project", "rows": "compact"}
      """
    Then the result field "items.0.match" is not set
    And the result field "items.0.type" is not set

  @bug:a2kay-6x01.32
  Scenario: Question boilerplate and common words are not terms the entity must hold or lack
    Given a project "Причал" with id "10" and body:
      """
      ## Заметки
      Ремонт причал завершен.
      """
    When the agent finds "what did we decide about harbor tide"
    Then the first result is "project/7"
    And the result field "items.0.match" is not set
    And the result field "items.0.missing" is not set
    And the result field "items" has 1 item
    When the agent finds "which tide tables should we choose for the harbor"
    Then the first result is "project/7"
    And the result field "items.0.match" is not set
    When the agent finds "что мы решили про причал"
    Then the first result is "project/10"
    And the result field "items.0.match" is not set
    And the result field "items.0.missing" is not set
    Given a project "Pier plan" with id "11" and body:
      """
      ## Plan
      We decide on Friday.
      """
    When the agent finds "decide"
    Then the first result is "project/11"

  @bug:a2kay-5jyh
  Scenario: A wide find with @live runs and names the kinds the class matches nothing of
    Given a project "Pier plan" with id "11" and body:
      """
      ## Plan
      Pier work.
      """
    When the agent calls "find" with:
      """
      {"type": ["decision", "project"], "where": {"status": "@live"}}
      """
    Then the result field "undeclared.status" is "project"
    When the agent calls "find" with:
      """
      {"where": {"status": "@live"}}
      """
    Then the result field "undeclared.status" contains "project"

  @bug:a2kay-6x01.32
  Scenario: A filter that would silently match nothing is refused with the fix
    When the agent calls "find" with:
      """
      {"type": "project", "where": {"status": "@live"}}
      """
    Then the call is refused with "invalid_filter"
    And the refusal field "message" contains "project"
    And the refusal field "message" contains "no lifecycle classes"
    When the agent calls "find" with:
      """
      {"type": ["project", "list_item"], "where": {"status": "@live"}}
      """
    Then the call is refused with "invalid_filter"
    And the refusal field "message" contains "no lifecycle classes"
    When the agent calls "find" with:
      """
      {"type": "conversation", "where": {"date>=": "2026-09"}}
      """
    Then the call is refused with "invalid_filter"
    And the refusal field "message" contains "started_at"
    And the refusal field "message" contains "when"
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"status": "@live"}}
      """
    Then nothing is found

  @bug:a2kay-6x01.32
  Scenario: A blank text is refused instead of paging the whole vault
    When the agent calls "find" with:
      """
      {"text": "   "}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "text"
    When the agent calls "find" with:
      """
      {"text": ["", " "], "type": "project"}
      """
    Then the call is refused with "invalid_argument"
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then "project/7" is among the results

  @bug:a2kay-ba8o.7
  Scenario: A name that matches nothing says so and offers the closest names, not rows that merely sit near it in meaning
    When the search index embeds every chunk
    And the agent finds "Rovin"
    Then the result field "total" is "0"
    And the result field "items" is not set
    And the result field "note" contains "no entity matches"
    And the result field "did_you_mean.0.ref" is "person/robin"
    And the result field "did_you_mean.0.name" is "Robin Vale"

  @bug:a2kay-ba8o.7
  Scenario: A name that matches nothing and is close to nothing offers no names
    When the search index embeds every chunk
    And the agent finds "Qqxzvk"
    Then the result field "total" is "0"
    And the result field "items" is not set
    And the result field "note" contains "no entity matches"
    And the result field "did_you_mean" is not set

  @bug:a2kay-6x01.37
  Scenario: A miss says nothing matched and lists what is nearest in meaning, marked related
    When the search index embeds every chunk
    And the agent finds "qqxzvk flarb"
    Then the result field "total" is "0"
    And the result field "items.0.match" is "related"

  @bug:a2kay-ba8o.43
  Scenario: A several-word text that matches nothing says which word the vault does not know and what to do
    When the search index embeds every chunk
    And the agent finds "harbor zzqxv"
    Then the result field "total" is "0"
    And the result field "words.harbor" is "1"
    And the result field "words.zzqxv" is "0"
    And the result field "note" contains "zzqxv"
    And the result field "note" contains "close in meaning only"
    And the result field "note" contains "drop"
    And the result field "items.0.match" is "related"

  @bug:a2kay-ba8o.43
  Scenario: A function word beside an unknown word is not blamed for the miss
    When the search index embeds every chunk
    And the agent finds "what is zzqxv"
    Then the result field "words.zzqxv" is "0"
    And the result field "words.what" is not set
    And the result field "words.is" is not set
    And the result field "note" contains "zzqxv"
    And the result field "note" does not contain "'what'"

  @bug:a2kay-ba8o.43
  Scenario: A text of function words alone blames no word
    When the agent finds "what is"
    Then the result field "total" is "0"
    And the result field "words" is not set
    And the result field "note" contains "no entity matches"

  @bug:a2kay-ba8o.43
  Scenario: Words the vault knows singly but never together are said to be known
    When the search index embeds every chunk
    And the agent finds "harbor vale"
    Then the result field "total" is "0"
    And the result field "words.harbor" is "1"
    And the result field "words.vale" is "1"
    And the result field "note" contains "no item holds them all"

  @bug:a2kay-ba8o.43
  Scenario: A text with matches carries no word counts
    When the agent finds "harbor"
    Then the result field "words" is not set
    And the result field "note" is not set

  @bug:a2kay-ba8o.43
  Scenario: An exact name or alias of a person ranks before a doc that holds the same name
    Given a doc "Robin Vale" with id "rv" and body:
      """
      ## Plan
      Robin Vale.
      """
    When the agent finds "Robin Vale"
    Then the first result is "person/robin"

  Scenario: Unmatched speaker tracks can be found until attributed, and edits and reindexing keep the queue current
    Given the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"minutes": "pending", "speakers": [{"label": "me", "person": "[[person/robin]]"}, {"label": "Dana Reyes"}]}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor sync", "id": "2026-10-07_10-00-00Z", "fields": {"minutes": "pending", "speakers": [{"label": "me", "person": "[[person/robin]]"}, {"label": "S1"}, {"label": "others"}]}}
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor chat", "id": "2026-10-08_10-00-00Z", "fields": {"minutes": "pending"}}
      """
    When the agent calls "find" with:
      """
      {"type": "conversation", "where": {"unmatched_speakers": true}}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z"
    When the agent calls "find" with:
      """
      {"type": "conversation", "where": {"unmatched_speakers": false}}
      """
    Then the results are "conversation/2026-10-07_10-00-00Z, conversation/2026-10-08_10-00-00Z"
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "fields": {"speakers": [{"label": "me", "person": "[[person/robin]]"}, {"label": "Dana Reyes", "person": "[[person/robin]]"}]}}
      """
    And the agent calls "find" with:
      """
      {"type": "conversation", "where": {"unmatched_speakers": true}}
      """
    Then the result field "total" is "0"
    When the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.md" in the vault containing:
      """
      ---
      type: conversation
      title: Harbor weekly
      minutes: pending
      speakers:
        - label: Dana Reyes
      ---
      """
    And the background file watcher runs once
    And the agent calls "find" with:
      """
      {"type": "conversation", "where": {"unmatched_speakers": true}}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z"
    When the owner runs "a2kay admin reindex"
    And the agent calls "find" with:
      """
      {"type": "conversation", "where": {"unmatched_speakers": true}}
      """
    Then the results are "conversation/2026-10-06_10-00-00Z"


  Scenario: A row carries the sha256 of each file attached to it, so a job tells files on file from new ones in one paged find
    Given a local file "harbor-call.md" containing:
      """
      Berth seven is booked.
      """
    And the agent calls "create" with:
      """
      {"type": "conversation", "title": "Harbor call", "id": "2026-10-09_10-00-00Z", "fields": {"minutes": "pending"}, "attach": {"local_file": "harbor-call.md"}}
      """
    When the agent calls "find" with:
      """
      {"type": "conversation", "rows": "compact", "fields": ["attachment_sha256"]}
      """
    Then the result matches:
      """
      {"items": [{"ref": "conversation/2026-10-09_10-00-00Z", "fields": {"attachment_sha256": "8da4138bfa14775398905069c5721f62443422963d2ec930ae36b550c4cd9d81"}}]}
      """
    When the agent calls "find" with:
      """
      {"type": "conversation", "where": {"attachment_sha256": "8da4138bfa14775398905069c5721f62443422963d2ec930ae36b550c4cd9d81"}}
      """
    Then the results are "conversation/2026-10-09_10-00-00Z"
