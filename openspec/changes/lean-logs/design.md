## Context

Main at 3dc1330 (sqlite-graph-and-logs archived). `AuditStore` is a SQLite table in
`audit.sqlite`, opened through `services/sqlite_sidecar.py`; its first open copies rows from an
old `audit.duckdb` through `services/legacy_duckdb.py`, the only module that imports `duckdb`.
`RunHistoryStore` does the same for `runs.duckdb`. A CLI read verb beside a running owner
(`build_components(reader=True)`) opens `audit.sqlite` normally and appends its own row.

Two readers: `FeedbackStore._recent_audit` (rows in the last few minutes, capped) and
`AdminRouter.audit_log` (CLI-only; filter by verb, principal, result prefix; newest first).

## Goals / Non-Goals

**Goals:**
- No `duckdb` anywhere: code, dependency, import contract.
- The audit log as a plain append-only file whose write costs less than the SQLite insert it
  replaces, bounded in size without a cleanup job.
- Both readers unchanged in what they return.

**Non-Goals:**
- Keeping old audit or run rows.
- Moving run history off SQLite.
- Tamper resistance, `fsync` per line, or a cross-machine log.

## Decisions

### D1. One JSON object per line, the entry model is the codec

`AuditEntry` becomes a pydantic model. A line is `entry.model_dump_json(fallback=json_fallback)`
plus `\n`; a read is `AuditEntry.model_validate_json(line)`. Fields and their order are today's
row: `ts`, `instance`, `principal`, `session_id`, `verb`, `args_redacted`, `result`,
`latency_ms`, `trace_id`, `schema_version`. `ts` is UTC ISO 8601 (`...Z`) and reads back
UTC-aware. `schema_version` stays `2`: the record has the same fields; only the container
changed. The redaction rules are unchanged — they run before the entry exists.

### D2. Size rotation: five files of 5 MiB

The writer keeps the byte size of `audit.jsonl` in memory (seeded by `stat` at open). Before
an append that would take the file past 5 MiB (5 × 1024 × 1024 bytes), it closes the file and
shifts: `audit.jsonl.3` → `.4` (replacing the oldest), …, `audit.jsonl` → `.1`, then opens a
new `audit.jsonl`. Five files are kept, at most about 25 MiB. One line is never split across
files. A line on its own larger than the limit is still written (into a fresh file).

Rejected: rotation by day (unbounded size on a busy day); a `logging.handlers.RotatingFileHandler`
(a logger hierarchy, a formatter and a lock for one call site, and its `shouldRollover` seeks and
stats on every record).

### D3. Append and flush, no fsync

`append` writes one `bytes` line to a file opened in append mode and flushes it — one `write(2)`
per call, on the event loop like the SQLite insert was. No `fsync`: losing the last lines in a
power cut is logging loss, which the spec already accepts. A torn last line is skipped by readers
(D5).

Measured (Apple M-series laptop, APFS, 10,000 appends of a 350-byte `entity.update` entry, two
runs): JSON line p50 4.7-5.1 µs, p99 10.6-13.3 µs; the SQLite insert it replaces (same table and
indexes, WAL, `synchronous=NORMAL`) p50 22.0 µs, p99 61 µs. About 4x cheaper on the event loop.
A read is not: `query(limit=100)` over 10,000 lines (3.5 MB) takes 62-68 ms, so a CLI read with no
window over a full 25 MiB set is about half a second, and the feedback trail (one 5 MiB file at
most) under 100 ms.

### D4. One writer: the owner

Only the process holding the owner lock appends. `AuditStore.open(path, read_only=True)` — the
reader path in `app._open_reader_stores` — returns a store whose `append` does nothing: the
emitter still wraps every verb, and a raise there would fail the verb. So a CLI read verb run
beside a server is not recorded. This removes the only second writer, so rotation never races
another appender, and needs no lock.

Rejected: letting the reader append with `O_APPEND` and never rotate — small appends are
atomic on a local file system, but a reader that opened `audit.jsonl` just before the owner
rotated it would write into `audit.jsonl.1`, and the rule "one process writes" is simpler to hold.

### D5. Readers scan newest first and tolerate damage

`query(verb, principal, result_prefix, since, until, limit)` reads `audit.jsonl`, then
`audit.jsonl.1` … `.4`. A file that does not exist (not yet rotated, or rotated away mid-read)
is skipped. A line that does not parse as an entry is skipped. Lines are appended in time order
within a process, so once a file's first entry is older than `since`, older files are not read.
Matches are sorted newest first and cut to `limit`. The feedback trail asks for a window of a
few minutes, so it reads the current file and at most one more. Each file is at most 5 MiB, so
a full read is bounded.

### D6. Leftovers are deleted on the owner's start

`derived_store.remove_leftovers(derived_root)` deletes, in the instance's derived-data
directory, every file whose name contains `.duckdb` (the store, `.wal`, `.migrated`,
`.migrated-<stamp>`, `.rebuild`, `.corrupt-<stamp>`) and `audit.sqlite`, `audit.sqlite-wal`,
`audit.sqlite-shm`. It replaces the per-store `remove(legacy_graph_db)` /
`remove(legacy_search_db)` calls and runs only in `_open_owned_stores`; a reader deletes
nothing. `.corrupt-*` copies of DuckDB files go too: nothing can open them without DuckDB.
`.corrupt-*` copies of the SQLite stores are untouched.

### D7. Run history keeps SQLite

`RunHistoryStore.open(path)` loses `legacy=` and nothing else. It and the graph and search
stores remain the consumers of `services/sqlite_sidecar.py` (three, not four), which matters for
the shelf promotion of that module.

### D8. The CLI read takes a time window

`admin.audit_log` gains `since` and `until` (ISO 8601), parsed by the helper `feedback_list`'s
`since` already uses: a value that does not parse is an `InvalidArgumentError`. The helper now
reads a naive value as UTC — before, a date-only `since` compared a naive datetime with the
records' aware ones and raised `TypeError`.

## Risks / Trade-offs

- Audit history before the upgrade is gone → Alex's decision; the spec has never promised
  retention, and run history is rebuilt by the next runs.
- A CLI read beside a server leaves no trace → it changes nothing; every write still runs in
  the owner and is recorded.
- Readers parse up to 25 MiB for a query with no time window → only the CLI-only `audit-log`
  does that, and `limit` does not shorten the scan. Acceptable at this size.

## Migration Plan

None by design. The first owner start after the upgrade deletes the old files; `audit.jsonl`
starts empty. Rollback to the previous release would find no `audit.sqlite` and start an empty
one.
