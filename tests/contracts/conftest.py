"""The cold vault, served once per session over the in-memory fastmcp Client.

Session-scoped because building it costs: the boot graph index over ~900 files, and on
the first text question the search index, embedded by the suite's fake (`A2KAY_FAKE_MODELS`). The
search index is brought up warm (lexical build, then every embedding), as a server has it once
its search-warm service has drained: a cold index runs hybrid as keyword-only, and the
contracts measure the server agents meet, not its first seconds. Every module
here carries `xdist_group("coldvault")` and the justfile runs `--dist loadgroup`, so one
worker builds one vault and one index, instead of every worker building its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from a2kay.app import Components, build_components
from a2kay.mcp.server import fastmcp_server_from_components
from tests._vault import init_plugin_vault, write_config
from tests.coldvault import Manifest, build_cold_vault
from tests.conftest import DEFAULT_INSTANCE
from tests.contracts._ask import Answer, Call, ask

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastmcp import FastMCP


@dataclass
class ColdServer:
    """The cold vault: what it holds (`manifest`), where, and its MCP server."""

    manifest: Manifest
    root: Path
    components: Components
    server: FastMCP
    warm: bool = False

    def ask(self, call: Call) -> Answer:
        if call.tool == "find" and "text" in call.args and not self.warm:
            self._warm_search()
        return ask(self.server, call)

    def _warm_search(self) -> None:
        search, schemas = self.components.search, self.components.ontology.schemas
        search.build(self.root, schemas)
        search.embed_pending()
        self.warm = True


@pytest.fixture(scope="session")
def cold(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ColdServer]:
    base = tmp_path_factory.mktemp("coldvault")
    vault, config = base / "vault", base / "config"
    init_plugin_vault(DEFAULT_INSTANCE, vault_root=vault, config_root=config, plugin="numbered")
    manifest = build_cold_vault(vault)
    write_config(vault, "sensitivity: on\n")  # the privacy contract holds a vault that enforces it
    components = build_components(DEFAULT_INSTANCE, vault_root=vault, config_root=config)
    try:
        yield ColdServer(manifest, vault, components, fastmcp_server_from_components(components))
    finally:
        components.close()
