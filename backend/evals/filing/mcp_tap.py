"""A logging tap between an MCP client and a stdio server: `mcp_tap.py --calls F --out F -- <server command>`.

The MCP cohort has no wrapper to log its calls, so the client's `.mcp.json` starts the server through
this tap. It forwards every newline-delimited JSON-RPC message untouched and writes each `tools/call`
in the format the CLI wrapper writes (see measure.py): `calls.log` gets the tool name and its JSON
arguments, `out.log` a `=== rc=<0|1> args=<tool> <json>` block with the result text (rc 1 when the
result is an error). Standard library only: it runs as a plain script.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import cast


def result_text(message: dict[str, object]) -> tuple[int, str]:
    """(rc, text) of a JSON-RPC response to `tools/call`: 1 when the result or the protocol said error."""
    if "error" in message:
        return 1, json.dumps(message["error"], ensure_ascii=False)
    result = cast("dict[str, object]", message.get("result") or {})
    parts = [c.get("text", "") for c in cast("list[object]", result.get("content", [])) if isinstance(c, dict)]
    return (1 if result.get("isError") else 0), "\n".join(parts)


def call_line(name: str, arguments: dict[str, object]) -> list[str]:
    return [name, json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))]


def log_call(calls: Path, out: Path, argv: list[str], rc: int, text: str) -> None:
    with calls.open("a", encoding="utf-8") as f:
        f.write("".join(a + "\0" for a in argv) + "\n")
    with out.open("a", encoding="utf-8") as f:
        f.write(f"=== rc={rc} args={' '.join(argv).replace(chr(10), chr(92) + 'n')}\n{text}\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("server", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.server[1:] if args.server[:1] == ["--"] else args.server
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    pending: dict[object, list[str]] = {}
    lock = threading.Lock()

    def upstream() -> None:
        for line in sys.stdin:
            try:
                msg = json.loads(line)
                if msg.get("method") == "tools/call" and "id" in msg:
                    params = msg.get("params", {})
                    with lock:
                        pending[msg["id"]] = call_line(params.get("name", "?"), params.get("arguments") or {})
            except ValueError:
                pass
            child.stdin.write(line)  # type: ignore[union-attr]
            child.stdin.flush()  # type: ignore[union-attr]
        child.stdin.close()  # type: ignore[union-attr]

    threading.Thread(target=upstream, daemon=True).start()
    for line in child.stdout:  # type: ignore[union-attr]
        try:
            msg = json.loads(line)
            with lock:
                called = pending.pop(msg.get("id"), None) if ("result" in msg or "error" in msg) else None
            if called:
                rc, text = result_text(msg)
                log_call(args.calls, args.out, called, rc, text)
        except ValueError:
            pass
        sys.stdout.write(line)
        sys.stdout.flush()
    return child.wait()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
