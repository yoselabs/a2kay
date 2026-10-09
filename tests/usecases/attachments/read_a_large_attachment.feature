@agent @spec:entity-attachments
Feature: Read a large attachment
  An agent reads a data file far bigger than one reply, a window of whole lines at a time.

  Background:
    Given a fresh vault served over MCP
    And a local file "berths.csv" of 40000 lines like "{n},berth {n},Acme pier,the ops team"
    And a project "Harbor migration" with:
      """
      {"id": "7", "body": "## Plan\nMove the harbor.\n", "attach": {"local_file": "berths.csv"}}
      """

  Scenario: The agent looks the file up, then reads it window by window
    When the agent calls "attachment" with:
      """
      {"ref": "project/7", "name": "berths.csv", "format": "link"}
      """
    Then the result field "media_type" is "text/csv"
    And the result field "size" is more than "1048576"
    When the agent reads attachment "berths.csv" of "project/7" as text
    Then the result field "text" starts with "1,berth 1,Acme pier,the ops team"
    And the result field "line_count" is "40000"
    And the result field "lines" starts with "1-"
    And the result field "lines" is not "1-40000"
    When the agent calls "attachment" with:
      """
      {"ref": "project/7", "name": "berths.csv", "format": "text", "lines": "$next_line"}
      """
    Then the text starts on the line after the last read

  Scenario: A range with only a start reads to the end of the file
    When the agent calls "attachment" with:
      """
      {"ref": "project/7", "name": "berths.csv", "format": "text", "lines": "39999"}
      """
    Then the result field "lines" is "39999-40000"
    And the result field "line_count" is "40000"
    And the text is:
      """
      39999,berth 39999,Acme pier,the ops team
      40000,berth 40000,Acme pier,the ops team
      """

  Scenario: A range past the end of the file is refused naming the argument
    When the agent calls "attachment" with:
      """
      {"ref": "project/7", "name": "berths.csv", "format": "text", "lines": "50000"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "lines"

  Scenario: A binary file over 1 MiB is refused as bytes
    Given a local file "pier-survey.png" of 2 MiB of random bytes
    When the agent attaches "pier-survey.png" to "project/7"
    And the agent calls "attachment" with:
      """
      {"ref": "project/7", "name": "pier-survey.png", "format": "bytes"}
      """
    Then the call is refused with "attachment_too_large"
