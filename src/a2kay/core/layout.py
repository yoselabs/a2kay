"""VaultLayout — the single source of path resolution for a2kay (ADR 0014/0017).

Two homes, deliberately split:

- **Portable config** lives in ``.a2kay/`` at the vault root: ``ontology/``,
  ``templates/``, ``skills/``, ``jobs/``, ``prompt.md``. Clone or sync the vault
  and this travels with it — same ontology, templates, skills, jobs, discovery
  pitch on every device.

- **Derived data + secrets** live under ``$A2KAY_CONFIG_HOME/a2kay/`` and NEVER
  enter the vault or its git history: the instance registry, ``graph.duckdb``,
  ``activity.duckdb``, ``audit.duckdb``, the conversion cache, and provider
  tokens. All of it is reconstructable from the vault (the graph) or is a
  machine-local secret (tokens).

A fresh vault is also made git-ready: ``.gitignore`` + ``.gitattributes`` are
written so ``git init`` works out of the box. Writing them is all this module does
with git — but a2kay as a whole is not bring-your-own-git: ``services/sync.py``
commits, pulls, resolves merge stages and pushes. That path is opt-in and reached
only through ``admin.synchronize``; ``A2KAY_SYNC_MODE`` decides whether it runs, and
defaults to ``off``.

Every path a2kay touches resolves through a ``VaultLayout`` so the split is
enforced by construction, never duplicated per call site.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from atomic_io import atomic_write_text

from a2kay.core import vault_paths
from a2kay.core.config_home import default_config_root, migrate_legacy_config

# Derived/machine-local artifacts that must never be committed to the vault.
_GITIGNORE_CONTENT = """\
# a2kay — derived data and machine-local artifacts (never commit these)
*.duckdb
*.duckdb.wal
.a2kay/cache/
.a2kay/tokens
.DS_Store
# Regenerated overlays (LLM-derived, non-deterministic, per-instance) — never sync
# them, or instances ping-pong conflicting versions (a2kay-sync).
*.distilled.md
"""

# Keep attachment binaries out of textual diffs; the paired `*-md/` stubs stay
# diffable as normal markdown.
_GITATTRIBUTES_CONTENT = """\
# a2kay — attachment binaries are opaque; stubs (`*-md/`) diff as text
raw/** binary
artifacts/** binary
"""

_PROMPT_STUB = """\
# a2kay copilot conventions

<!-- This feeds the `copilot` section of the `intro` discovery handshake
     (ADR 0015) — hand-authored KB-wide conventions surfaced to an agent inside
     intro. (The short connect-time server-instructions pitch is a separate
     fixed constant in app.py, not this file.) Edit freely; it travels with the
     vault. -->

This is a personal knowledge base. Use the `intro` verb to
discover what is here before reading or writing.
"""

_A2KAY_SUBDIRS = ("ontology", "templates", "skills", "jobs")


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
    def templates_dir(self) -> Path:
        return self.dot_a2kay / "templates"

    @property
    def validation_baseline(self) -> Path:
        """The ratchet baseline (two-gate-validation D-2): block-severity findings a node
        already had when the gate was seeded. In the vault so it travels with it."""
        return self.dot_a2kay / "validation-baseline.yml"

    @property
    def skills_dir(self) -> Path:
        return self.dot_a2kay / "skills"

    @property
    def jobs_dir(self) -> Path:
        return self.dot_a2kay / "jobs"

    @property
    def pack_marker(self) -> Path:
        """Descriptive record of the installed ontology pack(s) (ADR 0014 companion)."""
        return self.dot_a2kay / "pack.yml"

    @property
    def prompt_path(self) -> Path:
        return self.dot_a2kay / "prompt.md"

    @property
    def context_distilled_path(self) -> Path:
        """Distilled active-context overlay surfaced by `meta.intro` (ADR 0015/0016)."""
        return self.dot_a2kay / ("context" + vault_paths.DERIVED_SUFFIX)

    @property
    def constitution_path(self) -> Path:
        """Ingestion constitution — cross-cutting ingest rules (ingestion-constitution).

        Indexer-skipped prose (like the overlays), surfaced by `meta.intro` and
        `ontology.describe`; seeded by bootstrap, human-authored thereafter.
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
    def derived_root(self) -> Path:
        return self.config_root / "a2kay" / self.instance

    @property
    def graph_db(self) -> Path:
        return self.derived_root / "graph.duckdb"

    @property
    def activity_db(self) -> Path:
        return self.derived_root / "activity.duckdb"

    @property
    def audit_db(self) -> Path:
        return self.derived_root / "audit.duckdb"

    @property
    def search_db(self) -> Path:
        # ADR 0023: native search index. Its own DuckDB file (separate connection
        # from the graph's single-writer handle); the graph-join is logical via
        # node_uri, and a later graph-boost can ATTACH the graph db for SQL joins.
        return self.derived_root / "search.duckdb"

    @property
    def runs_db(self) -> Path:
        # job-scheduler: durable run history (one append-only row per job run).
        # Its own single-writer DuckDB sidecar; replaces the process-local
        # last-run dict so `job_status` survives a serve restart and the
        # scheduler's "is this job due?" check has a durable `last_run_at`.
        return self.derived_root / "runs.duckdb"

    @property
    def cache_dir(self) -> Path:
        return self.derived_root / "cache"

    @property
    def tokens_path(self) -> Path:
        return self.derived_root / "tokens"

    # --- constructors -----------------------------------------------------

    @classmethod
    def resolve(
        cls,
        instance: str,
        vault_root: Path,
        config_root: Path | None = None,
    ) -> VaultLayout:
        if config_root is None:
            # Using the default home: one-time-migrate any derived tree left under
            # the old pre-eviction config root (audit history is not regenerable).
            root = default_config_root()
            migrate_legacy_config(root)
        else:
            root = config_root
        return cls(instance=instance, vault_root=Path(vault_root), config_root=root)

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
            atomic_write_text(self.prompt_path, _PROMPT_STUB)
            created.append(".a2kay/prompt.md")
        return created

    def ensure_git_files(self) -> list[str]:
        """Write ``.gitignore`` + ``.gitattributes`` into the vault if absent.

        Makes the vault git-ready; runs no git commands itself. The commands live in
        ``services/sync.py``, behind ``A2KAY_SYNC_MODE`` (default ``off``).

        Atomic, like every other vault write (``frontmatter_io``). "If absent" makes
        that matter more here, not less: a torn file exists, so it is never rewritten.
        """
        written: list[str] = []
        if not self.gitignore_path.exists():
            atomic_write_text(self.gitignore_path, _GITIGNORE_CONTENT)
            written.append(".gitignore")
        if not self.gitattributes_path.exists():
            atomic_write_text(self.gitattributes_path, _GITATTRIBUTES_CONTENT)
            written.append(".gitattributes")
        return written

    def ensure_derived(self) -> None:
        """Create the machine-local derived-data dirs (outside the vault)."""
        self.derived_root.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)


__all__ = ["VaultLayout"]
