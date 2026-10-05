## MODIFIED Requirements

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL be the shape of the `anyembed` package (an `Embedder` interface,
a `LocalEmbedder` transformers backend and a `LlamaCppEmbedder` GGUF backend on `llama.cpp`), which
SHALL NOT depend on a2kay, a2kit, or a2effect. a2kay SHALL embed with `bge-m3` as the GGUF Q8_0 file
(`ggml-org/bge-m3-Q8_0-GGUF`) on `llama.cpp`, GPU-offloaded where the build has one (Metal), with CLS
pooling and L2 normalization for documents and queries alike and no query instruction; its model id
names the quantization (`ggml-org/bge-m3-q8_0`). a2kay SHALL depend on `anyembed[llamacpp]` at a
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
- **THEN** the two vectors are the same unit vector

### Requirement: The search index warms in the background under serve

Under `serve`, the system SHALL run a search-warm service that builds a cold search index and then
embeds every chunk that has no embedding, continuing for the process lifetime so chunks written
later are embedded too. It SHALL embed entities first, then calls, then artifacts, then markdown no
kind places, so the `related` tier serves the entities while documents are still being embedded.
Each chunk SHALL be embedded under its context header (kind · title · parent title · heading path).
The service MUST NOT delay the MCP handshake: the serve lifespan SHALL NOT wait for it before
accepting calls. Once its first embedding batch has run, it SHALL load the related tier's reranker,
once, off the event loop, so the first `find(text=…)` does not pay that load; it SHALL hold a claim
on that load from its start until the load ends, and a reranker that cannot be loaded SHALL be
logged and SHALL NOT end the service (the claim is released and `find` loads it, failing loud). It
SHALL embed in small batches without holding the write guard while the model loads or vectors are
computed, so writes interleave. On shutdown it SHALL finish any in-flight thread before the search
store is closed.

#### Scenario: Serve is ready before the index is

- **WHEN** the serve lifespan starts on a vault with a cold search index
- **THEN** the lifespan yields before the index build has finished

#### Scenario: The warm service leaves a built, embedded index

- **GIVEN** the warm service has run on a cold vault
- **WHEN** it reaches an idle pass
- **THEN** the built marker is set, no chunk lacks an embedding, and the next `search` builds nothing

#### Scenario: Entities are embedded before documents

- **GIVEN** a built index holding chunks of a note, a call, an artifact and markdown no kind places, none embedded
- **WHEN** the pending chunks are listed
- **THEN** the note's come first, then the call's, then the artifact's, then the markdown's

#### Scenario: The reranker is loaded after the first embedding batch

- **GIVEN** the warm service has started on a vault with chunks to embed
- **WHEN** its first embedding batch has run
- **THEN** it loads the reranker once, and releases its claim when the load ends

#### Scenario: A missing reranker does not stop the warm service

- **GIVEN** a reranker that cannot be loaded offline
- **WHEN** the warm service runs
- **THEN** every chunk is still embedded and the claim on the reranker is released

### Requirement: The related tier is reranked

The `related` tier SHALL be reordered by a local cross-encoder reranker (`BAAI/bge-reranker-v2-m3`)
that reads the first phrasing with up to two best chunks of each of the top 30 fused entities, each
chunk under its context header (kind · title · parent title · heading path); an entity's score is
its best chunk's, and its passages are shown in the reranker's order. Entities past the top 30 SHALL
follow in fused order. The reranker SHALL load offline — ahead of time under `serve` (the
search-warm service), else lazily and only for a text that has a `related` tier — on the GPU when
there is one (MPS), else the CPU; a missing model SHALL fail loud as `SearchAssetMissingError`
naming the `rerank_model` asset. A text made only of exact terms SHALL NOT load it. While the
search-warm service holds its claim on the load, a `find` SHALL NOT wait for it: the `related` tier
keeps its fused order. The model call SHALL run off the event loop, one call at a time, so other
verbs are served while it runs; the candidates are read before it.

#### Scenario: The reranker decides the related order

- **GIVEN** two notes that both say "stripes", one about a zebra
- **WHEN** `find(text="animal stripes")` is called with a reranker that prefers the zebra
- **THEN** the zebra note is the first `related` row

#### Scenario: Another verb completes while the reranker runs

- **GIVEN** a `find(text=…)` whose reranker call is in progress
- **WHEN** a cheap read verb is called concurrently
- **THEN** it completes before the `find` does

#### Scenario: An identifier never loads the reranker

- **WHEN** `find(text="R-204")` is called
- **THEN** every row is a `name` or `text` row and the reranker is not loaded

#### Scenario: A find during the warm-up keeps the fused order

- **GIVEN** serve's warm service is still loading the reranker
- **WHEN** `find(text="connection pool")` is called
- **THEN** the `related` rows come in fused order and the reranker is not called
