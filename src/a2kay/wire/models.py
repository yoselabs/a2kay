"""The wire contract: what a verb returns, named once.

Typed returns give MCP clients richer tool-output schemas than raw dicts. These models
live BELOW the verb layer, not beside it, because more than the routers have to name
the shape a verb returns: the job runtime declares them to rehydrate a subprocess
result, and `services/discovery.py` and `services/sync.py` build them directly. While
they lived in `routers/`, a service could only name a verb's return type by importing
the verb — six upward imports for models that depend on nothing but pydantic.

Nothing here imports an a2kay module at all — pydantic and typing only. That is what
lets `services` name a verb's return type without depending on verbs; keep it that way.

The two ``frontmatter`` fields carry arbitrary vault YAML — their ``dict[str, Any]``
looseness is the contract (same justification as ``document.Document``);
the no-dict-str-any lint is disabled in the lint target for this reason.
"""

from __future__ import annotations

from typing import Any, Literal

from page_tsv import Page
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

# Alias so ``DownloadResult.bytes`` (a field named ``bytes``, which shadows the
# builtin once it has a default) keeps a resolvable type annotation.
_Bytes = bytes

# --- ontology ---------------------------------------------------------------


def _drop_none(data: Any, keys: tuple[str, ...]) -> Any:
    """``data`` without those of ``keys`` whose value is ``None``: absent, not ``null``, on the wire."""
    if isinstance(data, dict):
        for key in keys:
            if data.get(key) is None:
                data.pop(key, None)
    return data


class FieldDescription(BaseModel):
    name: str
    type: str = "string"
    required: bool = False
    enum: list[str] | None = None
    default: str | int | bool | None = None


class TypeSummary(BaseModel):
    """One row of `ontology.list` — the menu an agent reads before asking for a type.

    A model rather than a bare dict because the list view derives its columns from
    the row model: a dict gets whatever order it happened to be built in, and gains
    or loses a column the moment a caller adds a key.
    """

    name: str
    file_pattern: str


class TypeDescription(BaseModel):
    """The EntityType-derived description of a registered type (ontology.describe)."""

    name: str
    file_pattern: str
    # Where an entity created with no parent goes, when the kind may also nest (ontology-v2 D9).
    root_pattern: str | None = None
    # Effective file shape (shape-and-convert): "leaf" | "container". Always
    # populated (declared value, else inferred from file_pattern) so a cold agent
    # reads a type's shape without re-deriving it.
    shape: str
    fields: list[FieldDescription] = []
    # What this kind contains: child kind → cardinality token ("1", "0..n", ...).
    children: dict[str, str] = {}
    on_create_emit: list[str] = []
    # What is required while a field has a value (ontology-v2 D9), as the kind declares it.
    conditions: list[dict[str, Any]] = []
    cardinality_per_instance: int | None = None
    validation_overrides: dict[str, str] = {}
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # How an entity of this kind is usually written (kinds-without-templates).
    guidance: str = ""
    # The ingestion-constitution slice relevant to this type: the `global` rules plus
    # any scoped section whose heading matches a field this type declares. Read-only
    # prose sourced from `.a2kay/constitution.md`; null when absent (ingestion-constitution).
    constitution: str | None = None


class DeletedType(BaseModel):
    deleted: str


class CheckEntry(BaseModel):
    check: str
    reason: str


class TypeValidation(BaseModel):
    severity: str | None
    warnings: list[CheckEntry] = []
    errors: list[CheckEntry] = []


# --- entity -----------------------------------------------------------------


class EntitySummary(BaseModel):
    """Scalar row for ``graph.query`` — opts items into page-tsv encoding."""

    uri: str
    type: str
    id: str
    title: str | None = None
    # A file-backed entity's path. An inline item (a statement) has no file of its own;
    # its ``derived_from`` names the entity whose frontmatter holds it.
    path: str | None = None
    derived_from: str | None = None
    # Domain time at its precision (`2026-07`, `2026-07-09`, an instant), and `created`
    # in `when_source` when the kind's own time field was empty (02-time-and-order).
    when: str | None = None
    when_source: str | None = None


class QueryPage(Page[EntitySummary]):
    """A ``graph.query`` page: the rows, the cursor, and how many match in all."""

    total: int = 0


