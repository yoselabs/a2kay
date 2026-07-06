## REMOVED Requirements

### Requirement: Upload attachment creates stub plus binary

**Reason**: The `entity.upload` verb was removed by attachment-projection. Inline-bytes ingest now rides `entity.create(file=)` / `entity.update(file=)` (the `path` mode was dropped), and is owned by the `entity-attachments` capability ("create and update attach inline bytes, guarded" + "Storing a source attachment on a projecting kind marks the entity pending", explicitly the ingest replacement for the removed `upload` verb). This requirement described a verb that no longer exists.

### Requirement: Download returns binary

**Reason**: The download contract is now owned in full by `entity-attachments` ("download is node-scoped, named, and format-shaped": bytes under the 1 MiB wire ceiling, `format="link"` → resource_link, ambiguous/no_attachment) and `resource-retrieval` (resource_link, `fetch_resource`, wire ceiling, out-of-vault refusal). This requirement was stale — it claimed `format="link"` returns `not_implemented`, which surface-hardening replaced with a resource_link. The out-of-vault boundary refusal it specified is re-covered by `resource-retrieval`'s `fetch_resource` refusal scenario, so no coverage is lost.
