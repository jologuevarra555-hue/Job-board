# Chat 3: non-profit and charitable organizations (started 2026-12-22)

Chat 3 collects category 3 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`). Its state is kept on this
page, not in HANDOFF.md, so its saves do not collide with chats 1 and 2, who both edit HANDOFF.md.

## How chat 3 works
- The list of organizations is in `discover/candidates.json`: every entry with `"kind": "nonprofit"` (from "Boyle Street
  Community Services" on). Alberta first, then national, then the other provinces.
- Only an organization's own official careers page, or the hiring system that page links to, is used. The same rules as
  everywhere: robots.txt is followed, and a robot check or a "forbidden" answer is a no.
- Steps: Find job sites (looks up the hiring system) → an entry in `sources.json`, switched off → a trial run
  (`only` = `quick:<id>,...`) → switched on when the trial shows real jobs.
- Left to chat 1 because they are already on its list: Good Samaritan Society, Canadian Blood Services.

## State
- Already on the board before chat 3 started: Bissell Centre.
- First list of organizations added to `discover/candidates.json` on 2026-12-22. The web addresses were written from memory, so
  check that a site really is the Canadian organization before switching it on. No results yet.
