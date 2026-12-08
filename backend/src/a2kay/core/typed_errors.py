"""The error catalogue: one typed error class per code (error-catalogue D3, D4).

a2effect requires every concrete ``AppError`` subclass to declare a class-level ``kind``
(``input | auth | policy | infra | bug``) and a snake_case ``code``. ``kind`` picks the
CLI exit code and HTTP status (ADR 0004); ``code`` is what an agent or a job branches
on, and the only machine-readable "what went wrong" on the wire — there is no
``details.reason``. ``details`` carries exactly the fields the catalogue lists for the
code. A raise site picks a class, never a string.

Convention for ``kind``:
- ``input``  — the caller supplied something malformed, missing or unknown.
- ``policy`` — a rule (cardinality, composition, a held lock, a precondition) said no.
- ``infra``  — IO / engine / external service failure.
- ``bug``    — invariant violation; should not reach the user under normal use.

``retryable`` is true only where the same call can succeed unchanged or after a re-read:
``version_conflict``, ``llm_failed``, ``git_failed``.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, ClassVar, cast

from a2effect import AppError, ErrorKind, codes

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.entity import Entity


class A2KayError(AppError, abstract=True):
    """Root of every a2kay-raised typed error; abstract, so it is never raised itself.

    ``kind`` is narrowed from the base's ``ClassVar[str]`` to a2effect's ``ErrorKind``
    literal. The base is deliberately open — ``a2effect.register_error_kind`` lets a
    consumer add one — but a2kay registers none, so for a2kay the open annotation only
    meant a ``kind`` with a typo in it type-checked here and failed at dispatch instead.
    """

    kind: ClassVar[ErrorKind]


# --- consumer codes: an agent can receive these from an entity verb -----------------


class NotFoundError(A2KayError):
    """A registered type but no such entity, or a parent / link target that must exist
    does not. ``details``: ``ref``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "not_found"
    http_status = 404


class UnknownTypeError(A2KayError):
    """A verb was given a ``type`` that is not registered. ``details``: ``type``,
    ``registered`` (sorted). Raised through the single ``require_type`` helper."""

    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_type"


class AmbiguousRefError(A2KayError):
    """A name resolves to several entities. ``details``: ``field`` (a link field) or
    ``argument`` (an addressing parameter), ``text``, ``candidates[{ref, title}]``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "ambiguous_ref"


class LinkTargetKindError(A2KayError):
    """Every blocking finding is ``link_target``: a link points at a kind its field does
    not accept. ``details``: ``field``, ``ref``, ``actual_kind``, ``accepted_kinds``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "link_target_kind"


class VersionConflictError(A2KayError):
    """A write's ``version`` is not the entity's current one.

    ``details``: ``expected``, ``actual`` and ``current`` — the entity as a read returns
    it, with its ``version``, but never its body: ``body_sha256`` stands for it. ``note``
    appears when ``expected`` was a ``~part`` token sent without its suffix. Retryable: the
    caller re-applies its change to ``current`` and retries with ``current.version`` (or
    passes ``force=True``).
    """

    kind: ClassVar[ErrorKind] = "policy"
    code = "version_conflict"
    http_status = 409
    retryable = True
    hint = (
        "re-read the body if needed, re-apply your change to details.current and retry with its version, "
        "or pass force=true; a ~part version goes whole, suffix included"
    )

    #: The entity as it is now, set by the store that refused the write. The verb puts it
    #: on the wire in ``details["current"]``, in the same shape a read returns.
    current: Entity | None = None


class IdExistsError(A2KayError):
    """A create named an id that is already taken. ``details``: ``ref``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "id_exists"


class ChildTypeNotPermittedError(A2KayError):
    """A child kind is not in the parent's composition. ``details``: ``parent_type``,
    ``child_type``, ``permitted``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "child_type_not_permitted"


class ReferencedRequiredError(A2KayError):
    """A delete of an entity that still contains children. ``details``: ``ref``,
    ``referrers``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "referenced_required"


class ValidationFailedError(A2KayError):
    """Validation of a write returned ``block``. ``details``: ``findings[{check, field,
    reason}]`` — every blocking finding."""

    kind: ClassVar[ErrorKind] = "input"
    code = "validation_failed"


class EntityUnreadableError(A2KayError):
    """The entity's file does not parse (fence, not a mapping, bad YAML, conflict
    markers). ``details``: ``ref``, ``cause`` (one line). The file is left as it is."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "entity_unreadable"
    hint = "fix the file by hand (an unclosed --- fence, merge markers, or frontmatter that is not a mapping), then retry"


