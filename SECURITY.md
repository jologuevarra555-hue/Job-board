# Security

Job Finder publishes public job postings on GitHub Pages. Browsing needs no account.
The optional [report inbox](reports/README.md) runs separately. Visitor comments can contain
personal data. Never publish the database or add comments, notes or enrollment codes to Git.
The public Apps Script project accepts submissions only. Deploy the separate inbox as
Only myself. It checks the active Google account against the owner on every request.
The shortcut opens that deployment. Google controls sign-in, including any account passkey.

| Risk | What protects against it |
| --- | --- |
| A careers site (or a fake one) slips a harmful link or script into a job posting | Links are kept only if they are plain https/http addresses (`pipeline/board.py` `safe_url`, again in `ui/board.js`); job text is only ever added as text, never as HTML; the page's Content-Security-Policy runs no inline script; the scam check hides jobs with harmful links or scam wording (`pipeline/trust.py`) |
| A hostile or hacked job site names a file on the collecting computer, or an address inside GitHub's network, as a job page (what is read is saved in public) | Every reader refuses anything but public http(s) addresses, checks every redirect and the computer it really reached, and gives up on answers that never end (`pipeline/public_web.py`, 2026-12-26) |
| A job site is hacked or fake: reported for viruses or phishing, a broken security certificate, or it sends the reader to a strange address | It is not read, its saved jobs are kept, and the owner sees it on the dashboard's Collection health tab (`pipeline/site_check.py`; the names of sites are looked up in Cloudflare's free malware list, nothing else is sent) |
| Another website shows the board inside its own page and tricks visitors into clicking it | The board hides itself when it is inside another page (`ui/look.js`) |
| A chat's change hides from the safety checks behind an accented or odd file name, a link, `.gitattributes`, or a program placed in `data/` or `tests/` | `scripts/review_check.py` reads all of these and holds the change (2026-12-26) |
| Someone uses the "Add a job site" form to reach private networks or to inject commands | Typed text reaches scripts only as data; the site check only visits public addresses and honours robots.txt (`pipeline/check_site.py`, `pipeline/safefetch.py`); nothing is collected until the owner merges the pull request |
| A stranger's pull request tries to run code with write access | No workflow uses `pull_request_target`; pull request checks get a read-only token; only `chat/*` branches pushed by collaborators are merged automatically, and the merge rules run from `main`, not from the branch; a branch's tests run in a throwaway Docker container with no token or history, and a branch that changes the merge rules (`scripts/auto-merge.sh`, `scripts/check_overlap.py`) or a workflow waits for the owner |
| A password or key is committed by mistake | `.gitignore` blocks key files; `pipeline/security_scan.py` checks every tracked file before every merge and every week |
| A chat is tricked (for example by a fake job posting) into saving harmful work | Safety checks (`scripts/review_check.py`) hold risky changes (keys, code that runs text, new websites, packages, removed tests, changed instructions, sign-in, page readers or security files) for the owner's review on the private dashboard; accept and reject are signed with `REVIEW_KEY`, so only the owner can decide (`.github/workflows/review-decision.yml`) |
| The owner's dashboard shows collection details | `health.json` on the public site is built only from files already public in the repository (counts and statuses, no job text, nothing personal, `pipeline/health.py`); the dashboard itself opens only for the owner with an authenticator code |
| Somebody else puts an employer on the site | New employers go on only with the owner's Approve on the private dashboard: a message signed with `REVIEW_KEY`, valid for one hour and once, for exactly the settings the owner saw (`.github/workflows/employer-decision.yml`, `scripts/decide_employers.py`); a save that switches one on any other way waits in Code review |
| A package the project uses gets a known security hole | Dependabot opens an update pull request; the Security watch workflow runs `pip-audit` every week |
| A mistake in the code opens a hole | CodeQL scans the Python, JavaScript and workflows every week and on every change to `main` |

## The automatic security system

1. **Before every merge** (Auto merge chat branches): `tests/test_security.py` runs with the other tests. A change that
   brings back a known hole (a script link, inline script, an unsafe workflow, a committed secret) is not merged.
2. **Every week and after every change to `main`** (Security watch workflow): the security check, `pip-audit` and
   CodeQL run. If anything is found, an issue titled **Security watch: problems found** is opened (or updated) with the
   details and what to do. When a later run is clean, the issue is closed by itself.
3. **Dependabot** opens pull requests for package and Action updates, security fixes first.
4. **Getting better over time:** every new kind of problem gets a check in `pipeline/security_scan.py` and a test in
   `tests/test_security.py`, so it is checked for on every change from then on.

## The merge robot's keys

GitHub runs a workflow that starts from a branch as it is **on that branch**, so a tricked chat could rewrite one and use its
keys, or save straight to `main`. Three things stop that (`tests/test_workflow_keys.py` watches the first):

1. A chat's save starts only `chat-saved.yml`, which has no permissions and no secrets. The merge robot then starts from `main`.
2. The secrets are in the GitHub **environment** `robot`, which only opens for `main`, and no longer in the repository's own list.
3. The ruleset for `main` accepts changes only from a pull request or from the robot's own key (`ROBOT_KEY`).

Set up once, in this order. Never paste a key into a chat.

1. Merge the pull request with these workflows.
2. Settings > Environments > New environment, name `robot`. Under "Deployment branches and tags" choose "Selected branches and tags" and add `main`.
3. In the dashboard's Apps Script editor run `makeReviewKey` and copy the new key from the log. In the environment `robot`, add it as the environment
   secret `REVIEW_KEY`.
4. Settings > Secrets and variables > Actions: delete the **repository** secret with that name (and `FIRECRAWL_API_KEY`, which nothing uses any more). Until then a chat's branch can still reach them.
5. Make the robot's own key: open shell.cloud.google.com and run `ssh-keygen -t ed25519 -N "" -C robot -f robot`. `cat robot.pub` shows the public half:
   Settings > Deploy keys > Add deploy key, title `robot`, tick "Allow write access". `cat robot` shows the secret half: add all of it as the environment
   secret `ROBOT_KEY`. Then run `rm robot robot.pub`.
6. Run "Auto merge chat branches" once from the Actions tab. Its "checkout" step must be green.
7. Only then: Settings > Rules > Rulesets > the rule for `main`: tick "Require a pull request before merging" (0 approvals), and add "Deploy keys" to the
   bypass list. If saving job data ever fails after this, untick it again: nothing else depends on it.

What this does not stop: a chat works on GitHub with the owner's own account, so it could still open **and merge** a pull request. That shows in the
pull request list. Only a separate GitHub account for the chats would close it.

## Settings the owner should have on (GitHub > Settings)

- Code security: Dependabot alerts, Dependabot security updates, Secret scanning, **Push protection**, Private
  vulnerability reporting, CodeQL (default setup is fine if the Security watch workflow is not used).
- Branches: a rule (ruleset) for `main`: block force pushes and deletion, require a pull request (see "The merge robot's keys").
- Actions > General: "Read repository contents" as the default token permission; require approval for workflows
  from outside contributors (first-time contributors at least); allow only GitHub's and verified actions.
- Your GitHub account: two-factor authentication with a passkey or security key.

## Reporting a problem

Please report security problems privately: **Security tab > Report a vulnerability** on this repository. Do not open a
public issue for them.