#: How ``search`` ranks: ``hybrid`` fuses keyword and embedding hits; ``lex`` is keyword
#: only, and never loads the embedding model.
SearchMode = Literal["hybrid", "lex"]
SearchMatch = Literal["name", "text", "related"]


class EdgeRow(BaseModel):
    """One edge for ``graph.edges`` — opts items into page-tsv encoding."""

    source_uri: str
    edge_type: str
    target_uri: str | None = None
    text: str
    origin: str


class OutlineEntry(BaseModel):
    # One section a budgeted read left out: its `id` goes back as `section`.
    id: str
    heading: str
    level: int  # 1-6 for a heading; 0 for a ``lines:A-B`` part
    chars: int


class EntityRead(BaseModel):
    uri: str
    type: str
    id: str
    path: str
    frontmatter: dict[str, Any]  # arbitrary vault YAML — A2K-NO-DICT-STR-ANY disabled by design
    body: str
    version: str
    # At most 20 distinct refs each. Children (``contained_in``) are never listed in
    # ``backlinks``: they are counted in ``link_counts`` and listed by ``graph_query``.
    backlinks: list[str] = []
    outgoing: list[str] = []
    # Present only when a list above is not complete: distinct refs per
    # ``in:<type>:<edge_type>`` / ``out:<type>:<edge_type>``, over every link.
    link_counts: dict[str, int] | None = None
    # Present only when ``body`` is not the whole body (``meta.truncated``).
    outline: list[OutlineEntry] | None = None
    # A stable, additive envelope populated by the read-enricher pipeline
    # (surface-hardening D). Empty (``{}``) when no enricher-relevant field is
    # present; a client that ignores it is unaffected. The read verb never writes
    # domain fields here directly — only the pipeline does.
    meta: dict[str, Any] = {}  # additive enricher envelope — A2K-NO-DICT-STR-ANY disabled by design


class LinkRead(BaseModel):
    """A link field value as a read returns it (links-as-values D4).

    ``ref`` is the target's ``type/id`` as the graph binds it now, ``None`` while the link
    waits. ``title`` is the target's current title, else the text as written; optional, so
    a reader that may not see a target's title can be handed none.
    """

    ref: str | None
    title: str | None = None


class UnresolvedMention(BaseModel):
    """A body ``[[…]]`` of the written entity that binds to nothing, or to several."""

    text: str
    candidates: list[LinkRead] = []


class CreateResult(BaseModel):
    uri: str
    # The entity's id — either the one supplied or the value auto-minted for a
    # numeric-{id}/{n} type (lean-mcp-surface D-2). Explicit so a caller reads the
    # minted id without parsing the uri.
    id: str = ""
    path: str
    version: str
    emitted: list[str] = []
    unresolved_mentions: list[UnresolvedMention] = []


class WriteResult(BaseModel):
    """What a write returns. ``changed`` is part of the contract, not a convenience.

    An agent re-sending content it already sent is ordinary, and without this flag it is
    indistinguishable from a real edit — the caller cannot tell whether its write did
    anything, so neither can anything it reports to. A returned handle that cannot say
    whether it changed something is incomplete (AGENTS.md §2).
    """

    uri: str
    path: str
    version: str
    changed: bool = True
    warnings: list[str] = []
    unresolved_mentions: list[UnresolvedMention] = []


class ContextOverlayResult(BaseModel):
    """Result of a fixed-path context-overlay write (no entity uri — the context
    overlay is anchored on no entity; see distilled-overlay)."""

    path: str
    version: str


class FeedbackResult(BaseModel):
    """Result of a `meta.feedback` write — the persisted friction report (feedback-loop).

    No entity uri (feedback is not a kind); `path` is the vault-relative markdown
    file under `.a2kay/feedback/`."""

    path: str
    kind: str
    ts: str
    source_tool: str


class BaselineResult(BaseModel):
    """Outcome of `admin.baseline_validation` (two-gate-validation D-3): the
    ratchet baseline was (re)written with the vault's current block violations."""

    path: str
    nodes: int = 0
    checks: int = 0


class DeleteResult(BaseModel):
    deleted: str
    dangling_referrers: list[str] = []


class MoveResult(BaseModel):
    uri: str
    old_path: str
    new_path: str