class DoubleEscapedBodyError(A2KayError):
    """The body looks JSON-encoded twice."""

    kind: ClassVar[ErrorKind] = "input"
    code = "double_escaped_body"


class IdRequiredError(A2KayError):
    """A slug-named create with nothing to name the entity by. ``details``: ``type``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "id_required"


class ServerOwnedKeyError(A2KayError):
    """A write names a server-owned key as a field to set or unset. ``details``:
    ``keys``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "server_owned_key"


class AttachmentNameCollisionError(A2KayError):
    """An attachment name differs from an existing one only by case or Unicode
    normalization. ``details``: ``ref``, ``name``, ``existing``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "attachment_name_collision"


class AttachmentBinaryAsTextError(A2KayError):
    """A text-named attachment holds binary bytes. ``details``: ``ref``, ``name``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "attachment_binary_as_text"


class SecretFileNameError(A2KayError):
    """A write would put a file named like a secret file (``.env``, ``id_rsa``, ``*.pem``)
    into the vault (secret-names). ``details``: ``name``, ``pattern``, ``argument``. Nothing
    was written; rename the file and retry."""

    kind: ClassVar[ErrorKind] = "input"
    code = "secret_file_name"


class LfsMissingError(A2KayError):
    """git LFS is not available where the server commits, and the write would store a
    binary attachment (attachments-behind-a-blob-store D5). ``details``: ``ref``,
    ``name``. Nothing was written; install git-lfs and retry."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "lfs_missing"


class AttachmentTooLargeError(A2KayError):
    """Attachment bytes over a limit, on ingest or on the wire. ``details``: ``size``,
    ``limit``, ``boundary`` (``ingest``/``wire``), ``uri`` (on the wire)."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "attachment_too_large"


class NoAttachmentError(A2KayError):
    """The entity has no attachment to return. ``details``: ``ref``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "no_attachment"


class AmbiguousAttachmentError(A2KayError):
    """Several attachments and no name given. ``details``: ``ref``, ``names``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "ambiguous_attachment"


class InvalidFilterError(A2KayError):
    """A query filter the ontology rules out. ``details``: ``type``, ``findings[{check,
    field, reason, value?, allowed?}]``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "invalid_filter"


class BadOrderError(A2KayError):
    """A query ``order`` names no sortable field. ``details``: ``order``, ``allowed``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "bad_order"


class CursorMismatchError(A2KayError):
    """A cursor replayed against another query."""

    kind: ClassVar[ErrorKind] = "input"
    code = "cursor_mismatch"
    hint = "start again from the first page of this query"


class CursorExpiredError(A2KayError):
    """A cursor the server no longer holds (a restart, or too many pages since): the question is asked again."""

    kind: ClassVar[ErrorKind] = "input"
    code = "cursor_expired"
    hint = "ask the question again from the first page (omit `cursor`)"


class UnknownSectionError(A2KayError):
    """A read names a section id the body does not have. ``details``: ``section``,
    ``allowed`` (up to 20 ids)."""

    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_section"


class DuplicateValueError(A2KayError):
    """A ``unique`` field's value is held by another entity of the kind. ``details``:
    ``field``, ``existing`` (a ref)."""

    kind: ClassVar[ErrorKind] = "input"
    code = "duplicate_value"


class VaultLockedError(A2KayError):
    """A merge of the remote conflicted and waits for a person to resolve it in the
    vault folder (server-owned-history D34). ``details``: ``files``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "vault_locked"


class ReadOnlyError(A2KayError):
    """A write reached a server run read-only (``A2KAY_READ_ONLY=1``, ADR 0090). Never retryable here."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "read_only"


class PrivateWithheldError(A2KayError):
    """A call named a private entity without opting in (entity-sensitivity D8).
    ``details``: ``ref``. Never retryable as it stands: the caller opts in only if the
    user asked."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "private_withheld"
    hint = "private: retry with sensitive={level: private, reason} only if the user asked about it"


class RestrictedError(A2KayError):
    """A call named a restricted entity without the owner's approval (entity-sensitivity D8).
    ``details``: ``ref``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "restricted"
    hint = "restricted: only if the user asked, retry with sensitive={level: restricted, reason}; the user is asked to approve"


class ConsentDeclinedError(A2KayError):
    """The owner declined (or dismissed) the approval a restricted read asked for.
    ``details``: none."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_declined"
    hint = "the user said no; do not ask again for this"


class ConsentUnavailableError(A2KayError):
    """A restricted read needs the owner's approval and this client cannot ask for it
    (no MCP elicitation). ``details``: none."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_unavailable"
    hint = "this client cannot ask the user to approve; the owner can read it with the a2kay CLI"


