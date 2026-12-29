# Plan: the Security page of the owner's portal (2026-12-27)

**The goal:** the owner sees, without technical words, how the project is protected, tries pretend attacks, and sees what the
guards report right now. The job board is a house; each protection is a guard at one way in.

| In the house | What it really is | Code |
|---|---|---|
| Gate | address checks: public address, virus list, strange detours | `pipeline/public_web.py`, `pipeline/site_check.py` |
| X-ray | text written to steer an AI (prompt injection), also hidden text | `pipeline/injection.py` |
| Sniffer dog | scam wording and links | `pipeline/trust.py` |
| Shop window | postings are shown as text and never run | `ui/board.js`, `scripts/build_site.py` |
| Staff door | risky chat changes wait for the owner | `scripts/review_check.py` |
| Your office | Google account and authenticator code | `reports/owner.gs` |
| Night patrol | the Security watch workflow | `.github/workflows/security.yml` |

## Step 1: the draft (built)
- **Trials:** 15 in `tests/fixtures/security_trials.json`. `scripts/security_trials.py` puts the postings and chat changes through the real checks;
  `node --test reports/test.mjs` does the same for the two portal trials. `tests/test_security_trials.py` runs before every merge, so weakening a guard
  makes a trial fail. One trial ("polite") is allowed to slip past: the word checks do not catch every wording, and the page says so.
- **Try your own:** the same word lists, in the browser (`reports/public/guards.js`). It does not check hidden text or addresses of pages.
- **On duty right now:** `security_()` in `reports/owner.gs` (GitHub runs, kept 4 minutes), `health.json` and the Code review list.
- **To change a trial:** edit the JSON file and run the two tests. The page's answers are from the day the owner script was built.

## Putting it in the portal (owner)
Build the owner script as in `reports/README.md`, paste it into the owner Apps Script project (keep the SHEET_ID and OWNER lines), then
Deploy > Manage deployments > Edit > New version > Deploy. No new key or permission is needed.

## Later steps (each needs the owner's yes)
2. **History:** keep a row per week in the reports spreadsheet: postings stopped, by guard, so a sudden rise shows.
3. **A round on demand:** a button that starts the Security watch workflow. The portal's token can already do that.
4. **An alarm:** an e-mail when a guard has something new, sent with the Code review e-mails that exist.
