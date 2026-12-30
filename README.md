# Job Finder

Collects public job postings from several employers' careers sites and shows them all in one place: a **job board** on
GitHub Pages (no Codespace needed, no passkey). Every open job from every employer, with its full posting
text, search, and filters by employer and location. Nothing is compared with a profile.

## What is where

    pipeline/               collecting and reading jobs (Python); board.py (the board's data); web.py (the board in a Codespace)
    pipeline/sources/       one reader per careers site
    ui/                     the job board (board.html, board.js, board.css)
    data/                   collected jobs, written only by the Collect jobs workflow
    scripts/                build_site.py (published site), start_web.sh, safe-push.sh, auto-merge.sh
    tests/                  unit tests (no network)
    e2e/board_check.py      a quick browser check of the published job board
    docs/knowledge/         the project's Obsidian notes
    .github/workflows/      Collect jobs, Publish site, Checks, Auto merge, Add a job site
    pipeline/security_scan.py  the security check (see SECURITY.md); tests/test_security.py runs it before every merge
    sources.json            the employers that are collected
    filters.toml            the keyword filter (data/matches.json) and the time zone that decides when a job has closed

## The collectors

    sources.json            which careers sites scheduled collection reads (Collect jobs)
    pipeline/fetch.py       HTTP only: timeouts, retries, size cap, robots.txt
    pipeline/sources/       one module per site: HTML/PDF in, plain data out (no network)
    pipeline/run.py         ties them together; protects existing data when anything fails
    pipeline/storage.py     atomic JSON/file writes
    pipeline/cli.py         commands
    tests/                  unit tests + the real-page fixture (created by the fixture command)
    data/raw/<source>/      output: postings.json (and listing.latest.html, not committed)

Run in a Codespace terminal, from the repo root:

    pip install -r requirements.txt
    python -m unittest discover -s tests -t . -v
    python -m pipeline.cli fetch vpd-civilian --limit 2
    python -m pipeline.cli fetch vpd-civilian
    python -m pipeline.cli fixture vpd-civilian
    python -m unittest discover -s tests -t . -v
    python -m pipeline.cli fetch-enabled           every source not marked "enabled": false (what Collect jobs runs)

Scheduled collection (the Collect jobs workflow) fetches every source in `sources.json` that is not marked
`"enabled": false`. To add, pause or resume a source, change `sources.json` through a pull request; the workflow itself
stays the same. A paused source is skipped, and the jobs already collected from it are kept.

## Where jobs may come from

Jobs are collected only from an employer's own official job site, or the hiring system that site links to. The employers are
well known and fit one of three groups: public organizations, private companies, and non-profits.

- **Job Bank (jobbank.gc.ca), LinkedIn and Indeed are not used as sources.** Third parties post there, it is hard to confirm that
  they are real employers, and Job Bank often cuts descriptions short.
- Job Bank may help to find the name of an employer. Its jobs are then collected from the employer's own job site, or not at all.
- Small local businesses without a careers page (a neighbourhood store, an auto shop, a phone shop) are left out.

The full rule is in `docs/HANDOFF.md`.

## Adding a careers site

Many employers' job pages are hosted on a job-board service, or publish standard job data for search engines. Job
Finder reads these without any new code:

- **Greenhouse, Lever and Ashby** job boards (`pipeline/sources/job_board_api.py`), through each service's public job list.
- **Any site whose job pages carry standard job data** (schema.org JobPosting, `pipeline/sources/schema_jobs.py`), found
  through the careers page's links or the site's sitemap.

To add one, from your phone or computer: on GitHub open **Actions → Add a job site → Run workflow**, paste the careers
page address and the employer's name, and press **Run workflow**. It checks the site safely and, if sample jobs were read in full, opens a pull request adding it to `sources.json`. Merge the pull
request, and the next Collect jobs run brings its jobs into the app. Sites on other platforms need their own reader: send the careers page address to
Claude in a chat. On a computer the same thing is `python -m pipeline.add_source URL --name "Employer"`.

The first time, GitHub may not let the workflow open the pull request itself; the run summary then gives a link that
opens it in one tap. (Settings → Actions → General → "Allow GitHub Actions to create and approve pull requests" lets the
workflow do it.)

## Open it without a Codespace (GitHub Pages)

The **Publish site** workflow (`.github/workflows/publish-site.yml`) runs after every Collect jobs run (every 3 hours)
and publishes the job board (`ui/board.*`, data from `pipeline/board.py`) to GitHub Pages:

    https://www.easyjobfind.ca/

It lists every saved job that is still listed and not closed, from every enabled source in `sources.json`. Pick a job to
read its full posting; **Open on employer site** goes to the original. A few postings have no text the app can read (pages an
employer has taken down, for example): those say so and link to the employer site.

Starring a job keeps a full copy of its posting in the visitor's own account (Firestore `applications/{uid}`, beside its
Tracker stage), so it can still be read on Starred and the Tracker after it closes. The copy is deleted only when the job is
unstarred or removed from the Tracker. One account holds up to 1 MiB, about 140 full postings; after that new stars keep
only the details (`keepCopies` in `ui/board.js`).

A visitor can keep all of this in **their own Google Drive** instead (`ui/drive.js`): one file, "Job Finder data.json", read and
written straight from their browser. Firestore then holds only a mark with the file's id. This needs the **Google Drive API**
switched on in the Google Cloud project `easy-job-find-841d9`; until it is, choosing Drive says it can't be used and moves
nothing. `ui/privacy.html` tells visitors what is kept where: update it whenever that changes.

