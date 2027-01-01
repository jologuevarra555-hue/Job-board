# Private Google Drive report inbox

Use one private spreadsheet and two separate standalone Apps Script projects. Neither project needs a visitor login or stored user profiles. Keep the spreadsheet, both script projects and the generated code private. Only the intake web app accepts anonymous submissions.

1. In the owner's My Drive, create a new restricted spreadsheet called Job Finder Reports. Rename its blank tab Reports. Avoid shared folders. Keep row order intact. Use the dashboard to sort through reports.
2. Set REPORT_SHEET to the spreadsheet ID and REPORT_OWNER to the primary Google account email in the local environment. Run `node reports/build.mjs` from the repository root. It writes local/google/owner and local/google/intake, excluded from Git. Each directory contains the standalone script and its Apps Script manifest.
3. Deploy the owner project first, running as the deploying owner with Only myself access. Open the /exec link and immediately enroll a time-based authenticator to initialize the header. Choose Show one-time setup key in private. Save it securely and verify within 15 minutes. Reloading retains the pending setup without revealing the key. Restarting invalidates the unfinished key. Only the first successful code registers the key. Check that signed-out visitors cannot open it. Require a new code on each open. Lock inbox revokes access on the server and clears the view. Sessions expire when the timer in the header runs out: 15 minutes at first. Reset timer starts it again, and Lock after changes its length (5 minutes to 8 hours, remembered for the next unlock). The server enforces the same time. Five failures trigger a cooldown. The next unlock shows the latest lockout and submission limit events. These controls do not cover direct Drive or Apps Script access. Protect the Google account with a passkey and two-step verification. Reserve M1 for the latest traffic warning.
4. Deploy intake separately, running as the owner with Anyone access including anonymous users. Never put owner code in this project. Check that the owner account allows anonymous web apps. The public endpoint accepts JSON as text/plain. The script limits submissions to 20 per minute and 1,000 per UTC day, with best-effort duplicate suppression and 12 submissions per job or website per ten-minute window and stops after 50,000 reports. Monitor Apps Script quotas and archive old reports privately.
5. Set REPORTS and INBOX in scripts/build_site.py to the respective intake and owner deployment IDs. They are public routing information. Never add the spreadsheet ID, account email, tokens or visitor data to GitHub. Use the project save queue. Confirm job and site reports from the live board, then review and change their status using Ctrl+Z outside editable fields.

Run `node --test reports/test.mjs` with Node 24 to check the generated scripts against an in-memory simulation. Redeploy intake when categories in ui/reasons.js change. Build and deploy owner when the dashboard changes.

Starred jobs remain local to the visitor's browser. Future Google sign-in and individual saved jobs must be isolated from this owner-only spreadsheet.

## Code review page (owner dashboard)

The merge robot holds back any chat change that the safety checks flag (scripts/review_check.py), and any change it
cannot merge (a failing test, a conflict, a workflow change). The dashboard's Code review tab lists them with a plain
explanation of each warning, and Accept and Reject buttons. New items are emailed to the owner.

Three locks keep it safe: the dashboard opens only for the owner with an authenticator code; the GitHub token it holds
can only start the Review decision workflow (Actions: Read and write on Job-board, nothing else); and every list and
decision is signed with REVIEW_KEY, a secret only the dashboard and the repository's Actions secrets hold, so a
decision nobody signed is refused.

Setup, once:
1. Merge the pull request that adds `.github/workflows/review-decision.yml` (GitHub lets only the owner change workflows).
2. Build the owner script as above and paste it into the owner Apps Script project (keep the first two lines, SHEET_ID
   and OWNER, from the deployed copy), then Deploy > Manage deployments > Edit > New version > Deploy.
3. In the Apps Script editor, run `makeReviewKey` once and copy the key from the log into GitHub: Settings >
   Environments > `robot` > Add environment secret, named `REVIEW_KEY` (see "The merge robot's keys" in `SECURITY.md`).
4. Create a fine-grained token on GitHub (Settings > Developer settings > Fine-grained tokens): only the Job-board
   repository, permission Actions: Read and write, nothing else. In Apps Script > Project Settings > Script
   properties, add it as `GITHUB_REVIEW_TOKEN`. Renew it before it expires.
5. Run `setupCodeReviewEmails` once in the editor to get an email when something new is waiting.

