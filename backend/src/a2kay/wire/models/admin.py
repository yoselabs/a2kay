"""The admin verbs' returns: history, health, reindex, profile, jobs, trust."""

from __future__ import annotations

from pydantic import BaseModel


class BaselineResult(BaseModel):
    """Outcome of `admin.baseline_validation` (two-gate-validation D-3): the
    ratchet baseline was (re)written with the vault's current block violations."""

    path: str
    nodes: int = 0
    checks: int = 0


class LocateResult(BaseModel):
    """Where an entity is stored — the operator's view, CLI only (``admin locate``)."""

    ref: str
    file: str
    attachments: str | None = None
    node: str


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


class DuplicateReport(BaseModel):
    """What ``check_duplicates`` did (ADR 0090): each exact copy dropped as ``dropped -> kept`` (its links moved to the one
    that stays), each ask filed for entities that share a name but differ, and each copy it could not collapse."""

    collapsed: list[str] = []
    asked: list[str] = []
    refused: list[str] = []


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
    vault_format: int | None = None  # the format the vault records (ADR 0051); None: it records none
    code_format: int = 0  # the one format this a2kay reads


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
    frontmatter: dict[str, object]  # arbitrary profile YAML — A2K-NO-DICT-STR-ANY disabled by design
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
    llm_provider: str | None = None
    timeout_seconds: int = 300


class SeverityCounts(BaseModel):
    """What the doctor found, counted by how serious each finding is, and when it last looked."""

    block: int
    warn: int
    info: int
    checked_at: str


class CountAt(BaseModel):
    """One number and when it was taken."""

    count: int
    checked_at: str


class JobStates(BaseModel):
    """The jobs counted by the state of their last run: ``success``, ``failed``, ``timed-out`` (as the run history says),
    ``never_run`` (valid, no run on record) or ``invalid`` (the file does not parse as a job)."""

    states: dict[str, int] = {}
    checked_at: str


class EmbeddingCoverage(BaseModel):
    """How much of the vault's text the search has embedded (``/healthz`` ``search.coverage``, ADR 0073)."""

    total: int
    embedded: int
    pending: int
    skipped: int
    percent: float
    checked_at: str


class ProblemsDigest(BaseModel):
    """The owner's Problems at a glance: counts only, each with when it was taken. A reply is a cache of work done in the
    background, so ``checked_at`` can be minutes old; the lists behind the counts are ``graph_doctor`` and ``graph_validate_vault``."""

    findings: SeverityCounts
    broken_refs: CountAt
    jobs: JobStates
    pending: CountAt
    embedding: EmbeddingCoverage


class JobRunReport(BaseModel):
    name: str
    status: str  # success | failed | timed-out
    duration_ms: int
    result: object = None
    error: str | None = None


class JobStatusReport(BaseModel):
    name: str
    found: bool
    status: str | None = None
    duration_ms: int | None = None
    result: object = None
    error: str | None = None


class TrustResult(BaseModel):
    vault: str
    trusted: bool
