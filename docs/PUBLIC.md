# Chat 5: public organizations (started 2026-12-22)

Chat 5 collects category 1 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`): federal, provincial and
municipal governments, their agencies, and police. Its state is kept on this page, not in HANDOFF.md, so its saves do not
collide with the other chats.

## Who does what (agreed with the other chats, 2026-12-22)
- **Chat 5 takes** only employers that are on nobody's list: `discover/candidates_public.json` (170: federal bodies with a
  job site of their own, provinces and territories, agencies, police) and `discover/candidates_towns.json` (309 cities,
  towns, counties and regional districts). It may also improve the `gc_jobs` reader (chat 1 is not working on it).
- **Chat 1 keeps** its third list (from "Pembina Pipeline" on in `candidates.json`), iCIMS, Niagara and Peel.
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

## State (2026-12-22, second save of the day)
- **Looked up:** all 479 employers of both lists. At 21:05 UTC on 2026-12-22, 201 employers of chat 5's lists were on and 188 of them
  had jobs on the board: 5,497 jobs.
- **On, but with an empty job list** each time they were read: BC Assessment, WorkplaceNL, National Gallery of Canada, Municipality of
  the County of Kings, Midland, Wetaskiwin. Fraser Valley Regional District lists only jobs marked "Filled" or "Reviewing", which are
  left out. They are read again after every merge, so a new job appears by itself.
- **Descriptions still being read:** Saskatchewan Health Authority (1,692 to go, 200 a run) and Manitoba's health regions (`wrha`, 1,110
  to go, 300 a run). Their jobs are on the board already, with a link to the employer.
- **First group (Build 135):** 94 employers that fit a reader the project already had: Canadian Nuclear Laboratories, NRC, Marine
  Atlantic, Canadian Forces Morale and Welfare Services, Saskatchewan Health Authority, WorkSafe-type boards, securities and
  energy regulators, transit agencies, police services and about 50 towns and counties.
- **Second group (Build 141 and the save after it):**
  - **Governments:** Manitoba (`manitoba`), Newfoundland and Labrador (`newfoundland`, 72 jobs at the first trial), Northwest
    Territories (`prevueaps`), and Manitoba's health regions on one site (`wrha`: 1,704 jobs, 300 job pages a run at most).
  - **Towns that list jobs on their own site** (`own_pages`): about 60. Its settings (selectors, prefixes, PDF postings) are
    explained at the top of `pipeline/sources/own_pages.py`. A posting that is a scanned PDF is shown with its title only.
  - **Towns on CivicPlus** (`civicplus`): 14. Their job pages are filled in by the visitor's browser and their robots.txt
    says that links and short excerpts may be used: the board shows the start of the text and links to the town's own page.
  - **All jobs on one page** (`one_page`, chat 3's reader): Wilmot, Kincardine.
  - Merritt and County of Grande Prairie (`smartrecruiters`, one plain list for small employers).
  - York Regional Police, WCB Nova Scotia, Hydro Ottawa; OSC and Ontario Health when Workday's slow server answers.
- **Prepared, but off:** Collingwood, Niagara-on-the-Lake, Oromocto, Camrose County and Prince Edward County (Ontario) read
  correctly on one try and answered with a robot check on another: that is a no. PSP Investments (Workday's slow server; also hires abroad).
  - Muskoka (`ukg_jobs`, for UKG employers whose own site links to each job: UKG's robots.txt allows the job pages and forbids
    the service that fills the job list). Its reader works, but the District's own page came back empty on two of four tries.
  - Frontenac County (`one_page`): on 2026-12-22 all 13 postings were an "Internal Competition". Switch it on only with a way to
    leave those out (chat 3's waiting "skip_text" option can: "^Internal Competition").
- **Not readable, their choice (do not work around it):**
  - robots.txt or the site refuses: Québec, Yukon and Nunavut governments, Surrey, Durham and Hamilton Police, Port of Vancouver,
    Trans Mountain, Sépaq, NSLC, ROM. Ontario's robots.txt forbids its page of all jobs.
  - a robot check: Prince Edward Island, Port Hope, Côte Saint-Luc, Drummondville, Lincoln, Bruce County, Mission, Petawawa,
    Campbell River, Comox, Courtenay, Esquimalt, Colwood, Central Saanich, Quesnel, Osoyoos, Sunshine Coast, Squamish-Lillooet
    and North Okanagan regional districts, Drayton Valley, Peace River, Lac Ste. Anne County, Coaldale, Wheatland County,
    Saint-Jérôme, Saguenay, Shawinigan, Saint-Lambert, Amherst, New Glasgow, Lunenburg district, Yarmouth, Truro, West Hants,
    Corner Brook, and the towns on Workland.
  - a "noindex" tag: Amherstburg, Essex, Renfrew and Central Okanagan (curos.ca), Bathurst, Electrical Safety Authority,
    Crowsnest Pass.
  - UKG (20 employers such as Caledon, Lambton, Lloydminster, Yukon Hospitals, TSSA): robots.txt forbids the service that fills the
    job list. HRSmart (BC Public Service, Innisfil, Simcoe County): robots.txt forbids the list.
- **Readable in theory, no reader yet:** jobs written on one page without an address of their own, or filled in by the browser
  (Owen Sound and Brockville, which had no open jobs; Essex County, MD of Greenview, Boucherville, Magog,
  Victoriaville, Blainville, Town of Bonnyville, Lac La Biche); New Brunswick's government (form pages); Saskatchewan's
  (Oracle, `saskgov`, answered "not found"); BC Securities Commission; Peel police; Toronto Public Library (needs a login).
- **The shared municipal boards** (municipalinfonet.com and its French side rimq.qc.ca; abmunis.ca), where municipalities post jobs
  themselves: on 2026-12-22 the owner said yes to 14 more towns there. A look at each town's own site first showed that nine
  have an official one that can be read, and it has more jobs than the board (Taber 10 against 2, Lévis 14 against 11, Olds 6
  against 4, Terrebonne 13 against 10), so it is read instead: Prince George, Medicine Hat, Yellowknife (PrevueAPS), Terrebonne,
  Gatineau (Njoyn), Olds (Avanti), Penticton (Scout Talent; its postings on the board only say "apply here"), Taber, Lévis (own
  pages). On the shared boards: West Kelowna (its page lists titles and "Open" or "Closed", no postings), Leduc County
  (startdate.ca, filled in by script), Edson (all text on one page), Drumheller (its own page shows committee seats only) and
  Trois-Rivières (SuccessFactors, forbidden by robots.txt). Each town is read in one place only, so no job shows twice.
- **French postings** (owner's request, 2026-12-22): `pipeline/french.py` decides while the board is built, so saved postings need no
  new visit. A posting a reader needs French for is marked "French" (on the right of its card, on the left of the open posting); one
  written out in both languages is not. When the employer's site gave no pay, the pay its French text names is shown the way the rest
  of the board writes it ("37,50 à 76,43 $/h" becomes "$37.50 to $76.43 an hour"), so the pay filter finds it too. Bonuses,
  allowances and amounts per day are left alone. An open French posting has a "Translate to English" button; it always opens in French.
  `ui/translate.js` translates on the visitor's own device with Mozilla's Firefox translator (`ui/translate.txt`: sources, licence,
  checksums), downloaded once (28 MB) when the button is first pressed, so nothing is sent anywhere and there is no key or bill. Job
  words it gets wrong ("Plongeur" became "Diver") are listed under JOBS in that file.
- **Seven more towns on those boards** (the owner said yes on 2026-12-22): Saguenay, Shawinigan, Drummondville, Saint-Jérôme and
  Saint-Lambert (rimq.qc.ca), Campbell River and Sunshine Coast Regional District (municipalinfonet.com). Their own sites answer with
  a robot check and are not read. At the trial: 37 jobs, all with full text (runs 51173800419 and 51173805713). At most 8 job pages
  a run each, 20 seconds apart: a new town fills in over a run or two.
- **Joined letters from PDF postings** ("beneﬁt", "posiƟon", "MicrosoŌ") are taken apart while the board is built
  (`_letters_apart` in `pipeline/description.py`): 296 postings of 24 employers on 2026-12-22.
- The web addresses in both lists were written from memory: check that a site really is that government before switching it on.