The page is made to be calm and to read as if explained to a young child (owner's wish, 2026-12-31): one change at a time, short
questions where "yes" is the safe answer, technical details folded away. The words are in `scripts/review_check.py` (RULES and KINDS;
`tests/test_review_check.py` keeps them easy) and reach the page and the emails by themselves. The layout needs step 2 above.

## The timer of "Take in jobs"

`checkForNewJobs` looks every 15 minutes whether the owner's computer delivered jobs and starts the workflow "Take in jobs" with
`GITHUB_REVIEW_TOKEN`. GitHub's own timer is only the reserve: it runs a few times a day at best (measured 2026-12-30).
Setup, once: paste the newest owner code (or only this section, at the end), save, and run `setupJobTimer` in the editor.
A timer uses the saved code, so no new deployment is needed.

## Collection health (owner dashboard)

The Collection health tab shows the same checks as the Collection health page Codex made for the owner's PC
(Employers, History, Accuracy, Efficiency, Recommendations), from anywhere. The numbers come from `health.json`, which
`scripts/build_site.py` writes next to `board.json` after every collection (`pipeline/health.py`; tests in
`tests/test_health.py`). It is built only from files already public in this repository: per-employer counts and
statuses, no job text and nothing personal. Run history comes from GitHub's list of workflow runs (read with the same
`GITHUB_REVIEW_TOKEN`, or without it), cached for 20 minutes. Coverage over time is kept in a "Health history" tab that
the dashboard adds to the reports spreadsheet, one row per new collection.

