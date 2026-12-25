"""``a2kay owner-update``: parse its flags and run :mod:`a2kay.owner.update` on this checkout."""

from __future__ import annotations

import argparse
import sys

from a2kay.cli.commands import OWN_COMMANDS, own_args
from a2kay.core.ports import DEFAULT_PORT
from a2kay.owner import update
from a2kay.owner.login_item import LoginItemError


def run_owner_update(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="a2kay owner-update", description=OWN_COMMANDS["owner-update"])
    parser.add_argument("--instance", default="default", help="the instance whose login item to restart")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the port its server answers on")
    parser.add_argument("--wait", type=float, default=update.DEFAULT_WAIT, help="seconds the restarted server has to be ready")
    args = parser.parse_args(own_args(argv, "owner-update"))
    try:
        update.update(update.find_checkout(), update.this_machine(print), instance=args.instance, port=args.port, wait=args.wait)
    except (update.UpdateError, LoginItemError) as exc:
        print(f"a2kay: update stopped: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
