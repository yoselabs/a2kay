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
    return re.search(rb"^(?:<{7,}|\|{7,}|>{7,})(?:[ \r\n]|$)", data, flags=re.MULTILINE) is not None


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


def plain_conflicts(vault: Path, base: bytes, ours: bytes, theirs: bytes) -> list[bytes]:
    with tempfile.TemporaryDirectory(prefix="a2kay-merge-inspect-") as scratch:
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            (Path(scratch) / name).write_bytes(data)
        results: list[bytes] = []
        for style in ((), ("--diff3",), ("--zdiff3",)):
            for algorithm in ((), ("--diff-algorithm=histogram",)):
                files = (str(Path(scratch) / name) for name in ("ours", "base", "theirs"))
                results.append(git(vault, "merge-file", "-p", *style, *algorithm, *files).stdout)
        return results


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


def merge_list(origin: object, left: list[object], right: list[object]) -> list[object]:
    before: list[object] = origin if isinstance(origin, list) else []
    dropped = [item for item in before if item not in left or item not in right]
    merged = [item for item in left if item not in dropped]
    for item in right:
        if item not in merged and item not in dropped:
            merged.append(item)
    left[:] = merged
    return left


def merge_fields(base: dict[str, object], ours: dict[str, object], theirs: dict[str, object]) -> tuple[dict[str, object], int]:
    absent = object()
    result = theirs
    conflicts = 0
    for key in [*ours, *(key for key in theirs if key not in ours)]:
        left, right, origin = ours.get(key, absent), theirs.get(key, absent), base.get(key, absent)
        unchanged = (right, origin)
        if left in unchanged:
            continue
        if right == origin:
            if left is absent:
                del result[key]
            else:
                result[key] = left
        elif right is absent:
            result[key] = left
        elif left is absent:
            continue
        elif isinstance(left, list) and isinstance(right, list):
            held: list[object] = left
            published: list[object] = right
            result[key] = merge_list(origin, held, published)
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


def merge_lines(base: str, ours: str, theirs: str) -> str | None:
    with tempfile.TemporaryDirectory(prefix="a2kay-merge-section-") as scratch:
        paths: list[str] = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            path = Path(scratch) / name
            path.write_bytes(text.rstrip("\r\n").encode("utf-8") + b"\n")
            paths.append(str(path))
        result = subprocess.run(["git", "merge-file", "-p", *paths], capture_output=True, check=False)
    return None if result.returncode else result.stdout.decode("utf-8")


def both_appended(base: str, ours: str, theirs: str) -> str | None:
    origin = base.strip()
    added: list[str] = []
    for side in (theirs.strip(), ours.strip()):
        rest = side[len(origin) :]
        if not side.startswith(origin) or (origin and not rest.startswith(("\n", "\r"))):
            return None
        added.append(rest.strip("\r\n"))
    return "\n".join(part for part in (origin, *added) if part) + "\n"


def merge_rewrites(origin: str | None, left: str, right: str, *, has_base: bool) -> tuple[str, int]:
    if origin is not None:
        merged = merge_lines(origin, left, right) or both_appended(origin, left, right)
        return (right, 1) if merged is None else (merged, 0)
    if has_base:
        return right.rstrip("\r\n") + "\n\n" + left, 0
    return right, 1


def merge_section(origin: str | None, left: str | None, right: str | None, *, has_base: bool) -> tuple[str | None, int]:
    mine = None if left is None else left.strip()
    published = None if right is None else right.strip()
    original = None if origin is None else origin.strip()
    if mine in {published, original}:
        return (left if mine == published else right), 0
    if published == original or right is None:
        return left, 0
    if left is None or contains(published, mine):
        return right, 0
    if contains(mine, published):
        return left, 0
    return merge_rewrites(origin, left, right, has_base=has_base)


def merge_body(base: str | None, ours: str, theirs: str) -> tuple[str, int]:
    before = {} if base is None else sections(base)
    left_sections, right_sections = sections(ours), sections(theirs)
    values: list[str] = []
    conflicts = 0
    for key in [*left_sections, *(key for key in right_sections if key not in left_sections)]:
        chosen, count = merge_section(before.get(key), left_sections.get(key), right_sections.get(key), has_base=base is not None)
        conflicts += count
        if chosen is not None:
            values.append(chosen)
    return "".join(value + ("\n" if value and not value.endswith("\n") else "") for value in values), conflicts


