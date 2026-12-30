from __future__ import annotations

from datetime import datetime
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
    guide: str | None = None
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

    shape: str = "container"
    composition: list[str] = []


class InlineCount(BaseModel):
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
    when_to_use: str = ""
    structure: TypeStructure | None = None
    count: int = 0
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


class JobWarning(BaseModel):
    subject: str
    code: str
    since: datetime
    reason: str
    fix: str
    message: str

    @property
    def identity(self) -> tuple[str, str, datetime]:
        return self.subject, self.code, self.since


class StatsSection(BaseModel):
    """The graph's size, its waiting links, and markdown ``find`` cannot reach."""

    nodes_total: int = 0
    inline_items: int | None = None
    broken_refs: int = 0
    unindexed_files: int = 0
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
        data = handler(self)
        if isinstance(data, dict) and not self.asks:
            data.pop("asks", None)
            data.pop("shown", None)
        return data


class ConstitutionSection(BaseModel):
    """The `global` rules `intro` sends (ingestion-constitution): the plugins' brief, then the vault's own (ADR 0056).

    The scoped rules are the write-time slice of `intro(kinds=[…])`; a2kay sends none of its own (ADR 0068).
    """

    plugin_rules: str | None = None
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
        "warnings",
    )

    catalog: CatalogPage | None = None
    health: str | None = None
    warnings: list[JobWarning] = Field(default_factory=list, exclude_if=lambda value: not value)
    purpose: Literal["read", "write", "both"] | None = None
    plugin_guidance: list[str] | None = None
    global_rules: str | None = None
    complete: bool | None = None
    shared_fields: list[KindField] | None = None
    shared_queries: list[KindFilter] | None = None
    revision: str | None = None
    next_call: DiscoveryCall | None = None
    copilot: CopilotSection | None = None
    build: str | None = None
    user: UserSection | None = None
    groups: list[GroupLine] | None = None
    find_first: str | None = None
    constitution: ConstitutionSection | None = None
    next: str | None = None
    skills: SkillsSection | None = None
    ontology: list[TypeLine] | None = None
    stats: StatsSection | None = None
    asks: AsksSection | None = None
    kinds: list[KindStructure] = Field(default_factory=list, exclude_if=lambda value: not value)
