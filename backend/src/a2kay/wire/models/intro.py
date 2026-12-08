"""``intro``: the first screen, its sections, the catalog, and the profile packet."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from a2kay.wire.models.find import RefTitle
from a2kay.wire.models.kind import KindField, KindFilter, KindStructure
from a2kay.wire.models.lean import Lean, drop_none


class CopilotSection(BaseModel):
    """Hand-authored KB conventions from `.a2kay/prompt.md`."""

    text: str | None = None


class UserSection(Lean, BaseModel):
    """Owner context from the authored profile or an unambiguous self-tagged person."""

    # `status` says which answer this is (06-orientation §4.1): `ok` from the kernel;
    # `fallback` when there is none but a person carries the `self` tag — then only that
    # person's `ref` and title, never its fields or body; `missing` when there is
    # neither. `fix` is present exactly when `status` is not `ok`.
    _OMIT: ClassVar[tuple[str, ...]] = (
        "text",
        "ref",
        "name",
        "aliases",
        "person",
        "fix",
        "guide",
        "standing_docs",
        "standing_docs_total",
        "complete",
    )

    text: str | None = None
    #: How big the profile body should be, sent with an authored profile (a2kay-ba8o.19).
    guide: str | None = None
    #: The owner's working docs the profile links, a bounded list; ``complete`` is false and
    #: ``standing_docs_total`` says how many exist when it is cut (a2kay-ba8o.20).
    standing_docs: list[RefTitle] | None = None
    standing_docs_total: int | None = None
    complete: bool | None = None
    status: Literal["ok", "fallback", "missing"] = "missing"
    ref: str | None = None
    name: str | None = None
    aliases: list[str] | None = None
    person: RefTitle | None = None
    fix: str | None = None


class RecentEntity(BaseModel):
    type: str
    id: str
    title: str | None = None
    path: str | None = None
    # The graph's `updated` stamp the list is ordered by (newest first).
    updated: str | None = None


class GroupLine(Lean, BaseModel):
    """One group of kinds on the first screen: its word, what it is for, and the kinds' names (space-separated, no more)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("about",)

    group: str
    about: str | None = None
    kinds: str


class SkillLine(BaseModel):
    name: str
    description: str | None = None


class SkillsSection(BaseModel):
    skills: list[SkillLine] = []
    total: int = 0


class TypeStructure(BaseModel):
    """A type's write-time shape — L1 only (lean-l0-ontology D1)."""

    # Effective file shape ("leaf" | "container"), so an agent learns which types are
    # per-node folders.
    shape: str = "container"
    # The kinds that may live under this one (named by their own ``parents``).
    composition: list[str] = []


class InlineCount(BaseModel):
    # How many inline items one field of a kind holds, across the vault.
    field: str
    kind: str
    count: int


class TypeLine(Lean, BaseModel):
    """One routing line per registered kind — the intro menu.

    L0 answers the question a cold agent has at connect time — *which kind do I reach
    for* — with its name, its ``when_to_use`` trigger and its count. The write-time
    structure is L1-only (``detail=True``); one kind's fields are ``intro(kinds=[…])``.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("structure", "items")

    name: str
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # L1-only write-time structure, nested under ONE optional member.
    structure: TypeStructure | None = None
    # Entities of this kind in the vault (06-orientation §4.3): the menu and the
    # counts are one enumeration, so they cannot disagree.
    count: int = 0
    # The inline items this kind's entities carry (a person's rows of an inline kind): never a
    # row of their own. Left out when there are none.
    items: list[InlineCount] | None = None


class TypeCount(BaseModel):
    type: str
    count: int


class ModelBudgetSummary(BaseModel):
    """UTC-day model attempts, not an estimate of token usage or currency cost."""

    day: str
    jobs: int
    attempts: int
    exhausted: int


class StatsSection(BaseModel):
    """The graph's size, its waiting links, and markdown ``find`` cannot reach."""

    nodes_total: int = 0
    #: Items inside an entity (for example a person's employment rows) that ``find`` lists as rows of their
    #: own kind; not in ``nodes_total``, so the two totals reconcile (mcp-feedback r3 §3).
    inline_items: int | None = None
    broken_refs: int = 0
    unindexed_files: int = 0
    #: How many entities are private and restricted, left out of every other number here
    #: (entity-sensitivity); absent when there are none.
    sensitive: dict[str, int] | None = None
    model_budget: ModelBudgetSummary | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return drop_none(handler(self), ("sensitive", "inline_items", "model_budget"))


class AskLine(BaseModel):
    """One open ask: a question from the system waiting for the owner's answer (asks)."""

    id: str
    question: str
    about: list[str] = []
    asked_by: str | None = None


