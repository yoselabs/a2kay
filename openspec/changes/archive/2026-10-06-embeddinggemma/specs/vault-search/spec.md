## MODIFIED Requirements

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL be the shape of the `anyembed` package (an `Embedder` interface,
a `LocalEmbedder` transformers backend and a `LlamaCppEmbedder` GGUF backend on `llama.cpp`), which
SHALL NOT depend on a2kay, a2kit, or a2effect. a2kay SHALL embed with `embeddinggemma-300m` as the GGUF Q8_0
file (`ggml-org/embeddinggemma-300M-GGUF`) on `llama.cpp`, GPU-offloaded where the build has one
(Metal), with mean pooling and L2 normalization for documents and queries alike, and the model card's
prompts: `task: search result | query: ` before a query, `title: none | text: ` before a document; its
model id names the quantization (`ggml-org/embeddinggemma-300m-q8_0`). a2kay SHALL depend on `anyembed[llamacpp]` at a
tagged release and SHALL hold no copy of it. a2kay SHALL consume it through a seam that owns the model *choice* (`MODEL_NAME`/`EMBED_DIM`)
and translates `AnyEmbedError` into a2kay's `SearchAssetMissingError` (fail loud on a missing baked
model, never a request-path download). A loaded model SHALL be freed before interpreter teardown, so
a process that embedded exits cleanly.

#### Scenario: the package carries no host coupling and owns the heavy deps

- **WHEN** the `anyembed` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** each backend's dependencies (`torch`/`transformers`/`numpy`; `llama-cpp-python` in the `[llamacpp]` extra) are declared by the package; a2kay declares neither `llama-cpp-python` nor `huggingface-hub` itself

#### Scenario: a2kay translates a missing model at the seam

- **WHEN** the baked embedding model cannot be loaded offline
- **THEN** the embedder raises `AnyEmbedError`
- **AND** a2kay's `embed_documents`/`embed_query` surface it as `SearchAssetMissingError`

#### Scenario: documents and queries share one encoding

- **WHEN** the same text is embedded as a document and as a query
- **THEN** both are unit vectors of the same pooling
- **AND** the query vector is nearer that document than a document on another subject

### Requirement: no chunk is truncated silently

Before embedding, the system SHALL count each text's tokens with the embedding model's own
vocabulary. A text within the short embedder's limit (512 tokens) SHALL be embedded by it; a longer
text SHALL be embedded whole by a long embedder of the same model with a 2,048-token limit (the
model's whole context). Both instances SHALL cache under the one model id: a text both read whole
gets the same vector from either. A text over the long limit SHALL be cut there and logged. The reranker's limit for
a question and passage together SHALL be at least the long embedder's.

#### Scenario: a long chunk is embedded whole

- **GIVEN** a chunk whose embedded text is over 512 tokens
- **WHEN** the index embeds it
- **THEN** the long embedder computes its vector
- **AND** the cache holds it under the model id

#### Scenario: counting needs no weights

- **WHEN** the tokens of a text are counted and no model is loaded
- **THEN** only the model's vocabulary is loaded
