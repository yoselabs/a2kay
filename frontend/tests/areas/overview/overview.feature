@spec:ui-overview
Feature: The Overview shows the shape of the vault, what moved and whether anything is broken
  The owner opens the home page to see which kinds the vault holds, what was written lately, and whether a problem needs a look.
  Every block loads on its own: one that fails or waits never blanks the rest.

  Background:
    Given today is "2026-01-20"
    And the server answers from the contract samples

  Scenario: The kinds that hold entities are tiles, grouped as the ontology groups them, and empty kinds fold away
    When the owner opens the page "/ui/"
    Then the kind tiles read "decision, project, person"
    And the empty kinds are folded into "19 empty kinds"

  Scenario Outline: A tile says what the kind holds and links to its list
    When the owner opens the page "/ui/"
    Then the tile of "<kind>" says "<line>"
    And the tile of "<kind>" links to "<href>"

    Examples:
      | kind     | line                                | href            |
      | decision | 2 · reasoning · leaf · 5 days ago   | /ui/k/decision  |
      | project  | 2 · work · container · 5 days ago   | /ui/k/project   |

  Scenario: A day is lit in the hue of the kind written most that day
    When the owner opens the page "/ui/"
    Then the pulse strip has 1 lit squares
    And the square for "2026-01-15" has the hue of "decision"

  Scenario Outline: Busy days are marked high and the rest are not
    Given the activity also holds <quiet> quiet days and one busy day
    When the owner opens the page "/ui/"
    Then the pulse strip has <lit> lit squares
    And the square for "2026-01-16" has the hue of "project"
    And the square for "2026-01-16" is marked "high"
    And the square for "2026-01-15" is marked "<mark>"

    Examples:
      | quiet | lit | mark   |
      | 10    | 12  | normal |
      | 19    | 21  | high   |

  Scenario Outline: Pointing at a square reads that day's writes
    Given the activity also holds 10 quiet days and one busy day
    When the owner opens the page "/ui/"
    And the owner points at the square for "<day>"
    Then the strip reads "<text>"

    Examples:
      | day        | text                                     |
      | 2026-01-15 | 2026-01-15: decision 2, project 2, person 1 |
      | 2026-01-16 | 2026-01-16: project 30                   |

  Scenario Outline: The recent table shows the newest ten at most, and no link to a list that does not exist yet
    Given the server holds <held> recent writes
    When the owner opens the page "/ui/"
    Then the recent table shows <shown> rows
    And the page asked for 10 recent writes
    And the page has no link "All recent"

    Examples:
      | held | shown |
      | 12   | 10    |
      | 5    | 5     |

  Scenario Outline: A recent row names its kind, says new or changed, and links to the entity
    Given the server holds 12 recent writes
    When the owner opens the page "/ui/"
    Then the row "<title>" is marked "<change>"
    And the row "<title>" is of the kind "<kind>"
    And the row "<title>" links to "<href>"

    Examples:
      | title          | change  | kind   | href                    |
      | Robin Vale     | new     | person | /ui/e/person/robin-vale |
      | Robin Vale (2) | changed | person | /ui/e/person/robin-vale-2 |

  Scenario: A healthy vault shows its problems without a banner, and does not read the doctor
    When the owner opens the page "/ui/"
    Then there is no problem banner
    And the problem "Broken links" has the "ok" shape
    And the problem "Data-quality findings" has the "idle" shape
    And the problem "Data-quality findings" reads "2 info"
    And the problem "History: untracked" has the "idle" shape
    And the problem "Jobs, 10" reads "10 never run"
    And the doctor has not been read

  Scenario Outline: A finding raises the banner, and the findings are read only when the owner opens them
    Given the server reports <warnings> warnings and <broken> broken links
    When the owner opens the page "/ui/"
    Then the problem banner says "<banner>"
    And the problem "Broken links" has the "<shape>" shape
    And the problem "Broken links" reads "<broken>"
    And the doctor has not been read
    When the owner opens the findings
    Then the findings list shows 2 rows

    Examples:
      | warnings | broken | banner     | shape |
      | 2        | 0      | 1 problem  | ok    |
      | 2        | 3      | 2 problems | bad   |

  Scenario Outline: A block that fails says so and can be retried, and the rest of the page stays
    Given the server refuses "<verb>" once with "bad_request"
    When the owner opens the page "/ui/"
    Then the page shows "<message>"
    And the page says "Overview"
    And the kind tiles read "decision, project, person"
    And the empty kinds are folded into "19 empty kinds"
    When the owner presses Retry in the block "<block>"
    Then the page does not show "<message>"

    Examples:
      | verb           | block    | message                    |
      | graph_recent   | Recent   | Recent could not load      |
      | admin_problems | Problems | Pipeline could not load    |

  Scenario: A locked vault shows one locked tile and keeps the problems
    Given the server refuses "graph_recent" once with "vault_locked"
    When the owner opens the page "/ui/"
    Then the page shows "The vault is locked"
    And the page does not show "Browse"
    And the problem "Broken links" has the "ok" shape

  Scenario Outline: A block that waits shows a placeholder where it will be
    Given the server never answers "<verb>"
    When the owner opens the page "/ui/"
    Then the block "<block>" shows a placeholder

    Examples:
      | verb           | block     |
      | ontology_ui    | Browse    |
      | graph_activity | Last year |
      | graph_recent   | Recent    |
      | admin_problems | Problems  |

  Scenario Outline: An empty vault is one tile, while the problems stay
    Given the vault holds <held> entities
    When the owner opens the page "/ui/"
    Then the page shows "<shows>"
    And the page does not show "<absent>"
    And the problem "Broken links" has the "ok" shape
    And there is no problem banner

    Examples:
      | held | shows                | absent           |
      | 0    | Nothing here yet.    | Browse           |
      | 5    | 5 entities in 3 kinds | Nothing here yet. |

  Scenario: The title line counts what waits in every queue and links to Work
    Given the server holds the work data
    When the owner opens the page "/ui/"
    Then the page shows "6 things need your attention"
    And the attention link goes to "/ui/work"
    And the page asked for one waiting item of each queue

  Scenario Outline: The title line says nothing about attention when no queue holds an item
    Given the server holds the work data
    And the vault is set up as "<setup>"
    When the owner opens the page "/ui/"
    Then the page shows "entities"
    And the page does not show "need your attention"

    Examples:
      | setup         |
      | nothing waits |
      | no queue      |
