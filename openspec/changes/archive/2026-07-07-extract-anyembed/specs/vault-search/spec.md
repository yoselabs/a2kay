# vault-search Specification

## ADDED Requirements

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL live in the `anyembed` package (an `Embedder` interface + a
`LocalEmbedder` transformers/BGE backend), which SHALL NOT depend on a2kay, a2kit, or a2effect and
SHALL own the heavy embedding dependencies (`torch`, `transformers`, `numpy`). a2kay SHALL consume it
through a seam that owns the model *choice* (`MODEL_NAME`/`EMBED_DIM`/the BGE query prefix) and
translates `anyembed`'s `AnyEmbedError` into a2kay's `SearchAssetMissingError` (fail loud on a missing
baked model, never a request-path download).

#### Scenario: the package carries no host coupling and owns the heavy deps

- **WHEN** the `anyembed` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** `torch`/`transformers`/`numpy` are declared by the package, not by a2kay

#### Scenario: a2kay translates a missing model at the seam

- **WHEN** the baked embedding model cannot be loaded offline
- **THEN** `anyembed` raises `AnyEmbedError`
- **AND** a2kay's `embed_documents`/`embed_query` surface it as `SearchAssetMissingError`

### Requirement: the embedder surfaces its (model_id, dim) state

The embedder SHALL surface its model identity and vector dimension as `(model_id, dim)`. The search
index schema (`FLOAT[EMBED_DIM]`) SHALL derive from this dimension, so a change of model or dimension
is a detectable, rebuild-triggering change rather than a silent mixing of incompatible vectors.

#### Scenario: dimension drives the index schema

- **WHEN** the search index is built
- **THEN** the vector column width equals the embedder's `dim`
- **AND** the embedded document and query vectors are that same length
