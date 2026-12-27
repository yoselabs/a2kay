# ruff: noqa: INP001, T201, E402 — a script: it reports on stdout and imports the package after fixing sys.path
"""A fictional vault of ~150 entities for the web UI's real-browser lanes (epic a2kay-lsdg, ticket .28).

One tool seeds it, in-process through the routers (no CLI process per create), under a throwaway folder, with the models fake
(``A2KAY_FAKE_MODELS``, ADR 0067): 130 ``source`` rows (a virtualised kind list), 9 tasks (overdue, due soon, later, undated), a
project with a long code fence, a list, an unbroken word and 8 children, people and orgs linked by wikilink, one private
person (the vault enforces sensitivity, so it reads as a withheld stub), a doc, a meeting and a decision. Ids come from titles, so
they are the same on every run; only the task due days move with today (they are relative, to stay overdue or upcoming).

``--serve`` then serves the vault and the committed ``frontend/dist`` as a real a2kay would, and prints one line,
``URL http://127.0.0.1:<port>``, once ``/healthz`` answers. ``--port 0`` (the default) takes a free port. ``--out DIR`` keeps
the vault at ``DIR`` instead of a folder that is removed on exit. Nothing here touches the owner's vault.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import os
import signal
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # backend/
sys.path.insert(0, str(ROOT / "src"))

from a2kay.app import Components, build_components, init_vault
from a2kay.core.vault.vault_config import config_path
from a2kay.serve import serve
from a2kay.services.search.embed import FAKE_MODELS_ENV

INSTANCE = "kay-demo"
SOURCES = 130
LONG_WORD = "Averyveryveryverylongunbrokenword" * 4
FENCE = "```\n" + "code line that is long and must scroll inside the sheet, never widen the page " + "." * 120 + "\n```"
LOOPBACK = "127.0.0.1"
READY_SECONDS = 60.0


def free_port() -> int:
    """A port the kernel has just handed out and nobody holds."""
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])


def open_vault(root: Path) -> Components:
    """A fresh vault and config under ``root``, enforcing sensitivity (ADR 0077), models fake."""
    os.environ[FAKE_MODELS_ENV] = "1"
    init_vault(INSTANCE, vault_root=root / "vault", config_root=root / "config")
    with config_path(root / "vault").open("a", encoding="utf-8") as config:
        config.write("sensitivity: on\n")
    return build_components(INSTANCE, vault_root=root / "vault", config_root=root / "config")


async def fill(c: Components, today: dt.date) -> int:
    """Write every entity, then the bodies that link; the number of entities written."""
    e = c.entity_router
    linked: dict[str, tuple[str, str]] = {}  # ref -> (version, the body whose wikilinks wait for their targets)
    written = 0

    async def make(type_: str, title: str, body: str, *, parent: str | None = None, fields: dict[str, object] | None = None) -> str:
        """Create with the body, or with a stand-in when it links (the write refuses a link to an entity not yet there)."""
        nonlocal written
        stand_in = "[[" in body
        made = await e.create(type_=type_, title=title, body="Pending.\n" if stand_in else body, parent=parent, fields=fields)
        written += 1
        if stand_in:
            linked[made.ref] = (made.version, body)
        return made.ref

    await make("org", "Acme", "Acme builds anvils. Contact: [[person/robin-vale|Robin]].\n")
    await make("org", "Fabrikam", "Fabrikam supplies parts.\n")
    await make("org", "Contoso", "Contoso buys anvils.\n")
    await make("person", "Robin Vale", "Robin Vale leads the anvil work at [[org/acme|Acme]]. Works with [[person/sam-quill|Sam]].\n")
    await make("person", "Sam Quill", "Sam Quill from [[org/fabrikam|Fabrikam]] supplies parts for [[project/anvil-v2]].\n")
    await make("person", "Ada Quill", "Private notes.\n", fields={"sensitivity": "private"})
    project = await make(
        "project",
        "Anvil V2",
        "## What\nShip the second anvil generation with [[person/robin-vale|Robin Vale]] and [[org/contoso]].\n\n"
        "## Why\nBecause Acme asked. See [[org/acme]] and [[person/sam-quill]].\n\n"
        f"{LONG_WORD} end.\n\n{FENCE}\n\n- list item one\n- list item two with [[org/acme]]\n",
    )
    statuses = ("proposed", "open", "open", "doing", "done", "dropped", "open", "doing")
    for n, status in enumerate(statuses, 1):  # 8 children: the first two overdue, the rest ahead
        due = (today + dt.timedelta(days=n * 2 - 6)).isoformat()
        fields: dict[str, object] = {"status": status, "due": due, "assignee": "person/robin-vale", "urgency": "soon", "firmness": "firm"}
        await make("task", f"Task {n}: forge part {n} for Acme", f"Forge part {n}.\n", parent=project, fields=fields)
    await make("task", "Undated task", "No date.\n", fields={"status": "open"})
    await make("list", "Anvil shopping", "What to buy for the forge.\n", parent=project)
    await make(
        "doc", "Anvil brief", "The brief for [[person/robin-vale]].\n", parent=project, fields={"doc_type": "brief", "status": "working"}
    )
    await make(
        "conversation",
        "Anvil kickoff meeting",
        "Kickoff with [[person/robin-vale]] and [[person/sam-quill]].\n",
        fields={"medium": "meeting", "started_at": "2026-01-15T09:30:00", "tz": "UTC"},
    )
    decision: dict[str, object] = {"decided_by": "person/robin-vale", "source_lost": "fixture"}
    await make("decision", "Use cast steel", "Decided by Robin Vale.\n", parent=project, fields=decision)
    for n in range(1, SOURCES + 1):
        await make(
            "source", f"Source {n:03d}: anvil notes", f"Notes {n} about anvils.\n", fields={"source_type": "article" if n % 2 else "report"}
        )
    for ref, (version, body) in linked.items():
        await e.update(ref=ref, version=version, body=body)
    return written


def seed(root: Path, today: dt.date | None = None) -> tuple[Components, int]:
    """The vault under ``root``, filled: its components (the caller closes them) and the number of entities written."""
    c = open_vault(root)
    return c, asyncio.run(fill(c, today or dt.datetime.now().astimezone().date()))


def announce_when_ready(port: int) -> None:
    """Print ``URL http://127.0.0.1:<port>`` as soon as ``/healthz`` answers 200, from a thread beside the blocking server."""

    def poll() -> None:
        deadline = time.monotonic() + READY_SECONDS
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"http://{LOOPBACK}:{port}/healthz", timeout=1) as reply:
                    if reply.status == 200:
                        print(f"URL http://{LOOPBACK}:{port}", flush=True)
                        return
            except OSError:
                time.sleep(0.2)
        print(f"a2kay ui_vault: no /healthz on port {port} after {READY_SECONDS:.0f} s", file=sys.stderr, flush=True)

    threading.Thread(target=poll, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, help="keep the vault and its config in DIR (made if absent); default: a temp folder, removed on exit"
    )
    parser.add_argument("--serve", action="store_true", help="serve the vault and frontend/dist, print `URL http://127.0.0.1:<port>`")
    parser.add_argument("--port", type=int, default=0, help="with --serve: the port to bind (0: a free one)")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        root = args.out.resolve() if args.out else Path(tmp)
        if root.exists() and any(root.iterdir()):
            parser.error(f"--out {root} is not empty: the vault is made fresh, name a new or empty folder")
        root.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        c, written = seed(root)
        c.close()
        print(f"seeded {written} entities under {root} in {time.monotonic() - started:.1f} s", flush=True)
        if args.serve:
            port = args.port or free_port()
            announce_when_ready(port)
            # uvicorn stops on SIGTERM, then raises it again at the handler it replaced: with the default one the process dies
            # there, and the throwaway folder stays. Exiting from the handler lets the `with` remove it.
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            serve(INSTANCE, transport="http", host=LOOPBACK, port=port, vault_root=root / "vault", config_root=root / "config")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
