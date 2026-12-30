# Switching on the record sync merge

How to switch [the record merge](conflict-strategy.md) on for a vault two servers share, check it, and go back.
The switch is `A2KAY_SYNC_MERGE=records` in the server process's environment. Anything else is off, and off is the default.
Switching it on for a real vault is the owner's decision.

## Before

1. Both servers run the same build, one that keeps the failure history described below.
2. One day with no failed syncs on either (see [Seeing failed syncs](#seeing-failed-syncs)).
3. `a2kay admin history_status` on both: state `ok`, `unpushed` 0, nothing `conflicted`, no alerts.
4. Note the vault remote's HEAD commit as a reference point.

## Order

Switch both within a few minutes.

**Shared server (container).** Add the literal line `A2KAY_SYNC_MERGE: records` to the service's `environment` in
`deploy/compose.yml` and merge it; the merge deploys. Do not write it as a `${…}` variable: the homelab refuses a compose
variable its stack does not declare, and the whole deploy fails. Check: `docker exec <a2kay container> printenv A2KAY_SYNC_MERGE`.

**Mac (login item).** Right after:

```sh
/usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:A2KAY_SYNC_MERGE string records" \
  ~/Library/LaunchAgents/dev.a2kay.menubar.plist
a2kay owner-login-item stop && a2kay owner-login-item start
```

A restart (`owner-update` does one) does not reread an edited plist, so stop and start. A later
`owner-login-item install` keeps the setting. Check: `launchctl print gui/$(id -u)/dev.a2kay.menubar | grep SYNC_MERGE`.

## While only one server is switched

The trial did not cover this. It is safe but not fully protective.

- Whichever server syncs a diverged history uses its own method. The other one still does the text merge and can lock.
- Only the switched server writes job claims to the remote, so both can still run the same job.
- Commits from the other server carry no edit-time or paid-job marks. A clash then keeps the version already on the
  remote and files an ask with the other one, and an unmarked job counts as paid.

## Right after

- Both servers have the variable, state `ok`, `unpushed` 0, and jobs still run where they ran before.
- The first diverged sync makes a commit `sync: merge records` (the text merge writes `sync: merge <upstream>`). The first
  one is slower, because it fills the identity cache.
- An ask `Sync kept another value for …` is the merge reporting a clash, not a fault.
- Do not `git pull` in a vault folder: that is the text merge. `a2kay sync` with the server stopped refuses unless the
  variable is set in that shell.

## Going back

1. While still switched on, run `a2kay sync` on both and make sure `.git/record-merge-asks/` in each vault is empty.
   Asks still waiting there are not filed once the switch is off.
2. Shared server: remove the line from `deploy/compose.yml` and merge. Mac: change the plist value to `off`
   (`PlistBuddy -c "Set :EnvironmentVariables:A2KAY_SYNC_MERGE off"`), then stop and start. Start the server once: it
   removes the marker that makes a serverless `a2kay sync` refuse.

Merges already made stay. They are ordinary commits, the vault format does not change, and the text merge reads them. Repair
a wrong result by hand, from the ask or from the merge commit's parents, and never rewrite history. Claim refs left under
`refs/a2kay/claims/` do no harm. A record-merge lock is dropped by the next sync, which then tries the text merge and may
lock with conflict markers.

## Seeing failed syncs

`a2kay admin history_status` reports `failures` (the last 10, with time, state and reason) and `failure_count`. They
survive restarts and redeploys. The reasons are built from known phrases, so they never name a file or a record. The same
report is on the server's HTTP API at `/v1/admin_history_status`.

A `rejected` entry is a push that lost a race with the other server. The next sync settles it; on its own it is not a
reason to stop. Any other entry is worth reading before going on.
