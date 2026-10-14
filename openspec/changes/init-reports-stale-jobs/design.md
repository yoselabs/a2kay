## Decisions

- **Report, do not overwrite, by default.** The vault copy is the owner's code (trust hashes it; editing a job
  is allowed). No record says what a copy looked like when it was shipped, so a stale copy and an edited one
  look the same. A silent overwrite would destroy edits, so the default only reports.
- **`--refresh-jobs` is the explicit yes.** One flag replaces every differing bundled job copy. Git history
  keeps the old text. Only jobs a2kay ships are compared; a job the owner added, or a bundled job the vault
  never installed, is not touched.
- **Trust.** Init never grants or revokes trust (it is machine-local, ADR 0018). Its output says the grant no
  longer matches once a job changes, and to run `a2kay admin trust_vault`.
- **Dry run** runs the same step on the copy, so it lists the files and says which jobs are stale.