class ResourceLink(BaseModel):
    """A durable handle to an attachment, carrying no bytes (surface-hardening F1).

    ``download(format="link")`` returns one instead of the raw payload; a client
    resolves it with ``fetch_resource(uri)``. The ``uri`` uses the a2kay-internal
    scheme ``kay://attachment/{type}/{id}/{name}`` (parallel to the
    ``kay://entity/{type}/{id}`` resource). Not the MCP protocol ``ResourceLink``
    type (the framework offers no emit hook) — a plain a2kay response model."""

    uri: str
    name: str
    media_type: str | None = None
    size: int = 0


class DownloadResult(BaseModel):
    # ``filename`` is the legacy field (kept for back-compat with existing
    # callers); ``name`` is the attachment's recorded name (entity-attachments).
    # For ``format="bytes"`` ``bytes`` carries the raw payload (subject to the 1 MiB
    # wire ceiling). ``format="link"`` populates ``link`` with a durable resource_link
    # and no bytes (surface-hardening F1) — no bytes are ever base64'd through the model.
    filename: str
    name: str = ""
    media_type: str | None = None
    link: ResourceLink | None = None
    # ``bytes`` shadows the builtin in the class namespace once it carries a
    # default, so annotate it through an alias to keep the type resolvable.
    bytes: _Bytes = b""


# --- graph ------------------------------------------------------------------


class WalkEdge(BaseModel):
    source_uri: str
    target_uri: str | None = None
    edge_type: str


class WalkResult(BaseModel):
    nodes: list[str] = []
    edges: list[WalkEdge] = []


class BrokenRefRow(BaseModel):
    source_uri: str
    link_text: str | None = None
    reason: str = "not_found"


class MentionClusterRow(BaseModel):
    """One `(source type, target type)` pair that recurs in prose but is not modelled.

    `coverage` is how much of the source type does it; `per_source` is how many
    targets each one names. Both are reported because a missing field is the
    combination — high coverage with `per_source` near 1 — and either alone
    describes ordinary prose just as well.
    """

    source_type: str
    target_type: str
    sources: int
    of_type: int
    coverage: float
    mentions: int
    per_source: float


class SchemaFindingRow(BaseModel):
    type: str
    check: str
    reason: str
    severity: str = "warn"


class ValidateVaultReport(BaseModel):
    broken_refs: list[BrokenRefRow] = []
    schema_findings: list[SchemaFindingRow] = []
    summary: dict[str, int] = {}


# --- admin ------------------------------------------------------------------


class HistoryReport(BaseModel):
    """The vault's history, as the operator sees it (server-owned-history D18, D29).

    ``state`` is what the serve process last reported: ``ok``, ``pending`` (commits
    waiting for the push delay), ``offline``, ``auth``, ``conflict`` (the knowledge base is
    locked until ``conflicted`` are resolved), ``blocked`` (a local file is in the way of a
    merge), ``degraded``, ``no_remote``, ``off``, ``untracked``, or ``unknown`` when no server
    has reported.
    ``alerts`` are what a human must act on. Identity is not reported: the server supplies
    one per commit, so a missing git user never stops history.
    """

    tracked: bool = False
    remote: bool = False
    push_access: bool | None = None
    state: str = "unknown"
    alerts: list[str] = []
    unpushed: int = 0
    conflicted: list[str] = []
    last_error: str | None = None
    refused: list[str] = []
    checked_at: str | None = None
    synced_at: str | None = None


class PendingPaths(BaseModel):
    """What is in the vault but not yet in history, by why: ``tracked`` and ``untracked``
    wait for a commit (the watcher, the daily sweep); ``too_large`` and ``refused`` never
    enter history on their own."""

    tracked: list[str] = []
    untracked: list[str] = []
    too_large: list[str] = []
    refused: list[str] = []


class HistoryStatusResult(BaseModel):
    history: HistoryReport
    pending: PendingPaths


class AttachmentProblem(BaseModel):
    """One attachment whose bytes and manifest disagree (attachments-behind-a-blob-store D8).

    ``verdict``: ``missing`` (no bytes), ``mismatch`` (bytes whose SHA-256 differs from the
    recorded one, an unfetched LFS pointer included), ``unhashed`` (recorded before hashes
    were), ``binary_as_text`` (text-named bytes holding a NUL), ``unrecorded`` (a file in
    an attachment folder its manifest does not list).
    """

    entity: str
    name: str
    path: str
    verdict: str


