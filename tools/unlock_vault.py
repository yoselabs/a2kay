# /// script
# requires-python = ">=3.11"
# dependencies = ["ruamel.yaml>=0.18,<0.19"]
# ///
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError


class StopError(Exception):
    pass


def say(message: str) -> None:
    sys.stdout.write(message + "\n")


def git(vault: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    env.update(extra_env or {})
    return subprocess.run(["git", "--no-optional-locks", "-C", str(vault), *args], capture_output=True, env=env, check=False)


def required(vault: Path, *args: str, extra_env: dict[str, str] | None = None) -> bytes:
    result = git(vault, *args, extra_env=extra_env)
    if result.returncode:
        msg = "Git could not verify the expected repository state"
        raise StopError(msg)
    return result.stdout


def merge_head(vault: Path) -> Path:
    path = os.fsdecode(required(vault, "rev-parse", "--git-path", "MERGE_HEAD")).strip()
    return vault / path


def unmerged(vault: Path) -> dict[str, dict[int, tuple[str, str]]]:
    paths: dict[str, dict[int, tuple[str, str]]] = {}
    for row in required(vault, "ls-files", "--unmerged", "-z").split(b"\0"):
        if row:
            info, path = row.split(b"\t", 1)
            mode, oid, stage = info.decode("ascii").split()
            paths.setdefault(os.fsdecode(path), {})[int(stage)] = (mode, oid)
    return paths


def labels(data: bytes) -> bytes:
    return re.sub(rb"^(<{7,}|\|{7,}|>{7,})(?: [^\r\n]*)?(?=\r?$)", rb"\1", data, flags=re.MULTILINE)


def has_markers(data: bytes) -> bool:
    return re.search(rb"^(?:<{7,}|\|{7,}|>{7,}|={7,})(?:[ \r\n]|$)", data, flags=re.MULTILINE) is not None


def conflict_blob(vault: Path, relpath: str, head: str, other: str) -> bytes:
    objects = os.fsdecode(required(vault, "rev-parse", "--git-path", "objects")).strip()
    with tempfile.TemporaryDirectory(prefix="a2kay-merge-inspect-") as scratch:
        env = {"GIT_OBJECT_DIRECTORY": scratch, "GIT_ALTERNATE_OBJECT_DIRECTORIES": str((vault / objects).resolve())}
        result = git(vault, "merge-tree", "--write-tree", head, other, extra_env=env)
        tree = result.stdout.splitlines()[0].decode("ascii") if result.returncode in {0, 1} and result.stdout else ""
        if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
            msg = "Git could not recreate the conflict"
            raise StopError(msg)
        return required(vault, "show", f"{tree}:{relpath}", extra_env=env)


def parse_record(data: bytes) -> tuple[dict[str, object], str]:
    text = data.decode("utf-8")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)(.*)\Z", text, re.DOTALL)
    if match is None:
        msg = "Missing frontmatter"
        raise ValueError(msg)
    fields: dict[str, object] = YAML().load(match[1])
    if not isinstance(fields, dict) or not all(isinstance(key, str) for key in fields):
        msg = "Frontmatter must be a mapping"
        raise ValueError(msg)
    return fields, match[2]


def contains(left: object, right: object) -> bool:
    return left == right or (isinstance(left, str) and isinstance(right, str) and right in left)


def timestamp(value: object) -> datetime:
    parsed = datetime.fromisoformat(str(value))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def merge_fields(ours: dict[str, object], theirs: dict[str, object]) -> tuple[dict[str, object], int]:
    result = theirs
    conflicts = 0
    for key, left in ours.items():
        if key not in theirs:
            result[key] = left
            continue
        right = theirs[key]
        if left == right:
            continue
        if isinstance(left, list) and isinstance(right, list):
            held: list[object] = left
            published: list[object] = right
            for item in published:
                if item not in held:
                    held.append(item)
            result[key] = held
        elif key in {"created", "updated"}:
            result[key] = sorted((left, right), key=timestamp)[key == "updated"]
        elif contains(left, right):
            result[key] = left
        else:
            conflicts += int(not contains(right, left))
    return result, conflicts


