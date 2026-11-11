@agent @spec:source-kind @spec:entity-crud
Feature: File a source with its author and language
  An agent files a document someone else wrote, saying who wrote it and in what language, so a claim
  that rests on it can be weighed by its author and a quote from it is read in the right language.

  Background:
    Given a fresh vault served over MCP
    And an org "Fabrikam" with:
      """
      {"id": "fabrikam"}
      """
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """

  Scenario: A source names its author, who may be a person or an org, and the language of its text
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pegel handbook", "id": "pegel-handbook", "fields": {"url": "https://example.com/pegel", "author": ["org/fabrikam", "person/robin"], "lang": "de"}}
      """
    Then the result field "ref" is "source/pegel-handbook"
    And the entity "source/pegel-handbook" matches:
      """
      {"fields": {"author": [{"ref": "org/fabrikam"}, {"ref": "person/robin"}], "lang": "de"}}
      """
    When the agent calls "find" with:
      """
      {"type": "source", "where": {"author": "org/fabrikam"}}
      """
    Then the first result is "source/pegel-handbook"

  Scenario: An author that is no person or org is refused with the kinds that are
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pegel handbook", "id": "pegel-handbook", "fields": {"author": ["source/tide-log"]}}
      """
    Then the call is refused with "link_target_kind"
    And the refusal field "message" contains "person"
    And the refusal field "message" contains "org"
