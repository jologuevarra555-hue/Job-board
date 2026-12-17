# Private Google Drive report inbox

Use one private spreadsheet and two separate standalone Apps Script projects. Neither project needs a visitor login or stored user profiles. Keep the spreadsheet, both script projects and the generated code private. Only the intake web app accepts anonymous submissions.

1. In the owner's My Drive, create a new restricted spreadsheet called Job Finder Reports. Rename its blank tab Reports. Avoid shared folders. Keep row order intact. Use the dashboard to sort through reports.
2. Set REPORT_SHEET to the spreadsheet ID and REPORT_OWNER to the primary Google account email in the local environment. Run `node reports/build.mjs` from the repository root. It writes local/google/owner and local/google/intake, excluded from Git. Each directory contains the standalone script and its Apps Script manifest.
3. Deploy the owner project first, running as the deploying owner with Only myself access. Open the /exec link to initialize the header row. Check that signed-out visitors cannot open it. Google handles sign-in. An existing Google session may open the dashboard without another passkey prompt. Hide reports clears the screen after 15 minutes without signing out.
4. Deploy intake separately, running as the owner with Anyone access including anonymous users. Never put owner code in this project. Check that the owner account allows anonymous web apps. The public endpoint accepts JSON as text/plain. The script limits submissions to 60 per minute using a best-effort cache and stops after 50,000 reports. Monitor Apps Script quotas and archive old reports privately.
5. Set REPORTS and INBOX in scripts/build_site.py to the respective intake and owner deployment IDs. They are public routing information. Never add the spreadsheet ID, account email, tokens or visitor data to GitHub. Use the project save queue. Confirm job and site reports from the live board, then review and change their status using Ctrl+D.

Run `node --test reports/test.mjs` with Node 24 to check the generated scripts against an in-memory simulation. Redeploy intake when categories in ui/reasons.js change. Build and deploy owner when the dashboard changes.

Starred jobs remain local to the visitor's browser. Future Google sign-in and individual saved jobs must be isolated from this owner-only spreadsheet.
