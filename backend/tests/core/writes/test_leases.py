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