def sections(body: str) -> dict[tuple[str, int], str]:
    matches = list(re.finditer(r"^##[ \t]+[^\r\n]*(?:\r?\n|$)", body, re.MULTILINE))
    result = {("", 0): body[: matches[0].start()] if matches else body}
    counts: dict[str, int] = {}
    for index, match in enumerate(matches):
        title = match[0].strip()
        counts[title] = counts.get(title, 0) + 1
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        result[title, counts[title]] = body[match.start() : end]
    return result


def merge_body(ours: str, theirs: str) -> tuple[str, int]:
    result = sections(ours)
    conflicts = 0
    for key, right in sections(theirs).items():
        left = result.get(key, "")
        if contains(left.strip(), right.strip()):
            continue
        conflicts += int(not contains(right.strip(), left.strip()))
        result[key] = right
    return "".join(value + ("\n" if value and not value.endswith("\n") else "") for value in result.values()), conflicts


def combine(ours: bytes, theirs: bytes) -> tuple[bytes, int, str | None]:
    try:
        left, left_body = parse_record(ours)
        right, right_body = parse_record(theirs)
    except (YAMLError, ValueError):
        side = "HEAD (your Mac)" if len(ours) > len(theirs) else "MERGE_HEAD (published)"
        return (ours if len(ours) > len(theirs) else theirs), 0, side
    fields, field_count = merge_fields(left, right)
    body, section_count = merge_body(left_body, right_body)
    stream = io.StringIO()
    writer = YAML()
    writer.width = 4096
    writer.indent(mapping=2, sequence=4, offset=2)
    writer.dump(fields, stream)
    merged = ("---\n" + stream.getvalue() + "---\n" + body).encode("utf-8")
    parse_record(merged)
    return merged, field_count + section_count, None


def inspect(vault: Path, relpath: str) -> tuple[bytes, bytes, bytes, bytes, int, str | None]:
    paths = unmerged(vault)
    if set(paths) != {relpath} or set(paths[relpath]) != {2, 3}:
        msg = "Expected exactly the requested add/add conflict, with stages 2 and 3"
        raise StopError(msg)
    head = required(vault, "rev-parse", "HEAD").decode("ascii").strip()
    heads = merge_head(vault).read_text(encoding="ascii").split()
    if len(heads) != 1 or not re.fullmatch(r"[0-9a-f]{40,64}", heads[0]):
        msg = "Expected exactly one MERGE_HEAD"
        raise StopError(msg)
    other = heads[0]
    for stage, revision in ((2, head), (3, other)):
        mode, oid = paths[relpath][stage]
        actual = required(vault, "rev-parse", f"{revision}:{relpath}").decode("ascii").strip()
        if mode not in {"100644", "100755"} or oid != actual:
            msg = "Conflict stages do not match HEAD and MERGE_HEAD"
            raise StopError(msg)
    ours = required(vault, "show", f"{head}:{relpath}")
    theirs = required(vault, "show", f"{other}:{relpath}")
    current = (vault / relpath).read_bytes()
    merged, count, fallback = combine(ours, theirs)
    if has_markers(merged):
        msg = "The proposed result still contains conflict markers"
        raise StopError(msg)
    if current != merged and labels(current) != labels(conflict_blob(vault, relpath, head, other)):
        msg = "The working file was edited by hand; refusing to overwrite it"
        raise StopError(msg)
    return ours, theirs, current, merged, count, fallback


def backup_versions(ours: bytes, theirs: bytes, current: bytes) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    backup = Path.home() / ("a2kay-conflict-backup-" + stamp)
    backup.mkdir(mode=0o700)
    for name, data in (("HEAD.md", ours), ("MERGE_HEAD.md", theirs), ("working.md", current)):
        with (backup / name).open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    say(f"Originals saved in {backup}")
    return backup


def replace_file(path: Path, data: bytes) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".a2kay-unlock-", delete=False) as stream:
            temporary = stream.name
            os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def ahead(vault: Path) -> int | None:
    result = git(vault, "rev-parse", "--verify", "--quiet", "@{upstream}")
    if result.returncode:
        return None
    return int(required(vault, "rev-list", "--count", "@{upstream}..HEAD"))