City of Grande Prairie postings live only in its applicant portal (a JavaScript app), so they are read in a browser.
**Scrapling goes first** ([Scrapling](https://github.com/D4Vinci/Scrapling), `pipeline/scrapling_fetch.py`): free, no
monthly limit, running in a browser on GitHub's runner (it installs itself there when needed). **Firecrawl is only the last
resort** ([Firecrawl](https://firecrawl.dev), `pipeline/firecrawl.py`), for a page Scrapling cannot read; that keeps
Firecrawl's free monthly pages for the rare failure, so collection can run as often as needed without paying. Firecrawl
needs a repository secret named `FIRECRAWL_API_KEY` (Settings > Secrets and variables > Actions); without it, Scrapling
alone is used. The same order applies to Government of Canada postings on department sites that need a browser, and to
CFSEU when its host shows a robot check. To check Scrapling works: **Actions > Collect jobs > Run workflow**, tick
"Test the Scrapling backup". If neither can read a posting, the job still appears with the City's table details only.

**Scrapling is also the free backup for every other job site, including ones added later.** Every reader downloads
through `pipeline/fetch.py`; when a site refuses, says "too many requests", has a server error or drops the connection
(after the usual retries), Scrapling tries the same address again: first as a browser-like download, then for web pages
in a headless browser (Workday's job search is sent again the same way). A page that is gone (404) is not
retried. The code still checks robots.txt first; the owner decided on 2026-12-24 that it no longer has to (`docs/SCRAPER_PLAN.md`). Government of Canada postings on department sites that need a browser also get the
Scrapling browser before Firecrawl. On GitHub's runner Scrapling installs itself the first time a site needs it in a run.
Limits per run: 15 minutes of backup reading in total, and a site that fails 3 backup reads waits for the next run.
`SCRAPLING_BACKUP=0` turns the backup off.

Large sites fill in over a few runs. GC Jobs (Government of Canada, about 460 jobs) and Alberta Health Services (over
1,000) set `max_pages_per_run` in `sources.json`: each run opens at most that many job pages, new jobs first, and a job
still waiting shows what the job list says (title, department, place, closing date, salary) until its page is read.
Some GC Jobs postings are advertised on the department's own site; those are read from there (Scrapling's browser when
that page needs one, Firecrawl only if Scrapling fails), and their **Apply** link goes to that site.

Alberta Health Services is paused (`"enabled": false`): its site answers Job Finder's collector with "403 Forbidden"
because the collector says honestly that it is a program, not a browser. Its reader is ready if that changes.

The site has no passkey (since 2026-12-15): the jobs are public postings, published as `board.json` (the first
2,000) and `board/` (the rest), with their posting text in `text/` (the page fetches the small file with a job's text when that
job is opened), word lists for the search in `search/` and the order of "New posts" in `newest.json` (`pipeline/site_data.py`).
How many files there are, and whether they are packed, is chosen from the number of jobs every time the site is published; the
page itself adjusts to each visitor's device (`ui/smooth.js`) and recovers from faults (`ui/care.js`). Why and how: "Keeping the site fast" in `docs/HANDOFF.md`.
`list.html#/job/...` links still open their job.

One-time setup, in the repository's **Settings**:

1. **Secrets and variables > Actions**: `FIRECRAWL_API_KEY` (used by some job site readers; optional).
2. **Pages > Build and deployment > Source**: "GitHub Actions".
3. **Actions > Publish site > Run workflow** once (after that it runs by itself).

    python scripts/build_site.py _site                     build the site by hand

## The job board in a Codespace

A Codespace is optional now. `.devcontainer/devcontainer.json` runs `scripts/start_web.sh` when the Codespace starts, which
starts `python -m pipeline.web` (the same job board) on port 8000 unless it is already running. Its
log is `/tmp/job-finder-web.log`. It reads the saved jobs, so pull `main` first to see the newest ones.

    bash scripts/start_web.sh          start it by hand (does nothing if it is already running)

After pulling a code update, restart it. This one line stops only this project's Job Finder (never other Python
programs) and starts it again; it is safe to paste as a single line:

    cd /workspaces/job-board && for p in $(pgrep -f 'pipeline\.web'); do c=$(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null); c=${c% }; if [ "$(readlink /proc/$p/cwd 2>/dev/null)" = "$PWD" ] && [[ "$c" =~ ^([^\ ]*/)?python3?\ -m\ pipeline\.web(\ --port\ [0-9]+)?$ ]]; then echo "Stopping this project's Job Finder (process $p)"; kill "$p"; fi; done; sleep 2; bash scripts/start_web.sh

Keep port 8000 "Private" in the PORTS tab.

## Checks

Every change from a chat runs the unit tests before it is merged (Auto merge). After a merge that changes the app,
**Checks** runs `e2e/board_check.py`: it builds the site from the saved jobs and uses the job board in Chromium at desktop
and phone sizes (about two minutes on GitHub). It can also be run by hand from the Actions tab.

## Working with several chats at once

Every chat saves with `scripts/safe-push.sh "what changed"`, which pushes to its own `chat/...` branch. The Auto merge
chat branches workflow merges those into `main` one at a time as `Build N`, after the Python tests pass. See `CLAUDE.md`.
