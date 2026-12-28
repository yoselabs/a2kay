from __future__ import annotations

from typing import TYPE_CHECKING

from layered_config.env import SecretsFileModeError, SecretsFileSource
from pydantic import ValidationError
from pydantic_settings import BaseSettings, TomlConfigSettingsSource

from a2kay.core.typed_errors import JobConfigError

if TYPE_CHECKING:
    from pathlib import Path

    from pydantic_settings import PydanticBaseSettingsSource


def job_config_path(config_root: Path, job: str) -> Path:
    return config_root / "a2kay" / "jobs" / f"{job}.toml"


def secrets_path(config_root: Path, job: str) -> Path:
    return config_root / "a2kay" / "jobs" / f"{job}.secrets.toml"


def load_job_config[T: BaseSettings](settings: type[T], *, config_root: Path, job: str) -> T:
    values, secrets = job_config_path(config_root, job), secrets_path(config_root, job)

    class _Loaded(settings):  # type: ignore[valid-type, misc]
        @classmethod
        def settings_customise_sources(
            cls,
            settings_cls: type[BaseSettings],
            init_settings: PydanticBaseSettingsSource,
            env_settings: PydanticBaseSettingsSource,
            dotenv_settings: PydanticBaseSettingsSource,  # noqa: ARG003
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
    parts: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        field = ".".join(str(p) for p in error["loc"]) or "(root)"
        parts.append(f"{field} {error['msg']}")
    return f"job {job} config: " + "; ".join(parts)
