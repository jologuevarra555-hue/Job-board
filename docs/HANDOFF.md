# Handoff: where Job Finder stands (2026-12-15, Version 14)

Read `CLAUDE.md` first (how to save, versions, no AI attribution, private data). This page is the state of the work and
what is still open, so a new chat can pick up without the old conversation.

## Moved to a public repository (2026-12-15)
- This repository, `job-board`, is a fresh public copy of the private `Job-finder` (made public for unlimited free
  Actions minutes). It starts with one save so the owner's personal email in the old history is not published.
  The old history stays in the private `Job-finder`, which is kept as a backup with its workflows turned off.
- Public means anyone can read the code, `data/` and the Actions logs. Never commit anything personal (see `CLAUDE.md`).

## What Job Finder is now
- **One job board, nothing else.** Every open job from every employer, with full posting text, search and filters.
  The fit list (good fit / possible fit / gaps), Radar/Horizon, the Universe, the matcher and the profile were removed
  on 2026-12-14 at the owner's request (they remain in git history).
- **Goal:** keep adding job sites so all jobs are in one place, read once a day.
- Published to GitHub Pages, no passkey (removed 2026-12-15 at the owner's request; the jobs are public postings): https://jologuevarra555-hue.github.io/job-board/
- Code: `pipeline/board.py` + `ui/board.*` (the board), `pipeline/sources/*` (one reader per site), `sources.json`
  (the list of sites), `scripts/build_site.py` (builds the locked site).

## Workflows (GitHub Actions)
- **Collect jobs:** once a day at 5:37 a.m. Edmonton time (changed from 4×/day on 2026-12-15 to stay inside the free
  2,000 minutes a month of a private repo; minutes ran out on 2026-12-14). 25-minute limit.
- **Publish site** runs after each collection. Needs no secrets.
- **Auto merge chat branches** merges `chat/*` branches as "Build N" after the Python tests (~30 s now).
- **Checks:** one quick browser check of the board (`e2e/board_check.py`, ~4 s) after app changes.
- Workflow files cannot be merged by Auto merge. Open a pull request with
  `gh api repos/jologuevarra555-hue/job-board/pulls -f title=... -f head=... -f base=main -f body=...`
  (`gh pr create` fails: GraphQL is blocked) and, when the owner has asked for it, merge with
  `gh api -X PUT repos/jologuevarra555-hue/job-board/pulls/N/merge -f merge_method=squash`.

## Job sites (sources.json)
| Site | Reader | State |
|---|---|---|
| Government of Alberta, City of Edmonton, City of Calgary, Vancouver Police (civilian), Bissell Centre, Strathcona County, City of Beaumont | various | working |
| City of Grande Prairie | `grandeprairie_listing` | job pages via Firecrawl (`FIRECRAWL_API_KEY` secret), Scrapling as free backup |
| GC Jobs (Government of Canada) | `gc_jobs` | working: 461 jobs listed; 100 postings read per run, so full text for all needs ~4 more daily runs. Postings advertised on department sites are followed there (Firecrawl only if a page needs a browser). |
| CAMH | `camh_oracle` | working: 48 jobs, full text (Oracle's public job data) |
| Legislative Assembly of Alberta | `assembly_ab` | working; no openings on 2026-12-14, so a real job link has never been seen |
| CFSEU-BC | `cfseu_wordpress` | failed on GitHub 2026-12-15 (its data feed answered GitHub with something else). Fallback to the ordinary pages added in Version 14: **check the next Collect jobs run.** |
| Alberta Health Services | `ahs_careers` | reader built and tested on saved pages, **paused** (`"enabled": false`): the site answers HTTP 403 to the collector's honest program name. Owner decision pending. ~1,160 jobs. |
| civicjobs.ca | none yet | behind a Cloudflare robot check; readable only through Firecrawl (one test on 2026-12-15: 421 jobs, 50 per page, job pages `/jobs?id=<n>`). Owner decision pending. |

The shared saving rules for the newer readers are in `pipeline/sources/listed_jobs.py`: a job missing from a fully read
list is marked no longer listed (kept, not deleted); at most `max_pages_per_run` job pages per run, new jobs first.

## Waiting on the owner (do not decide for them)
1. **civicjobs.ca:** needs Firecrawl credits (~500–700 a month at once a day; more than the free credits). If approved,
   build a reader that reads the list daily and drops a civicjobs job when the same employer + title already comes from
   that employer's own site (the owner wants the original employer's copy kept).
2. **AHS:** only browsers are answered. Firecrawl would cost ~3,500+ credits a month. The cheap way is to make the
   collector present itself as a browser for AHS, which goes against the site's firewall. The owner's call; not done.
3. **"Collect now" button:** the owner asked for a button in the app to run a collection, ideally on their own computer.
   Suggested plan: a button that starts the Collect jobs workflow (a GitHub token limited to running this repo's
   workflows, stored in the browser), plus GitHub's self-hosted runner on the owner's computer so button runs
   happen there and use no GitHub minutes. Waiting for: Windows or Mac, and whether they want this plan.
4. The owner said they want to think about a better overall plan before more is built.

## Housekeeping
- Three old branches are duplicates of work already in Version 13 and could not be deleted from the chat:
  `chat/1214-041609-24946`, `chat/1214-051124-24230`, `chat/1214-060747-14008`. They may show as red Auto merge runs.
  The owner can delete them on GitHub (Branches), or a chat can once the owner says so.
- Cloud chat sessions: the Default environment allows these job sites' hosts and api.firecrawl.dev (Firecrawl key is
  injected by the proxy: send `Authorization: Bearer proxy-injected`). Department sites linked from GC Jobs are not
  reachable from a chat session, only from GitHub's runner.
