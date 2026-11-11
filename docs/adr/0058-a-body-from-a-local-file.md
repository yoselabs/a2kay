---
id: 0058
title: A write takes its body from a local file under the attach guard and returns the body's hash
statement: create and update take body_file={local_file, strip_front_matter}, read under the attach guard (same host, vault and attach folders, UTF-8 up to 2 MiB); the result carries body_sha256.
concerns: [attachments]
status: proposed
decided_by: agent
updated: 2026-10-18
---

# 0058 — A write takes its body from a local file under the attach guard and returns the body's hash

## Context

The first real filing job (a2kay-6x01) spent about 70% of an import session's tokens retyping transcripts and briefs
through `body`, and agents turned large files into pointer bodies to avoid it. The file was already on the machine the
server runs on; `attach.local_file` could store it, but only as an attachment, never as the body.

## Decision

1. **`body_file={local_file, strip_front_matter}`** on `create` and `update`, its own argument beside `body` and
   `edits`, not a second shape of `body`. Exactly one of `body`, `edits` and `body_file` per call; a `body_file` is a
   whole body, so it is refused with the version of a partial read, as `body` is.
2. **The same guard as `attach.local_file`, one policy for every path a client names** (ADR 0034 clause 1): the
   argument exists only on a same-host server (stdio, or a loopback bind) and is left out of the schema otherwise;
   the path, after `..` and symlinks, must sit in the vault, an `A2KAY_ATTACH_DIRS` folder (default `~/Workspaces`
   and `~/Downloads`) or the inbox folder; a secret file's name is refused; a directory or device is refused before
   it is opened.
3. **UTF-8 text up to 2 MiB.** The text becomes Markdown in the entity's own file, read and indexed whole. A binary
   file, bytes that are not UTF-8, or a file past the cap is refused with the attach to use instead.
4. **`strip_front_matter`** (default false) leaves out a leading `---` block, parsed by the same reader as an entity
   file; front matter that does not parse is refused rather than guessed. False by default: the body is the file,
   unless the agent asks for less.
5. **`body_sha256`** in the result: the SHA-256 of the body as stored, what `read` returns. Present only on a
   `body_file` write, so the lean result stays lean for every other write.

## Rejected

- `body` as either text or `{local_file, …}`: the remote gate drops whole arguments from the schema; a union would
  need its type rewritten per binding, and an off-host client would still see the object shape.
- A separate allow-list for bodies: two lists drift, and the attach folders already state where a client's files may
  be read from.
- Reading any path the server can open: one prompt-injected call would put `~/.ssh/config` into a synced git vault,
  whose history keeps it after a delete (attach-allowlist).
- No size cap: a body is held in memory, written into one file and indexed whole; past 2 MiB it is an attachment
  read by lines through its projection.

## History

- 2026-10-18: proposed (agent, a2kay-6x01.1); the owner decides whether it is accepted.
- 2026-11-11: owner (a2kay-ba8o.40): the folders a file may be read from stay an explicit allowlist, one rule for attach and
  `body_file`, agents and non-agents alike: the vault, `~/Workspaces`, `~/Downloads`, `A2KAY_ATTACH_DIRS`, the inbox and
  calls folders, Claude Code's scratchpads (`/tmp/claude-<uid>/*/*/scratchpad`) and Codex's task checkouts
  (`~/.codex/worktrees/*/*`). Not a home-wide rule (`~/.ssh/config`, `~/.kube/config` and `~/.bash_history` are no
  secret file *names*), not all of `/tmp`, not `~/.codex` as a whole, not `~/Documents`. The secret-name guard and
  symlink and `..` resolution are unchanged; a refusal names the folders and the scratch patterns.
