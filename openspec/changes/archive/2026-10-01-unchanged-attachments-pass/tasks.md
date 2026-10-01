## 1. Unchanged attachments pass

- [x] 1.1 Tests in `tests/routers/test_entity_wire_mapping.py`: a different list is refused; the read's frontmatter sent back with one field changed succeeds; sent back unchanged reports `changed: false` and publishes nothing
- [x] 1.2 `entity.update` compares an `attachments` key with the stored attachments; equal → dropped, else `server_owned_key`; `make check`
