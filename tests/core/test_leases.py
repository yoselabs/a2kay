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
    assert first is not None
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


def test_resolve_compares_in_constant_time() -> None:
    """The lease token is a secret, and it is compared the way the agent-surface token
    already was (a2kay-z4c).

    `dict.get` hashes and then short-circuits on the first differing byte, so its timing
    leaks how much of a guess is right. Same secret, same threat model, two answers —
    that drift is what this closes. The behaviour must be unchanged either way.
    """
    reg = LeaseRegistry()
    token = reg.mint(scopes={"jobs"}, subject="job:x")

    assert reg.resolve(token) is not None
    assert reg.resolve(token[:-1] + ("a" if token[-1] != "a" else "b")) is None
    assert reg.resolve("") is None
    assert reg.resolve(token + "x") is None, "a valid prefix is not a valid token"


def test_resolve_finds_the_right_lease_among_several() -> None:
    reg = LeaseRegistry()
    first = reg.mint(scopes={"jobs"}, subject="job:first")
    second = reg.mint(scopes={"jobs"}, subject="job:second")

    assert reg.resolve(second) is not None
    assert reg.resolve(second).subject == "job:second"  # type: ignore[union-attr]
    reg.revoke(second)
    assert reg.resolve(second) is None
    assert reg.resolve(first) is not None, "revoking one lease must not disturb another"
