"""Vault trust: machine-local, content-hashed, invalidates on edit (vault-trust)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.jobs.trust import TrustStore, jobs_hash

if TYPE_CHECKING:
    from pathlib import Path


def _job(jobs_dir: Path, name: str, content: str) -> None:
    jobs_dir.mkdir(parents=True, exist_ok=True)
    (jobs_dir / name).write_text(content, encoding="utf-8")


def test_grant_then_trusted(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    _job(jobs, "a.py", "def run(ctx): ...\n")
    store = TrustStore(tmp_path / "config" / "trust.yml")
    assert store.is_trusted(vault, jobs) is False
    store.grant(vault, jobs)
    assert store.is_trusted(vault, jobs) is True


def test_trust_recorded_outside_vault(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    _job(jobs, "a.py", "def run(ctx): ...\n")
    trust_file = tmp_path / "config" / "trust.yml"
    TrustStore(trust_file).grant(vault, jobs)
    assert trust_file.exists()
    # nothing written into the vault
    assert not (vault / ".a2kay" / "trust.yml").exists()
    assert not any(p.name == "trust.yml" for p in vault.rglob("*"))


def test_editing_a_job_invalidates_trust(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    _job(jobs, "a.py", "def run(ctx): ...\n")
    store = TrustStore(tmp_path / "config" / "trust.yml")
    store.grant(vault, jobs)
    assert store.is_trusted(vault, jobs) is True
    _job(jobs, "a.py", "def run(ctx):\n    do_something_new()\n")  # edit
    assert store.is_trusted(vault, jobs) is False


def test_adding_a_job_invalidates_trust(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    _job(jobs, "a.py", "def run(ctx): ...\n")
    store = TrustStore(tmp_path / "config" / "trust.yml")
    store.grant(vault, jobs)
    _job(jobs, "b.py", "def run(ctx): ...\n")
    assert store.is_trusted(vault, jobs) is False


def test_revoke(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    _job(jobs, "a.py", "def run(ctx): ...\n")
    store = TrustStore(tmp_path / "config" / "trust.yml")
    store.grant(vault, jobs)
    assert store.revoke(vault) is True
    assert store.is_trusted(vault, jobs) is False


def test_hash_is_order_independent(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _job(jobs, "z.py", "z\n")
    _job(jobs, "a.py", "a\n")
    h1 = jobs_hash(jobs)
    # rewrite in different filesystem order — same content → same hash
    (jobs / "a.py").write_text("a\n", encoding="utf-8")
    assert jobs_hash(jobs) == h1
