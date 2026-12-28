from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from atomic_io import atomic_write_text
from managed_region import replace_region

from a2kay.core.vault.attachments import TEXT_EXTENSIONS
from a2kay.core.vault.config_home import default_config_root, default_vault_root
from a2kay.core.vault.vault_config import config_path

_GITIGNORE_REGION = """\
*.duckdb
*.duckdb.wal
.a2kay/cache/
.DS_Store
# Regenerated overlays (LLM-derived, non-deterministic, per-instance).
*.distilled.md
# A crashed atomic write leaves its temp file behind.
.*.tmp
*.conflict.*.md
# Python bytecode: a job's import would write it beside the job file (a2kay-w9bm).
__pycache__/
*.py[cod]
# What the owner's own tools leave in a folder: macOS and Windows folder files, an editor's
# swap and backup files, an office suite's lock file beside an open document.
._*
Thumbs.db
desktop.ini
*.swp
*~
~$*
.~lock.*#
"""
_REGION_START = "# >>> a2kay (managed: edits between these markers are replaced) >>>"
_REGION_END = "# <<< a2kay <<<"

_ATTACHMENT_FOLDERS = ("**/*.attachments/**", "**/attachments/**")


def _any_case(ext: str) -> str:
    return "".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else c for c in ext)


def _gitattributes_region() -> str:
    lines = ["# Attachment bytes: binaries through git LFS, text names as ordinary content."]
    lines += [f"{folder} filter=lfs diff=lfs merge=lfs -text" for folder in _ATTACHMENT_FOLDERS]
    lines += [f"{folder}/*.{_any_case(ext)} -filter !diff !merge !text" for ext in TEXT_EXTENSIONS for folder in _ATTACHMENT_FOLDERS]
    return "\n".join(lines) + "\n"


_GITATTRIBUTES_REGION = _gitattributes_region()


PROMPT_STUB = """\
# a2kay copilot conventions

<!-- This feeds the `copilot` section of the `intro` discovery handshake
     (ADR 0015) — hand-authored KB-wide conventions surfaced to an agent inside
     intro. (The short connect-time server-instructions pitch is built by the
     server from the owner profile, not from this file.) Edit freely; it travels
     with the vault. -->

This is a personal knowledge base. Call `intro` to
discover what is here before reading or writing.
"""

CONSTITUTION_STUB = """\
<!-- This vault's own rules: what binds an entity here beyond the rules a2kay and its plugins
     (the kernel) ship. a2kay sends those first, from the version installed, and keeps them
     current itself: they are never copied here, so do not repeat them. Write a rule under
     `## global` (every entity) or under `## <field>` (every kind that declares the field;
     `## doc_type, source_type` names two). A comment like this one is never sent to an agent. -->
"""

_A2KAY_SUBDIRS = ("ontology", "jobs")


@dataclass(frozen=True)
class VaultLayout:
    """Resolved paths for one a2kay instance over one vault.

    Construct via :meth:`resolve`; the dataclass itself is a pure value object
    so it is cheap to pass around and trivial to test.
    """

    instance: str
    vault_root: Path
    config_root: Path

    @property
    def dot_a2kay(self) -> Path:
        return self.vault_root / ".a2kay"

    @property
    def ontology_dir(self) -> Path:
        return self.dot_a2kay / "ontology"

    @property
    def aspects_dir(self) -> Path:
        return self.dot_a2kay / "aspects"

    @property
    def validation_baseline(self) -> Path:
        return self.dot_a2kay / "validation-baseline.yml"

    @property
    def config_path(self) -> Path:
        return config_path(self.vault_root)

    @property
    def jobs_dir(self) -> Path:
        return self.dot_a2kay / "jobs"

    @property
    def shipped_ledger(self) -> Path:
        return self.dot_a2kay / "shipped-kinds.yml"

    @property
    def plugin_marker(self) -> Path:
        return self.dot_a2kay / "plugin.yml"

    def is_vault(self) -> bool:
        return self.plugin_marker.is_file()

    @property
    def prompt_path(self) -> Path:
        return self.dot_a2kay / "prompt.md"

    @property
    def constitution_path(self) -> Path:
        return self.dot_a2kay / "constitution.md"

    @property
    def feedback_dir(self) -> Path:
        return self.dot_a2kay / "feedback"

    @property
    def gitignore_path(self) -> Path:
        return self.vault_root / ".gitignore"

    @property
    def gitattributes_path(self) -> Path:
        return self.vault_root / ".gitattributes"

    @property
    def registry_path(self) -> Path:
        return self.config_root / "a2kay" / "registry.yml"

    @property
    def trust_path(self) -> Path:
        return self.config_root / "a2kay" / "trust.yml"

    @property
    def history_status_path(self) -> Path:
        return self.derived_root / "history-status.json"

    @property
    def cli_url_path(self) -> Path:
        return self.derived_root / "cli.url"

    @property
    def derived_root(self) -> Path:
        return self.config_root / "a2kay" / self.instance

    @property
    def graph_db(self) -> Path:
        return self.derived_root / "graph.sqlite"

    @property
    def owner_lock(self) -> Path:
        return self.derived_root / "owner.lock"

    @property
    def audit_log(self) -> Path:
        return self.derived_root / "audit.jsonl"

    @property
    def search_db(self) -> Path:
        return self.derived_root / "search.sqlite"

    @property
    def embed_cache(self) -> Path:
        return self.derived_root / "embed-cache.sqlite"

    @property
    def runs_db(self) -> Path:
        return self.derived_root / "runs.sqlite"

    @property
    def cache_dir(self) -> Path:
        return self.derived_root / "cache"

    @property
    def tokens_path(self) -> Path:
        return self.derived_root / "tokens"

    @property
    def deploy_key_dir(self) -> Path:
        return self.derived_root / "ssh"

    @classmethod
    def resolve(
        cls,
        instance: str,
        vault_root: Path | None = None,
        config_root: Path | None = None,
    ) -> VaultLayout:
        vault = default_vault_root() if vault_root is None else Path(vault_root)
        root = default_config_root() if config_root is None else config_root
        return cls(instance=instance, vault_root=vault, config_root=root)

    def scaffold_config(self) -> list[str]:
        created: list[str] = []
        for sub in _A2KAY_SUBDIRS:
            target = self.dot_a2kay / sub
            if not target.exists():
                target.mkdir(parents=True, exist_ok=True)
                created.append(f".a2kay/{sub}/")
        if not self.prompt_path.exists():
            self.prompt_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.prompt_path, PROMPT_STUB)
            created.append(".a2kay/prompt.md")
        return created

    def ensure_git_files(self) -> list[str]:
        written: list[str] = []
        if _write_region(self.gitignore_path, _GITIGNORE_REGION):
            written.append(".gitignore")
        if _write_region(self.gitattributes_path, _GITATTRIBUTES_REGION):
            written.append(".gitattributes")
        return written

    def attributes_current(self) -> bool:
        return gitattributes_current(self.vault_root)

    def ensure_derived(self) -> None:
        self.derived_root.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)


def gitattributes_current(vault_root: Path) -> bool:
    path = vault_root / ".gitattributes"
    if not path.exists():
        return False
    current = path.read_text(encoding="utf-8")
    return _with_region(current, _GITATTRIBUTES_REGION) == current


def _with_region(current: str, region: str) -> str:
    return replace_region(current, region, start_marker=_REGION_START, end_marker=_REGION_END)


def _write_region(path: Path, region: str) -> bool:
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    wanted = _with_region(current, region)
    if wanted == current:
        return False
    atomic_write_text(path, wanted)
    return True


__all__ = ["VaultLayout", "gitattributes_current"]
