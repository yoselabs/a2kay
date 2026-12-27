"""A job's configuration: per-job TOML plus a private secrets file, validated lazily (ADR 0035, epic a2kay-7mxq)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from a2kay.core.typed_errors import JobConfigError
from a2kay.jobsdk.config import job_config_path, load_job_config, secrets_path

if TYPE_CHECKING:
    from pathlib import Path


class ArchiveConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARCHIVE_JOB_TEST_")

    bucket: str
    endpoint: str = "https://s3.example.invalid"
    secret_key: SecretStr = SecretStr("")


def _write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def test_the_files_sit_beside_each_other_under_the_config_home(tmp_path: Path) -> None:
    assert job_config_path(tmp_path, "archive") == tmp_path / "a2kay" / "jobs" / "archive.toml"
    assert secrets_path(tmp_path, "archive") == tmp_path / "a2kay" / "jobs" / "archive.secrets.toml"


def test_values_come_from_the_job_file_and_secrets_from_the_private_file(tmp_path: Path) -> None:
    _write(job_config_path(tmp_path, "archive"), 'bucket = "acme-archive"\n')
    _write(secrets_path(tmp_path, "archive"), 'secret_key = "s3cr3t"\n', 0o600)
    config = load_job_config(ArchiveConfig, config_root=tmp_path, job="archive")
    assert config.bucket == "acme-archive"
    assert config.secret_key.get_secret_value() == "s3cr3t"
    assert config.endpoint == "https://s3.example.invalid"


def test_the_environment_beats_the_secrets_file_and_the_secrets_file_beats_the_job_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(job_config_path(tmp_path, "archive"), 'bucket = "from-job-file"\nendpoint = "https://job"\n')
    _write(secrets_path(tmp_path, "archive"), 'endpoint = "https://secrets"\n', 0o600)
    monkeypatch.setenv("ARCHIVE_JOB_TEST_BUCKET", "from-env")
    config = load_job_config(ArchiveConfig, config_root=tmp_path, job="archive")
    assert (config.bucket, config.endpoint) == ("from-env", "https://secrets")


def test_no_files_at_all_is_fine_when_the_defaults_cover_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARCHIVE_JOB_TEST_BUCKET", "only-env")
    assert load_job_config(ArchiveConfig, config_root=tmp_path, job="archive").bucket == "only-env"


def test_a_missing_required_field_names_the_field_and_the_file_to_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARCHIVE_JOB_TEST_BUCKET", raising=False)
    with pytest.raises(JobConfigError) as caught:
        load_job_config(ArchiveConfig, config_root=tmp_path, job="archive")
    assert "bucket" in str(caught.value)
    assert str(job_config_path(tmp_path, "archive")) in (caught.value.hint or "")


def test_a_secrets_file_open_to_others_is_refused_naming_it(tmp_path: Path) -> None:
    _write(job_config_path(tmp_path, "archive"), 'bucket = "b"\n')
    path = secrets_path(tmp_path, "archive")
    _write(path, 'secret_key = "x"\n', 0o644)
    with pytest.raises(JobConfigError, match="chmod 600") as caught:
        load_job_config(ArchiveConfig, config_root=tmp_path, job="archive")
    assert str(path) in str(caught.value)


def test_a_secret_never_shows_in_the_error(tmp_path: Path) -> None:
    _write(job_config_path(tmp_path, "archive"), "endpoint = 5\n")
    _write(secrets_path(tmp_path, "archive"), 'secret_key = "hunter2-do-not-print"\n', 0o600)
    with pytest.raises(JobConfigError) as caught:
        load_job_config(ArchiveConfig, config_root=tmp_path, job="archive")
    assert "hunter2" not in str(caught.value)


def test_a_job_that_shares_another_jobs_settings_reads_that_jobs_files(tmp_path: Path) -> None:
    import types  # noqa: PLC0415

    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from a2kay.jobsdk.main import _config_factory  # noqa: PLC0415

    _write(job_config_path(tmp_path, "archive"), 'bucket = "acme-archive"\n')
    module = types.ModuleType("archive_job")
    module.__dict__.update(__a2kay_config__=ArchiveConfig, __a2kay_config_job__="archive")
    layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path)

    factory = _config_factory(module, {"name": "importer", "needs": ["config"]}, job="importer", layout=layout)

    assert factory is not None
    assert factory().bucket == "acme-archive"  # type: ignore[attr-defined]
