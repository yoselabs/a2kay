"""The `dropped_file` quarantine kind (attachment-inbox, design D7).

An adopted drop-directory file lands as a `dropped_file` with `status: unlinked` —
a holding pen, never an evidence kind and never auto-linked to a real entity. It
carries no `projection` block on purpose: an adopted file is not yet *known* to be
a projecting artifact, and the user's triage is what decides that.

Note the field is a plain `status`. There is no `k_status` anywhere in this
ontology; the proposal's name for it was wrong.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _ontology(tmp_path: Path, *, pack: str) -> OntologyStore:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack=pack)
    store = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    store.load()
    return store


def test_dropped_file_kind_is_registered_by_the_kernel_pack(tmp_path: Path) -> None:
    schema = _ontology(tmp_path, pack="kernel").schemas["dropped_file"]
    assert schema.shape == "leaf", "leaf, so the adopted bytes land in a sibling {stem}.attachments/"
    assert schema.projection is None, "a quarantined file is not yet known to be projecting"


def test_dropped_file_declares_the_quarantine_fields(tmp_path: Path) -> None:
    schema = _ontology(tmp_path, pack="kernel").schemas["dropped_file"]
    fields = {f.name: f for f in schema.fields}
    for name in ("title", "status", "sha256", "origin_path", "adopted_at"):
        assert name in fields, f"missing {name}"
    assert tuple(fields["status"].enum or ()) == ("unlinked", "linked")
    assert fields["adopted_at"].type == "datetime"
    # No field is required: the sweep supplies what it knows and nothing more.
    assert not [f.name for f in schema.fields if f.required]


def test_the_k_pack_inherits_the_kind(tmp_path: Path) -> None:
    """`k` extends `kernel`, so kernel placement covers both packs."""
    assert "dropped_file" in _ontology(tmp_path, pack="k").schemas