class ConsentLimitError(A2KayError):
    """One call asked the owner to approve restricted content as many times as it may (three):
    the refs after those are refused unasked. ``details``: ``asked``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_limit"
    hint = "ask for fewer restricted entities per call, or read them in another call"


class ReplyTooLargeError(A2KayError):
    """A batch read reached its reply budget: the refs after it were not read. ``details``: ``read``
    (how many were read) and ``left`` (how many were not)."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "reply_too_large"
    hint = "read the refs left in another call, or ask for a `section` or an `outline`"


class SensitivityLowerError(A2KayError):
    """An agent's write would lower an entity's sensitivity: unmark it, mark it lower, or
    move it out of a more sensitive container (entity-sensitivity D11). ``details``:
    ``ref``, ``from``, ``to``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "sensitivity_lower"
    hint = "only the owner lowers a sensitivity mark, from the a2kay CLI"


class TrustRaiseError(A2KayError):
    """An agent's write would take the ``low`` trust mark off a record an importer filed.
    ``details``: ``ref``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "trust_raise"
    hint = "only the owner takes a low-trust mark off, from the a2kay CLI"


class InvalidArgumentError(A2KayError, ValueError):
    """A parameter's value is outside its valid set or malformed. ``details``:
    ``argument``, ``allowed`` (when there is a set), ``value`` (when it helps).

    Also a ``ValueError``: a type or id that cannot form a ``kay://`` address raises this
    from :mod:`a2kay.core.uri`, and a reader that skips unaddressable text catches it."""

    kind: ClassVar[ErrorKind] = "input"
    code = "invalid_argument"


class DependencyFailedError(A2KayError):
    """A batch item names, by ``$name``, an item that was refused or that names it back, so
    it was not tried. ``details``: ``item``, ``needs`` (the ``$names``)."""

    kind: ClassVar[ErrorKind] = "input"
    code = "dependency_failed"


class ConflictError(A2KayError):
    """A write would make two entities say one thing: a conversation filed over one of the same chat and span, or
    narrowing the span of one already filed (ADR 0065). ``details``: ``existing`` (a ref), the spans."""

    kind: ClassVar[ErrorKind] = "input"
    code = "conflict"


class UnknownArgumentError(A2KayError):
    """A call names an argument the tool does not have: the client's tool list is older than
    the server's (mcp-surface). ``details``: ``argument``, ``tool``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_argument"


class IndexBuildingError(A2KayError):
    """A text ``find`` met a search index not built yet (a2kay-6x01.32): it is refused at once rather than
    held for the build. ``details``: ``stage`` (``indexing``) and, once the build reports it, ``done`` and
    ``total`` (files). A structured ``find`` (kind, ``where``, ``parent``, ``backlinks_of``) answers meanwhile."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "index_building"
    retryable = True
    hint = "retry the text find in a few seconds; with no server running, `a2kay admin reindex` builds the index"


class InternalError(A2KayError):
    """A typed invariant break — a defect, never the caller's. The MCP boundary logs it
    with a trace id and puts that id in ``details.trace_id``."""

    kind: ClassVar[ErrorKind] = "bug"
    code = "internal_error"


# --- operator codes: CLI, ontology, job and serve verbs ------------------------------


class OntologyInvalidError(A2KayError):
    """A type definition fails its checks. ``details``: ``type``, ``check``,
    ``violations`` (when several)."""

    kind: ClassVar[ErrorKind] = "input"
    code = "ontology_invalid"


class JobInvalidError(A2KayError):
    """A job is unknown, its metadata or args are wrong, or its kinds are missing.
    ``details``: ``job``, ``check``, ``missing`` (for ``job_kinds_missing``)."""

    kind: ClassVar[ErrorKind] = "input"
    code = "job_invalid"


class JobFailedError(A2KayError):
    """A job failed, timed out or crashed. ``details``: ``job``, ``run_id``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "job_failed"


class TrustRequiredError(A2KayError):
    """A job was asked to run from a vault that is not trusted here. ``details``:
    ``vault``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "trust_required"


class NoProviderError(A2KayError):
    """A job needs an LLM but no provider is configured."""

    kind: ClassVar[ErrorKind] = "input"
    code = "no_provider"


class JobConfigError(A2KayError):
    """A job's configuration is missing, invalid, or its secrets file is open to others; the message names the fields or the file."""

    kind: ClassVar[ErrorKind] = "input"
    code = "job_config_invalid"


