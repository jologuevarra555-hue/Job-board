# Job Finder reports

The board stays public. The separate Worker accepts submissions from the board origin and serves the owner inbox. Only the Worker has the D1 binding. Keep production data, credentials and local state out of Git. Treat all visitor comments as untrusted.

## Activate once

1. From reports/ with Node 24 and pnpm 11, run `pnpm install --frozen-lockfile`, then `pnpm exec wrangler login`. Confirm the Cloudflare account.
2. Run `pnpm exec wrangler d1 create job-finder-reports`. Put the returned database_id in wrangler.toml, replacing the placeholder. Check BOARD matches the public origin.
3. Run `pnpm exec wrangler d1 execute job-finder-reports --remote --file=schema.sql`, then `pnpm exec wrangler deploy`. Keep the resulting HTTPS origin. Without SETUP the empty database refuses enrollment.
4. Generate a random, unique 32-byte code in a password manager. Use `pnpm exec wrangler secret put SETUP` and paste it only at the prompt. Visit the Worker directly, expand First time here, enter that code and register the owner passkey. Lock and unlock to confirm access. Remove the temporary secret with `pnpm exec wrangler secret delete SETUP`. Only one owner row can exist.
5. Set REPORTS in scripts/build_site.py to the exact Worker origin without a trailing slash. Use the repository save queue. Check a real submission from the published site. After changes to ui/reasons.js deploy the Worker before publishing the new board.

Ctrl+D or Command+D opens the inbox. Bookmark its address on mobile or if the browser intercepts the shortcut. The board sends the job key, title, employer, category and visitor comments. The Worker uses the connecting IP for rate limiting without putting it in the reports table. Reports and notes persist until removed from D1. Review stored information periodically. Copy issue omits private notes.

The session expires after 15 minutes. Save notes before that time. For a lost passkey, the Cloudflare account owner must first remove SETUP if present, clear tickets and the owner row in D1, and repeat enrollment with a new secret. Preserve the reports table.

## Checks

Run `node --test test.mjs` from this folder. For local browser tests use a separate local D1 database, a fresh .dev.vars with SETUP and BOARD, and a localhost Worker. Never use production credentials in a test.
