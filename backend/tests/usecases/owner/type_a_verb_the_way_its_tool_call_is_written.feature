@owner @spec:cli-fast-path @spec:mcp-surface
Feature: Type a verb the way its tool call is written
  An agent at the command line copies the call syntax `intro` teaches: `find order=-when limit=20`,
  `intro 'kinds=["decision"]'`, `candidates=false`, `graph find`. The CLI reads those as the flags they
  stand for, so the first spelling an agent tries is the one that works.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the owner runs "a2kay entity create --type project --id p1 --title 'Harbor migration' --body 'Move the cranes.'"
    And the owner runs "a2kay entity create --type project --id p2 --title 'Dock repair' --body 'Fix the pier.'"

  Scenario Outline: name=value stands for the verb's flag of that name
    When the owner runs "a2kay <command>"
    Then the exit code is "0"
    And the output field "<field>" is "<value>"

    Examples:
      | command                           | field            | value       |
      | find type=project order=title limit=1 | items.0.ref  | project/p2  |
      | find type=project order=title limit=1 | total        | 2           |
      | intro 'kinds=["decision"]'               | kinds.0.kind        | decision    |
      | graph query type=project limit=1  | total            | 2           |

  Scenario Outline: One bare word is the verb's first argument
    Given the owner runs "a2kay admin reindex"
    When the owner runs "a2kay <command>"
    Then the exit code is "0"
    And the output field "<field>" is "<value>"

    Examples:
      | command                | field        | value        |
      | find Harbor            | items.0.ref  | project/p1   |
      | entity read project/p1 | ref          | project/p1   |
      | read project/p1        | ref          | project/p1   |

  Scenario: A word that is a flag's value is not taken for the first argument
    Given the owner runs "a2kay admin reindex"
    When the owner runs "a2kay find --text 'order=title' limit=1"
    Then the exit code is "0"
    And the output contains "order=title"

  Scenario Outline: A boolean flag takes true and false in any spelling
    When the owner runs "a2kay entity create --type project --id p3 --title 'Quay survey' --body 'Measure.' <switch>"
    Then the exit code is "0"
    And the output field "ref" is "project/p3"
    And the output field "near_matches" is not set

    Examples:
      | switch               |
      | --candidates=false   |
      | candidates=false     |
      | --no-candidates      |

  Scenario Outline: List arguments use their declared representation
    When the owner runs "a2kay <command>"
    Then the exit code is "0"
    And the output field "<field>" is "<value>"

    Examples:
      | command                        | field        | value                |
      | find --type project,decision   | items.*.ref  | project/p1, project/p2 |
      | find type=project,decision     | items.*.ref  | project/p1, project/p2 |
      | intro --kinds '["decision","option"]'   | kinds.*.kind | decision, option     |

  Scenario Outline: A router takes an MCP verb name for its verb
    When the owner runs "a2kay <command>"
    Then the exit code is "0"
    And the output field "<field>" is "<value>"

    Examples:
      | command                        | field        | value        |
      | graph find --type project      | items.*.ref  | project/p1, project/p2 |
      | search find --type project     | items.*.ref  | project/p1, project/p2 |
      | graph read project/p1          | ref          | project/p1   |
      | entity read project/p1         | ref          | project/p1   |

  @bug:a2kay-wl94.28
  Scenario Outline: A word for an argument that takes an object is refused, naming the argument
    When the owner runs "a2kay <command>"
    Then the exit code is not "0"
    And the output contains "invalid_argument"
    And the output contains "<argument> takes an object"
    And the output contains "<hint>"
    And the output does not contain "Traceback"

    Examples:
      | command                                                | argument | hint                |
      | find where=project/p1                                  | where    | contained_in        |
      | find where=project/p1                                  | where    | parent=project/p1   |
      | graph query where=42                                   | where    | contained_in        |
      | entity update --ref project/p1 --version v fields=oops | fields   | write fields=       |
      | entity update --ref project/p1 --version v add=oops    | add      | write add=          |
      | entity update --ref project/p1 --version v remove=oops | remove   | write remove=       |
      | entity create --type project --title T fields=oops     | fields   | write fields=       |
      | admin run_job --name nightly args=oops                 | args     | write args=         |

  Scenario Outline: Intro kinds uses a deliberate JSON array including a singleton
    When the owner runs "a2kay intro 'kinds=<kinds>' purpose=both"
    Then the exit code is "0"
    And the output field "kinds.*.kind" is "<names>"
    And the output field "purpose" is "both"

    Examples:
      | kinds                   | names            |
      | ["ask"]                 | ask              |
      | ["decision", "option"]  | decision, option |

  Scenario Outline: Intro refuses scalar comma-separated and empty kinds
    When the owner runs "a2kay intro <argument>"
    Then the exit code is not "0"
    And the output contains "invalid_argument"
    And the output contains "nonempty array"
    And the output does not contain "Traceback"

    Examples:
      | argument               |
      | kinds=decision         |
      | kinds=decision,option  |
      | kinds=[]               |
