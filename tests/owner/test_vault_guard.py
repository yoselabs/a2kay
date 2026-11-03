"""The PreToolUse hook that refuses a file tool or a shell command aimed at the vault, and names the MCP verb (a2kay-mwpr)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from a2kay.owner.vault_guard import decide, run

VAULT = Path("/home/robin/Knowledge/Vault")


def _call(tool: str, **tool_input: str) -> dict[str, object]:
    return {"tool_name": tool, "tool_input": tool_input, "cwd": "/home/robin/Knowledge"}


@pytest.mark.parametrize(
    ("payload", "verb"),
    [
        (_call("Read", file_path=f"{VAULT}/Notes/harbor.md"), "read"),
        (_call("Edit", file_path=f"{VAULT}/Notes/harbor.md"), "update"),
        (_call("Write", file_path=f"{VAULT}/Notes/new.md"), "update"),
        (_call("NotebookEdit", notebook_path=f"{VAULT}/Notes/n.ipynb"), "update"),
        (_call("Read", file_path="Vault/Notes/harbor.md"), "read"),
        (_call("Bash", command=f"cat {VAULT}/Notes/harbor.md"), "find"),
        (_call("Read", file_path=f"{VAULT}/../Vault/Notes/a.md"), "read"),
    ],
)
def test_a_tool_aimed_at_the_vault_is_refused_naming_the_verb(payload: dict[str, object], verb: str) -> None:
    reason = decide(payload, VAULT)
    assert reason is not None
    assert f"`{verb}`" in reason
    assert "MCP" in reason


@pytest.mark.parametrize(
    "command",
    [
        f"A2KAY_VAULT={VAULT} a2kay status",
        f"a2kay doctor --vault {VAULT}",
        f"/home/robin/.local/bin/a2kay admin health --vault {VAULT}",
        f"A2KAY_VAULT={VAULT} A2KAY_INSTANCE=demo a2kay status",
        f"a2kay read --ref person/robin --vault '{VAULT}'",
    ],
)
def test_the_a2kay_command_line_may_name_the_vault(command: str) -> None:
    assert decide(_call("Bash", command=command), VAULT) is None


@pytest.mark.parametrize(
    "command",
    [
        f"a2kay status; cat {VAULT}/a.md",
        f"a2kay status && cat {VAULT}/a.md",
        f"a2kay status | tee {VAULT}/a.md",
        f"a2kay status > {VAULT}/a.md",
        f"a2kay status $(cat {VAULT}/a.md)",
        f"a2kay status `cat {VAULT}/a.md`",
        f"cat {VAULT}/a.md",
        f"not-a2kay doctor {VAULT}",
        f"A2KAY_VAULT={VAULT} cat {VAULT}/a.md",
        f"a2kay status\ncat {VAULT}/a.md",
    ],
)
def test_anything_else_in_a_command_that_names_the_vault_is_still_refused(command: str) -> None:
    assert decide(_call("Bash", command=command), VAULT) is not None


@pytest.mark.parametrize(
    "payload",
    [
        _call("Read", file_path="/home/robin/Knowledge/Import/scan.pdf"),
        _call("Read", file_path="/home/robin/Knowledge/VaultNotes/a.md"),
        _call("Edit", file_path="/home/robin/Workspaces/app/main.py"),
        _call("Bash", command="ls ~/Knowledge/Import"),
        _call("Grep", pattern="Vault"),
        {"tool_name": "Read"},
    ],
)
def test_anything_else_passes(payload: dict[str, object]) -> None:
    assert decide(payload, VAULT) is None


def test_the_hook_prints_a_deny_decision_and_exits_clean(capsys: pytest.CaptureFixture[str]) -> None:
    code = run(json.dumps(_call("Read", file_path=f"{VAULT}/a.md")), VAULT)
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "read" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_the_hook_says_nothing_to_a_pass_and_to_unreadable_input(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(json.dumps(_call("Read", file_path="/home/robin/x")), VAULT) == 0
    assert run("not json", VAULT) == 0
    assert capsys.readouterr().out == ""
