## Why

The history refuse-list (ADR 0040 D5) refuses any file whose name contains `token` or `secret`. Knowledge notes hit it: the secret-scanning research, token-cost claims, and 11 files of the new-researches import. Their writes succeed on disk and are never committed; only the history status says so. Bead a2kay-oub; Alex chose option A on 2026-10-02.

## What Changes

- A vault note — an indexable markdown file outside any attachments folder — is not refused for `*secret*` or `*token*` in its name. A note is text the owner chose to write, not a credential file.
- `.env*`, `.envrc`, `credentials*`, `*.pem`, `*.key`, `id_rsa*` stay refused everywhere, notes included; attachments and loose files keep the whole list.

## Capabilities

### Modified Capabilities
- `vault-history`: the refuse-list spares notes for the two content-word patterns.

## Impact

`src/a2kay/services/history.py` (`refused`). Every staging path calls it, so verb commits, the watcher, boot recovery and the sweep change together.
