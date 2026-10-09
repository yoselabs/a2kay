"""Vault trust — a2kay's policy over dir-trust: only job files count, and an unusable trust
file is trust_required. The mechanism's own tests live in the shelf."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import TrustRequiredError
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from pathlib import Path


def test_only_job_files_count(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    jobs = vault / ".a2kay" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "a.py").write_text("def run(ctx): ...\n", encoding="utf-8")
    store = TrustStore(tmp_path / "config" / "trust.yml")
    store.grant(vault, jobs)
    (jobs / "README.md").write_text("notes\n", encoding="utf-8")
    assert store.is_trusted(vault, jobs) is True
    (jobs / "b.py").write_text("def run(ctx): ...\n", encoding="utf-8")
    assert store.is_trusted(vault, jobs) is False


def test_an_unusable_trust_file_is_trust_required(tmp_path: Path) -> None:
    trust_file = tmp_path / "trust.yml"
    trust_file.write_text("vault: [unclosed\n", encoding="utf-8")
    with pytest.raises(TrustRequiredError) as caught:
        TrustStore(trust_file).is_trusted(tmp_path, tmp_path)
    assert str(trust_file) in (caught.value.hint or "")
