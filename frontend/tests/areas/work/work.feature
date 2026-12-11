@spec:ui-work
Feature: The Work page shows what waits on the owner and the state of the work as lanes
  The owner opens Work to see every queue the ontology declares, soonest due first, above a board whose lanes are the values of a status.
  Nothing on it can be changed: it is read only. Everything is derived from the ontology; no kind or field is named in the page.

  Background:
    Given today is "2026-01-20"
    And the server answers from the contract samples
    And the server holds the work data

  Scenario: The page says it is read only
    When the owner opens the page "/ui/work"
    Then the page says "Work"
    And the page shows "Read only. Nothing here can be dragged or filed"

  Scenario Outline: A queue lists what waits, earliest first and the undated last
    When the owner opens the page "/ui/work"
    Then the queue "<kind>" lists "<titles>"

    Examples:
      | kind | titles                                                                                                                             |
      | task | Send Acme the revised schedule, Confirm the pilot dates, Book the dry run with Contoso, Draft the Fabrikam schedule               |
      | ask  | Does Contoso need a second manifest?, Which warehouse goes first?                                                                  |

  Scenario Outline: A row says its state as a shape, who it waits on, and when it is due
    When the owner opens the page "/ui/work"
    Then the queue row "<title>" reads "<cells>"
    And the queue row "<title>" has the "<shape>" shape

    Examples:
      | title                          | cells                       | shape |
      | Send Acme the revised schedule | open, Acme, 18 Jan          | bad   |
      | Draft the Fabrikam schedule    | proposed, Contoso, no date  | ok    |

  Scenario: A queue that waits on an empty field says how long each item has waited
    When the owner opens the page "/ui/work"
    Then the queue row "Which warehouse goes first?" reads "waiting 3 days ago"

  Scenario Outline: The counts come from the server, not from the rows shown
    When the owner opens the page "/ui/work"
    Then the count "<count>" reads "<figure>"

    Examples:
      | count                | figure |
      | need your attention  | 6      |
      | overdue              | 1      |
      | open on the board    | 4      |

  Scenario Outline: The page asks each queue for what waits, with the fields the ontology names
    When the owner opens the page "/ui/work"
    Then the page asked for the queue "<kind>" with "<where>" and the fields "<fields>"
    And the page asked for one waiting item of each queue

    Examples:
      | kind | where             | fields             |
      | task | status=@live      | status, owed_by, due |
      | ask  | answer=null       | answer             |

  Scenario Outline: Overdue is counted by the server against today, only for a queue with a due field
    When the owner opens the page "/ui/work"
    Then the page asked how many "<kind>" items are overdue with "<where>"

    Examples:
      | kind | where                        |
      | task | status=@live, due<2026-01-20 |
      | ask  | none                         |

  Scenario: The board has a lane for each value, in the order the kind lists them
    When the owner opens the page "/ui/work"
    Then the board lanes read "proposed, open, doing, done, dropped"

  Scenario Outline: A lane is open or folded by its class, and shows its exact total
    When the owner opens the page "/ui/work"
    Then the lane "<lane>" is <state> and counts <total>

    Examples:
      | lane     | state  | total |
      | proposed | open   | 1     |
      | open     | open   | 2     |
      | done     | folded | 3     |
      | dropped  | folded | 1     |

  Scenario: A folded lane shows its latest two cards until the owner asks for more
    When the owner opens the page "/ui/work"
    Then the lane "done" shows 2 of 3 cards
    When the owner presses More in the lane "done"
    Then the lane "done" shows 3 of 3 cards

  Scenario Outline: A lane pages by the cursor, twenty cards at a time
    Given the vault holds <extra> more open tasks
    When the owner opens the page "/ui/work"
    And the owner presses More in the lane "open" <times> times
    Then the lane "open" shows <shown> of <held> cards
    And the page asked for the lane "open" with 20 cards a page

    Examples:
      | extra | times | shown | held |
      | 45    | 1     | 40    | 47   |
      | 45    | 2     | 47    | 47   |

  Scenario Outline: A card is a link with a meta line made from the ontology
    When the owner opens the page "/ui/work"
    Then the card "<title>" links to "<href>"
    And the card "<title>" reads "<meta>"

    Examples:
      | title                          | href                    | meta                                      |
      | Send Acme the revised schedule | /ui/e/task/send-acme    | overdue 2 d, soon, firm, Acme, Robin Vale |
      | Confirm the pilot dates        | /ui/e/task/confirm-pilot | due tomorrow, Fabrikam                   |

  Scenario Outline: A kind with a board and neither a queue nor an open hint opens the first class listed
    Given the ontology gives "task" no queue and no open hint
    And the ontology lists the classes of "task" as "<classes>"
    When the owner opens the page "/ui/work"
    Then the board lanes read "proposed, open, doing, done, dropped"
    And the lane "<open>" is open and counts <total>
    And the lane "<folded>" is folded and counts <ftotal>

    Examples:
      | classes    | open     | total | folded   | ftotal |
      | live, done | proposed | 1     | done     | 3            |
      | done, live | done     | 3     | proposed | 1            |

  Scenario Outline: A kind that says which class is open opens on it, whatever the order of its classes
    Given the ontology lists the classes of "task" as "<classes>"
    And the ontology says "task" opens on the class "<open class>"
    When the owner opens the page "/ui/work"
    Then the lane "<open>" is open and counts <total>
    And the lane "<folded>" is folded and counts <ftotal>

    Examples:
      | classes    | open class | open     | total | folded   | ftotal |
      | done, live | live       | proposed | 1     | done     | 3      |
      | live, done | done       | done     | 3     | proposed | 1      |

  Scenario Outline: More than one board kind makes a switcher, and the choice is kept in the address
    Given the ontology holds <boards> board kinds
    When the owner opens the page "/ui/work"
    Then the kind switcher reads "<tabs>"

    Examples:
      | boards | tabs                 |
      | 1      | none                 |
      | 3      | task, chore, errand  |

  Scenario Outline: Picking a kind swaps the board and the address keeps it
    Given the ontology holds 3 board kinds
    When the owner opens the page "/ui/work"
    And the owner picks the kind "<kind>" in the switcher
    Then the board shows cards of "<kind>"
    And the address holds the kind "<kind>"

    Examples:
      | kind   |
      | chore  |
      | errand |

  Scenario Outline: A reload keeps the kind the owner picked
    Given the ontology holds 3 board kinds
    When the owner opens the page "/ui/work?kind=<kind>"
    Then the board shows cards of "<kind>"

    Examples:
      | kind   |
      | chore  |
      | errand |

  Scenario Outline: Selecting an entity highlights it in the attention list and in the board, and the address keeps it
    When the owner opens the page "/ui/work"
    And the owner selects "<title>" in the "<place>"
    Then "<title>" is selected in the attention list and in the board
    And the address holds the selection "<ref>"

    Examples:
      | title                          | place          | ref                  |
      | Send Acme the revised schedule | attention list | task/send-acme       |
      | Confirm the pilot dates        | board          | task/confirm-pilot   |

  Scenario Outline: A reload keeps the selection
    When the owner opens the page "/ui/work?sel=<ref>"
    Then "<title>" is selected in the attention list and in the board

    Examples:
      | ref                | title                          |
      | task/send-acme     | Send Acme the revised schedule |
      | task/confirm-pilot | Confirm the pilot dates        |

  Scenario Outline: Selecting the selected entity again clears the selection
    When the owner opens the page "/ui/work?sel=task/send-acme"
    And the owner clears the selection of "Send Acme the revised schedule" in the "<place>"
    Then nothing is selected
    And the address holds no selection

    Examples:
      | place          |
      | attention list |
      | board          |

  Scenario Outline: A section with nothing to draw says why
    Given the vault is set up as "<setup>"
    When the owner opens the page "/ui/work"
    Then the page shows "<line>"

    Examples:
      | setup         | line                                    |
      | nothing waits | You are clear                           |
      | no queue      | No kind declares a queue.               |
      | no board      | No kind has a board.                    |

  Scenario Outline: Private items are counted under their queue and never drawn
    Given the queue "<kind>" withheld <held> private items
    When the owner opens the page "/ui/work"
    Then the page shows "<line>"

    Examples:
      | kind | held | line                      |
      | task | 3    | 3 private items not shown |
      | ask  | 1    | 1 private item not shown  |

  Scenario Outline: A block that waits shows a placeholder where it will be
    Given the server never answers "graph_query"
    When the owner opens the page "/ui/work"
    Then the block "<block>" shows a placeholder

    Examples:
      | block      |
      | task queue |
      | open lane  |

  Scenario Outline: A block that fails says so, leaves the others alone, and can be retried
    Given the server refuses the find of "<block>" once with "bad_request"
    When the owner opens the page "/ui/work"
    Then the page shows "<block> could not load"
    And the block "<other>" holds a card or a row
    When the owner presses Retry in the block "<block>"
    Then the page does not show "<block> could not load"

    Examples:
      | block      | other      |
      | task queue | ask queue  |
      | open lane  | doing lane |

  Scenario: A locked vault says so in place of the page
    Given the server refuses "ontology_ui" once with "vault_locked"
    When the owner opens the page "/ui/work"
    Then the page shows "The vault is locked"

  Scenario: A locked queue says so inside its block, with no retry
    Given the server refuses the find of "task queue" once with "vault_locked"
    When the owner opens the page "/ui/work"
    Then the page shows "The vault is locked"
    And the block "ask queue" holds a card or a row
