## REMOVED Requirements

### Requirement: The owner deletes files no store can read

**Reason**: every instance on the owner's machine was opened after the stores moved to SQLite;
the cleanup runs on each start for files that no longer appear.
**Migration**: an instance still holding a `*.duckdb` or `audit.sqlite` file has it deleted by hand.
