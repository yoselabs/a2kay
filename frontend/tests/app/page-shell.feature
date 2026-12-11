@spec:ui-shell
Feature: Every page sits in one shell
  The owner moves between pages from one bar, reaches the search box from the keyboard, and sees a page that cannot be shown as one explained tile.

  Scenario Outline: The bar links to each page
    Given the owner opens the page "/ui/kit"
    Then the bar links to "<page>"

    Examples:
      | page     |
      | Overview |
      | Work     |
      | Kit      |

  Scenario Outline: Following a bar link opens that page and marks it
    Given the owner opens the page "/ui/kit"
    When the owner follows the bar link "<page>"
    Then the bar marks "<page>" as the current page

    Examples:
      | page    |
      | Work    |
      | Kit     |

  Scenario: The slash key goes to the search box
    Given the owner opens the page "/ui/kit"
    When the owner presses "/"
    Then the search box is "focused"

  Scenario: Escape leaves the search box
    Given the owner opens the page "/ui/kit"
    And the owner presses "/"
    When the owner presses "Escape"
    Then the search box is "not focused"

  Scenario Outline: A page that does not exist is explained, inside the bar
    Given the owner opens the page "<path>"
    Then the page says "Not found"
    And the bar links to "Work"

    Examples:
      | path        |
      | /ui/nowhere |
      | /ui/e       |
      | /ui/palette |
