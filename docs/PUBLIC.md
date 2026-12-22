# Chat 5: public organizations (started 2026-12-22)

Chat 5 collects category 1 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`): federal, provincial and
municipal governments, their agencies, and police. Its state is kept on this page, not in HANDOFF.md, so its saves do not
collide with the other chats.

## Who does what (agreed with the other chats, 2026-12-22)
- **Chat 5 takes** only employers that are on nobody's list: `discover/candidates_public.json` (170: federal bodies with a
  job site of their own, provinces and territories, agencies, police) and `discover/candidates_towns.json` (309 cities,
  towns, counties and regional districts). It may also improve the `gc_jobs` reader (chat 1 is not working on it).
- **Chat 1 keeps** its third list (from "Pembina Pipeline" on in `candidates.json`), iCIMS, Job Bank, Niagara and Peel.
- **Chat 2 keeps** its two lists and the readers `abmunis` and `municipal_network`, with the towns named in its next steps.
- **Chat 3** has non-profits (`docs/NONPROFITS.md`), **chat 4** businesses (`docs/PRIVATE.md`).
- `tests/test_find_sites.py` fails when the same employer is on two lists.

## How to look up a list
Find job sites with `only` = `list:public` or `list:towns` (add names after it for only those employers).

## CSIS, CRA, DND: already on the board through GC Jobs
The federal reader `gc_jobs` brings in every "open to the public" job from GC Jobs. On 2026-12-22 that included CSIS (9),
CRA (10), National Defence, CSE, RCMP, Parks Canada, the House of Commons, the Senate, NRC, OSFI, the Royal Canadian Mint and
about 60 more. Do not add a second reader for one of them unless its own site shows jobs that GC Jobs does not have:
the same job would then be on the board twice.
- When GC Jobs only links to an agency's own site and that site is read too (Bank of Canada, CMHC), the board shows the job
  once, from the agency's own site (`without_copies` in `pipeline/board.py`, compared by the address of the job page).

## State
- The web addresses in both lists were written from memory: check that a site really is that government before switching it on.
