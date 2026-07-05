"""Pre-commit gate entrypoint (two-gate-validation D-4).

Invoked by the installed ``.git/hooks/pre-commit`` hook as
``python -m a2kay.cli.precommit``. It loads the vault's ontology + ratchet
baseline, evaluates the STAGED files, and exits non-zero on a new block-severity
violation so a ``git commit`` made outside ``a2kay sync`` is caught locally.

Kept deliberately light: it opens no DuckDB stores (the gate resolves type from
file_patterns + frontmatter, and validation is schema-only), so the hook is fast.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from a2kay.core.layout import VaultLayout
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _staged_paths(vault_root: Path) -> list[str]:
    """Vault-relative paths of files staged for commit (added/copied/modified/renamed)."""
    proc = subprocess.run(
        ["git", "-C", str(vault_root), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        text=True,
        check=False,
    )
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def main(
    *,
    vault_root: Path | None = None,
    config_root: Path | None = None,
    instance: str | None = None,
) -> int:
    """Gate the staged files; return non-zero on a new block-severity violation.

    Env fallbacks mirror the job runner: ``A2KAY_VAULT`` (default cwd),
    ``A2KAY_CONFIG``, ``A2KAY_INSTANCE`` (default ``default``).
    """
    vault_root = vault_root or (Path(os.environ["A2KAY_VAULT"]) if os.environ.get("A2KAY_VAULT") else Path.cwd())
    config_root = config_root or (Path(os.environ["A2KAY_CONFIG"]) if os.environ.get("A2KAY_CONFIG") else None)
    instance = instance or os.environ.get("A2KAY_INSTANCE", "default")

    layout = VaultLayout.resolve(instance, vault_root, config_root)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    validation = ValidationService(
        schemas=ontology.schemas,
        baseline_path=layout.dot_a2kay / "validation-baseline.yml",
    )

    staged = [p for p in _staged_paths(vault_root) if p.endswith(".md")]
    violations = validation.gate(staged, vault_root=vault_root)
    if not violations:
        return 0
    sys.stderr.write("a2kay: commit blocked by new validation violations (fix the node or edit .a2kay/validation-baseline.yml):\n")
    for v in violations:
        sys.stderr.write(f"  {v.path}: {v.check}\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
