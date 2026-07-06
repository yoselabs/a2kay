## REMOVED Requirements

### Requirement: Upload is dual-mode (inline bytes XOR local path)

**Reason**: The `entity.upload` verb was removed by attachment-projection, and its `path` mode (an absolute local filesystem path the server reads directly) was dropped entirely — `entity.create` / `entity.update` accept only inline `file` bytes (confirmed in `routers/entity.py`). Inline-bytes ingest is owned by the `entity-attachments` capability. This requirement described a verb and a mode that no longer exist.
