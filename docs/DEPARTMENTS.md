# The three departments (owner's plan, 2026-12-31)

Scouting finds a trustworthy employer -> Pending -> Collection tries its job site -> the owner approves it -> its jobs go live and stay updated.
The Improvement Manager watches every step and makes it work better. **No new employer goes live without the owner's Approve.**

| Department | Program | Runs |
|---|---|---|
| Scouting and the trust check | `scripts/scout.py`, `pipeline/employer_check.py`, `pipeline/approved_lists.json` | owner's computer, in the searcher's turn |
| Collection, team A (current employers) | the collector, `pipeline/run.py` | owner's computer, goes first |
| Collection, team B (pending employers) | `scripts/look_up.py`, `scripts/find_sites.py`, `scripts/moved_site.py` | owner's computer, the searcher |
| Approve and Reject | the page "Ready for review" in the private dashboard, `.github/workflows/employer-decision.yml`, `scripts/decide_employers.py` | Google and GitHub |
| Manager, level 1: remember | `pipeline/learned.py`, `scripts/learned.py` | owner's computer |
| Manager, level 2: experiment | `pipeline/experiments.py` within `pipeline/limits.json` | owner's computer, the searcher |
| Manager, level 3: write code | `docs/IMPROVER.md`, `scripts/needs_code.py` | a weekly chat, only after the owner turned it on |
| Weekly report | `scripts/weekly_report.py` | owner's computer, shown in the dashboard |

## What may never change by itself
The trust check, safety rules, approved lists, limits, CLAUDE.md, existing tests, permissions, keys and the owner's approval. Programs on the owner's computer can only write in
`/work` of their own box, and the computer's key opens only `job-inbox`. Changes to those files by a chat wait in Code review.

## How the parts talk to each other
**On the owner's computer** (inside the box; the program is read-only, `/work` is the only place to write):
- `/work/found/state.json`: what team B knows of each employer, `{key: row}`; key = `new:<domain or plain name>` or `off:<source id>`. Written by `look_up.py` only.
- `/work/found/scouted.json`: what Scouting did, and `scouted_<list>.json`: the employers of a list, so that it is read only once a month. Written by `scout.py` only.
- `/work/learned/`: what the manager remembers. Every program (the "who": `searcher`, `collector`) writes only files with its own name.
- Nothing is written to the repository from there.

**From the owner's computer to everybody**: one file, `found.json`, on the branch `found` of the public `job-inbox`, every hour. So no private data, no page text beyond job titles, and whoever
reads it believes nothing without checking again. Its blocks:

| Block | Made by | Content |
|---|---|---|
| `made`, `counts`, `causes`, `recheck`, `found`, `others` | `look_up.py` | as before; each row of `found` also has `print` (see below), `rank` (higher first), `warnings` (plain English) and `day` |
| `scouted` | `scout.report(folder)` | `{"lists": {id: {"name", "read": day, "employers": n, "problem"}}, "passed": [row, sometimes with "doubt"], "unsure": [row + "why", "reasons", "vouch": the website the owner may say yes to ("" = never), "to"], "failed": {reason: n}}` |
| `learned` | `learned.summary(folder)` | `{"version", "good", "attempts": {who: n}, "best": {system: method}, "last": [{"version", "day", "why"}]}` |
| `experiments` | `experiments.summary(folder)` | `{"paused": "" or the reason, "now": [exp], "done": [exp]}`, and "note" when there is something to say |
| `needs_code` | `experiments.needs_code(folder)` | `[{"cause", "system", "employers": n, "examples": [{"key", "name", "domain", "url", "tried": [method]}]}]`, most employers first |
| `report` | `weekly_report.py` | `{"week": "2027-W01", "made", "text": plain English, "numbers": {...}, "before": numbers of the week before}` |

`print` is the first 16 letters of the sha256 of `json.dumps(row["entry"] or row["settings"] or {}, sort_keys=True, ensure_ascii=True)`: what the owner approved is exactly what goes on.

**From the owner back to the computer**: the repository, which the computer fetches at each turn.
- `sources.json`: an approved employer. `discover/looked_at.json`: `{key: why}` of those left out.
- `discover/owner_choices.json`: `{key: {"choice": "approve" | "reject" | "same", "day", "name", "domain", "system", "flags": [..], "to": domain}}`. "same" = the owner says that the website an
  employer moved to ("to") is really its own, or that one which Scouting was not sure of is the right one: the computer then tries it, and it waits for Approve like the others.
  The key "experiments" is no employer: `{"choice": "go on", "day"}` ends a pause of the experiments.
- `discover/owner_messages.json`: what became of each message from the dashboard, for 30 days. `refused`: a person must look. `later`: only press it again.
- `discover/candidates_scouted.json`: scouted employers that Job Finder checked again, `{"candidates": [{"name", "domain", "kind", "province", "city", "list"}]}`.

## The words for an attempt
One line for each try: `{"at": ISO time, "who", "key", "site": domain, "system": reader or hiring system ("" if unknown), "method", "result", "cause": see pipeline/failures.py, "jobs": n, "seconds": n}`.
- `result`: `good` (jobs, or a list that is really empty), `nothing`, `failed`.
- `system` is the reader's name (`entry["adapter"]`) where there is one. A line may carry `"times": n`: it stands for n alike tries of one day.
- `method` (only these): `usual` (today's way), `usual address` (more addresses to guess), `sitemap`, `browser`, `slow`, `other hour`, `reader:<adapter>` (another known reader).

## The owner's message
The dashboard signs it with `REVIEW_KEY` (HMAC-SHA256 of `"employers|" + payload`) and starts `employer-decision.yml`. It is valid for one hour and counts once. Each choice is
`[key, choice, print, website, name]`: what the owner saw. The page works `print` out itself from the settings it shows. Another print, website or name by then: "look again". `scripts/decide_employers.py` holds the exact form and checks every part again.

## When something here changes
`python3 -m unittest tests.test_departments` plays the whole chain once on a pretend internet, in a few seconds: list, trust check, looks, experiments, `found.json`, weekly report, the owner's
choices, and the next turn. A red one usually means that two parts no longer use the same words, file or key. It was written to notice exactly that, so change it only together with this file.