class AttachmentVerifyReport(BaseModel):
    """What ``admin.verify_attachments`` found: problems only, with how many were ``ok``,
    the bytes held in git LFS (its storage only grows), and how many entries ``backfill``
    recorded a hash for."""

    ok: int = 0
    problems: list[AttachmentProblem] = []
    lfs_bytes: int = 0
    backfilled: int = 0


class HistorySyncResult(BaseModel):
    """What one sync did (server-owned-history D11, D12).

    ``state`` is the history state after it; ``merge`` what the merge did (``up_to_date``,
    ``fast_forward``, ``merged``, ``conflict``, ``blocked``, or None when it never got that
    far); ``pushed`` whether the remote now has every local commit; ``conflicted`` the files
    still holding conflict markers; ``hint`` what to do next.
    """

    state: str
    merge: str | None = None
    pushed: bool = False
    conflicted: list[str] = []
    last_error: str | None = None
    hint: str | None = None


class HealthResult(BaseModel):
    vault_writable: bool
    dot_a2kay_present: bool
    graph_db_present: bool
    config_readable: bool
    types_registered: int
    history: HistoryReport = HistoryReport()


class InstanceInfo(BaseModel):
    instance: str
    vault_root: str
    derived_root: str
    node_count: int
    types: list[str] = []


class ReindexResult(BaseModel):
    nodes_before: int
    nodes_after: int
    nodes_upserted: int
    edges_upserted: int
    pending_edges: int


class ReconcileResult(BaseModel):
    created: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    orphan: list[str] = []
    summary: dict[str, int] = {}


class ProfileResult(BaseModel):
    frontmatter: dict[str, Any]  # arbitrary profile YAML — A2K-NO-DICT-STR-ANY disabled by design
    body: str


class ProfileSetResult(BaseModel):
    path: str
    written: bool


class ExportResult(BaseModel):
    dest: str
    files_copied: int


class ResyncNamesResult(BaseModel):
    links_updated: int
    files_changed: int
    #: Markdown with stale link names that no kind places — left alone, because there is
    #: no store to write it through (ADR 0037).
    skipped_non_entity: int = 0


# --- jobs (admin.* job verbs) -----------------------------------------------


class JobSummary(BaseModel):
    name: str
    valid: bool
    reason: str | None = None
    schedule: str | None = None
    triggers: list[str] = []
    needs: list[str] = []
    #: Kinds the job declares that this vault does not register; the job will not run
    #: until they are (ADR 0037).
    missing_kinds: list[str] = []
    llm_model: str | None = None
    timeout_seconds: int = 300


class JobRunReport(BaseModel):
    name: str
    status: str  # success | failed | timed-out
    duration_ms: int
    result: Any = None
    error: str | None = None


class JobStatusReport(BaseModel):
    name: str
    found: bool
    status: str | None = None
    duration_ms: int | None = None
    result: Any = None
    error: str | None = None


class TrustResult(BaseModel):
    vault: str
    trusted: bool


class SearchHit(BaseModel):
    """One hybrid-search result chunk (ADR 0023). ``node_uri``/``type`` are null
    for non-entity content (journals, calls). ``file``/``line`` locate the hit;
    ``node_uri`` joins it to the graph."""

    node_uri: str | None = None
    type: str | None = None
    file: str
    line: int
    snippet: str
    score: float
    #: Which kind of match this is: the query IS its name (ref, id, title, alias), every
    #: word and exact term occurs in it (`text`), or it is only similar (`related`).
    #: Unset for `mode="lex"`.
    match: SearchMatch | None = None
    #: Matching passages in this entity (text tier).
    hits: int | None = None


class SearchPage(Page[SearchHit]):
    """One hit per entity, best first. ``total`` counts the name and text matches,
    however many ``limit`` kept; the related tail is never counted."""

    total: int | None = None


# --- discovery (meta.intro) -------------------------------------------------


class CopilotSection(BaseModel):
    """Hand-authored KB conventions from `.a2kay/prompt.md`."""

    text: str | None = None


class RefTitle(BaseModel):
    ref: str
    title: str | None = None


