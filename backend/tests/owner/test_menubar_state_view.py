from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from a2kay.menubar.state_view import menu_model
from a2kay.owner.clients import ClientState, ClientStatus
from a2kay.owner.daemon import DaemonState


def test_work_warnings_show_full_text_alongside_sync_alerts() -> None:
    text = "harbor-job: waiting; inspect the job budget"
    model = menu_model(DaemonState.up, history_alerts=("conflict",), job_warnings=(text,))
    assert model.history_line is not None
    assert text in model.history_line
    assert "conflict" in model.history_line
    assert menu_model(DaemonState.up).history_line is None


def test_up_shows_the_filled_glyph_and_an_enabled_restart() -> None:
    model = menu_model(DaemonState.up, instance="default", port=8000, version="0.1.0+9")
    assert model.title == "●"
    assert model.status_line == "default · up · 0.1.0+9 · :8000"
    assert model.restart_enabled is True


def test_every_state_has_its_own_glyph_and_not_answering_is_never_the_filled_circle() -> None:
    glyphs = {state: menu_model(state).title for state in DaemonState}
    assert len(set(glyphs.values())) == len(glyphs), glyphs
    assert glyphs[DaemonState.unresponsive] == "⊘"
    assert menu_model(DaemonState.unresponsive).status_line.endswith("— not answering")


def test_open_ui_is_offered_only_while_the_server_is_up() -> None:
    assert menu_model(DaemonState.up).ui_enabled is True
    for state in (DaemonState.idle, DaemonState.starting, DaemonState.down, DaemonState.conflict, DaemonState.skewed):
        assert menu_model(state).ui_enabled is False, state


def test_idle_and_stopping_disable_restart() -> None:
    assert menu_model(DaemonState.idle).restart_enabled is False
    assert menu_model(DaemonState.stopping).restart_enabled is False


@pytest.mark.parametrize(
    ("state", "title", "status_suffix"),
    [
        pytest.param(DaemonState.down, "⚠", "— another owner already holds this vault", id="down_surfaces_its_reason_in_the_info_row"),
        pytest.param(
            DaemonState.conflict,
            "⛔",
            "— another owner already holds this vault — quit it, then Restart",
            id="conflict_is_a_distinct_glyph_with_a_quit_the_other_owner_line",
        ),
    ],
)
def test_a_failed_state_shows_its_glyph_and_reason_and_stays_restartable(state: DaemonState, title: str, status_suffix: str) -> None:
    model = menu_model(state, reason="another owner already holds this vault")
    assert model.title == title
    assert model.status_line.endswith(status_suffix)
    assert model.restart_enabled is True


def test_skew_is_a_distinct_glyph_with_its_own_line_and_restartable() -> None:
    model = menu_model(DaemonState.skewed, version="0.1.0+8", reason="server is older")
    assert model.title == "⇡"
    assert model.skew_line == "Code changed since start — Restart to load"
    assert "server is older" not in model.status_line
    assert model.restart_enabled is True


def test_no_skew_line_unless_skewed() -> None:
    assert menu_model(DaemonState.up).skew_line is None
    assert menu_model(DaemonState.down, reason="x").skew_line is None


@pytest.mark.parametrize(
    ("vault", "inbox", "vault_line", "inbox_line"),
    [
        pytest.param(
            Path("/Users/robin/Documents/Knowledge"),
            Path("/Users/robin/Documents/Drop/Inbox"),
            "Vault: ~/Documents/Knowledge · git",
            "Inbox: ~/Documents/Drop/Inbox",
            id="vault_and_inbox_lines_use_the_home_tilde",
        ),
        pytest.param(Path("/srv/vault"), None, "Vault: /srv/vault · git", "Inbox: off", id="no_inbox_reads_off"),
    ],
)
def test_vault_and_inbox_lines(vault: Path, inbox: Path | None, vault_line: str, inbox_line: str) -> None:
    model = menu_model(DaemonState.up, vault=vault, inbox=inbox, home=Path("/Users/robin"))
    assert model.vault_line == vault_line
    assert model.inbox_line == inbox_line


def test_vault_line_names_the_storage_mode() -> None:
    model = menu_model(DaemonState.up, vault=Path("/Users/robin/Knowledge/Vault"), storage="icloud", home=Path("/Users/robin"))
    assert model.vault_line == "Vault: ~/Knowledge/Vault · icloud"


def test_client_lines_follow_their_states() -> None:
    clients = (
        ClientStatus("Claude Code", ClientState.connected),
        ClientStatus("Claude Desktop", ClientState.not_connected),
        ClientStatus("OpenCode", ClientState.not_installed),
    )
    model = menu_model(DaemonState.up, clients=clients)
    assert model.client_lines == (
        "Claude Code ✓ connected",
        "Claude Desktop not connected",
        "OpenCode not installed",
    )


def test_missing_version_renders_a_dash() -> None:
    assert "· — ·" in menu_model(DaemonState.starting).status_line


def test_serve_spine_imports_without_the_desktop_shell() -> None:
    code = (
        "import sys\n"
        "import a2kay.__main__\n"
        "import a2kay.owner.daemon\n"
        "import a2kay.menubar.state_view\n"
        "assert 'rumps' not in sys.modules, sorted(m for m in sys.modules if 'rumps' in m)\n"
        "assert 'a2kay.menubar.app' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_no_history_line_when_history_needs_nothing() -> None:
    model = menu_model(DaemonState.up, history_alerts=())
    assert model.history_line is None


@pytest.mark.parametrize("alert", ["conflict", "blocked", "auth", "degraded", "offline>24h", "format: incompatible vault"])
def test_stopped_sync_changes_the_daemon_glyph(alert: str) -> None:
    model = menu_model(DaemonState.up, history_alerts=(alert,))
    assert model.title == "⛔"
    assert model.history_line is not None


def test_sync_now_is_offered_only_while_the_server_is_up() -> None:
    assert menu_model(DaemonState.up).sync_enabled is True
    assert menu_model(DaemonState.down).sync_enabled is False
    assert menu_model(DaemonState.starting).sync_enabled is False


def test_unresponsive_has_its_own_glyph_and_line_and_stays_restartable() -> None:
    model = menu_model(DaemonState.unresponsive, reason="probe timed out")
    assert model.title == "⊘"
    assert model.status_line.endswith("— not answering: probe timed out")
    assert model.restart_enabled is True
    assert model.sync_enabled is False


def test_starting_names_the_stage_it_waits_for_and_stays_restartable() -> None:
    model = menu_model(DaemonState.starting, reason="models: pulling 3 model file(s), 2288.8 MB (5%)")
    assert model.title == "◐"
    assert model.status_line.endswith(" — models: pulling 3 model file(s), 2288.8 MB (5%)")
    assert model.restart_enabled
