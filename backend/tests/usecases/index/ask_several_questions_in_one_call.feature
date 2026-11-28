@agent @spec:vault-search
Feature: Ask several questions in one call
  An agent with several separate questions sends them as one `find` with `queries`. Each question is ranked
  as a find of its own and gets its own result (rows, total, semantic flag), in the order sent; rows are
  compact unless the call asks otherwise. A bad question refuses only itself.
  (`text` as a list is one question in several wordings; `queries` is several questions.)

  Background:
    Given a fresh vault served over MCP, with sensitivity on
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.

      ## Risks
      Tide tables are wrong.
      """
    And a project "Quay repairs" with id "9" and body:
      """
      ## Plan
      Fix the budget for the quay.
      """
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """

  Scenario: Three questions are answered in order, each with its own rows and total, compact
    When the agent calls "find" with:
      """
      {"queries": [{"text": "tide tables"}, {"text": "quay budget"}, {"text": "volcano"}]}
      """
    Then the result field "results.0.items.0.ref" is "project/7"
    And the result field "results.1.items.0.ref" is "project/9"
    And the result field "results.0.items" has 1 item
    And the result field "results.2.total" is "0"
    And the result field "results.2.items" is not set
    And the result field "results.0.items.0.passages" is not set
    And the result field "results.0.items.0.match" is not set

  @bug:a2kay-ba8o.43
  Scenario: A question may be plain words, as well as an object with text
    When the agent calls "find" with:
      """
      {"queries": ["tide tables", {"text": "quay budget"}]}
      """
    Then the result field "results.0.items.0.ref" is "project/7"
    And the result field "results.1.items.0.ref" is "project/9"

  Scenario: What is said beside queries is every question's default, and a question's own wins
    When the agent calls "find" with:
      """
      {"type": "project", "limit": 1, "queries": [{"text": "plan"}, {"text": "plan", "type": "person"}, {"text": "plan", "limit": 2}]}
      """
    Then the result field "results.0.items" has 1 items
    And the result field "results.1.total" is "0"
    And the result field "results.2.items" has 2 items

  Scenario: The caller can ask for full rows, for every question or for one
    When the agent calls "find" with:
      """
      {"rows": "full", "queries": [{"text": "tide tables"}]}
      """
    Then the result field "results.0.items.0.passages" is set
    When the agent calls "find" with:
      """
      {"queries": [{"text": "tide tables", "rows": "full"}, {"text": "tide tables"}]}
      """
    Then the result field "results.0.items.0.passages" is set
    And the result field "results.1.items.0.passages" is not set

  Scenario: A question that says rows null is compact, whatever the call defaults to
    When the agent calls "find" with:
      """
      {"rows": "full", "queries": [{"text": "tide tables", "rows": null}]}
      """
    Then the result field "results.0.items.0.passages" is not set

  Scenario: A question may carry a wording list, its own meaning
    When the agent calls "find" with:
      """
      {"queries": [{"text": ["tide tables", "tide lag"]}, {"text": "quay budget"}]}
      """
    Then the result field "results.0.items.0.ref" is "project/7"
    And the result field "results.1.items.0.ref" is "project/9"

  @bug:a2kay-ba8o.55
  Scenario: A question with a filter and no text lists by that filter, as a single find does
    When the agent calls "find" with:
      """
      {"queries": [{"type": "project", "limit": 1}, {"type": "person"}, {"type": "no_such_kind"}]}
      """
    Then the result field "results.0.total" is "2"
    And the result field "results.0.items" has 1 items
    And the result field "results.1.items.0.ref" is "person/robin"
    And the result field "results.2.code" is "unknown_type"

  Scenario: A bad question refuses only itself
    When the agent calls "find" with:
      """
      {"queries": [{"text": "tide tables"}, {"text": "  "}, {"limit": 3}, {"text": "quay", "type": "no_such_kind"}, {"text": "quay", "colour": "red"}, {"text": []}, {"text": "quay budget"}]}
      """
    Then the result field "results.0.items.0.ref" is "project/7"
    And the result field "results.1.code" is "invalid_argument"
    And the result field "results.2.code" is "invalid_argument"
    And the result field "results.2.message" contains "queries[2]"
    And the result field "results.3.code" is "unknown_type"
    And the result field "results.4.code" is "invalid_argument"
    And the result field "results.4.message" contains "queries[4]"
    And the result field "results.5.code" is "invalid_argument"
    And the result field "results.6.items.0.ref" is "project/9"

  Scenario Outline: A fault of the whole call refuses the call, whatever the questions
    When the agent calls "find" with:
      """
      <call>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "<says>"

    Examples:
      | call                                                                                                                                                                                                                  | says                 |
      | {"queries": []}                                                                                                                                                                                                       | queries              |
      | {"queries": [{"text": "a"}, {"text": "b"}, {"text": "c"}, {"text": "d"}, {"text": "e"}, {"text": "f"}, {"text": "g"}, {"text": "h"}, {"text": "i"}, {"text": "j"}, {"text": "k"}]}                                   | 10                   |
      | {"text": "tide", "queries": [{"text": "quay"}]}                                                                                                                                                                       | text beside queries  |
      | {"text": "", "queries": [{"text": "quay"}]}                                                                                                                                                                        | text beside queries  |
      | {"text": [], "queries": [{"text": "quay"}]}                                                                                                                                                                      | text beside queries  |
      | {"cursor": "", "queries": [{"text": "quay"}]}                                                                                                                                                                    | cursor beside queries |
      | {"cursor": "x", "queries": [{"text": "quay"}]}                                                                                                                                                                        | cursor beside queries |

  @bug:a2kay-ba8o.10
  Scenario Outline: A queries that is not a list of questions is refused with the shape, never run as one unfiltered find
    When the agent calls "find" with:
      """
      <call>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "queries"

    Examples:
      | call                                                       |
      | {"queries": {"text": "quay", "type": "project"}}           |
      | {"queries": "quay budget"}                                 |

  @bug:a2kay-ba8o.10
  Scenario Outline: A question that is neither text nor an object refuses the call, naming queries
    When the agent calls "find" with:
      """
      <call>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "queries"

    Examples:
      | call                                          |
      | {"queries": [["tide", "tables"]]}             |
      | {"queries": ["tide", 7]}                      |
      | {"queries": [null, {"text": "quay"}]}         |

  @bug:a2kay-ba8o.10
  Scenario: A question with a key a find does not take refuses itself, naming it, and the others still answer
    When the agent calls "find" with:
      """
      {"queries": [{"text": "quay", "rows_compact": true}, {"text": "quay", "type": "project", "colour": "red"}, {"text": "quay budget"}]}
      """
    Then the result field "results.0.code" is "invalid_argument"
    And the result field "results.0.message" contains "queries[0].rows_compact"
    And the result field "results.1.message" contains "queries[1].colour"
    And the result field "results.2.items.0.ref" is "project/9"

  @bug:a2kay-ba8o.27
  Scenario Outline: A text that reads OR between words is refused with queries, in find and in each question
    When the agent calls "find" with:
      """
      <call>
      """
    Then the refusal field "message" contains "queries"

    Examples:
      | call                                          |
      | {"text": "Robin OR Sam", "type": "person"}   |
      | {"text": ["tide tables", "Robin OR Sam"]}     |

  @bug:a2kay-ba8o.27
  Scenario: A question whose text reads OR is refused for itself, naming queries
    When the agent calls "find" with:
      """
      {"queries": [{"text": "tide OR quay"}, "tide OR quay", {"text": "quay budget"}]}
      """
    Then the result field "results.0.code" is "invalid_argument"
    And the result field "results.0.message" contains "queries"
    And the result field "results.1.code" is "invalid_argument"
    And the result field "results.2.items.0.ref" is "project/9"

  Scenario: A default that every question trips refuses each question, not the call
    When the agent calls "find" with:
      """
      {"type": "no_such_kind", "queries": [{"text": "quay"}, {"text": "tide"}]}
      """
    Then the result field "results.*.code" is "unknown_type, unknown_type"

  @bug:a2kay-6x01.32
  Scenario: While the index builds each text question is refused for it, and the call still answers
    Given the search index is not built
    When the agent calls "find" with:
      """
      {"queries": [{"text": "tide"}, {"text": "quay"}]}
      """
    Then the result field "results.*.code" is "index_building, index_building"
    And the result field "results.0.details.stage" is "indexing"
    When the search index finishes building
    And the agent calls "find" with:
      """
      {"queries": [{"text": "tide"}, {"text": "quay"}]}
      """
    Then the result field "results.0.items.0.ref" is "project/7"

  @bug:a2kay-6x01.32
  Scenario: Each question says whether its meaning leg is off or partial
    When the agent calls "find" with:
      """
      {"queries": [{"text": "harbor"}, {"text": "quay"}]}
      """
    Then the result field "results.*.semantic" is "off, off"
    When the search index embeds every chunk
    And the agent calls "find" with:
      """
      {"queries": [{"text": "harbor"}, {"text": "quay"}]}
      """
    Then the result field "results.0.semantic" is not set
    And the result field "results.1.semantic" is not set

  Scenario: A private match is left out and counted for its question, until the call opts in
    Given a project "Salaries" with:
      """
      {"id": "11", "fields": {"sensitivity": "private"}, "body": "## Notes\nThe tide of salaries rises.\n"}
      """
    When the agent calls "find" with:
      """
      {"queries": [{"text": "rises"}, {"text": "quay"}]}
      """
    Then the result field "results.0.withheld" is "1"
    And the result field "results.1.withheld" is not set
