@spec:ui-kind-list
Feature: A kind's list page shows its entities, newest first, a page at a time
  The owner follows a tile or a breadcrumb to the list of one kind. Its columns are the fields the ontology says summarise the kind.
  Rows are a fixed height and only the ones in view are drawn, so a long list stays light.

  Background:
    Given today is "2026-01-20"
    And the server answers from the contract samples

  Scenario Outline: The columns are the kind's summary fields, and the rows are its entities
    When the owner opens the page "/ui/k/<kind>"
    Then the page says "<kind>"
    And the table columns read "<columns>"
    And the list says "2 entities"
    And the table row "Acme Rollout" links to "/ui/e/project/acme-rollout"

    Examples:
      | kind     | columns                                  |
      | project  | Title, status, horizon, part_of, When    |
      | decision | Title, date, status, decided_by, When    |

  Scenario: A row shows the values of the summary fields the find returned for it
    Given the server returns each project row with the fields "status" as "active" and "horizon" as "2026-Q2"
    When the owner opens the page "/ui/k/project"
    Then the table row "Acme Rollout" shows "active, 2026-Q2" under the columns

  Scenario Outline: A row wears the stamp of the kind its ref names, though the find sends no type
    When the owner opens the page "/ui/k/<kind>"
    Then the table row "Acme Rollout" has the stamp "<stamp>"

    Examples:
      | kind     | stamp |
      | project  | Pr    |
      | decision | Pr    |

  Scenario Outline: The page asks for the kind newest first, a page at a time
    When the owner opens the page "/ui/k/<kind>"
    Then the page asked for the kind "<kind>" newest first, 50 at a time with "<fields>"

    Examples:
      | kind     | fields                    |
      | project  | status, horizon, part_of  |
      | decision | date, status, decided_by  |

  Scenario Outline: The breadcrumb leads back to the Overview
    When the owner opens the page "/ui/k/<kind>"
    Then the breadcrumb reads "Overview / <kind>"
    And the breadcrumb links "Overview" to "/ui/"

    Examples:
      | kind     |
      | project  |
      | decision |

  Scenario Outline: Only the rows in view are drawn
    Given the server holds <held> entities of the kind "project"
    When the owner opens the page "/ui/k/project"
    Then the list says "50 of <held> entities"
    And the table draws fewer than 50 rows

    Examples:
      | held |
      | 120  |
      | 300  |

  Scenario Outline: Loading more reads the next page by the cursor until the list is whole
    Given the server holds 120 entities of the kind "project"
    When the owner opens the page "/ui/k/project"
    And the owner loads more <times> times
    Then the list says "<line>"
    And the page has read <asks> pages

    Examples:
      | times | line                | asks |
      | 1     | 100 of 120 entities | 2    |
      | 2     | 120 entities        | 3    |

  Scenario: A kind that does not exist is not found
    When the owner opens the page "/ui/k/kind-zz"
    Then the page says "Not found"
    And the page shows "kind-zz"

  Scenario Outline: A kind with no entity says so
    Given the server holds 0 entities of the kind "<kind>"
    When the owner opens the page "/ui/k/<kind>"
    Then the page shows "Nothing of this kind yet."
    And the page does not show "entities"

    Examples:
      | kind     |
      | project  |
      | decision |

  Scenario Outline: Private entities are counted and never drawn
    Given the server withheld <held> private entities
    When the owner opens the page "/ui/k/project"
    Then the page shows "<line>"

    Examples:
      | held | line                       |
      | 3    | 3 private entities withheld |
      | 1    | 1 private entity withheld   |

  Scenario Outline: A private row shows a word and no field
    Given the server holds a private row marked "<mark>"
    When the owner opens the page "/ui/k/project"
    Then the table has a private row with no link and no field value
    And the page does not show "secret-status"

    Examples:
      | mark        |
      | withheld    |
      | sensitivity |

  Scenario Outline: A block that fails says so and can be retried
    Given the server refuses "<verb>" once with "bad_request"
    When the owner opens the page "/ui/k/project"
    Then the page shows "Entities could not load"
    When the owner presses Retry in the block "Entities"
    Then the page does not show "Entities could not load"
    And the table row "Acme Rollout" links to "/ui/e/project/acme-rollout"

    Examples:
      | verb        |
      | graph_query |
      | ontology_ui |

  Scenario Outline: A block that waits shows a placeholder where it will be
    Given the server never answers "<verb>"
    When the owner opens the page "/ui/k/project"
    Then the block "Entities" shows a placeholder

    Examples:
      | verb        |
      | graph_query |
      | ontology_ui |
