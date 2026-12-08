"""What validation returns: results, broken refs, the vault report, and the two protocols the service reads through."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.schema import Aspect, CheckName, EntityType, Severity
    from a2kay.services.findings import Finding


@dataclass(frozen=True)
class ValidationResult:
    severity: Severity | None  # None means "ok"
    warnings: tuple[Finding, ...] = ()
    errors: tuple[Finding, ...] = ()

    @property
    def is_ok(self) -> bool:
        return self.severity is None

    @property
    def is_block(self) -> bool:
        return self.severity == "block"


BrokenRefReason = str  # "not_found" | "scope_denied" | "wrong_type"


@dataclass(frozen=True)
class BrokenRef:
    source_uri: str
    link_text: str
    position: int
    reason: BrokenRefReason
    suggested_targets: tuple[str, ...] = ()


class RefResolver(Protocol):
    """Implemented by GraphStore in Group 4.

    ``resolve(link_text, source_type)`` returns ``(uri, candidates)``:
    - ``uri``: exact-id match's URI if unambiguous, else ``None``.
    - ``candidates``: list of (uri, score) for ambiguous / fuzzy matches.
    """

    def resolve(
        self, link_text: str, source_type: str, *, kinds: Collection[str] | None = None, scope: str | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]: ...


@dataclass
class VaultReport:
    by_entity: dict[str, list[Finding]] = field(default_factory=dict)
    broken_refs: list[BrokenRef] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class SchemaFinding:
    """A structural problem with a *schema* (not an entity), surfaced by the
    ontology consistency checks (ADR 0027 D-5/D-6). ``check`` is one of
    ``"composition_unknown_type"`` | ``"pattern_cardinality_mismatch"``.
    """

    type_: str
    check: CheckName
    reason: str


class SchemaSource(Protocol):
    """Where the kinds come from: the ontology store, read live."""

    @property
    def schemas(self) -> dict[str, EntityType]: ...

    @property
    def aspects(self) -> dict[str, Aspect]: ...

    def installed_plugins(self) -> frozenset[str]: ...
