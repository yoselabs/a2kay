"""The write verbs' returns: ``create``, ``update``, ``delete``, ``attachment``, and the inputs they take."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict

from a2kay.wire.models.find import RefTitle
from a2kay.wire.models.lean import Lean, Sensitivity
from a2kay.wire.models.read import LinkRead
from a2kay.wire.models.search import SearchMatch

# Alias so ``AttachmentResult.bytes`` (a field named ``bytes``, which shadows the
# builtin once it has a default) keeps a resolvable type annotation.
_Bytes = bytes


class UnresolvedMention(BaseModel):
    """A body ``[[…]]`` of the written entity that binds to nothing, or to several."""

    text: str
    candidates: list[LinkRead] = []


class WriteResult(Lean, BaseModel):
    """What ``update`` returns. ``changed`` is part of the contract, not a convenience.

    An agent re-sending content it already sent is ordinary, and without this flag it is
    indistinguishable from a real edit — the caller cannot tell whether its write did
    anything, so neither can anything it reports to. A returned handle that cannot say
    whether it changed something is incomplete (AGENTS.md §2).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "validate_only")

    ref: str
    version: str
    changed: bool = True
    #: True when the call sent ``validate_only``: every check ran, nothing was written (a2kay-sdz9).
    validate_only: bool | None = None
    warnings: list[str] = []
    unresolved_mentions: list[UnresolvedMention] = []
    #: Each set the update's ``add``/``remove`` named, by dotted path, with its members after
    #: the write: a link as its ref, an inline item as its key, a string as itself.
    members: dict[str, list[str]] = {}
    #: The SHA-256 of the body as stored, when the write read it from a ``body_file``: what the
    #: agent checks to know the file landed whole without reading it back.
    body_sha256: str | None = None


class ActionReview(BaseModel):
    """One action-item decision."""

    model_config = ConfigDict(extra="forbid")

    line_key: str
    decision: Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]


class SplitPart(BaseModel):
    """One call of a recording being split (a2kay-ba8o.65). The first part is the original conversation, and needs
    no ``at``; each next one starts at ``at`` (``HH:MM:SS`` into the recording) and needs a ``title``. Its own links."""

    model_config = ConfigDict(extra="forbid")

    at: str | None = None
    title: str | None = None
    projects: list[str] | None = None
    people: list[str] | None = None
    companies: list[str] | None = None
    thread: str | None = None


class SplitResult(WriteResult):
    """The conversations a recording became, in order: the original first. ``changed`` is false for a repeat."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "validate_only")

    parts: list[str]


class ActionReviewResult(WriteResult):
    """The reviewed conversation and its existing or newly created task."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "task")

    decision: Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]
    task: RefTitle | None = None


class Candidate(Lean, BaseModel):
    """An entity a create of a ``novelty`` kind may repeat (ADR 0055): its ref and title, when it
    happened and who said it, how well its title matches, by which tier, and what the two share
    (the speaker field, ``about``, ``parent``). Advice for the agent; the server never merges."""

    _OMIT: ClassVar[tuple[str, ...]] = ("title", "date")

    ref: str
    title: str | None = None
    date: str | None = None
    attributed_to: list[str] = []
    score: float
    match: SearchMatch
    shares: list[str] = []


class Nearest(RefTitle):
    """The best of a create's weaker near matches: its ref and title, and ``score`` (0 to 1, how much its title
    says the same words) so the caller can judge how near it is."""

    score: float | None = None


