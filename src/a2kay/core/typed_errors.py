"""Typed errors for a2kay, layered on top of the a2effect substrate.

a2effect requires every ``AppError`` subclass to declare a class-level
``kind`` literal (one of ``input | auth | policy | infra | bug``). The
dispatcher uses ``kind`` to map errors to MCP/CLI exit codes per ADR 0004.

Convention:
- ``input``  — user supplied something malformed or missing (validation, URI).
- ``policy`` — a rule (cardinality, scope, retention) said no.
- ``infra``  — IO / engine / external service failure.
- ``bug``    — invariant violation; should not reach the user under normal use.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from a2effect import AppError, ErrorKind

if TYPE_CHECKING:
    from a2kay.core.entity import Entity


class A2KayError(AppError):
    """Root of every a2kay-raised typed error.

    ``kind`` is narrowed from the base's ``ClassVar[str]`` to a2effect's ``ErrorKind``
    literal. The base is deliberately open — ``a2effect.register_error_kind`` lets a
    consumer add one — but a2kay registers none, so for a2kay the open annotation only
    meant a ``kind`` with a typo in it type-checked here and failed at dispatch instead.
    """

    kind: ClassVar[ErrorKind] = "bug"


class NotFoundError(A2KayError):
    """Entity, type, or attachment was not found."""

    kind: ClassVar[ErrorKind] = "input"


class ValidationError(A2KayError):
    """validate_entity returned severity=block."""

    kind: ClassVar[ErrorKind] = "input"


class CardinalityError(A2KayError):
    """A cardinality rule (per_instance / per_parent) was violated."""

    kind: ClassVar[ErrorKind] = "policy"


class FilePatternCollisionError(A2KayError):
    """Two types resolved to the same file_pattern."""

    kind: ClassVar[ErrorKind] = "policy"


class NoAttachmentError(A2KayError):
    """Stub entity has no `attachment` field — download impossible."""

    kind: ClassVar[ErrorKind] = "input"


class ConversionFailedError(A2KayError):
    """ConversionEngine returned fidelity=failed and caller asked to fail hard."""

    kind: ClassVar[ErrorKind] = "infra"


class UnknownTypeError(A2KayError):
    """A verb was given a `type` that is not registered in the ontology.

    Self-correcting (surface-hardening F4): `details` carry `reason="unknown_type"`,
    the offending `type`, and the sorted `registered` type set, so an agent corrects
    from the error alone. Raised through the single `require_type` helper. Distinct
    from `NotFoundError` (a registered type but no such entity id)."""

    kind: ClassVar[ErrorKind] = "input"


class AttachmentTooLargeError(A2KayError):
    """An attachment exceeds the 1 MiB wire ceiling (surface-hardening F1).

    A rule (the wire ceiling) said no, so effect category `policy`. `details` carry
    `reason="attachment_too_large_for_wire"`, the `size`, the `limit`, the attachment
    `uri`, and a `hint` pointing at `format="link"` + out-of-band retrieval. Both
    `download(format="bytes")` and `fetch_resource` route bytes through the single
    choke point that raises this — no over-ceiling binary ever crosses the wire."""

    kind: ClassVar[ErrorKind] = "policy"


class VersionConflictError(A2KayError):
    """A write's ``version`` is not the entity's current one.

    ``details`` carry the expected and actual versions and, on ``update``, the
    current entity, so the caller can redo its edit. Retryable: the caller may re-read
    and reissue with the fresh version (or ``force=True``).
    """

    kind: ClassVar[ErrorKind] = "policy"

    #: The entity as it is now, set by the store that refused the write. The verb puts it
    #: on the wire in ``details["current"]``, in the same shape a read returns.
    current: Entity | None = None


class TrustRequiredError(A2KayError):
    """A job was asked to run from a vault that is not trusted on this machine."""

    kind: ClassVar[ErrorKind] = "policy"


class JobError(A2KayError):
    """A job failed to run, timed out, or its file/metadata is invalid."""

    kind: ClassVar[ErrorKind] = "infra"


class LLMError(A2KayError):
    """An LLM provider failed (auth/credit exhaustion, bad output, or missing)."""

    kind: ClassVar[ErrorKind] = "infra"


class GitError(A2KayError):
    """A git operation failed: binary missing, not a repository, not configured,
    or a nonzero git exit (the message carries git's trimmed stderr)."""

    kind: ClassVar[ErrorKind] = "infra"


class NoProviderError(A2KayError):
    """A job needs an LLM but no provider is configured."""

    kind: ClassVar[ErrorKind] = "input"


class SearchAssetMissingError(A2KayError):
    """A bundled search asset (embedding model or DuckDB fts extension) could
    not be loaded offline. We fail loud rather than attempt a network fetch."""

    kind: ClassVar[ErrorKind] = "infra"


class NotAVaultError(A2KayError):
    """The folder a command was pointed at is not a knowledge base: it has no
    ``.a2kay/pack.yml``. Only `a2kay init` makes one (init-only-vaults D1, D2)."""

    kind: ClassVar[ErrorKind] = "input"


class ReadVerbWroteError(A2KayError):
    """A verb marked read tried to write to the vault (init-only-vaults D4). A defect in
    that verb, never the caller's: nothing was written."""

    kind: ClassVar[ErrorKind] = "bug"


class VaultLockedError(A2KayError):
    """The knowledge base is locked: a merge of the remote conflicted and is waiting for a
    person to resolve it in the vault folder (server-owned-history D34). ``details`` carry
    ``reason="merge_conflict"`` and the conflicted ``files``."""

    kind: ClassVar[ErrorKind] = "policy"


class LfsMissingError(A2KayError):
    """git LFS is not available where the server commits, and the write would store a
    binary attachment: committed without LFS its bytes would enter git as ordinary content
    (attachments-behind-a-blob-store D5). ``details`` carry ``reason="lfs_missing"``.
    Nothing was written; install git-lfs and retry."""

    kind: ClassVar[ErrorKind] = "policy"


class DerivedStoreDamagedError(A2KayError):
    """A derived store's indexes lost rows its table holds (duckdb/duckdb#26106), found
    while serving. The vault write itself is safe; the store is marked and the next start
    rebuilds it from the vault. ``details`` carry ``reason="index_drift"`` and ``store``."""

    kind: ClassVar[ErrorKind] = "infra"


class OwnerConflictError(A2KayError):
    """Another live process already owns this vault's writable derived state.

    Each DuckDB sidecar is opened read-write, and DuckDB takes a process-exclusive
    OS lock on the file (one writer XOR many readers). A second a2kay process on the
    same vault therefore cannot open the stores. Until multi-session (local-owner)
    serving lands, only one session per vault is supported — this error carries the
    "one at a time" guidance so the serve entrypoint can refuse cleanly instead of
    leaking an opaque `-32000`. ``details`` carry ``reason="owner_conflict"`` and the
    ``vault`` path. Distinct from a generic infra failure by that reason tag; the
    original DuckDB error is chained as the cause."""

    kind: ClassVar[ErrorKind] = "infra"
