from __future__ import annotations

import re
from pathlib import Path

_REMOTE = re.compile(r"^\s*url\s*=\s*(?P<url>\S+)", re.MULTILINE)


def normalise_remote(url: str) -> str:
    text = url.strip().split("://", 1)[-1]
    host, _, rest = text.partition("/")
    text = f"{host.split('@')[-1]}/{rest}" if rest or "@" in host else text
    text = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", text)
    return re.sub(r"\.git$", "", text).strip("/").lower()


def remote_of(cwd: str | None) -> str | None:
    if not cwd:
        return None
    start = Path(cwd)
    for folder in (start, *start.parents):
        config = folder / ".git" / "config"
        if config.is_file():
            found = _REMOTE.search(config.read_text(encoding="utf-8", errors="replace"))
            return normalise_remote(found["url"]) if found else None
    return None


def project_for(mapping: dict[str, str], cwd: str | None, *, local: bool = True) -> str | None:
    if not mapping or not cwd:
        return None
    remote = remote_of(cwd) if local else None
    remotes = {normalise_remote(k): v for k, v in mapping.items() if "/" in k and not k.startswith(("/", "~"))}
    if remote is not None and remote in remotes:
        return remotes[remote]
    folders = {k.rstrip("/"): v for k, v in mapping.items() if k.startswith(("/", "~"))}
    best = max((k for k in folders if cwd == k or cwd.startswith(k + "/")), key=len, default=None)
    return folders[best] if best else None