def combine(ours: bytes, theirs: bytes, base: bytes | None = None) -> tuple[bytes, int, str | None]:
    if base is not None and base in {ours, theirs}:
        return (theirs if base == ours else ours), 0, None
    try:
        left, left_body = parse_record(ours)
        right, right_body = parse_record(theirs)
    except (YAMLError, ValueError):
        side = "HEAD (your Mac)" if len(ours) > len(theirs) else "MERGE_HEAD (published)"
        return (ours if len(ours) > len(theirs) else theirs), 0, side
    before: dict[str, object] = {}
    before_body: str | None = None
    if base is not None:
        try:
            before, before_body = parse_record(base)
        except (YAMLError, ValueError):
            before_body = None
    fields, field_count = merge_fields(before, left, right)
    body, section_count = merge_body(before_body, left_body, right_body)
    stream = io.StringIO()
    writer = YAML()
    writer.width = 4096
    writer.indent(mapping=2, sequence=4, offset=2)
    writer.dump(fields, stream)
    merged = ("---\n" + stream.getvalue() + "---\n" + body).encode("utf-8")
    parse_record(merged)
    return merged, field_count + section_count, None


def describe(paths: dict[str, dict[int, tuple[str, str]]]) -> str:
    return "; ".join(f"{path}: stages {','.join(str(stage) for stage in sorted(found))}" for path, found in sorted(paths.items()))


def verified(vault: Path, relpath: str) -> tuple[str, str, dict[int, tuple[str, str]]]:
    paths = unmerged(vault)
    if set(paths) != {relpath} or set(paths[relpath]) not in ({2, 3}, {1, 2, 3}):
        msg = f"Expected one conflict in the requested file, edited or added on both sides; found {describe(paths) or 'none'}"
        raise StopError(msg)
    head = required(vault, "rev-parse", "HEAD").decode("ascii").strip()
    heads = merge_head(vault).read_text(encoding="ascii").split()
    if len(heads) != 1 or not re.fullmatch(r"[0-9a-f]{40,64}", heads[0]):
        msg = "Expected exactly one MERGE_HEAD"
        raise StopError(msg)
    for stage, revision in ((2, head), (3, heads[0])):
        mode, oid = paths[relpath][stage]
        actual = required(vault, "rev-parse", f"{revision}:{relpath}").decode("ascii").strip()
        if mode not in {"100644", "100755"} or oid != actual:
            msg = "Conflict stages do not match HEAD and MERGE_HEAD"
            raise StopError(msg)
    return head, heads[0], paths[relpath]


def untouched(vault: Path, relpath: str, head: str, other: str, versions: dict[str, bytes]) -> bool:
    current = labels(versions["working.md"])
    if current == labels(conflict_blob(vault, relpath, head, other)):
        return True
    if "BASE.md" not in versions:
        return False
    candidates = plain_conflicts(vault, versions["BASE.md"], versions["HEAD.md"], versions["MERGE_HEAD.md"])
    return current in [labels(candidate) for candidate in candidates]


def inspect(vault: Path, relpath: str) -> tuple[dict[str, bytes], bytes, int, str | None]:
    head, other, stages = verified(vault, relpath)
    versions = {"HEAD.md": required(vault, "show", f"{head}:{relpath}"), "MERGE_HEAD.md": required(vault, "show", f"{other}:{relpath}")}
    if 1 in stages:
        versions["BASE.md"] = required(vault, "cat-file", "blob", stages[1][1])
    versions["working.md"] = current = (vault / relpath).read_bytes()
    merged, count, fallback = combine(versions["HEAD.md"], versions["MERGE_HEAD.md"], versions.get("BASE.md"))
    if has_markers(merged):
        msg = "The proposed result still contains conflict markers"
        raise StopError(msg)
    if current != merged and not untouched(vault, relpath, head, other, versions):
        msg = "The working file was edited by hand; refusing to overwrite it"
        raise StopError(msg)
    return versions, merged, count, fallback


def backup_versions(versions: dict[str, bytes]) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    backup = Path.home() / ("a2kay-conflict-backup-" + stamp)
    backup.mkdir(mode=0o700)
    for name, data in versions.items():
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
        versions, merged, count, fallback = inspect(self.vault, self.relpath)
        current = versions["working.md"]
        self.backup = backup_versions(versions)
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
    parser = argparse.ArgumentParser(description="Back up and resolve one untouched record conflict, then ask a2kay to sync.")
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
