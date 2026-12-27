"""The filing eval's fixture vault: ~380 fictional entities across all 19 kinds, built from a seed.

`build_plan(seed)` is pure: the ordered `entity create` batches (plain dicts), same seed, same plan.
`seed_vault(...)` replays them through the real CLI, so every file on disk is one the write path
accepted (unlike `tests/coldvault`, which writes raw markdown with planted traps for the
migration; this vault is for an agent that files into it).

What the vault is built to catch (l0-challenge.md section 7):
- recents are not the target: the newest entities belong to a decoy project, so "copy the latest"
  files in the wrong place;
- decoys: projects with names a word apart from the target, and near-duplicate observation titles
  across them;
- people share first names (three Alex, three Jordan, ...), carry name variants, and four carry a
  Cyrillic spelling;
- eight conversations already exist, minutes written.

Every name is invented: Robin Vale and friends, Acme, Fabrikam, Contoso and the other placeholder
companies. No real data (AGENTS.md section 2).
"""

from __future__ import annotations

from evals.filing.fixture.data import TARGET
from evals.filing.fixture.plan import build_plan, entity_count, kinds_in
from evals.filing.fixture.seed import seed_vault

__all__ = ["TARGET", "build_plan", "entity_count", "kinds_in", "seed_vault"]
