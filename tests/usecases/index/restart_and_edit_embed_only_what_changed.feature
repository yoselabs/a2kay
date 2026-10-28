@agent @spec:vault-search @spec:store-lifecycle
Feature: A restart embeds nothing and an edit embeds only what changed
  Embedding is the slow part of a large vault (ADR 0073), so what is embedded is never embedded
  twice: the vectors live in the index and in the embed cache beside it, both in the config
  home, and a vector belongs to the exact text it was computed from. The embedder here counts the
  texts it computes; a text read back from the cache is not one.

  Background:
    Given a fresh vault served over MCP
    And the embedder counts the texts it computes
    And a doc "Harbor call notes" with id "20" and body:
      """
      ## Tides
      The tide tables are wrong.

      ## Cranes
      Two cranes are down for service.

      ## Berths
      Berth four is free on Monday.
      """
    And a doc "Dock rules" with id "21" and body:
      """
      ## Safety
      Hard hats at all times.
      """
    And the search index embeds every chunk
    And the embedder computed texts since the last check

  Scenario: A restart on an embedded index computes nothing
    When the server stops
    And the server starts
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check
    And the search index and the embed cache are files in the config home, outside the vault

  Scenario: A rebuilt index whose cache was kept computes nothing
    When the owner deletes the search index and keeps the embed cache
    And the server starts
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: Losing the cache as well computes everything once
    When the embed cache is emptied
    And the owner deletes the search index and keeps the embed cache
    And the server starts
    And the search index embeds every chunk
    Then the embedder computed texts since the last check

  Scenario: Editing one section of a note computes one text
    When the agent calls "update" with:
      """
      {"ref": "doc/20", "body": "## Tides\nThe tide tables are wrong.\n\n## Cranes\nBoth cranes are back in service.\n\n## Berths\nBerth four is free on Monday.\n"}
      """
    And the search index embeds every chunk
    Then the embedder computed 1 text since the last check

  Scenario: Rewriting a note with the same content computes nothing
    When the agent calls "update" with:
      """
      {"ref": "doc/20", "body": "## Tides\nThe tide tables are wrong.\n\n## Cranes\nTwo cranes are down for service.\n\n## Berths\nBerth four is free on Monday.\n"}
      """
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: A rebuild of the whole index from the vault computes nothing
    When the search index is rebuilt from the vault
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: A reindex of an embedded index computes nothing
    When the owner runs "a2kay admin reindex"
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: A new embedding model embeds everything once, and the restart after it nothing
    When the embedding model is replaced by "fabrikam/fake-embedder"
    And the server starts
    And the search index embeds every chunk
    Then the embedder computed texts since the last check
    When the server stops
    And the server starts
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: Moving a note computes only its own texts, whose header names the parent
    Given a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And the search index embeds every chunk
    And the embedder computed texts since the last check
    When the agent calls "update" with:
      """
      {"ref": "doc/20", "parent": "project/7"}
      """
    And the search index embeds every chunk
    Then the embedder computed 4 texts since the last check
    When the agent calls "update" with:
      """
      {"ref": "doc/20", "parent": "project/7"}
      """
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: A change outside the text computes nothing
    When the agent calls "update" with:
      """
      {"ref": "doc/20", "set": {"summary": "Notes from the harbor call"}}
      """
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: A new chunking computes the texts it made new, once
    When the chunk window is narrowed
    And the search index is rebuilt from the vault
    And the search index embeds every chunk
    Then the embedder computed texts since the last check
    When the search index is rebuilt from the vault
    And the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: Losing only the embed cache changes nothing the agent sees, the vectors being in the index
    When the embed cache is emptied
    And the server starts
    And the agent finds "tide tables"
    Then the first result is "doc/20"
    And the result field "semantic" is not set
    When the search index embeds every chunk
    Then the embedder computed nothing since the last check

  Scenario: Losing the embed cache and the index leaves find lexical at once, and the vectors are computed again in the background
    When the embed cache is emptied
    And the owner deletes the search index and keeps the embed cache
    And the server starts
    And the agent finds "tide tables"
    Then the first result is "doc/20"
    And the result field "semantic" is "off"
    When the search index embeds every chunk
    Then the embedder computed texts since the last check
    When the agent finds "tide tables"
    Then the first result is "doc/20"
    And the result field "semantic" is not set
