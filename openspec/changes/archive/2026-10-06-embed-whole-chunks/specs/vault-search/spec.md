## ADDED Requirements

### Requirement: no chunk is truncated silently

Before embedding, the system SHALL count each text's tokens with the embedding model's own
vocabulary. A text within the short embedder's limit (512 tokens) SHALL be embedded by it; a longer
text SHALL be embedded whole by a long embedder of the same model with a 2,048-token limit, and its
vector SHALL be cached under the long embedder's model id (`ggml-org/bge-m3-q8_0@2048`), never under
the short one's. A text over the long limit SHALL be cut there and logged. The reranker's limit for
a question and passage together SHALL be at least the long embedder's.

#### Scenario: a long chunk is embedded whole

- **GIVEN** a chunk whose embedded text is over 512 tokens
- **WHEN** the index embeds it
- **THEN** the long embedder computes its vector
- **AND** the cache holds it under `ggml-org/bge-m3-q8_0@2048` and not under `ggml-org/bge-m3-q8_0`

#### Scenario: counting needs no weights

- **WHEN** the tokens of a text are counted and no model is loaded
- **THEN** only the model's vocabulary is loaded
