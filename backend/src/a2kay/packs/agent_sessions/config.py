from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, Self, cast

from any_objectstore import LocalStore, S3Store
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from any_objectstore import ObjectStore


class PackCtx(Protocol):
    @property
    def config(self) -> object: ...


class StoreConfig(BaseModel):
    """An S3-compatible bucket (Backblaze B2 is one endpoint), or a directory for a machine with no cloud account and for tests."""

    kind: Literal["s3", "local"]
    path: Path | None = None
    endpoint_url: str | None = None
    bucket: str | None = None
    region: str | None = None
    prefix: str = ""
    access_key_id: str | None = None
    secret_access_key: SecretStr | None = None

    @field_validator("path", mode="after")
    @classmethod
    def _home(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        needed = {"local": ["path"], "s3": ["endpoint_url", "bucket", "access_key_id", "secret_access_key"]}[self.kind]
        missing = [name for name in needed if getattr(self, name) is None]
        if missing:
            msg = f"store kind {self.kind!r} needs {', '.join(missing)}"
            raise ValueError(msg)
        return self


class SourceEntry(BaseModel):
    """One more folder to archive from: a machine's home folder (``.claude`` and ``.codex`` inside it) or one harness folder.

    What the folder holds is recognised from its shape (``sources.py``); ``name`` is the machine it belongs to and defaults to the
    folder's own name (the parent's for a ``.claude`` or ``.codex``).
    """

    path: Path
    name: str | None = None
    allow_empty: bool = False

    @field_validator("path", mode="after")
    @classmethod
    def _home(cls, value: Path) -> Path:
        return value.expanduser()


class ArchiveConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2KAY_ARCHIVE_", env_nested_delimiter="__", extra="ignore")

    store: StoreConfig | None = None
    batch: int = Field(default=200, ge=1)
    claude_home: Path = Field(default_factory=lambda: Path.home() / ".claude")
    desktop_dir: Path = Field(default_factory=lambda: Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions")
    codex_home: Path | None = Field(default_factory=lambda: Path.home() / ".codex")
    seed_dir: Path | None = None
    sources: list[SourceEntry] = Field(default_factory=list)
    import_batch: int = Field(default=100, ge=1)
    verify_sample: int = Field(default=20, ge=1)
    projects: dict[str, str] = Field(default_factory=dict)
    state_dir: Path = Field(default_factory=lambda: Path.home() / ".local" / "state" / "a2kay" / "agent-sessions")

    @field_validator("sources", mode="before")
    @classmethod
    def _bare_paths(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        items = cast("list[object]", value)
        return [{"path": item} if isinstance(item, str) else item for item in items]

    @field_validator("projects", mode="after")
    @classmethod
    def _expand_folders(cls, value: dict[str, str]) -> dict[str, str]:
        return {str(Path(k).expanduser()) if k.startswith("~") else k: v for k, v in value.items()}

    @field_validator("claude_home", "desktop_dir", "seed_dir", "codex_home", "state_dir", mode="after")
    @classmethod
    def _home(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None


def locator_for(config: StoreConfig, key: str) -> str:
    if config.kind == "local":
        return f"file://{config.path}/{key}"
    prefix = config.prefix.strip("/")
    return f"s3://{config.bucket}/{prefix + '/' if prefix else ''}{key}"


def open_store(config: StoreConfig) -> ObjectStore:
    if config.kind == "local":
        return LocalStore(config.path)  # type: ignore[arg-type]
    return S3Store.connect(
        endpoint_url=config.endpoint_url,  # type: ignore[arg-type]
        bucket=config.bucket,  # type: ignore[arg-type]
        access_key_id=config.access_key_id,  # type: ignore[arg-type]
        secret_access_key=config.secret_access_key.get_secret_value(),  # type: ignore[union-attr]
        region=config.region,
        prefix=config.prefix,
    )
