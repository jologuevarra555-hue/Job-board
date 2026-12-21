# Private Google Drive report inbox

Use one private spreadsheet and two separate standalone Apps Script projects. Neither project needs a visitor login or stored user profiles. Keep the spreadsheet, both script projects and the generated code private. Only the intake web app accepts anonymous submissions.

1. In the owner's My Drive, create a new restricted spreadsheet called Job Finder Reports. Rename its blank tab Reports. Avoid shared folders. Keep row order intact. Use the dashboard to sort through reports.
2. Set REPORT_SHEET to the spreadsheet ID and REPORT_OWNER to the primary Google account email in the local environment. Run `node reports/build.mjs` from the repository root. It writes local/google/owner and local/google/intake, excluded from Git. Each directory contains the standalone script and its Apps Script manifest.
3. Deploy the owner project first, running as the deploying owner with Only myself access. Open the /exec link and immediately enroll a time-based authenticator to initialize the header. Choose Show one-time setup key in private. Save it securely and verify within 15 minutes. Reloading retains the pending setup without revealing the key. Restarting invalidates the unfinished key. Only the first successful code registers the key. Check that signed-out visitors cannot open it. Require a new code on each open. Lock inbox revokes access on the server and clears the view. Sessions expire after 15 minutes. Five failures trigger a cooldown. The next unlock shows the latest lockout and submission limit events. These controls do not cover direct Drive or Apps Script access. Protect the Google account with a passkey and two-step verification. Reserve M1 for the latest traffic warning.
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
3. In the Apps Script editor, run `makeReviewKey` once and copy the key from the log into GitHub: Settings > Secrets and
   variables > Actions > New repository secret, named `REVIEW_KEY`.
4. Create a fine-grained token on GitHub (Settings > Developer settings > Fine-grained tokens): only the Job-board
   repository, permission Actions: Read and write, nothing else. In Apps Script > Project Settings > Script
   properties, add it as `GITHUB_REVIEW_TOKEN`. Renew it before it expires.
5. Run `setupCodeReviewEmails` once in the editor to get an email when something new is waiting.

## Collection health and PC tools (owner dashboard)

The Collection health tab shows the same checks as the Collection health page Codex made for the owner's PC
(Employers, History, Accuracy, Efficiency, Recommendations), from anywhere. The numbers come from `health.json`, which
`scripts/build_site.py` writes next to `board.json` after every collection (`pipeline/health.py`; tests in
`tests/test_health.py`). It is built only from files already public in this repository: per-employer counts and
statuses, no job text and nothing personal. Run history comes from GitHub's list of workflow runs (read with the same
`GITHUB_REVIEW_TOKEN`, or without it), cached for 20 minutes. Coverage over time is kept in a "Health history" tab that
the dashboard adds to the reports spreadsheet, one row per new collection.

The PC tools tab lists the Chrome extension pages that must run on the owner's PC (Daily sync, Collect WD3 boards,
Verify jobs, Collected postings) and shows when the daily browser sync last sent checked jobs
(`pipeline/browser_jobs.json`). The PC tools themselves stay on the PC; they are not in this repository.

Setup: none beyond pasting the newly built owner script (keep the SHEET_ID and OWNER lines) and deploying a new
version. If the tab says health is not published yet, run Publish site from GitHub's Actions tab once.
