@spec:ui-palette
Feature: The palette shows every component, in either theme
  The owner reads the foundation page to see how each component looks, and flips it between the light and the dark theme.

  Background:
    Given the owner opens the palette

  Scenario: The theme toggle flips the page
    When the owner switches to the dark theme
    Then the page is dark
    When the owner switches to the light theme
    Then the page is light

  Scenario: The theme choice is remembered when the page is opened again
    When the owner switches to the dark theme
    And the owner opens the palette again
    Then the page is dark

  Scenario: A light choice is remembered too
    When the owner switches to the dark theme
    And the owner switches to the light theme
    And the owner opens the palette again
    Then the page is light

  Scenario: A kind's stamp keeps its letters and its hue
    Then the stamp of "kind-a" reads "Ka"
    And the stamp and the name of "kind-a" share one hue
    When the owner opens the palette again
    Then the stamp of "kind-a" has the hue it had before

  Scenario Outline: A preset status keeps the shape it was drawn with
    Then the status "<label>" has the "<shape>" shape

    Examples:
      | label    | shape |
      | on track | ok    |
      | due soon | warn  |
      | blocked  | bad   |
      | closed   | idle  |

  Scenario Outline: A free label takes its shape from the classes and the due date
    Then the status "<label>" has the "<shape>" shape

    Examples:
      | label                           | shape |
      | Harbor migration, due in 5 days | ok    |
      | Harbor migration, due tomorrow  | warn  |
      | Harbor migration, 3 days late   | bad   |
      | Harbor migration, finished      | idle  |

  Scenario Outline: A field value reads by its type, counted from the demo day
    Then the value labelled "<label>" reads "<text>"

    Examples:
      | label       | text           |
      | Datetime    | 3 days ago     |
      | Date        | today          |
      | Later       | in 2 weeks     |
      | Duration    | 52 min         |
      | Flag        | yes            |
      | Link        | First item     |
      | Withheld    | private        |
      | Class value | open           |

  Scenario Outline: A markdown body shows raw markup as text
    Then the markdown sample shows "<markup>" as plain text

    Examples:
      | markup                |
      | <b>not bold</b>      |
      | <script>alert(1)</script> |

  Scenario Outline: A markdown link keeps only a safe address
    Then the markdown sample links "<name>" to "<href>"

    Examples:
      | name       | href                      |
      | Acme page  | https://example.com/acme  |
      | Robin Vale | /ui/e/kind-a/robin-vale   |

  Scenario Outline: A markdown link with a script address is only its words
    Then the markdown sample has no link named "<name>"

    Examples:
      | name           |
      | script link    |
      | run the script |
