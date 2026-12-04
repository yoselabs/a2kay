"""A job's own configuration (ADR 0035, epic a2kay-7mxq): one TOML file per job, secrets in a private file beside it.

A job that declares ``needs: ["config"]`` and a module-level ``__a2kay_config__`` (a pydantic ``BaseSettings`` class)
gets ``ctx.config``: that class, validated, built on first use. The files live under the machine's config home, never
in the vault, so a vault that is shared or pushed carries no endpoint and no key:

    <config home>/a2kay/jobs/<job>.toml           values
    <config home>/a2kay/jobs/<job>.secrets.toml   secrets, mode 0600 or refused

An environment variable (the class's own ``env_prefix``) beats the secrets file, which beats the job file.
A job that shares another job's settings names it in a module-level ``__a2kay_config_job__``, and reads that job's files.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import ValidationError
from pydantic_settings import BaseSettings, TomlConfigSettingsSource
from settings_base import SecretsFileModeError, SecretsFileSource

from a2kay.core.typed_errors import JobConfigError

if TYPE_CHECKING:
    from pathlib import Path

    from pydantic_settings import PydanticBaseSettingsSource


def job_config_path(config_root: Path, job: str) -> Path:
    """The job's value file."""
    return config_root / "a2kay" / "jobs" / f"{job}.toml"


def secrets_path(config_root: Path, job: str) -> Path:
    """The job's secrets file, which must be private to its owner."""
    return config_root / "a2kay" / "jobs" / f"{job}.secrets.toml"


def load_job_config[T: BaseSettings](settings: type[T], *, config_root: Path, job: str) -> T:
    """``settings`` filled from environment, then the job's secrets file, then its value file; refused loudly when it does not fit.

    Raises:
        JobConfigError: a field is missing or invalid (the message names each, never its value), or the secrets file is
            readable by group or others.
    """
    values, secrets = job_config_path(config_root, job), secrets_path(config_root, job)

    class _Loaded(settings):  # type: ignore[valid-type, misc]  # a subclass built per load: only the sources differ
        @classmethod
        def settings_customise_sources(
            cls,
            settings_cls: type[BaseSettings],
            init_settings: PydanticBaseSettingsSource,
            env_settings: PydanticBaseSettingsSource,
            dotenv_settings: PydanticBaseSettingsSource,  # noqa: ARG003 — the signature is pydantic-settings'
            file_secret_settings: PydanticBaseSettingsSource,  # noqa: ARG003
        ) -> tuple[PydanticBaseSettingsSource, ...]:
            file_sources = (SecretsFileSource(settings_cls, path=secrets), TomlConfigSettingsSource(settings_cls, toml_file=values))
            return (init_settings, env_settings, *file_sources)

    _Loaded.__name__ = settings.__name__
    try:
        return _Loaded()  # type: ignore[return-value]
    except SecretsFileModeError as exc:
        raise JobConfigError(str(exc), hint=f"chmod 600 {secrets}") from exc
    except ValidationError as exc:
        raise JobConfigError(_describe(exc, job), hint=f"set them in {values} (secrets in {secrets}, mode 600) or the environment") from exc


def _describe(exc: ValidationError, job: str) -> str:
    """``job <job> config: <field> <reason>; ...`` — field names and reasons only, never the offending value."""
    parts: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        field: Any = ".".join(str(p) for p in error["loc"]) or "(root)"
        parts.append(f"{field} {error['msg']}")
    return f"job {job} config: " + "; ".join(parts)
