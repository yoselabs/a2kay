from __future__ import annotations

import re
from pathlib import Path

COMPOSE = Path(__file__).parents[3] / "deploy" / "compose.yml"
DECLARED_BY_THE_HOMELAB = frozenset(
    {"IMAGE_TAG", "A2KAY_ALLOWED_HOSTS", "A2KAY_VAULT_REMOTE", "A2KAY_VAULT_SSH_KEY", "A2KAY_VAULT_SSH_KEY_FILE"}
)


def test_the_compose_file_asks_the_deploy_for_no_variable_it_does_not_declare() -> None:
    used = set(re.findall(r"\$\{([A-Z0-9_]+)", COMPOSE.read_text(encoding="utf-8")))

    assert used <= DECLARED_BY_THE_HOMELAB