class UserSection(BaseModel):
    """Who the user is, from the profile kernel (+ distilled overlay when real)."""

    # `status` says which answer this is (06-orientation §4.1): `ok` from the kernel;
    # `fallback` when there is none but a person carries the `self` tag — then only that
    # person's `ref` and title, never its fields or body; `missing` when there is
    # neither. `fix` is present exactly when `status` is not `ok`. Comments, not the
    # docstring: a docstring is output schema every session pays for.

    text: str | None = None
    # The FILENAME the text came from — the regenerated overlay when it has one, else
    # the hand-written kernel. A name, not a path: which file it is, is the ontology's
    # answer, and the reader only needs to know which of the two it got.
    source: str | None = None
    status: Literal["ok", "fallback", "missing"] = "missing"
    ref: str | None = None
    name: str | None = None
    aliases: list[str] | None = None
    person: RefTitle | None = None
    fix: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):  # noqa: ANN202  # pyrefly: ignore[unannotated-return] — an annotation would replace the output schema
        return _drop_none(handler(self), ("ref", "name", "aliases", "person", "fix"))


class RecentEntity(BaseModel):
    type: str
    id: str
    title: str | None = None
    path: str | None = None
    # The graph's `updated` stamp the list is ordered by (newest first).
    updated: str | None = None


class MemorySection(BaseModel):
    """Recently-touched entities + optional distilled context overlay."""

    recent: list[RecentEntity] = []
    recent_shown: int = 0
    recent_total: int = 0
    context: str | None = None


class SkillLine(BaseModel):
    name: str
    description: str | None = None


class SkillsSection(BaseModel):
    skills: list[SkillLine] = []


class TypeStructure(BaseModel):
    """A type's write-time shape — L1 only (lean-l0-ontology D1).

    Not routing information: an agent choosing a kind needs the trigger and the
    location, and needs this once it is actually shaping the entity — at which point
    `ontology.describe` gives it this plus the full field schema.
    """

    # Effective file shape ("leaf" | "container"), so an agent learns which types are
    # per-node folders.
    shape: str = "container"
    # Parent→child composition: child type → cardinality token ("1", "0..n", ...).
    # Empty for leaf types. Lets an agent read a type's child structure (ADR 0027).
    composition: dict[str, str] = {}


class TypeLine(BaseModel):
    """One-line ontology summary per registered type — the intro type menu.

    L0 answers the only question a cold agent has at connect time — *which kind do I
    reach for, and where does it live* — with three fields: ``name``,
    ``when_to_use`` (lean-ontology D-4), and ``location``.

    The rest is write-time structure and is **L1-only** (``detail=True``), because
    shaping an entity is a later step that already has a verb: ``ontology.describe``
    returns the full field schema and constitution slice for one kind. Keeping it out
    of L0 is what let the manifest ceiling come down rather than up a fourth time
    (lean-l0-ontology D1/D3).

    ``location`` used to live in a parallel ``where_to_look`` array keyed by name;
    both enumerated all 18 types, and a type's location is a property of the type
    (D2). The standalone section still exists for callers that ask for it.
    """

    name: str
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # Where this type's files live, derived from its file_pattern (e.g. "Projects/").
    location: str = ""
    # L1-only write-time structure. Nested under ONE optional field rather than three
    # optional fields: pydantic serializes an unset field as an explicit `null`, so
    # three of them across 18 types cost ~990 chars of `"shape":null,...` — most of
    # the saving this change exists to make. One nesting costs ~330 and names the tier.
    structure: TypeStructure | None = None
    # Entities of this kind in the vault (06-orientation §4.3): the menu and the
    # counts are one enumeration, so they cannot disagree.
    count: int = 0
    # The inline items this kind's entities carry (``employment`` on a person): never a
    # row of their own. Left out when there are none.
    items: list[InlineCount] | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):  # noqa: ANN202  # pyrefly: ignore[unannotated-return] — an annotation would replace the output schema
        return _drop_none(handler(self), ("items",))


class InlineCount(BaseModel):
    # How many inline items one field of a kind holds, across the vault.
    field: str
    kind: str
    count: int


class WhereLine(BaseModel):
    """Where a type's files live, derived from its file_pattern."""

    type: str
    location: str


