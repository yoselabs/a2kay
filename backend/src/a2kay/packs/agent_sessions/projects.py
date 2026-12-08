"""Which project a session belongs to: the job config's map, applied to the session's git remote or working folder.

A key is a git remote (``github.com/acme/widgets``, ``.git`` and the scheme optional) or a folder prefix. The longest
matching folder wins; a remote beats a folder. A session nothing matches has no project and is listed in the job output.
"""

from __future__ import annotations

import re
from pathlib import Path

_REMOTE = re.compile(r"^\s*url\s*=\s*(?P<url>\S+)", re.MULTILINE)


def normalise_remote(url: str) -> str:
    """``git@github.com:acme/widgets.git`` and ``https://github.com/acme/widgets`` are one remote: ``github.com/acme/widgets``."""
    text = url.strip().split("://", 1)[-1]
    host, _, rest = text.partition("/")
    text = f"{host.split('@')[-1]}/{rest}" if rest or "@" in host else text
    text = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", text)  # scp-like `host:path`
    return re.sub(r"\.git$", "", text).strip("/").lower()


def remote_of(cwd: str | None) -> str | None:
    """The origin remote of the repository at ``cwd`` on this machine, read from ``.git/config``; ``None`` when it is not here."""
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
    """The project ref the map gives this working folder, or ``None``.

    ``local=False`` is a session from another machine: its folder is not on this disk, so only the folder prefixes of the map apply
    (list the other machine's own paths, ``/home/robin/acme``); a git remote cannot be read from here.
    """
    if not mapping or not cwd:
        return None
    remote = remote_of(cwd) if local else None
    remotes = {normalise_remote(k): v for k, v in mapping.items() if "/" in k and not k.startswith(("/", "~"))}
    if remote is not None and remote in remotes:
        return remotes[remote]
    folders = {k.rstrip("/"): v for k, v in mapping.items() if k.startswith(("/", "~"))}
    best = max((k for k in folders if cwd == k or cwd.startswith(k + "/")), key=len, default=None)
    return folders[best] if best else None
