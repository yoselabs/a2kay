"""VaultLayout — the single source of path resolution for a2kay (ADR 0014/0017).

Two homes, deliberately split:

- **Portable config** lives in ``.a2kay/`` at the vault root: ``ontology/``,
  ``skills/``, ``jobs/``, ``prompt.md``. Clone or sync the vault
  and this travels with it — same ontology, skills, jobs, discovery
  pitch on every device.

- **Derived data + secrets** live under ``$A2KAY_CONFIG_HOME/a2kay/`` and NEVER
  enter the vault or its git history: the instance registry, ``graph.sqlite``,
  ``search.sqlite``, ``audit.jsonl``, ``runs.sqlite``, the ``owner.lock``, the
  conversion cache, and provider tokens. Graph and search are reconstructable from the vault;
  logs, model-attempt accounting and secrets are machine state that backups must preserve.

A vault is also kept git-ready: a2kay's regions of ``.gitignore`` and ``.gitattributes``
are kept current by ``a2kay init``. Writing them is all this module does with
git. The server owns the vault's history: every write is committed by
``services/history.py`` through the write scope, and pushed by the history push service.

Every path a2kay touches resolves through a ``VaultLayout`` so the split is
enforced by construction, never duplicated per call site.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from atomic_io import atomic_write_text
from managed_region import replace_region

from a2kay.core.attachments import TEXT_EXTENSIONS
from a2kay.core.config_home import default_config_root, default_vault_root
from a2kay.core.vault_config import config_path

# What a2kay keeps out of history: derived and machine-local artifacts, a crashed atomic
# write's temp file and conflict copies (server-owned-history D5, D25).
# Written as a managed region, so an owner's own lines around it are never touched.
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

# Every file in an attachment folder goes through git LFS; the text names stay ordinary git
# content with git's own diff, merge and line endings (`!` = unspecified; `-diff -merge`
# would mark them binary, `text` would rewrite their line endings and so their bytes).
# Static, so no write ever changes it and two machines never conflict over it
# (attachments-behind-a-blob-store D1). Extensions match case-insensitively through
# bracket classes: `core.ignorecase` differs between macOS and Linux.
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

#: What ``init`` writes as ``.a2kay/constitution.md``: the vault's OWN rules and nothing else (ADR 0056).
#: a2kay sends its rules and its plugins' (the kernel's) from the code it ships, always current, before
#: these; the file starts as this note to its author, which is never sent to an agent.
CONSTITUTION_STUB = """\
<!-- This vault's own rules: what binds an entity here beyond the rules a2kay and its plugins
     (the kernel) ship. a2kay sends those first, from the version installed, and keeps them
     current itself: they are never copied here, so do not repeat them. Write a rule under
     `## global` (every entity) or under `## <field>` (every kind that declares the field;
     `## doc_type, source_type` names two). A comment like this one is never sent to an agent. -->