class ModelBudgetExceededError(A2KayError):
    """The job has no model attempts left today. ``details``: ``job``, ``day``, ``limit``, ``used``."""

    kind: ClassVar[ErrorKind] = "policy"
    code = "model_budget_exhausted"


class LLMError(A2KayError):
    """The LLM provider failed (auth/credit exhaustion, bad output). ``details``:
    ``provider``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "llm_failed"
    retryable = True


class ConversionFailedError(A2KayError):
    """A document conversion failed. ``details``: ``name``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "conversion_failed"


class SearchAssetMissingError(A2KayError):
    """A bundled search asset (the embedding model, or the sqlite-vec extension this
    Python's ``sqlite3`` must be able to load) could not be loaded offline. We fail loud rather than attempt a network fetch. ``details``:
    ``asset``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "search_asset_missing"


class GitError(A2KayError):
    """A git command failed. ``details``: ``command``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "git_failed"
    retryable = True


class OwnerConflictError(A2KayError):
    """Another live process already owns this vault's writable derived state.

    The owner holds an exclusive ``flock`` on the instance's ``owner.lock`` for its
    lifetime (``core.owner_lock``), so a second a2kay process asking to own the vault is
    refused. This carries the "one at a time" guidance so the serve entrypoint refuses
    cleanly instead of leaking an opaque ``-32000``. ``details``: ``vault``, and ``pid``
    of the holder when it wrote one."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "owner_conflict"


class DerivedStoreDamagedError(A2KayError):
    """A derived store is damaged, found while serving: the graph or search SQLite file is
    corrupt or not a database (never busy or locked).
    The vault write itself is safe; the store is marked and the next start rebuilds it
    from the vault. ``details``: ``store``."""

    kind: ClassVar[ErrorKind] = "infra"
    code = "index_drift"


class NotAVaultError(A2KayError):
    """The folder a command was pointed at is not a knowledge base: it has no
    ``.a2kay/plugin.yml``. Only `a2kay init` makes one (init-only-vaults D1, D2).
    ``details``: ``vault``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "not_a_vault"


class VaultFormatError(A2KayError):
    """The vault's recorded format is not the one this a2kay reads (ADR 0051): newer (update a2kay and
    restart) or older or unrecorded (run `a2kay migrate`). ``details``: ``vault``, ``vault_format``, ``code_format``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "vault_format"


class StorageModeError(VaultFormatError):
    """The vault's storage mode (``.a2kay/config.yml`` ``storage``, ADR 0046 section 5) contradicts where it lives:
    a git vault inside a synced folder, git history inside a synced-folder vault, or a folder under another service
    than the one the vault names. A vault format problem for every surface that already reports one (the CLI,
    ``a2kay status``, the menu bar). ``details``: ``vault``, ``storage``, ``service``."""

    kind: ClassVar[ErrorKind] = "input"
    code = "storage_mode"


def ambiguous_ref(
    text: str, candidates: Sequence[Mapping[str, object]], *, field: str | None = None, argument: str | None = None
) -> AmbiguousRefError:
    """The one ``ambiguous_ref`` refusal: link fields name ``field``, addressing
    parameters name ``argument``; ``candidates`` are ``{ref, title}``."""
    where = field if field is not None else argument
    msg = (
        f"ambiguous_ref: {where} {text!r} names {len(candidates)} entities — write the one you mean as its type/id, as listed in candidates"
    )
    details: dict[str, object] = {"field": field} if field is not None else {"argument": argument}
    return AmbiguousRefError(msg, details={**details, "text": text, "candidates": candidates})


def error_for(envelope: dict[str, object]) -> A2KayError | None:
    """The typed error an envelope v2 stands for, as the verb raised it in-process: looked up
    by ``code`` in the catalogue, with the same message, hint, retryable flag and details
    (self-correcting-errors). ``None`` for a code a2kay does not raise."""
    cls = _catalogue().get(str(envelope.get("code") or ""))
    if cls is None:
        return None
    message = str(envelope.get("message") or cls.code)
    hint, details = envelope.get("hint"), envelope.get("details")
    return cls(
        message,
        hint=hint if isinstance(hint, str) else None,
        retryable=bool(envelope.get("retryable")),
        details=dict(cast("dict[str, object]", details)) if isinstance(details, dict) and details else {},
    )


@functools.cache
def _catalogue() -> dict[str, type[A2KayError]]:
    """Every code a2kay raises, built once after every error class above is defined."""
    return cast("dict[str, type[A2KayError]]", codes(A2KayError))