class TypeCount(BaseModel):
    type: str
    count: int


class StatsSection(BaseModel):
    nodes_total: int = 0
    per_type: list[TypeCount] = []
    broken_refs: int = 0


class AskLine(BaseModel):
    """One open ask: a question from the system waiting for the owner's answer (asks)."""

    id: str
    question: str
    about: list[str] = []
    asked_by: str | None = None


class AsksSection(BaseModel):
    """Questions the system is waiting on the owner for.

    Tiered: L0 reports the count, L1 (`detail=True`) lists the asks,
    capped at `max_entities_per_section`. Answer one with an ordinary `update` of its
    `answer`; the asker applies it and deletes the ask.
    """

    asks: list[AskLine] = []
    shown: int = 0
    total: int = 0


class ConstitutionSection(BaseModel):
    """Ingestion-constitution spine for `intro` (ingestion-constitution).

    Connect-time view: the `global` rules that bind every entity, plus the list of
    non-`global` scope headings (the domains). The scoped rule bodies are the
    write-time slice, delivered by `ontology.describe`, not inlined here.
    """

    global_rules: str | None = None
    scopes: list[str] = []


class ProfileBacklink(BaseModel):
    """An entity that links to the profile kernel — identity projection (ADR 0016)."""

    type: str
    id: str
    title: str | None = None


class ProfileStaleness(BaseModel):
    """Whether activity has outrun the hand-edited kernel."""

    entities_touched_since_kernel: int = 0
    kernel_is_stale: bool = False


class ProfileSuggestResult(BaseModel):
    """The non-mutating proposal packet returned by `meta.suggest_profile` (ADR 0016).

    Deterministic assembly: the current kernel body (full, untruncated) plus the
    identity signals an agent needs to draft a kernel edit. The agent drafts the
    prose, shows the user, and applies via `entity.update`; this verb mutates
    nothing.
    """

    has_kernel: bool
    current_kernel: str | None = None
    identity_backlinks: list[ProfileBacklink] = []
    backlinks_total: int = 0
    recent: list[RecentEntity] = []
    type_counts: list[TypeCount] = []
    staleness: ProfileStaleness = ProfileStaleness()
    guidance: str = ""


class IntroResult(BaseModel):
    """The discovery manifest returned by `meta.intro` (ADR 0015).

    Every section is optional so the `sections=` filter and graceful
    degradation can omit what is absent or unrequested.
    """

    copilot: CopilotSection | None = None
    user: UserSection | None = None
    memory: MemorySection | None = None
    skills: SkillsSection | None = None
    ontology: list[TypeLine] | None = None
    # Registered kinds with no entity yet — a missing `profile` is visible, not silent.
    empty: list[str] | None = None
    where_to_look: list[WhereLine] | None = None
    stats: StatsSection | None = None
    constitution: ConstitutionSection | None = None
    asks: AsksSection | None = None


__all__ = [
    "AskLine",
    "AsksSection",
    "BrokenRefRow",
    "CheckEntry",
    "ConstitutionSection",
    "ContextOverlayResult",
    "CopilotSection",
    "CreateResult",
    "DeleteResult",
    "DeletedType",
    "DownloadResult",
    "EdgeRow",
    "EntityRead",
    "ExportResult",
    "FieldDescription",
    "HealthResult",
    "InlineCount",
    "InstanceInfo",
    "IntroResult",
    "JobRunReport",
    "JobStatusReport",
    "JobSummary",
    "MemorySection",
    "MoveResult",
    "OutlineEntry",
    "ProfileBacklink",
    "ProfileResult",
    "ProfileSetResult",
    "ProfileStaleness",
    "ProfileSuggestResult",
    "QueryPage",
    "RecentEntity",
    "ReconcileResult",
    "RefTitle",
    "ReindexResult",
    "ResourceLink",
    "SearchHit",
    "SearchMatch",
    "SearchMode",
    "SearchPage",
    "SkillLine",
    "SkillsSection",
    "StatsSection",
    "TrustResult",
    "TypeCount",
    "TypeDescription",
    "TypeLine",
    "TypeStructure",
    "TypeValidation",
    "UserSection",
    "ValidateVaultReport",
    "WalkEdge",
    "WalkResult",
    "WhereLine",
    "WriteResult",
]