"""

_A2KAY_SUBDIRS = ("ontology", "skills", "jobs")


@dataclass(frozen=True)
class VaultLayout:
    """Resolved paths for one a2kay instance over one vault.

    Construct via :meth:`resolve`; the dataclass itself is a pure value object
    so it is cheap to pass around and trivial to test.
    """

    instance: str
    vault_root: Path
    config_root: Path

    # --- portable config (.a2kay/ in the vault) --------------------------

    @property
    def dot_a2kay(self) -> Path:
        return self.vault_root / ".a2kay"

    @property
    def ontology_dir(self) -> Path:
        return self.dot_a2kay / "ontology"

    @property
    def aspects_dir(self) -> Path:
        """The aspects the installed plugins declare, one ``<plugin>.<aspect>.yml`` each (ADR 0042 item 11)."""
        return self.dot_a2kay / "aspects"

    @property
    def validation_baseline(self) -> Path:
        """The ratchet baseline (two-gate-validation D-2): block-severity findings a node
        already had when the gate was seeded. In the vault so it travels with it."""
        return self.dot_a2kay / "validation-baseline.yml"

    @property
    def config_path(self) -> Path:
        """The vault's own settings (:mod:`a2kay.core.vault_config`)."""
        return config_path(self.vault_root)

    @property
    def skills_dir(self) -> Path:
        return self.dot_a2kay / "skills"

    @property
    def jobs_dir(self) -> Path:
        return self.dot_a2kay / "jobs"

    @property
    def shipped_ledger(self) -> Path:
        """``.a2kay/shipped-kinds.yml``: the digest of each shipped kind file the vault's copy last equalled (``init`` refreshes by it)."""
        return self.dot_a2kay / "shipped-kinds.yml"

    @property
    def plugin_marker(self) -> Path:
        """Descriptive record of the installed ontology plugin(s) (ADR 0014 companion), and the
        mark that this folder is a vault (init-only-vaults D1)."""
        return self.dot_a2kay / "plugin.yml"

    def is_vault(self) -> bool:
        """True when `a2kay init` has made this folder a vault (or it is a clone of one)."""
        return self.plugin_marker.is_file()

    @property
    def prompt_path(self) -> Path:
        return self.dot_a2kay / "prompt.md"

    @property
    def constitution_path(self) -> Path:
        """Ingestion constitution — cross-cutting ingest rules (ingestion-constitution).

        Indexer-skipped prose (like the overlays), surfaced by `meta.intro` and
        `ontology.describe` after the rules a2kay and its plugins ship. It holds only the
        owner's own rules (ADR 0056): ``init`` writes :data:`CONSTITUTION_STUB` for a new vault;
        it may be absent.
        """
        return self.dot_a2kay / "constitution.md"

    @property
    def feedback_dir(self) -> Path:
        """In-band friction reports (feedback-loop). Indexer-skipped vault content
        under `.a2kay/`, git-committed alongside the overlays; not an entity kind."""
        return self.dot_a2kay / "feedback"

    @property
    def gitignore_path(self) -> Path:
        return self.vault_root / ".gitignore"

    @property
    def gitattributes_path(self) -> Path:
        return self.vault_root / ".gitattributes"

    # --- derived data + secrets ($A2KAY_CONFIG_HOME) ---------------------

    @property
    def registry_path(self) -> Path:
        """Instance registry (instance name → vault path). Global, not per-instance."""
        return self.config_root / "a2kay" / "registry.yml"

    @property
    def trust_path(self) -> Path:
        """Per-machine job-trust store (vault path → job-set hash). Global, never in the vault (ADR 0018)."""
        return self.config_root / "a2kay" / "trust.yml"

    @property
    def history_status_path(self) -> Path:
        """What the serve process last reported about history (machine-local, never synced)."""
        return self.derived_root / "history-status.json"

    @property
    def cli_url_path(self) -> Path:
        """Where the running server writes its CLI endpoint's URL (cli-through-the-server)."""
        return self.derived_root / "cli.url"

    @property
    def derived_root(self) -> Path:
        return self.config_root / "a2kay" / self.instance

    @property
    def graph_db(self) -> Path:
        # Its own SQLite file in WAL mode; one owner writes, another process may read.
        return self.derived_root / "graph.sqlite"

    @property
    def owner_lock(self) -> Path:
        """The file whose ``flock`` is the one-owner rule (serve-single-owner)."""
        return self.derived_root / "owner.lock"

    @property
    def audit_log(self) -> Path:
        """The audit log: JSON lines, rotated to ``audit.jsonl.1`` … ``.4`` (lean-logs)."""
        return self.derived_root / "audit.jsonl"

    @property
    def search_db(self) -> Path:
        # ADR 0023: native search index. Its own SQLite file in WAL mode (a writer and
        # readers, in this process or another); the graph-join is logical via node_uri.
        return self.derived_root / "search.sqlite"

    @property
    def embed_cache(self) -> Path:
        # find-fuzzy-tier: vectors by (model, exact text), beside the index and never
        # rebuilt with it — a rebuilt index reads them back instead of re-embedding.
        return self.derived_root / "embed-cache.sqlite"

    @property
    def runs_db(self) -> Path:
        # Durable run history and model-attempt accounting; pruning history never refunds attempts.
        # Its own SQLite sidecar; replaces the process-local last-run dict so
        # `job_status` survives a serve restart and the scheduler's "is this job
        # due?" check has a durable `last_run_at`.
        return self.derived_root / "runs.sqlite"

    @property
    def cache_dir(self) -> Path:
        return self.derived_root / "cache"

    @property
    def tokens_path(self) -> Path:
        return self.derived_root / "tokens"

    @property
    def deploy_key_dir(self) -> Path:
        """A deployment's SSH deploy key and the pinned host it reaches (ADR 0066): machine-local, never in the vault."""
        return self.derived_root / "ssh"

    # --- constructors -----------------------------------------------------

    @classmethod
    def resolve(
        cls,
        instance: str,
        vault_root: Path | None = None,
        config_root: Path | None = None,
    ) -> VaultLayout:
        """The layout of ``vault_root`` (default: ``$A2KAY_VAULT``, else the current folder) under
        ``config_root`` (default: ``$A2KAY_CONFIG_HOME``, else the XDG config dir)."""
        vault = default_vault_root() if vault_root is None else Path(vault_root)
        root = default_config_root() if config_root is None else config_root
        return cls(instance=instance, vault_root=vault, config_root=root)

    # --- scaffolding ------------------------------------------------------

    def scaffold_config(self) -> list[str]:
        """Create the ``.a2kay/`` subtree + prompt stub if absent.

        Never overwrites an existing ``.a2kay/`` (a synced one is authoritative).
        Returns the relative paths created.
        """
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
        """Keep a2kay's regions of ``.gitignore`` and ``.gitattributes`` current.

        Makes the vault git-ready; runs no git commands itself (history lives in
        ``services/history.py``). Each region is rewritten when it differs, and everything
        outside it is the owner's. Atomic, like every other vault write. Returns the files
        it wrote.
        """
        written: list[str] = []
        if _write_region(self.gitignore_path, _GITIGNORE_REGION):
            written.append(".gitignore")
        if _write_region(self.gitattributes_path, _GITATTRIBUTES_REGION):
            written.append(".gitattributes")
        return written

    def attributes_current(self) -> bool:
        """True when ``.gitattributes`` already holds the current a2kay region.

        The server reports a stale region and never rewrites it: only ``a2kay init``
        writes into the vault (init-only-vaults).
        """
        return gitattributes_current(self.vault_root)

    def ensure_derived(self) -> None:
        """Create the machine-local derived-data dirs (outside the vault)."""
        self.derived_root.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)


def gitattributes_current(vault_root: Path) -> bool:
    """True when the vault's ``.gitattributes`` already holds the current a2kay region."""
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
