@owner @scheduler @spec:attachment-inbox @spec:inbox-kind @spec:asks @bundled_jobs
Feature: Turn a dropped file into an inbox item
  The owner drops a file in the Import folder; the sweep takes it into the vault as a new inbox item, asks what it is, and moves
  the file to Imported/ (a refused file to Failed/ with its reason): the file leaving is the receipt.

  Background:
    Given a fresh vault served over MCP
    And an inbox folder is set
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: A settled file becomes a new inbox item with an ask, and moves to Imported
    Given the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG pier photo
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"
    And the inbox holds no "pier-photo.png"
    And the inbox holds "Imported/pier-photo.png"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then the result field "items.*.title" is "pier-photo.png"
    When the agent reads the first result
    Then the result field "fields.status" is "new"
    And the result field "fields.source" is "drop"
    And the result matches:
      """
      {"meta": {"attachments": [{"name": "pier-photo.png"}]}}
      """
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items.*.title" is "What is pier-photo.png?"
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "0"
    And the inbox holds "Imported/pier-photo.png"

  Scenario: Without an inbox folder the sweep does nothing
    Given no inbox folder is set
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "skipped" is "no inbox configured"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then nothing is found

  Scenario: Files the sweep must not take: a refused one goes to Failed with its reason, a partial one waits
    Given the owner puts the file "tide-table.pdf.part" in the inbox containing:
      """
      half a download
      """
    And the owner puts the file "install.sh" in the inbox containing:
      """
      echo hello
      """
    And the inbox file "dredge-scan.png" is over the size cap
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "0"
    And the result matches:
      """
      {
        "results": [
          {"name": "tide-table.pdf.part", "reason": "partial_or_placeholder"},
          {"name": "install.sh", "reason": "type_not_allowed"},
          {"name": "dredge-scan.png", "reason": "too_large"}
        ]
      }
      """
    And the inbox holds "tide-table.pdf.part"
    And the inbox holds no "install.sh"
    And the inbox holds "Failed/install.sh"
    And the inbox file "Failed/install.sh.reason.txt" contains "type_not_allowed"
    And the inbox file "Failed/dredge-scan.png.reason.txt" contains "too_large"

  Scenario: A file still being written waits for a later sweep
    Given the inbox file "pier-photo.png" is still being written
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"results": [{"name": "pier-photo.png", "reason": "not_settled"}]}
      """
    And the inbox holds "pier-photo.png"
    When the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG pier photo
      """
    And the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"

  Scenario: A sync tool's conflict copy of the same bytes is taken once, and the copy is linked to the item
    Given the owner puts the file "tide-table.pdf" in the inbox containing:
      """
      %PDF-1.4 tide table
      """
    And the owner puts the file "tide-table (1).pdf" in the inbox containing:
      """
      %PDF-1.4 tide table
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"
    And the result matches:
      """
      {"results": [{"adopted": false, "reason": "already_adopted", "duplicate_of": "inbox/1"}]}
      """
    And the inbox holds no "tide-table (1).pdf"
    And the inbox holds "Imported/tide-table.pdf"
    And the inbox holds "Imported/tide-table (1).pdf"

  # One title is one inbox item in the inbox (duplicate_entity): the second takes its digest's head.
  Scenario: Two different files dropped under one name become two inbox items
    Given the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG first photo
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    And the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG second photo
      """
    And the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "adopted" is "1"
    And the inbox holds "Imported/pier-photo.png"
    And the inbox holds "Imported/pier-photo (2).png"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then the result field "items.0.title" is "pier-photo.png"
    And the result field "items.1.title" starts with "pier-photo.png ("

  Scenario: Answering the ask with a link absorbs the inbox item into that entity
    Given the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG pier photo
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    And the owner answers the ask "What is pier-photo.png?" with "[[project/7]]"
    And the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "applied" is "1"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    And the agent reads the first result
    Then the result field "fields.status" is "absorbed"
    And the result field "fields.absorbed_into.ref" is "project/7"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then nothing is found

  Scenario: An answer linking an entity that does not exist is asked again
    Given the owner puts the file "pier-photo.png" in the inbox containing:
      """
      PNG pier photo
      """
    When the job "adopt-inbox" runs with:
      """
      {}
      """
    And the owner answers the ask "What is pier-photo.png?" with "[[project/404]]"
    And the job "adopt-inbox" runs with:
      """
      {}
      """
    Then the result field "applied" is "0"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    And the agent reads the first result
    Then the result field "fields.status" is "new"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items.*.title" is "What is pier-photo.png?"
    When the agent reads the first result
    Then the result field "fields.answer" is not set
