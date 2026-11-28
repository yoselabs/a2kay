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

  @bug:a2kay-h9gp
  Scenario: A source whose author sells what it argues for says so, and the stake is filterable
    Given a source "Vendor whitepaper" with:
      """
      {"id": "whitepaper", "fields": {"interest": "vendor"}}
      """
    And a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "find" with:
      """
      {"type": "source", "where": {"interest": "vendor"}}
      """
    Then the results are "source/whitepaper"
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Course page", "fields": {"interest": "friend"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "seller"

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

  @bug:a2kay-ba8o.22
  Scenario: A source or a doc naming a file on this machine outside the vault is warned, and a URL or a plain relative name is not
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Old agent memory", "id": "old-memory", "fields": {"url": "~/Documents/Agents/Claude/x.md"}}
      """
    Then the result field "ref" is "source/old-memory"
    And the result field "warnings" contains "local_path_outside_vault"
    And the result field "warnings" contains "~/Documents/Agents/Claude/x.md"
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Harbor notes", "id": "harbor-notes", "body": "See ~/Documents/Agents/Claude/x.md and /Users/robin/notes/y.md for the origin.\n"}
      """
    Then the result field "ref" is "doc/harbor-notes"
    And the result field "warnings" contains "local_path_outside_vault: body"
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Harbor links", "id": "harbor-links", "body": "See https://example.com/home/robin/x.md and `~/Documents/x.md` and Agents/Claude/x.md.\n"}
      """
    Then the result field "warnings" does not contain "local_path_outside_vault"
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Pegel web page", "id": "pegel-web", "fields": {"url": "https://example.com/pegel"}}
      """
    Then the result field "warnings" does not contain "local_path_outside_vault"
