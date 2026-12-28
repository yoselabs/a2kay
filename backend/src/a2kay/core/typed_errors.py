from __future__ import annotations

import functools
from typing import TYPE_CHECKING, ClassVar, cast

from a2effect import ErrorKind, codes

from a2kay.core import error_root
from a2kay.core.error_root import A2KayError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.entity import Entity


InvalidArgumentError = error_root.InvalidArgumentError


class NotFoundError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "not_found"
    http_status = 404


class UnknownTypeError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_type"


class AmbiguousRefError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "ambiguous_ref"


class LinkTargetKindError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "link_target_kind"


class VersionConflictError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "version_conflict"
    http_status = 409
    retryable = True
    hint = (
        "re-read the body if needed, re-apply your change to details.current and retry with its version, "
        "or pass force=true; a ~part version goes whole, suffix included"
    )

    current: Entity | None = None


class IdExistsError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "id_exists"


class ChildTypeNotPermittedError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "child_type_not_permitted"


class ReferencedRequiredError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "referenced_required"


class ValidationFailedError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "validation_failed"


class EntityUnreadableError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "entity_unreadable"
    hint = "fix the file by hand (an unclosed --- fence, merge markers, or frontmatter that is not a mapping), then retry"


class DoubleEscapedBodyError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "double_escaped_body"


class IdRequiredError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "id_required"


class ServerOwnedKeyError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "server_owned_key"


class AttachmentNameCollisionError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "attachment_name_collision"


class AttachmentBinaryAsTextError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "attachment_binary_as_text"


class SecretFileNameError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "secret_file_name"


class LfsMissingError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "lfs_missing"


class AttachmentTooLargeError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "attachment_too_large"


class NoAttachmentError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "no_attachment"


class AmbiguousAttachmentError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "ambiguous_attachment"


class InvalidFilterError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "invalid_filter"


class BadOrderError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "bad_order"


class CursorMismatchError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "cursor_mismatch"
    hint = "start again from the first page of this query"


class CursorExpiredError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "cursor_expired"
    hint = "ask the question again from the first page (omit `cursor`)"


class UnknownSectionError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_section"


class DuplicateValueError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "duplicate_value"


class VaultLockedError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "vault_locked"


class ReadOnlyError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "read_only"


class PrivateWithheldError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "private_withheld"
    hint = "private: retry with sensitive={level: private, reason} only if the user asked about it"


class RestrictedError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "restricted"
    hint = "restricted: only if the user asked, retry with sensitive={level: restricted, reason}; the user is asked to approve"


class ConsentDeclinedError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_declined"
    hint = "the user said no; do not ask again for this"


class ConsentUnavailableError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_unavailable"
    hint = "this client cannot ask the user to approve; the owner can read it with the a2kay CLI"


class ConsentLimitError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "consent_limit"
    hint = "ask for fewer restricted entities per call, or read them in another call"


class ReplyTooLargeError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "reply_too_large"
    hint = "read the refs left in another call, or ask for a `section` or an `outline`"


class SensitivityLowerError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "sensitivity_lower"
    hint = "only the owner lowers a sensitivity mark, from the a2kay CLI"


class TrustRaiseError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "trust_raise"
    hint = "only the owner takes a low-trust mark off, from the a2kay CLI"


class DependencyFailedError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "dependency_failed"


class ConflictError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "conflict"


class UnknownArgumentError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "unknown_argument"


class IndexBuildingError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "index_building"
    retryable = True
    hint = "retry the text find in a few seconds; with no server running, `a2kay admin reindex` builds the index"


class InternalError(A2KayError):
    kind: ClassVar[ErrorKind] = "bug"
    code = "internal_error"


class OntologyInvalidError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "ontology_invalid"


class JobInvalidError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "job_invalid"


class JobFailedError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "job_failed"


class TrustRequiredError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "trust_required"


class NoProviderError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "no_provider"


class JobConfigError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "job_config_invalid"


class ModelBudgetExceededError(A2KayError):
    kind: ClassVar[ErrorKind] = "policy"
    code = "model_budget_exhausted"


class LLMError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "llm_failed"
    retryable = True


class ConversionFailedError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "conversion_failed"


class SearchAssetMissingError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "search_asset_missing"


class GitError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "git_failed"
    retryable = True


class OwnerConflictError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "owner_conflict"


class DerivedStoreDamagedError(A2KayError):
    kind: ClassVar[ErrorKind] = "infra"
    code = "index_drift"


class NotAVaultError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "not_a_vault"


class VaultFormatError(A2KayError):
    kind: ClassVar[ErrorKind] = "input"
    code = "vault_format"


class StorageModeError(VaultFormatError):
    kind: ClassVar[ErrorKind] = "input"
    code = "storage_mode"


def ambiguous_ref(
    text: str, candidates: Sequence[Mapping[str, object]], *, field: str | None = None, argument: str | None = None
) -> AmbiguousRefError:
    where = field if field is not None else argument
    msg = (
        f"ambiguous_ref: {where} {text!r} names {len(candidates)} entities — write the one you mean as its type/id, as listed in candidates"
    )
    details: dict[str, object] = {"field": field} if field is not None else {"argument": argument}
    return AmbiguousRefError(msg, details={**details, "text": text, "candidates": candidates})


def error_for(envelope: dict[str, object]) -> A2KayError | None:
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
    return cast("dict[str, type[A2KayError]]", codes(A2KayError))
