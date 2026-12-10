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
