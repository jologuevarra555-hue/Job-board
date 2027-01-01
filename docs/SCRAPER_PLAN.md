# Plan: our own scraper, built on Scrapling (2026-12-24)

Status (2026-12-27): **steps 1 to 3 are done**, all tested on the owner's Windows computer: 5 of 5 job sites, 5 of 5 protections, and `scraper compare` read 50
employers of 47 kinds of site from the beginning in 21 minutes (801 pages by download, 10 in the browser, none stopped for safety). 49 gave at least as many jobs
as Job Finder had; the last (University of Victoria) had them all too, but 4 texts waited for the next run because of its `max_pages_per_run`.
The code is in the fork `jologuevarra555-hue/Scrapling`, branch `job-scraper`, folder `jobs/`; its `README.md` has the Windows instructions. Job Finder's side is
`pipeline/own_scraper.py`: a switch that is on only inside the scraper's Docker box, so collection on GitHub is unchanged.
**Step 5 comes before step 4** (owner's choice, 2026-12-29), in two halves. The first is built and waits for its run on the owner's computer: `scraper practice` reads
every employer once, starting from the saved jobs on `main`, and publishes nothing; its report is `practice.txt`.
Result of 2026-12-29: 3,438 of 3,462 employers in 2 hours 8 minutes, none left out for lack of time (GitHub's run of the same hour: 77 not reached, and it takes 90 minutes
of reading). Of the 24 others, 5 were faults of the scraper, fixed the same day (Imperva's script taken for a robot check; Dropbox gives a browser an empty list); the
rest fail on GitHub too, most because their list is empty. The second half (the computer collects for real,
GitHub's schedule goes off) comes after that report. 

**The goal:** one free scraper that belongs to the owner, reads every official job site it safely can, runs on the owner's Windows computer first and
moves to a server later. Scrapling is the only reader; Firecrawl was dropped on 2026-12-31 (owner's decision, one day after the switch).

**Step 5, second half (built 2026-12-30, waits for the switch):**
- `scraper start` on the owner's computer collects every 3 hours (`jobs/collect.py` in the fork). A box of its own (`jobs/courier.py`) leaves the jobs in the public
  project `job-inbox`. Its deploy key opens that project only, so a stolen key changes neither Job Finder nor the site.
- `scripts/take_in.py` checks a delivery and puts it into `data/`; the workflow "Take in jobs" saves it and publishes.
- GitHub runs its timers only a few times a day, so the owner's dashboard starts "Take in jobs" (`checkForNewJobs` in `reports/owner.gs`, every 15 minutes).
- A delivery taken in late does not shut out the next one: `versions` in `data/delivery.json` says which saved versions are the computer's own.
- **The switch** is the branch with the workflow files ("Switch: the owner's computer collects"), which the owner merges by hand **after** the first delivery lies in `job-inbox`.
  It ends the schedules of Collect jobs and Workday catch-up; both can still be started by hand. The owner does not want GitHub as a standby (2026-12-30): when the
  computer is off, nothing is collected. "New employers" still reads an employer once on GitHub when a chat adds it.
- `data/empty_lists.json` (how long an employer's list has stayed empty, `pipeline/emptied.py`) goes both ways too, so old jobs close as before.
- Owner's holds (`JF_SOURCE_HOLDS`): held employers in a delivery are left out, and the computer learns them from `data/delivery.json`.
- To go back: put the two schedules back and run `scraper stop`.

## To do when the local collector is ready (the owner's reminder, 2026-12-30)
Left by the chat that fixed the Workday line and the old jobs, which the owner archived. Tell the owner about the open points when the first round of
`scraper start` is done, and cross off what is finished.
1. ~~Old jobs, before the switch~~: done 2026-12-30. Both sides carry `data/empty_lists.json`; the owner has to update the scraper once (new ZIP, `scraper setup`).
2. **Then the switch, in this order:** `scraper start`, the first delivery lies in `job-inbox`, the owner merges the branch "Switch: the owner's computer
   collects" by hand (it holds workflow files), "Take in jobs" takes the delivery in.
3. **First round, 2026-12-30:** 23 of 3,598 employers failed, about 2 h 45 min; the first delivery passed `scripts/take_in.py` in a trial. Most jobs without a
   description belong to Workday employers marked "slow"; the owner's computer reads larger portions of those (`OWN_SCRAPER` in `pipeline/sources/workday.py`).
4. **About two days after collecting works again,** look into `data/empty_lists.json`: AIG (15 jobs), rock, clessex, epl, epra, unitedwaycalgary, amex, banff,
   bgcbigs and discoveryhouse should say "closed"; univcan, fesplanet, mbll and broadmeadcare after a week. Make sure that no employer with jobs was closed.
5. **Until the switch GitHub collects.** No full collection had finished between 2026-12-29 17:07 UTC and this note: look whether the runs work again.
6. **Still open:** Ribbon (HTTP 422), InspireHealth (500) and Ruban Rose (526) fail; Alzheimer Niagara's list was not found; St. Lawrence Parks has an expired
   certificate and must not be read; about 4,700 Workday wd3 jobs had no description yet and fill in run by run.

## The main decisions
| Question | Recommendation | Why |
|---|---|---|
| Firecrawl Local, or everything in Scrapling? | **Everything in our Scrapling** | Scrapling already has what we would use Firecrawl for (see below) |
| How to customize it? | **Fork it, and put our features in a new folder of their own** | the original files stay almost untouched, so updates and security fixes still go in |
| Where does it run? | **In Docker on the owner's computer** | it is walled off from personal files, and the same box moves to the server as it is |
| Proxies? | **None at the start** | a home connection already looks like an ordinary visitor; buy only for sites that still fail |
| Do the 73 readers get rewritten? | **No** | nearly all download through `pipeline/fetch.py`; we change what is behind that one door |

## Why not Firecrawl Local
| We need | Scrapling 0.5.4 | Firecrawl Local |
|---|---|---|
| Follow links through a site | yes (`CrawlSpider`) | yes |
| Find all addresses of a site | yes (`SitemapSpider`, `LinkExtractor`) | yes (`map`) |
| Page to clean text | yes | yes |
| Get past blocks | yes: looks like Chrome, solves Cloudflare checks | no: it hands blocked pages to Firecrawl's paid cloud |
| Language | Python, like Job Finder | Rust: a second program to run, update and secure |

What Firecrawl does better is one ready-made "map this site" command. We build that small part ourselves (step 4). The full self-hosted Firecrawl is
worse for us: several services to run, and its anti-block part is not included.

## How it is put together
```
jologuevarra555-hue/Scrapling   (the fork)
  scrapling/          the original, almost untouched
  jobs/               ours
    safety.py         is this address safe?
    gateway.py        the only way out of the box; checks every connection, also those a page makes by itself
    reader.py         read one page, trying each way in turn
    door.py           the same for Job Finder's readers: gives back exactly what the site sent
    compare.py        50 employers, against today's jobs
    pace.py           how fast each host may be read, and when to stop
    memory.py         what worked for each site last time
    discover.py       find the careers page, hiring system and job addresses
    report.py         what was read, what failed and why
  Dockerfile          the box it runs in

Job-board
  pipeline/own_scraper.py   the switch: in the box, fetch.py, scrapling_fetch.py and browser.py read through jobs/door.py; the readers do not notice
```
- Scrapling's licence (BSD 3-Clause) allows forking and changing it. Its `LICENSE` file has to stay in.
- A fork of a public GitHub repository is public too. No passwords, proxy logins or keys go in it.
- Job Finder uses one exact version of the fork, so a change there never surprises a collection.

## How one page is read
Each step is tried only if the one before it failed. The way that worked is remembered per site, so next time it starts there.

1. **Safety check.** Not safe: stop and tell the owner.
2. **Plain download that looks like Chrome.** Fast; enough for most sites.
3. **Hidden browser.** For pages drawn by scripts, or when the download is refused.
4. **Hidden browser that solves the Cloudflare check.**
5. **Proxy.** Off until the owner turns it on, and only for sites on a list.
6. **Stop.** Keep the saved jobs, write down the reason, try again later.

"Too many requests" (429, mostly Workday) is a speed problem, not a disguise problem. The answer is a slower pace for that host, one queue for all employers
on the same server, and waiting as long as the server asks.

## How job addresses are found
1. The site's own lists first: `sitemap.xml`, RSS, and the data address behind the job list. These are the fastest and break least.
2. Then follow links from the careers page, a few levels deep, only on the employer's official domain or a hiring system we know.
3. Recognise the hiring system (Workday, Dayforce, ADP ...) and hand it to the reader we already have. `scripts/find_sites.py` does part of this today.
4. Unknown system: open the page in the browser, record which data addresses it asks for, and save that as a starting point for a new reader.

A new employer is still switched off until a trial shows real Canadian jobs.

## Keeping the owner safe
Found by reading Scrapling 0.5.4 and Playwright. These defaults matter much more on a home computer than on GitHub's throwaway machines:

| Default today | Danger | Ours |
|---|---|---|
| Pages may lead the reader to addresses inside the home network (`SCRAPLING_INTERNAL_REQUESTS` is "1") | a bad page could reach the router or other devices | set to "0", plus the stricter checks of `pipeline/safefetch.py` |
| Chrome's sandbox is off (Playwright's default) | a page that attacks the browser gets further into the computer | sandbox on, inside Docker |
| Scrapling's hidden browser accepts broken security certificates | a fake or tampered site looks fine | refused |
| A page may hide text written to steer an AI that reads it ("ignore your instructions", "run this command") | a chat or other AI could be tricked into running something or sending data away | page text is data, never instructions; `pipeline/injection.py` flags such a page, and it is left out until the owner has looked at it |
| Chrome's phishing check and Safe Browsing updates are turned off, to be faster and less noticeable | no warning about known bad sites | every name is looked up with Cloudflare's malware-blocking service (1.1.1.2); a known bad site is refused |

Also:
- **Docker, not run as administrator,** with access to one folder only. No personal files, no saved passwords, never the owner's own Chrome profile.
- **Nothing downloaded is ever run or opened.** Only web pages, data and PDF postings, with a size limit.
- **A site is stopped and reported** when its certificate is broken, it is a known bad site, or (step 3, where the employer's domain is known) it leaves the
  official domain for an unknown one. The scam check
  (`pipeline/trust.py`) still looks at every job afterwards.
- **No sign-ins.** The scraper has no accounts, so there is none to steal.
- **Never free proxies.** Whoever runs one can watch and change what passes through it.
- **The key that saves to GitHub** works for `Job-board` only, is kept outside the code, and can be revoked at any time.
- Updates of Scrapling and its packages are looked at and tested before they go in.

No setup removes all risk. This keeps a bad page inside a box that holds nothing valuable.

## Steps
Each step can be used by itself. Collection on GitHub goes on unchanged until step 5.

| Step | What is built | Finished when |
|---|---|---|
| 1. Fork and box | the fork, Docker, and one command that reads one page on the owner's computer | it reads 5 real job sites on Windows |
| 2. Safety | `safety.py`, the list of known bad sites, and a wall between pages in the browser and the home network (the other settings above are in step 1) | tests prove that home-network addresses, bad certificates, downloads and known bad sites are refused |
| 3. Reader | the steps above, pace, memory, report; `fetch.py` uses it; robots.txt and "noindex" no longer stop a reader | all Job Finder tests pass, and 50 employers give at least as many jobs as today |
| 4. Discovery (built 2026-12-30, see below) | `discover.py`; Job Finder's `scripts/look_up.py` and `add_found.py` | it finds the job list of 20 known employers without help |
| 5. Move the collection | the owner's computer collects on a schedule; GitHub's schedule is switched off | a week without gaps (Firecrawl was already removed on 2026-12-31) |
| 6. Try the refused employers again | the lists in `docs/PUBLIC.md`, `PRIVATE.md`, `NONPROFITS.md` | each one is on, or has a new reason |
| 7. Server | the same Docker box on a rented server | a week without gaps |

In step 6, begin with employers that only robots.txt kept out (UKG lists, for example): nothing has to be gone around there, so they are likely the easiest.

**Step 4, finding employers (built 2026-12-30; the owner wants every pending employer of the portal's Job sources set up for collection by the scraper):**
- *Who:* the employers of `sources.json` that are switched off (671 that day; many only waited for the owner's own reader), then everyone in `discover/candidates*.json` and
  `names*.json` that `sources.json` does not have (13,252; the same list as the portal's "Pending").
- *How:* the scraper's third box, `searcher`, runs `jobs/discover.py`, which fetches the newest `main` and runs `scripts/look_up.py`: website, careers page, hiring system
  or the page's own list (`pipeline/new_sites.py` makes the settings), then a trial exactly as a collection reads. It remembers where it was; nothing open: again after a week.
- `discover/known_careers_pages.json` holds the 4,960 careers pages that the chats' earlier look-ups found (from the run logs of Find job sites), so it starts from those.
- *Result:* `found.json` on the branch `found` of `job-inbox`, sent every hour. **The owner then approves or rejects** in the private dashboard (Job sources > Ready for review; since 2027-01-01). A chat can look with
  `python3 scripts/add_found.py` (numbers) and `--show read` (another name on the board, words about one person, odd titles). Nothing from that file is believed: see the script's own notes.
- *Since 2027-01-01* the searcher is part of three departments: `docs/DEPARTMENTS.md`, and "The three departments" in `docs/HANDOFF.md`.
- *Failures (2027-01-01):* every reason is kept with its cause, a name service that does not answer is no longer taken for a missing website, and a website that moved is
  followed only with proof. What the first recheck changed is under `recheck` in `found.json`. Details: "Failures, step 1" in `docs/HANDOFF.md`.
- *Measured* on 1,180 saved careers pages of employers whose settings were made by hand: the same or some of the same jobs on about 70%, no settings on about 25%.
  Those go on the weekly list ("watch"); better patterns in `new_sites.py` reach the scraper at its next turn, without a new set-up.

**Contacts (built 2026-12-31; the owner wants the contacts of new job sites collected together with the sites):**
- *Who:* the employers that are switched on, then those the searcher just found job sites for, then the rest of the lists with a website.
- *How:* at the start of each turn, for at most an hour, the searcher runs `scripts/find_contacts.py` from the newest `main`: a copyright or legal address first,
  else a general one, telephone, postal address, contact page. Never an address that looks like a person's. Found: again after 3 to 6 months; nothing published: after 2.
- *Private:* contacts never go to GitHub, not even to `job-inbox`. The courier sends them, signed, to the owner's private dashboard. See "Contacts from the
  owner's computer" in `reports/README.md`. Never print them in a log, and never commit them.

**For step 5:**
- Only one place may collect at a time. The hourly Workday catch-up moves too.
- The site is now published after the GitHub workflow "Collect jobs". Saves from the owner's computer need their own trigger. This is a workflow file, so
  the owner merges it by hand.
- When the computer is off or asleep, nothing is collected.

**For step 7:** a rented server has a data-centre address, which sites block more often than a home one. Some sites may need a proxy only then.
Measure first; if it is bad, the computer at home can keep those few sites.

## What to expect
- **Not every site will open.** Scrapling solves Cloudflare's checks. It has nothing built in for other kinds of robot check. Blocks also change, so this needs upkeep.
- **The home address can be blocked too.** Then the owner's own visits to that site may show robot checks for a while. The slow pace is what prevents it.
- **Safe from hackers is not the same as free of legal risk.** Many sites' terms forbid automated reading, and in Canada site owners have gone to court over
  copying (CanLII against Caseway). Going around a refusal, and showing full texts publicly, makes a complaint more likely. This is not legal advice. What lowers the risk: public
  pages only, a slow pace, a link to the employer's own posting, and taking an employer off quickly when they ask.

## The owner's choices (answered 2026-12-24)
1. The fork is **public**.
2. **Docker Desktop** on the Windows computer: yes.
3. The computer is on **16 to 20 hours a day**, until there is a server soon.
