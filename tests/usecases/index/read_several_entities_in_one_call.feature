@agent @spec:vault-search @spec:resource-retrieval @spec:entity-sensitivity
Feature: Read several entities in one call
  An agent that holds several refs (the hits of a find, the links of an entity) sends them as one `read` with
  `refs`. Each ref is a plain string or an object with its own options; what is said beside `refs` is every
  ref's default, and a ref's own wins. Each ref gets its own entity or refusal, in the order sent, as a single
  `read` of it would answer; a bad or withheld ref refuses only itself.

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

  Scenario: Three refs are read in one call, a result each, in the order sent
    When the agent calls "read" with:
      """
      {"refs": ["project/9", "person/robin", "project/7"]}
      """
    Then the result field "results.*.ref" is "project/9, person/robin, project/7"
    And the result field "results.0.body" contains "Fix the budget"
    And the result field "results.2.body" contains "Tide tables are wrong."
    And the result field "results.0.type" is not set
    And the result field "results.0.meta.version" is set

  Scenario: Each result is what a single read of that ref returns
    When the agent reads "project/7"
    Then the result field "title" is "Harbor migration"
    When the agent calls "read" with:
      """
      {"refs": ["project/7"]}
      """
    Then the result field "results.0.title" is "Harbor migration"
    And the result field "results.0.fields.status" is "scoping"
    And the result field "results.0.ancestors" is not set

  Scenario: What is said beside refs is every ref's default, and a ref's own wins
    When the agent calls "read" with:
      """
      {"section": "plan", "refs": ["project/7", {"ref": "project/9"}, {"ref": "project/7", "section": "risks"}]}
      """
    Then the result field "results.*.section" is "plan, plan, risks"
    And the result field "results.0.body" contains "Move the harbor."
    And the result field "results.0.body" does not contain "Tide tables"
    And the result field "results.2.body" contains "Tide tables are wrong."
    And the result field "results.0.fields" is not set

  Scenario: An outline beside refs outlines each, and one ref can ask for its whole body
    When the agent calls "read" with:
      """
      {"outline": true, "refs": ["project/7", {"ref": "project/9", "outline": false}]}
      """
    Then the result field "results.0.size.lines" is "5"
    And the result field "results.0.outline.*.id" is "plan, risks"
    And the result field "results.0.body" is not set
    And the result field "results.1.size" is not set
    And the result field "results.1.outline" is not set
    And the result field "results.1.body" contains "Fix the budget"

  Scenario: A read showing a part carries the part version, a whole read does not
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/7", "section": "plan"}, {"ref": "project/7", "outline": true}, "project/9"]}
      """
    Then the result field "results.0.meta.version" ends with "~part"
    And the result field "results.1.meta.version" ends with "~part"
    And the result field "results.2.meta.version" is set
    And the result field "results.2.body" is set

  @bug:a2kay-ba8o.57
  Scenario: A ref may name its section by heading text, as a single read may
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/7", "section": "Risks"}, {"ref": "project/7", "section": "risks"}]}
      """
    Then the result field "results.0.body" contains "Tide tables are wrong."
    And the result field "results.1.body" contains "Tide tables are wrong."

  Scenario: A bad ref refuses only itself, with the details a single read's refusal carries
    When the agent calls "read" with:
      """
      {"refs": ["project/7", "project/404", {"ref": "project/7", "section": "Costs"}, {"ref": "project/7", "outline": true, "section": "plan"}, {"ref": "project/7", "colour": "red"}, {"ref": "project/7", "attach": "/etc/hosts"}, {"section": "plan"}, "", "project/9"]}
      """
    Then the result field "results.0.ref" is "project/7"
    And the result field "results.1.code" is "not_found"
    And the result field "results.2.code" is "unknown_section"
    And the result field "results.2.details.allowed" is "plan, risks"
    And the result field "results.3.code" is "invalid_argument"
    And the result field "results.3.details.argument" is "refs[3].outline"
    And the result field "results.4.code" is "invalid_argument"
    And the result field "results.4.message" contains "refs[4]"
    And the result field "results.5.code" is "invalid_argument"
    And the result field "results.5.message" contains "refs[5].attach"
    And the result field "results.6.code" is "invalid_argument"
    And the result field "results.6.message" contains "refs[6] has no ref"
    And the result field "results.7.code" is "invalid_argument"
    And the result field "results.8.ref" is "project/9"

  @bug:a2kay-jqro.5
  Scenario: An item takes its options flat, beside its ref; nested under `options` it is refused with the keys that work
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/7", "outline": true}, {"ref": "project/7", "options": {"outline": true}},{"ref": "project/9", "section": "plan"}]}
      """
    Then the result field "results.0.ref" is "project/7"
    And the result field "results.0.body" is not set
    And the result field "results.1.code" is "invalid_argument"
    And the result field "results.1.message" contains "refs[1].options"
    And the result field "results.1.hint" contains "section, aspect, outline, sensitive"
    And the result field "results.2.ref" is "project/9"

  @bug:a2kay-ba8o.51
  Scenario: A `fields` sent to a read, in any of its three spellings, is refused with what read takes and how to trim
    When the agent calls "read" with:
      """
      {"refs": ["project/7"], "fields": ["title"]}
      """
    Then the call is refused with "unknown_argument"
    And the refusal field "message" contains "it takes ref, section, aspect, outline, sensitive, refs"
    And the refusal field "hint" contains "outline=true"
    And the refusal field "hint" contains "update takes `edits`"
    When the agent calls "read" with:
      """
      {"ref": "project/7", "fields": ["title"]}
      """
    Then the call is refused with "unknown_argument"
    And the refusal field "message" contains "it takes ref, section, aspect, outline, sensitive, refs"
    And the refusal field "hint" contains "section=<id>"
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/7", "fields": ["title"]}, "project/9"]}
      """
    Then the result field "results.0.code" is "invalid_argument"
    And the result field "results.0.message" contains "refs[0].fields"
    And the result field "results.0.hint" contains "an item takes: ref, section, aspect, outline, sensitive"
    And the result field "results.0.hint" contains "aspect=<name>"
    And the result field "results.1.ref" is "project/9"

  @bug:a2kay-ba8o.51
  Scenario: An item key the verb does not take is refused with the keys it does, on update and delete too
    When the agent calls "delete" with:
      """
      {"items": [{"ref": "project/9", "fields": ["title"]}]}
      """
    Then the result field "results.0.code" is "invalid_argument"
    And the result field "results.0.hint" contains "an item takes: ref, version, force"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "project/9", "version": "v", "colour": "red"}]}
      """
    Then the result field "results.0.hint" contains "an item takes: ref, version, title"

  Scenario: A default no ref can take is refused on that ref, not the call, while an unknown option is refused outright
    When the agent calls "read" with:
      """
      {"aspect": "no.such", "refs": ["project/7", "person/robin"]}
      """
    Then the result field "results.*.code" is "invalid_argument, invalid_argument"
    When the agent calls "read" with:
      """
      {"colour": "red", "refs": ["project/7"]}
      """
    Then the call is refused with "unknown_argument"

  Scenario: An empty value beside refs is no default
    When the agent calls "read" with:
      """
      {"ref": "", "section": "", "aspect": "", "outline": false, "sensitive": null, "refs": ["project/7", "project/9"]}
      """
    Then the result field "results.*.ref" is "project/7, project/9"
    And the result field "results.0.body" contains "Tide tables are wrong."
    And the result field "results.0.section" is not set

  Scenario Outline: A fault of the whole call refuses the call, whatever the refs
    When the agent calls "read" with:
      """
      <call>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "<says>"

    Examples:
      | call | says |
      | {"refs": []} | refs takes 1 to 20 |
      | {} | read takes a `ref`, or `refs` |
      | {"ref": "", "refs": []} | refs takes 1 to 20 |
      | {"ref": "project/7", "refs": ["project/9"]} | ref beside refs |
      | {"refs": ["project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7", "project/7"]} | refs takes 1 to 20 |

  Scenario: Reads stop at a reply budget, and the refs left come back unread
    Given a doc "Harbor call one" with id "21" and a long body:
      """
      <filler 120000>
      """
    And a doc "Harbor call two" with id "22" and a long body:
      """
      <filler 120000>
      """
    And a doc "Harbor call three" with id "23" and a long body:
      """
      <filler 120000>
      """
    When the agent calls "read" with:
      """
      {"section": "*", "refs": ["doc/21", "doc/22", "doc/23", "project/7"]}
      """
    Then the result field "results.0.ref" is "doc/21"
    And the result field "results.1.ref" is "doc/22"
    And the result field "results.2.code" is "reply_too_large"
    And the result field "results.2.details.read" is "2"
    And the result field "results.2.details.left" is "2"
    And the result field "results.3.code" is "reply_too_large"
    When the agent calls "read" with:
      """
      {"section": "*", "refs": ["doc/23", "project/7"]}
      """
    Then the result field "results.*.ref" is "doc/23, project/7"

  Scenario: A restricted-free batch asks the owner nothing, and a withheld ref does not count toward the budget
    When the agent calls "read" with:
      """
      {"refs": ["project/7", "project/404", "project/9"]}
      """
    Then the result field "results.1.code" is "not_found"
    And the result field "results.2.ref" is "project/9"

  Scenario: A private entity is withheld for its own ref, as a single read withholds it, until that ref opts in
    Given a project "Salaries" with:
      """
      {"id": "11", "fields": {"sensitivity": "private"}, "body": "## Notes\nThe tide of salaries rises.\n"}
      """
    When the agent reads "project/11"
    Then the call is refused with "private_withheld"
    When the agent calls "read" with:
      """
      {"refs": ["project/7", "project/11", "project/9"]}
      """
    Then the result field "results.0.ref" is "project/7"
    And the result field "results.1.code" is "private_withheld"
    And the result field "results.1.message" does not contain "salaries"
    And the result field "results.2.ref" is "project/9"
    When the agent calls "read" with:
      """
      {"refs": ["project/7", {"ref": "project/11", "sensitive": {"level": "private", "reason": "the owner asked about salaries"}}]}
      """
    Then the result field "results.0.sensitivity" is not set
    And the result field "results.1.ref" is "project/11"
    And the result field "results.1.sensitivity" is "private"
    When the agent calls "read" with:
      """
      {"sensitive": {"level": "private", "reason": "the owner asked about salaries"}, "refs": ["project/11", "project/7"]}
      """
    Then the result field "results.*.ref" is "project/11, project/7"