The PC tools tab was removed on 2026-12-29 (owner's decision). The Chrome extension on the owner's PC is optional; the board
still accepts its jobs from `pipeline/browser_jobs.json`.

Setup: none beyond pasting the newly built owner script (keep the SHEET_ID and OWNER lines) and deploying a new
version. If the tab says health is not published yet, run Publish site from GitHub's Actions tab once.

## Job sources

Only the owner deployment contains this page. Keep the intake project separate. Rebuild the owner code with the same REPORT_OWNER and REPORT_SHEET. When using the local inventory snapshot, set SOURCE_INVENTORY to its private JSON file before running node reports/build.mjs. This is the same data used for the Excel inventory. Without it, the build includes discovery leads, and live configuration and collection health still load. Rebuilding without the inventory drops the bundled historical counts and researched contact defaults. Keep the generated file and inventory out of Git.

The inbox requires owner sign-in and the existing authenticator. The first visit creates a Job sources tab in the restricted reports spreadsheet. It records revisions as JSON and rejects conflicting updates. Leave this tab in append order. Refresh reads current source settings from main, board counts and health from the published site. The most recent five saved snapshots can be opened per configured source. A saved snapshot is not proof that every job was read. The running indicator is for the entire workflow. Historical unique posting keys and discovery leads are dated snapshots. Rebuild with a fresh inventory to update them.

Use a portal export for bulk editing. Import the first sheet of an XLSX or a UTF-8 CSV with the same headers and at most 250 changed rows. Keep the Source ID for existing entries. Leave it blank to propose a new source. Blank fields do not erase values. Use the profile for clearing a field. Use YYYY-MM-DD text for dates. Only a configured source with saved postings, a posting history or open jobs moves to Existing. Adding a prospect never starts a scraper. A match by normalized name or domain carries forward private edits. Check shared domains and similarly named employers.

The No email tab lists the employers on the board (switched on in sources.json, not restricted) that have no general, partnership or copyright email, with their website, job site, phone, contact page and address. Saving an email in the profile takes the employer off the list. Phone and Address are ordinary fields: edit them in the profile or import them.

To update a deployed copy without rebuilding the private inventory, replace only what stands between the OWNER line and the SOURCE_SEED line. Those lines hold private settings and the bundled inventory.

### Contact finder

`reports/contacts.gs` looks up contacts by itself. The owner turns it on once: Job sources > Contact finder > Turn on. Every hour it takes the
employers in `sources.json`, and the sources added by hand with a website, that have no address yet; then, once each, those without a copyright or
legal address; last, the possible future employers in Pending sources that have a website, in the same order. It runs on Google's side, so it also
works while the dashboard is locked or closed. It reads the home page, the contact page and the copyright, legal or terms page (and a privacy or about page when nothing was found).
A copyright or legal address comes first, then the closest general one. Phone, contact page and postal address are filled in too.

- Only blank fields are filled, never one the owner typed or cleared, and never for a paused or blocked employer.
- Addresses must be on the employer's own site and name. Addresses that look like a person's are left out.
- Safety is as in `docs/HANDOFF.md`: public pages only, pauses between pages, no redirect to another site, no broken certificate, a look-up in Cloudflare's
  list of reported sites, and a page with text written to steer an AI is skipped. Page text is only searched for patterns.
- The tab "Contact finder" of the private spreadsheet has one line for each check: result and source pages. Three tries, after 1 and 14 days
  (a future employer that publishes nothing: one).
- Sites that refuse a plain download or need a browser stay "Could not be read". A chat can read those (see Collected emails).
- Nothing it finds goes to GitHub. It works about 2.5 minutes an hour, inside Google's daily limit for timers.

### Contacts from the owner's computer

The owner's job scraper (`docs/SCRAPER_PLAN.md`, "Contacts") looks up contacts with `scripts/find_contacts.py` and sends them here. It reaches more sites than the
finder above, because it has a browser. Once it works, the owner can turn the finder above off.

- Setup: paste and deploy both the intake and the owner script, then Job sources > Contact finder > Connect my computer. That makes a signing key, turns on
  the hourly timer `takeInContacts`, and shows one line for the scraper's window. The key is shown once. Make a new code ends the old one.
- The intake project puts a signed message in the tab "PC contacts" of the private spreadsheet; anything unsigned is refused. The key allows putting in, never reading.
- The timer checks every value again, fills blank fields only, leaves paused and blocked employers alone, and writes the results to the tab "Contact finder". It also
  works while the dashboard is locked. A message that was taken in is emptied.
- One wrong record never holds up the others: it is left out, and its line says "Not saved: ..." with the reason. A group that could not be saved waits for
  the next hour while the groups behind it go on. The page says how many deliveries still wait and what went wrong the last time.

### Collected emails

A chat that collects contact emails adds them to Job sources without an import by the owner:
1. Write one CSV with the headers Employer or job site, Source ID, General email, Copyright or legal, Contact page, Phone, Address.
2. Save it with the Google Drive connector as a restricted Google Sheet in the owner's own Drive. Never share it and never put its rows in Git.
3. Add only the sheet's ID to `reports/email-sheets.json` and save with `scripts/safe-push.sh`.

The next time the owner opens Job sources (or presses Refresh), the portal takes in each new sheet once. It fills blank fields only: a value the
owner typed or cleared stays, and paused or blocked employers are left alone. It opens only sheets the owner's own account owns, so it needs no
access to the rest of the Drive. The sheets already taken in are kept in the script property SOURCE_MAIL_DONE.

### Show or hide jobs

The Show or hide jobs tab takes every posting off the site, or puts them back. It sets the repository variable JF_BOARD_HIDDEN to yes or no with SOURCE_VARIABLE_TOKEN (below), then starts Publish site with GITHUB_REVIEW_TOKEN. Every publish reads the variable, so the jobs stay hidden through later collections until the owner shows them again. While hidden, the site is built without any job, employer name, posting text or health.json; visitors read that postings are hidden for now. Collection continues. The switch refuses to change anything until the publish-site.yml that reads the variable is on main. showing.txt on the site says yes or no, and the tab compares it with the setting. Without the dashboard, change JF_BOARD_HIDDEN under Settings > Secrets and variables > Actions > Variables and run Publish site.

Below the switch is the list of employers: those collected now and those planned (discovery leads and sources added by hand), with a search, Show or Hide for each, Hide all and Show all. Changes wait on the page until Publish changes, which saves them together in the repository variable JF_EMPLOYER_CHOICES and starts Publish site. The variable holds what happens to everybody ("rest") and the exceptions, so after Hide all an employer added later stays hidden until it is shown. pipeline/employer_choices.py explains the format and takes hidden employers out of every job file; if it cannot read the variable, nothing is published. A choice for a planned employer holds once it is collected, matched by the domain of its site (or its name). The switch above wins over the list. employer-choices.txt on the site is a fingerprint of the choices that are live. GitHub keeps up to about 3,000 exceptions. The needed publish-site.yml has to be merged by the owner first; until then the list changes nothing and says so. Hidden employers still count in health.json, and their ids and domains appear in the public logs of Publish site.

Hiding covers the site only. The saved postings in data/ and their history stay readable in the public repository.

### Collection controls

Merge the three workflow updates and the collector change together through owner review. Then add SOURCE_VARIABLE_TOKEN to the owner Apps Script project properties. Use a fine-grained GitHub token limited to Job-board with Variables read and write. Leave the review token unchanged. Never enter credentials into the spreadsheet. The portal manages the JF_SOURCE_HOLDS repository variable exclusively. Do not edit it by hand. It contains only held source IDs and the domains of held prospects. Requests requiring a hold fail visibly if controls cannot be configured.

Pausing, completing or discontinuing a source, denying or revoking permission, requesting removal, or selecting Do Not Collect stops future queued runs that receive that variable. Running or previously queued jobs may finish. Existing postings stay intact. Handle takedowns separately. Local and browser tools outside those workflows need the same holds before use. Scheduled never overrides a source disabled in sources.json. Changes to contact details alone do not grant permission or send email.
