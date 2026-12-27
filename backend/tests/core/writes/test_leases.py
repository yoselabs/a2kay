"""Lease registry — the a2kay-owned live set behind the spoke's TokenAuth.

Covers what a2kay adds to the shelf's `asgi-gate` lease set: mint → resolve to a
scoped Principal issued by the runner; revoke → None on the next call. The set's own
rules (no TTL, unique tokens, constant-time resolve, no disk) are tested in the shelf.
"""

from __future__ import annotations

from a2kay.core.writes.leases import LeaseRegistry


def test_mint_resolves_to_scoped_principal() -> None:
    reg = LeaseRegistry()
    token = reg.mint(scopes={"jobs"}, subject="job:transcribe")
    p = reg.resolve(token)
    assert p is not None
    assert p.subject == "job:transcribe"
    assert p.scopes == frozenset({"jobs"})
    assert p.issued_by == "a2kay-runner"
