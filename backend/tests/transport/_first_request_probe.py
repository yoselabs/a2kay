from __future__ import annotations

import json
import os
import socket
import sys
import threading
import urllib.request
from pathlib import Path

os.environ["A2KAY_FAKE_MODELS"] = "1"

from a2kay.__main__ import main
from a2kay.serve import HttpServer
from a2kay.transport.readiness import Readiness

root = Path(sys.argv[1])
vault, config = root / "vault", root / "config"
main(["--vault", str(vault), "--config", str(config), "init"])
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
readiness, ready = Readiness(), threading.Event()
_ = readiness.subscribe(lambda event, _stage: ready.set() if event == "ready" else None)
server = HttpServer("kay-demo", readiness=readiness, port=port, vault_root=vault, config_root=config)
threading.Thread(target=server.run, daemon=True).start()
assert ready.wait(120), "the server was not ready"

before = set(sys.modules)
headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def post(payload: dict[str, object], session: str | None = None) -> str | None:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp/",
        data=json.dumps(payload).encode(),
        headers={**headers, **({"mcp-session-id": session} if session else {})},
    )
    with opener.open(request, timeout=60) as response:
        _ = response.read()
        return str(response.headers.get("mcp-session-id") or "") or None


init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "probe", "version": "1"}}
session = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": init})
_ = post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
_ = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session)
for n, (name, args) in enumerate([("intro", {}), ("find", {"text": "alpha"}), ("read", {"ref": "alpha"})], start=3):
    _ = post({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": args}}, session)

stdlib = sys.stdlib_module_names
new = sorted(m for m in set(sys.modules) - before if m.split(".")[0] not in stdlib and not m.startswith(("a2kay", "_")))
print(json.dumps(new))
server.stop()
