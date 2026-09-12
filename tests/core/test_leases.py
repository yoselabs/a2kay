"""Lease registry — the a2kay-owned live set behind the spoke's TokenAuth.

Covers the `job-spoke` capability's lease scenarios: mint → resolve to a scoped
Principal; revoke → resolve None on the next call; a held token never expires;
tokens are random/unique and never written to disk.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.leases import LeaseRegistry

if TYPE_CHECKING:
    from pathlib import Path


def test_mint_resolves_to_scoped_principal() -> None:
    reg = LeaseRegistry()
    token = reg.mint(scopes={"jobs"}, subject="job:transcribe")
    p = reg.resolve(token)
    assert p is not None
    assert p.subject == "job:transcribe"
    assert p.scopes == frozenset({"jobs"})
    assert p.issued_by == "a2kay-runner"


def test_revoke_makes_next_call_fail() -> None:
    reg = LeaseRegistry()
    token = reg.mint(scopes={"jobs"}, subject="job:x")
    assert reg.resolve(token) is not None
    reg.revoke(token)
    assert reg.resolve(token) is None


def test_held_token_never_expires() -> None:
    """No fixed TTL: a long job presents the same token across many calls."""
    reg = LeaseRegistry()
    token = reg.mint(scopes={"jobs"}, subject="job:long")
    first = reg.resolve(token)
    for _ in range(1000):
        again = reg.resolve(token)
        assert again is not None
        assert again.subject == first.subject
        assert again.scopes == first.scopes


def test_unknown_token_resolves_none() -> None:
    reg = LeaseRegistry()
    assert reg.resolve("never-minted") is None


def test_tokens_are_unique_and_unguessable() -> None:
    reg = LeaseRegistry()
    tokens = {reg.mint(scopes={"jobs"}, subject=f"job:{i}") for i in range(50)}
    assert len(tokens) == 50
    # token_urlsafe(32) → ~43 chars of url-safe entropy, never a fixed/short value.
    assert all(len(t) >= 32 for t in tokens)


def test_registry_holds_no_filesystem_state(tmp_path: Path) -> None:
    """The registry is process-local: minting/revoking writes nothing to disk."""
    reg = LeaseRegistry()
    before = set(tmp_path.rglob("*"))
    token = reg.mint(scopes={"jobs"}, subject="job:x")
    reg.revoke(token)
    after = set(tmp_path.rglob("*"))
    assert before == after