def sync(vault: Path, executable: str) -> None:
    env = dict(os.environ, A2KAY_VAULT=str(vault))
    result = subprocess.run([executable, "sync"], cwd=vault, env=env, capture_output=True, check=False)
    state = None
    try:
        payload = json.loads(result.stdout)
        state = payload.get("state") if isinstance(payload, dict) else None
    except ValueError:
        pass
    suffix = f", state {state}" if isinstance(state, str) and re.fullmatch(r"[a-z_]{1,40}", state) else ""
    say(f"a2kay sync exit status {result.returncode}{suffix}")


def validate_path(vault: Path, relpath: str) -> Path:
    relative = Path(relpath)
    path = vault / relative
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != relpath or path.suffix.lower() != ".md":
        msg = "RELPATH must be a normalized relative Markdown path inside the vault"
        raise StopError(msg)
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        msg = "The requested file must be a regular file, without symlink components"
        raise StopError(msg)
    root = os.fsdecode(required(vault, "rev-parse", "--show-toplevel")).strip()
    if Path(root).resolve() != vault:
        msg = "VAULT must be the repository root"
        raise StopError(msg)
    return path


def finish(vault: Path, backup: Path | None) -> int:
    if merge_head(vault).exists() or unmerged(vault):
        say(f"STILL LOCKED: a2kay sync has not completed the merge; nothing lost, originals in {backup or 'the vault Git history'}")
        return 1
    remaining = ahead(vault)
    if remaining is None:
        say("UNLOCKED, NOT YET SYNCED: configure an upstream, then run a2kay sync")
        return 1
    if remaining:
        say("UNLOCKED, NOT YET SYNCED: check remote access, then run a2kay sync")
        return 1
    say("UNLOCKED AND SYNCED")
    return 0


class Unlock:
    def __init__(self, vault: Path, relpath: str) -> None:
        self.vault = vault
        self.relpath = relpath
        self.backup: Path | None = None

    def prepare(self) -> None:
        path = validate_path(self.vault, self.relpath)
        ours, theirs, current, merged, count, fallback = inspect(self.vault, self.relpath)
        self.backup = backup_versions(ours, theirs, current)
        say(f"{count} fields/sections differed; your Mac's version of those is in the backup")
        if fallback:
            say(f"Frontmatter could not be parsed; kept the longer whole version from {fallback}")
        if path.read_bytes() != current:
            msg = "The file changed during inspection; retry after stopping other writers"
            raise StopError(msg)
        if current != merged:
            replace_file(path, merged)

    def run(self) -> int:
        root = os.fsdecode(required(self.vault, "rev-parse", "--show-toplevel")).strip()
        if Path(root).resolve() != self.vault:
            msg = "VAULT must be the repository root"
            raise StopError(msg)
        executable = shutil.which("a2kay")
        if executable is None:
            msg = "a2kay is not on PATH"
            raise StopError(msg)
        if merge_head(self.vault).exists():
            self.prepare()
        elif unmerged(self.vault):
            msg = "Unmerged paths exist without MERGE_HEAD"
            raise StopError(msg)
        sync(self.vault, executable)
        if ahead(self.vault):
            sync(self.vault, executable)
        return finish(self.vault, self.backup)

    def failure(self, error: BaseException) -> int:
        reason = str(error) if isinstance(error, StopError) else "Inspection or sync was interrupted or failed; retry after checking access"
        try:
            unlocked = not merge_head(self.vault).exists() and not unmerged(self.vault)
        except (StopError, OSError):
            unlocked = False
        if unlocked:
            say(f"UNLOCKED, NOT YET SYNCED: {reason}; check access and run a2kay sync again")
            return 1
        location = str(self.backup) if self.backup else "the unchanged working file and vault Git history (no backup needed)"
        say(f"STILL LOCKED: {reason}; nothing lost, originals in {location}")
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up and resolve one untouched add/add record conflict, then ask a2kay to sync.")
    parser.add_argument("vault", type=Path, help="vault Git repository root")
    parser.add_argument("relpath", help="conflicted Markdown path relative to the vault")
    args = parser.parse_args(argv)
    attempt = Unlock(args.vault.expanduser().resolve(), args.relpath)
    try:
        return attempt.run()
    except (StopError, OSError, ValueError, YAMLError, KeyboardInterrupt) as error:
        return attempt.failure(error)


if __name__ == "__main__":
    raise SystemExit(main())
