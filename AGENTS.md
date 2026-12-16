# Parallel work

Read CLAUDE.md for project rules and checks. Use one fresh checkout or worktree per task. Never reuse another session's working directory. Keep local tasks on separate branches. Do not edit main directly.

1. Start from current origin/main. Run `bash scripts/session-start.sh` before editing. Review the waiting branches and their files. Pick a separate area when work overlaps. Local, unpublished work is invisible to other sessions.
2. Inspect the full task diff and untracked files before saving. Save only this task through `bash scripts/safe-push.sh "summary"`. The queue publishes successful changes. Never bypass a failed check, force-push, or discard another session's work.
3. If two sessions changed a file, inspect both diffs from the merge base. Preserve both changes, merge current origin/main locally, review the result and test it. If the goals conflict, ask the owner. For an already queued branch, retain its name and SHA and reconcile it before resubmitting. Do not delete or replace it without approval.
4. After saving, report the queue branch, tests and confirmed build or pending status. Start the next task from a fresh checkout. Never reset a checkout that contains ongoing work.