class CreateResult(WriteResult):
    """What ``create`` returns: the new entity's ref (its id minted when none was given),
    its version, and the companions created beside it as refs. A create that repeats an
    existing entity, at any time, returns that entity with ``changed`` false, ``duplicate_of`` and a ``deduplicated:``
    warning. ``links``: the link fields it was written with and each one's targets, so an agent need not read it back
    to see its ``about`` landed. ``candidates``:
    for a kind that declares ``novelty``, the entities it most likely repeats (the same speaker, a title
    overlapping at least 0.6), at most five, best first. With none that close, ``near_matches`` counts the weaker
    ones and ``nearest`` is the best of them (ref and title). All three are absent when there is nothing, or when the create
    sent ``candidates=false``."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "candidates", "duplicate_of", "nearest", "near_matches", "ref_as", "validate_only")

    #: Set when an identical entity already existed (ADR 0090): its ref, which is also ``ref``; nothing was written.
    duplicate_of: str | None = None
    #: In a batch, the ``ref_as`` name the item was given (``$name`` in the others), so a caller maps names to refs by name,
    #: not by position: the batch writes dependencies first, and its ids need not follow the items' order.
    ref_as: str | None = None
    emitted: list[str] = []
    #: The links the entity was written with, by link field: each target's ref, or the text of one still waiting.
    links: dict[str, list[str]] = {}
    candidates: list[Candidate] | None = None
    nearest: Nearest | None = None
    near_matches: int | None = None


class ItemRefusal(Lean, BaseModel):
    """One batch item that was not written: the refusal a single ``create`` of it would have
    returned, without its ``details``. ``dependency_failed`` names the ``$name`` it needed."""

    _OMIT: ClassVar[tuple[str, ...]] = ("hint", "details", "ref_as")

    code: str
    message: str
    hint: str | None = None
    #: In a batch, the ``ref_as`` name of the item that was refused.
    ref_as: str | None = None
    #: What the single call's refusal carries (``current`` of a stale write, ``links`` of a blocked delete); an
    #: ``update`` or ``delete`` batch fills it, a ``create`` batch leaves it out (ADR 0061).
    details: dict[str, object] | None = None


class FeedbackResult(BaseModel):
    """Result of a ``feedback`` write — the persisted friction report (feedback-loop).

    ``id`` names the record; feedback is not a kind, so it is no ref."""

    id: str
    kind: str
    ts: str
    source_tool: str


class DeleteResult(BaseModel):
    """What ``delete`` returns; ``dangling_referrers`` are the children a forced delete left."""

    ref: str
    dangling_referrers: list[str] = []


class AttachmentResult(Lean, BaseModel):
    """One attachment of ``ref``: its bytes, or with ``format="link"`` only its handle.

    ``(ref, name)`` is the durable handle: it stays valid for a later ``attachment`` call
    even when the bytes are too large to cross the wire.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("bytes", "text", "lines", "line_count", "projection")
    # Bytes travel as base64 in JSON: an attachment is binary as often as it is text. Pydantic's "base64" is the
    # URL-safe alphabet (`-`, `_`), so a plain decoder drops those characters and returns a shorter, broken file.
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")

    ref: str
    name: str
    media_type: str | None = None
    size: int = 0
    # ``bytes`` shadows the builtin in the class namespace once it carries a
    # default, so annotate it through an alias to keep the type resolvable.
    bytes: _Bytes | None = None
    #: With ``format="text"``: the lines read, which lines they are (``"A-B"``), and how many
    #: the attachment has, so the next call asks for the line after ``B``.
    text: str | None = None
    lines: str | None = None
    line_count: int | None = None
    #: With ``format="text"`` on a binary: the projection file the text was read from.
    projection: str | None = None


class Attach(BaseModel):
    """A file to store; `role` is what it is (a conversation's `transcript`)."""

    model_config = ConfigDict(extra="forbid")

    local_file: str
    name: str | None = None
    media_type: str | None = None
    role: str = "supporting"


class BodyFile(BaseModel):
    # The body read from a local file (ADR 0058). No docstring on purpose: pydantic would send it
    # in create's and update's schemas both, and create's description says it once.

    model_config = ConfigDict(extra="forbid")

    local_file: str
    strip_front_matter: bool = False


class BodyEdit(BaseModel):
    # Replace `old_string` with `new_string` in the body: it must occur once, or set `replace_all`.
    # No docstring on purpose: update's description says it, and the schema would say it again.

    model_config = ConfigDict(extra="forbid")

    old_string: str
    new_string: str
    replace_all: bool = False


#: Said by every refusal of a malformed ``sensitive``: a bad value never saw the schema (a2kay-ba8o.3).
#: The levels are :data:`Sensitivity`; ``reason`` is shown to the owner when restricted asks.
SENSITIVE_SHAPE = '`sensitive` is {"level": "private" or "restricted", "reason": "why"}; reason is required'


class Sensitive(BaseModel):
    """Opt in; restricted asks the user."""

    model_config = ConfigDict(extra="forbid")

    level: Sensitivity
    #: Why: logged, and shown to the user when restricted asks them to approve.
    reason: str