class AsksSection(BaseModel):
    """Pending-question count at overview; explicit asks view lists a bounded complete page.

    Answer with an update; the asker applies the answer and deletes the ask.
    """

    asks: list[AskLine] = []
    shown: int = 0
    total: int = 0

    @model_serializer(mode="wrap")
    def _drop_unlisted(self, handler: SerializerFunctionWrapHandler):
        """At L0 no ask is listed: `asks: []` and `shown: 0` say nothing, so only `total` is sent (ADR 0068)."""
        data = handler(self)
        if isinstance(data, dict) and not self.asks:
            data.pop("asks", None)
            data.pop("shown", None)
        return data


class ConstitutionSection(BaseModel):
    """The `global` rules `intro` sends (ingestion-constitution): the plugins' brief, then the vault's own (ADR 0056).

    The scoped rules are the write-time slice of `intro(kinds=[…])`; a2kay sends none of its own (ADR 0068).
    """

    #: The installed plugins' rules (the kernel's brief), shipped with a2kay and always current.
    plugin_rules: str | None = None
    #: The vault's own rules (``.a2kay/constitution.md``), the owner's, read last.
    vault_rules: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return drop_none(handler(self), ("plugin_rules", "vault_rules"))


class ProfileBacklink(BaseModel):
    """An entity that links to the profile kernel — identity projection (ADR 0037)."""

    type: str
    id: str
    title: str | None = None


class ProfileStaleness(BaseModel):
    """Whether activity has outrun the hand-edited kernel."""

    entities_touched_since_kernel: int = 0
    kernel_is_stale: bool = False


class ProfileSuggestResult(BaseModel):
    """The non-mutating proposal packet returned by `meta.suggest_profile` (ADR 0037).

    Deterministic assembly: the current kernel body (full, untruncated) plus the
    identity signals an agent needs to draft a kernel edit. The agent drafts the
    prose, shows the user, and applies it with an `update`; this verb mutates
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


class DiscoveryCall(BaseModel):
    """An exact supported next call, rendered from one typed machine contract."""

    tool: Literal["intro"] = "intro"
    args: dict[str, str | list[str]]


class CatalogCard(Lean, BaseModel):
    """One navigation choice, never evidence of stored personal data."""

    _OMIT: ClassVar[tuple[str, ...]] = ("applies_to",)
    name: str
    category: Literal["plugin", "group", "kind", "aspect"]
    about: str
    applies_to: list[str] | None = None
    next: DiscoveryCall

    @property
    def key(self) -> str:
        return f"{self.name}:{self.category}"


class CatalogPage(Lean, BaseModel):
    """A bounded branch with a revision-bound continuation."""

    _OMIT: ClassVar[tuple[str, ...]] = ("plugin", "group", "guidance", "next", "next_cursor")
    revision: str
    plugin: str | None = None
    group: str | None = None
    guidance: str | None = None
    items: list[CatalogCard]
    total: int
    next_cursor: str | None = None
    next: DiscoveryCall | None = None


class IntroResult(Lean, BaseModel):
    """A bounded catalog page, one explicit view, or kind contracts (ADR 0068).

    In a batch, each kind's shared-field indexes refer to this result's field definitions.
    A continuation is an exact typed call; it never implicitly expands unrelated views.
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "copilot",
        "user",
        "groups",
        "find_first",
        "constitution",
        "next",
        "skills",
        "ontology",
        "stats",
        "asks",
        "kinds",
        "build",
        "catalog",
        "shared_fields",
        "shared_queries",
        "revision",
        "next_call",
        "purpose",
        "plugin_guidance",
        "global_rules",
        "complete",
        "health",
    )

    catalog: CatalogPage | None = None
    #: Set only while the knowledge base is locked by a merge conflict: why, which files, and the way out (a2kay-ba8o.39).
    health: str | None = None
    purpose: Literal["read", "write", "both"] | None = None
    plugin_guidance: list[str] | None = None
    global_rules: str | None = None
    complete: bool | None = None
    shared_fields: list[KindField] | None = None
    #: Shared query definitions, referenced by cards' shared_filters/shared_relationships indexes.
    shared_queries: list[KindFilter] | None = None
    revision: str | None = None
    next_call: DiscoveryCall | None = None
    copilot: CopilotSection | None = None
    #: The code this server runs (``version+count.gsha``): a tool list older than the repo shows here (a2kay-p0h0.1).
    build: str | None = None
    user: UserSection | None = None
    #: The kinds by group, names only: choosing one is ``intro(kinds=[…])``'s to explain.
    groups: list[GroupLine] | None = None
    #: How to reach the parent a write files under: ``find`` it, never guess its ref.
    find_first: str | None = None
    constitution: ConstitutionSection | None = None
    #: What to do before a first create.
    next: str | None = None
    skills: SkillsSection | None = None
    ontology: list[TypeLine] | None = None
    stats: StatsSection | None = None
    asks: AsksSection | None = None
    #: Several kinds' structures, in the order ``intro(kinds=[…])`` named them.
    kinds: list[KindStructure] = Field(default_factory=list, exclude_if=lambda value: not value)
