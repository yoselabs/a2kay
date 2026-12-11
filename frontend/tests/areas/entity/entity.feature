@spec:ui-entity
Feature: The Entity page shows one entity: who it is, its fields, its text with what it mentions, and what links to and from it
  The owner follows a link to one entity. Its header and field panel are laid out by the ontology, its body reads with the
  entities each paragraph names beside it, and the links in and out are grouped by relation. Every block reads for itself.

  Background:
    Given today is "2026-01-20"
    And the server answers from the contract samples

  Scenario Outline: The header names the entity, and the page asks for the whole body
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the page says "<title>"
    And the header shows the kind "<kind>" and the ref "<ref>"
    And the page asked for the whole body of "<ref>"

    Examples:
      | fixture | ref                      | kind         | title                 |
      | letter  | project/acme-rollout     | project      | Acme Rollout          |
      | meeting | conversation/weekly-sync | conversation | Weekly sync with Acme |

  Scenario Outline: The breadcrumb runs from the kind through the ancestors to the entity
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the breadcrumb reads "<crumbs>"
    And the breadcrumb links "<link>" to "<href>"

    Examples:
      | fixture   | crumbs                                     | link             | href                          |
      | bare      | project / Acme Rollout                     | project          | /ui/k/project                 |
      | ancestors | project / Acme Programme / Acme Rollout    | Acme Programme   | /ui/e/project/acme-programme  |

  Scenario Outline: The summary line is the kind's summary fields, in order
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the summary line reads "<line>"

    Examples:
      | fixture  | ref                          | line                           |
      | meeting  | conversation/weekly-sync     | 5 days ago · call · 52 min     |
      | decision | decision/use-one-manifest    | 5 days ago · accepted · Robin Vale |
      | task     | task/draft-the-schedule      | tomorrow · today               |

  Scenario Outline: The status chip takes its shape from the ontology
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the header status reads "<status>" with the "<shape>" shape

    Examples:
      | fixture  | ref                       | status   | shape |
      | task     | task/draft-the-schedule   | doing    | warn  |
      | decision | decision/use-one-manifest | accepted | idle  |

  Scenario Outline: A restricted or low-trust entity says so in its header
    Given the server reads the entity fixture "restricted"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the header shows the chip "<chip>"

    Examples:
      | chip        |
      | restricted  |
      | trust: low  |

  Scenario Outline: The field panel keeps the ontology's order, drops hidden, empty and long fields, and joins fields that belong together
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the panel rows read "<rows>"

    Examples:
      | fixture | ref                       | rows                                                                          |
      | meeting | conversation/weekly-sync  | medium, started at, time approximate, participants, projects, extra, sensitivity |
      | task    | task/draft-the-schedule   | status, urgency, due, assignee, owed by, sources, sensitivity                  |
      | letter  | project/acme-rollout      | status, horizon, part of, stakeholders, tags                                  |

  Scenario Outline: A kind's ui hints reorder and hide panel rows
    Given the kind "project" has the ui hint "<hint>" set to "<names>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the panel rows read "<rows>"

    Examples:
      | hint  | names   | rows            |
      | order | horizon | horizon, status |
      | hide  | status  | horizon         |

  Scenario Outline: Fields that belong together read as one row
    Given the server reads the entity fixture "meeting"
    When the owner opens the page "/ui/e/conversation/weekly-sync"
    Then the panel row "<label>" reads "<value>"

    Examples:
      | label       | value                              |
      | started at  | 5 days ago to 5 days ago (52 min)  |
      | medium      | call                               |

  Scenario Outline: A date reads relative to today and keeps its exact value
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the panel row "<label>" is dated "<exact>"

    Examples:
      | fixture | ref                      | label      | exact                |
      | meeting | conversation/weekly-sync | started at | 2026-01-15T09:30:00Z |
      | task    | task/draft-the-schedule  | due        | 2026-01-21           |

  Scenario Outline: A value in a class is a status with a shape
    Given the server reads the entity fixture "task"
    When the owner opens the page "/ui/e/task/draft-the-schedule"
    Then the panel row "<label>" has the "<shape>" shape

    Examples:
      | label   | shape |
      | status  | warn  |
      | urgency | idle  |

  Scenario Outline: A list of strings is tags
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the panel row "<label>" has the tags "<tags>"

    Examples:
      | fixture | ref                      | label        | tags          |
      | meeting | conversation/weekly-sync | participants | acme, fabrikam |
      | letter  | project/acme-rollout     | tags         | warehouse, q1 |

  Scenario Outline: An object is a disclosure of its items
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the panel row "<label>" opens a disclosure of "<items>"

    Examples:
      | fixture | ref                      | label        | items   |
      | meeting | conversation/weekly-sync | extra        | 2 items |
      | letter  | project/acme-rollout     | stakeholders | 3 items |

  Scenario Outline: Sensitivity is a lock chip
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the panel row "sensitivity" is a lock chip reading "<level>"

    Examples:
      | fixture | ref                      | level      |
      | meeting | conversation/weekly-sync | restricted |
      | task    | task/draft-the-schedule  | private    |

  Scenario Outline: The body is a row per block, with the entities each names beside it
    Given the server reads the entity fixture "letter"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the body has 4 paragraphs
    And the paragraph <n> links "<text>" to "<href>"
    And the margin of paragraph <n> reads "<margin>"

    Examples:
      | n | text           | href                         | margin                                                                  |
      | 1 | Robin          | /ui/e/person/robin-vale      | Robin Vale: mentioned                                                   |
      | 2 | Contoso        | /ui/e/org/contoso            | Contoso: mentioned / person/ghost: link waits for its target / private  |
      | 3 | Acme Programme | /ui/e/project/acme-programme | Acme Programme: part of                                                 |

  Scenario Outline: A paragraph with no link has no margin
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the paragraph <n> has no margin

    Examples:
      | fixture | n |
      | letter  | 4 |
      | cut     | 1 |

  Scenario Outline: A link with no target waits, and a private one is a word
    Given the server reads the entity fixture "letter"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the margin row "<row>" has the "<shape>" shape
    And the paragraph 2 has no link named "<written>"

    Examples:
      | row          | shape | written          |
      | person/ghost | bad   | person/ghost     |
      | private      | idle  | person/ada-quill |

  Scenario: The sample's body links the person it mentions
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the body has 1 paragraphs
    And the paragraph 1 links "Robin Vale" to "/ui/e/person/robin-vale"
    And the margin of paragraph 1 reads "Robin Vale: mentioned"

  Scenario Outline: A body the server cut says so and lists its sections
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the body says "Showing the lead and outline"
    And the outline lists "<sections>"

    Examples:
      | fixture  | sections    |
      | cut      | Plan, Risks |
      | cut-flat |             |

  Scenario Outline: An entity with no body does not draw the sheet
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the page shows "No body. This entity has fields and links but no text."
    And the page has no body sheet

    Examples:
      | fixture | ref                  |
      | bare    | project/acme-rollout |
      | person  | person/robin-vale    |

  Scenario Outline: The footer says when it was written, its version and its files
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the footer reads "<footer>"

    Examples:
      | fixture | footer                                                                                                 |
      | bare    | Created 2026-01-15 09:30 / Updated 2026-01-18 11:02 / Version 0a1b2c3d                                  |
      | letter  | Created 2026-01-15 09:30 / Updated 2026-01-18 11:02 / Version 0a1b2c3d / Attachments 1 · notes.txt      |

  Scenario Outline: Links out are grouped by the field that holds them, then by the body's mentions
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the links group "<group>" says "<sub>"
    And the links group "<group>" lists "<titles>"

    Examples:
      | fixture | ref                     | group    | sub                   | titles                                       |
      | task    | task/draft-the-schedule | assignee | org, person           | Robin Vale                                   |
      | task    | task/draft-the-schedule | owed_to  | org, person           | Owner 1, Owner 2, Owner 3, Owner 4, Owner 5 |
      | letter  | project/acme-rollout    | part_of  | project               | Acme Programme                               |
      | letter  | project/acme-rollout    | mention  | from the body         | Robin Vale, Contoso                          |

  Scenario: Links that the server left out are counted
    Given the server reads the entity fixture "letter"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page shows "3 more links are not shown."

  Scenario Outline: Linked from has a group for each field of another kind that links in, with an exact total
    Given the server holds <held> entities that link in through "<key>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the linked-from group "<group>" says "<line>"
    And the linked-from group "<group>" lists "<titles>"
    And the linked-from group "<group>" offers "<button>"

    Examples:
      | held | key                  | group         | line            | titles                                                                       | button |
      | 3    | conversation.projects | conversation  | projects · 3    | conversation 1, conversation 2, conversation 3                              |        |
      | 12   | conversation.projects | conversation  | projects · 5 of 12 | conversation 1, conversation 2, conversation 3, conversation 4, conversation 5 | All 12 |
      | 2    | mention               | mentioned by  | weaker link · 2 | note 1, note 2                                                              |        |

  Scenario Outline: Each group asks for its own newest five
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page asked who links in through "<key>", 5 at a time

    Examples:
      | key                   |
      | conversation.projects |
      | project.part_of       |
      | research.projects     |
      | mention               |

  Scenario Outline: An inline kind that links in gets no group and no failed read
    Given the server reads the entity fixture "person"
    When the owner opens the page "/ui/e/person/robin-vale"
    Then the page did not ask who links in from the kind "<kind>"
    And the page shows "Nothing links here."

    Examples:
      | kind    |
      | speaker |
      | excerpt |

  Scenario Outline: All N opens the group inline and pages twenty at a time
    Given the server holds 45 entities that link in through "conversation.projects"
    When the owner opens the page "/ui/e/project/acme-rollout"
    And the owner opens "All 45" in the linked-from group "conversation"
    Then the linked-from group "conversation" shows 20 rows
    When the owner loads more in the linked-from group "conversation" <times> times
    Then the linked-from group "conversation" shows <rows> rows

    Examples:
      | times | rows |
      | 1     | 40   |
      | 2     | 45   |

  Scenario Outline: A group with no entity is not drawn
    Given the server holds <held> entities that link in through "conversation.projects"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page has no linked-from group "<group>"

    Examples:
      | held | group       |
      | 0    | conversation |
      | 3    | research    |

  Scenario: Nothing links in
    Given the server holds 0 entities that link in through "mention"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page shows "Nothing links here."

  Scenario Outline: A container lists what it holds, newest first, twenty at a time, counted by kind
    Given the server reads the entity fixture "<fixture>"
    And the server holds 2 entities inside the entity
    When the owner opens the page "/ui/e/<ref>"
    Then the page asked for the contents of "<ref>" newest first, 20 at a time
    And the contents find asked for the summary fields of every kind in the ontology
    And the contents table columns read "Title, Kind, Summary, Written"
    And the contents count line reads "decision 1 · task 1"

    Examples:
      | fixture | ref                  |
      | bare    | project/acme-rollout |
      | person  | person/robin-vale    |

  Scenario Outline: A child row has its kind and the summary its kind declares
    Given the server holds 2 entities inside the entity
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the contents row "<title>" reads "<cells>"

    Examples:
      | title              | cells                          |
      | Use one manifest   | decision / yesterday · accepted / yesterday |
      | Draft the schedule | task / tomorrow / yesterday          |

  Scenario Outline: A child row wears the stamp of the kind its ref names, though the find sends no type
    Given the server holds 2 entities inside the entity
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the contents row "<title>" has the stamp "<stamp>"

    Examples:
      | title              | stamp |
      | Use one manifest   | De    |
      | Draft the schedule | Ta    |

  Scenario Outline: A long container pages by the cursor
    Given the server holds 45 entities inside the entity
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the contents show 20 rows
    When the owner loads more contents <times> times
    Then the contents show <rows> rows

    Examples:
      | times | rows |
      | 1     | 40   |
      | 2     | 45   |

  Scenario Outline: A leaf has no contents
    Given the server reads the entity fixture "<fixture>"
    When the owner opens the page "/ui/e/<ref>"
    Then the page has no contents section

    Examples:
      | fixture | ref                      |
      | meeting | conversation/weekly-sync |
      | task    | task/draft-the-schedule  |

  Scenario Outline: An entity the server cannot find is a tile with its ref
    Given the server refuses "entity_read" once with "not_found"
    When the owner opens the page "/ui/e/<ref>"
    Then the page says "Not found"
    And the page shows "No entity <ref> exists."

    Examples:
      | ref                  |
      | project/acme-rollout |
      | person/ada-quill     |

  Scenario Outline: A private entity is withheld, with no field and no body
    Given the server refuses "entity_read" once with "private_withheld"
    When the owner opens the page "/ui/e/<ref>"
    Then the page shows "Private entity, withheld. The UI reads at normal visibility."
    And the page shows "<ref>"
    And the page has no field panel
    And the page has no body sheet

    Examples:
      | ref               |
      | person/ada-quill  |
      | person/robin-vale |

  Scenario: A locked vault says so and offers no retry
    Given the server refuses "entity_read" once with "vault_locked"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page says "The vault is locked"

  Scenario: An entity that fails to load says so and can be retried
    Given the server refuses "entity_read" once with "bad_request"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page shows "This entity could not load"
    When the owner presses Retry in the block "This entity"
    Then the page does not show "This entity could not load"
    And the page says "Acme Rollout"

  Scenario Outline: A group that fails says so alone and can be retried
    Given the server refuses "graph_query" once for the kind "<kind>" with "bad_request"
    And the server holds 3 entities that link in through "<other>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the page shows "Linked from <kind> could not load"
    And the linked-from group "<group>" lists "<titles>"
    When the owner presses Retry in the block "Linked from <kind>"
    Then the page does not show "Linked from <kind> could not load"

    Examples:
      | kind         | other                 | group        | titles                                   |
      | conversation | project.part_of       | project      | project 1, project 2, project 3          |
      | research     | conversation.projects | conversation | conversation 1, conversation 2, conversation 3 |

  Scenario Outline: A block that waits shows a placeholder where it will be
    Given the server never answers "<verb>"
    When the owner opens the page "/ui/e/project/acme-rollout"
    Then the block "<block>" shows a placeholder

    Examples:
      | verb         | block       |
      | entity_read  | Entity      |
      | graph_query  | Linked from |
