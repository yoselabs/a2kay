"""The archive's configuration: where sessions are read from and which object store they go to.

Values come from ``<config home>/a2kay/jobs/archive-agent-sessions.toml``, the store's key from the ``.secrets.toml`` beside
it (mode 0600), and either from ``A2KAY_ARCHIVE_*`` in the environment (nested names use ``__``). With no ``store`` the job
is off: it reports ``skipped`` and does nothing.

``sources`` lists more machines' folders to archive beside this one's (a mounted VM home, with no a2kay on it)::

    sources = ["~/OrbStack/pix/home/iorlas", { path = "/mnt/old/.claude", name = "old-laptop", allow_empty = true }]

What a folder holds is recognised from its shape (``sources.py``): a machine home (``.claude`` and ``.codex`` inside), or one
harness folder. ``name`` is the machine's name in the archive (default: the folder's, the parent's for ``.claude``/``.codex``)
and goes into each snapshot, so the same session id on two machines is two snapshots. A folder of no known shape fails the job
before any work; one that is not there (an unmounted VM) or is empty (unless ``allow_empty``) is archived around, and the job
then fails so the owner is told. A remote ``cwd`` finds its project only through the ``projects`` folder keys (the machine's own
paths, e.g. ``/home/iorlas/acme``): a git remote cannot be read from another machine's disk.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, Self, cast

from any_objectstore import LocalStore, S3Store
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from any_objectstore import ObjectStore


class PackCtx(Protocol):
    """The slice of a job's ``ctx`` every job of this pack reads: the validated config its ``__a2kay_config__`` names.

    A pack imports nothing of a2kay's own (ADR 0097), so it names the collaborator it uses instead of the runtime's ``JobCtx``."""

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
    #: A folder that is empty on purpose (a new VM with no sessions yet); by default an empty folder reads as a mount that is not up.
    allow_empty: bool = False

    @field_validator("path", mode="after")
    @classmethod
    def _home(cls, value: Path) -> Path:
        return value.expanduser()


class ArchiveConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2KAY_ARCHIVE_", env_nested_delimiter="__", extra="ignore")

    store: StoreConfig | None = None
    #: Sessions per run, newest first; the rest wait for the next run.
    batch: int = Field(default=200, ge=1)
    claude_home: Path = Field(default_factory=lambda: Path.home() / ".claude")
    desktop_dir: Path = Field(default_factory=lambda: Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions")
    #: Codex's own folder (``sessions/``, ``archived_sessions/``); a machine without one has no Codex sessions.
    codex_home: Path | None = Field(default_factory=lambda: Path.home() / ".codex")
    #: A working tree of an earlier transcript repository (``<machine>/sessions/<slug>/<sid>.jsonl``), read on every run.
    seed_dir: Path | None = None
    #: More machines' folders, beside this machine's own (which stays implicit): ``"~/OrbStack/pix/home/iorlas"`` or
    #: ``{ path = "/mnt/old/.claude", name = "old-laptop" }``.
    sources: list[SourceEntry] = Field(default_factory=list)
    #: Conversations imported per run (cheap: the archive is the heavy part).
    import_batch: int = Field(default=100, ge=1)  # ~4.5 s each measured: 100 stays far inside the job's 1800 s timeout
    #: Snapshots the weekly verify job downloads and checks per run.
    verify_sample: int = Field(default=20, ge=1)
    #: Which project a session belongs to: a git remote (``github.com/acme/widgets``) or a folder (``~/Workspaces/acme``) to a project
    #: ref (``project/acme``). A session nothing matches has no project and is listed in the import job's output.
    projects: dict[str, str] = Field(default_factory=dict)
    #: The ledger and scratch space; per machine, safe to lose (the store is the truth).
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
    """Where an archived object can be fetched: ``s3://<bucket>/<prefix><key>``, or ``file://<path>/<key>`` for a directory store."""
    if config.kind == "local":
        return f"file://{config.path}/{key}"
    prefix = config.prefix.strip("/")
    return f"s3://{config.bucket}/{prefix + '/' if prefix else ''}{key}"


def open_store(config: StoreConfig) -> ObjectStore:
    if config.kind == "local":
        return LocalStore(config.path)  # type: ignore[arg-type]  # `_complete` guarantees it
    return S3Store.connect(
        endpoint_url=config.endpoint_url,  # type: ignore[arg-type]
        bucket=config.bucket,  # type: ignore[arg-type]
        access_key_id=config.access_key_id,  # type: ignore[arg-type]
        secret_access_key=config.secret_access_key.get_secret_value(),  # type: ignore[union-attr]
        region=config.region,
        prefix=config.prefix,
    )
