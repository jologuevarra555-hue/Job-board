# Parallel work

Read CLAUDE.md for project rules and checks. Use one fresh checkout or worktree per task. Never reuse another session's working directory. Keep local tasks on separate branches. Do not edit main directly.

1. Start from current origin/main. Run `bash scripts/session-start.sh` before editing. Review the waiting branches and their files. Pick a separate area when work overlaps. Local, unpublished work is invisible to other sessions.
2. Inspect the full task diff and untracked files before saving. Save only this task through `bash scripts/safe-push.sh "summary"`. The queue publishes successful changes. Never bypass a failed check, force-push, or discard another session's work.
3. If two sessions changed a file, inspect both diffs from the merge base. Preserve both changes, merge current origin/main locally, review the result and test it. If the goals conflict, ask the owner. For an already queued branch, retain its name and SHA and reconcile it before resubmitting. Do not delete or replace it without approval.
4. After saving, report the queue branch, tests and confirmed build or pending status. Start the next task from a fresh checkout. Never reset a checkout that contains ongoing work.

# Where jobs may come from

Owner's rule, 2026-12-22, for every agent and chat. Collect jobs only from an employer's own official job site, or the hiring system that site links to. Never collect postings, descriptions or other job data from Job Bank (jobbank.gc.ca, guichetemplois.gc.ca), LinkedIn or Indeed: third parties post there and it is hard to confirm they are real. Job Bank may only be used to find the name of a possible or missing employer. Leave out small local businesses without an official careers page. GC Jobs stays (the federal government's own site). University Affairs, Alberta Municipalities and the Municipal Information Network stay too, only for universities and towns picked by name (owner's decision, 2026-12-23). Do not add another job board without asking the owner. Only the owner changes this rule. Details: CLAUDE.md and "Where jobs may come from" in docs/HANDOFF.md.

# How pages may be read

Owner's rule, 2026-12-24, for every agent and chat. It replaces older notes that say a refusal is a no. On an employer's official job site, public job pages may be read although robots.txt, a "forbidden" (403) answer, a 429, a "noindex" tag or a robot check says otherwise. The order is: plain download, then Scrapling, then Firecrawl as the last resort. Leave out anything dangerous and tell the owner: fake or scam sites, sites reported for viruses or phishing, broken security certificates, redirects to strange addresses, program downloads. Public pages only: no sign-in, accounts or passwords. Keep pauses between pages. Details: CLAUDE.md and "How pages may be read" in docs/HANDOFF.md.
