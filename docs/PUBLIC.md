# Chat 5: public organizations (started 2026-12-22)

> **Changed by the owner on 2026-12-24:** a refusal (robots.txt, 403, 429, "noindex", a robot check) is no longer a no, as long as the site is safe. See
> "How pages may be read" in `docs/HANDOFF.md`. Where this page says an employer was refused, forbidden or left alone, that is history: it may be tried again
> once the new scraper is in (`docs/SCRAPER_PLAN.md`). Job Bank, LinkedIn and Indeed stay out.

Chat 5 collects category 1 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`): federal, provincial and
municipal governments, their agencies, and police. Its state is kept on this page, not in HANDOFF.md, so its saves do not
collide with the other chats.

## From the shared boards to the employers' own sites (owner, 2026-12-30)
The owner wants the employers on University Affairs, the Municipal Information Network and Alberta Municipalities read from their own job sites.
- **Switched after a trial:** UVic, Mount Royal, Kamloops (`hrsmart`), Concordia, Trois-Rivières (`sf_xml`), U of Alberta (`camh_oracle`),
  Lethbridge, Dalhousie, Regina, Kelowna (`peopleadmin`, new), Leduc County (`startdate`), Drummondville, Saint-Jérôme (`own_pages`),
  Maple Ridge (`hiring_platform`), Saint-Lambert (`pdf_list`), Edson (`one_page`),
  Calgary, Okotoks, Shawinigan (`own_pages`), Campbell River (`smartrecruiters`),
  MacEwan (`macewan`), St. Albert (`njoyn`), Sunshine Coast (`pdf_list`).
  `list_changed` closes the old copies from the board once the new list was read in full.
- UVic's and Concordia's hiring systems hold staff jobs only. Their professors' jobs are read from their own pages under `uvicfaculty` and `concordiafaculty` (`own_pages`).
- **Manitoba, York and Coquitlam switched on 2026-12-30** (trial: 135, 70 and 9 jobs, every opened page with its full text). Manitoba is `vip_jobs` with "paged": its page numbers are
  pressed, each job opens at `/default.aspx?REQ_ID=<number>`. York and Coquitlam are `offer_list` (`?offerlist`): nothing is pressed there; York's own "More results" link gives the jobs after the first 50.
  York's list holds staff jobs only; its professors' jobs are PDFs on its Vice-Provost Faculty page: `yorkufaculty` (`own_pages`, 10 of 10 with text).
- Kingston's list answers with an hCaptcha (Radware).
- **Being tried:** the entries whose id ends in `-own` (switched off). After a good trial the entry takes the employer's normal id.
- Drumheller's own page shows only seats on council boards (checked again 2026-12-30), so it stays on Alberta Municipalities for now.
- MacEwan's page fills its list
  from /data/careers/queries/all-active-postings.json. West Kelowna's own list (Oracle, `westkelowna-own`) said "no results" on 2026-12-30: try again later.
- Laval refused every way of reading on 2026-12-30. An employer whose own site cannot be read stays on its board.
- **Owner's decision (2026-12-30):** Saguenay, Longueuil, Laval, Drumheller, West Kelowna, Chilliwack and Kingston stay on the shared boards, and their own
  sites are tried again every week (a scheduled task). One that can be read is switched after a good trial, like the others.

## Start here (handoff written 2026-12-23 at Build 228, brought up to date the same day)
Whoever takes over is **chat 5, "Public"**. The first chat 5 stopped at Build 228; a second one took over on 2026-12-23.

**First steps**
1. Read `CLAUDE.md`, `AGENTS.md`, "Where jobs may come from" in `docs/HANDOFF.md`, then this page. Run `bash scripts/session-start.sh`.
2. Look at what the other chats are doing before you pick work ("Who does what" below), and tell them you took over chat 5. Keep
   this page as your state, not HANDOFF.md: chats that edit the same file hold each other's saves up.

**Where things stand**
- All 479 employers of chat 5's two lists were looked up. At Build 228, 208 were on and 195 of them had jobs: 5,379 jobs. All public
  employers together, from every chat: about 373 on, 12,700 of the board's 62,800 jobs.
- **Switched on by the second chat 5 on 2026-12-23**, each after a trial with the right places and closing dates:
  - Essex County, Ontario (JazzHR, 13 jobs) and Frontenac County (12; a posting that never mentions external applicants is left out);
  - Government of Saskatchewan (134 jobs, full texts). Its own address passes the visitor on to an Oracle server, which is now `host`;
  - Government of New Brunswick, in two entries. `newbrunswick` (the old list, 72 jobs): a title is pressed once (the owner's yes, below), the
    opened posting names its own address, and from then on it is read there. `newbrunswickportal` (30 jobs): the new Career Portal the
    government is moving to, an Oracle site its old postings link to. The 33 jobs of the old list with a portal
    number ("18163") are left to that entry ("portal" in `sources.json`); 5 of them were closed on the portal. So 39 + 30 = 69 jobs;
  - Town of Bonnyville (4; `pdf_list` now knows the "Download" buttons of WordPress Download Manager) and Magog (7; plain job data).
  - Victoriaville (5) and Blainville (6): reader `vip_jobs`, opened in a real browser. Nothing has to be pressed after all: each posting's
    share button names an address that opens it (`/rep.aspx?REQ_ID=...`), which is also the link visitors get;
  - BC Securities Commission (1): its Taleo page has no job data behind it, so `taleo_business` takes the text the page shows.
  - MD of Greenview (`mdgreenview`, 4 jobs): the text on a job page is a summary; `linked_posting` adds the PDF with the full posting. The
    end date in its job data is the end of a month, while the posting read says "until a suitable candidate is found": it is not shown;
  - Peel police (`peelpolice`, 5): its job pages do open at their own address, nothing has to be pressed. They only lack the site's job
    number field (`job_id_hidden`), so the number, pay and kind of work come from the table inside the text.
  Together: 11 employers, 260 jobs at their trials.

- **Hospitals, health regions, schools and conservation authorities (2026-12-24 and 25):** 77 more public employers on, each after a trial. At their
  first collection 72 of them had 3,100 jobs, 3,097 with full text (Version 297). What they use:
  - **Quebec's health network** (`wp_job_feed`): 13 hospitals and regions of Santé Québec share one kind of website with a feed of 100 jobs at a time;
    the reader now asks for the next pages (`&paged=2`). A region without a town is written "QC" in `places`, never "Québec (province)" (that is read
    as Quebec City). Côte-Nord is on Workland.
  - **eRecruit** (`erecruit`): Lakeridge, Niagara Health, Thunder Bay Regional. The list is the site's own RSS feed.
  - **Workland** (`workland`): North Bay hospital, Montreal Heart Institute, FrancoSud, Côte-Nord. Opened in the browser; the list already holds every text.
  - **TalentPoolBuilder** (`talentpool`): Windsor Regional, St. Joseph's Care Group, Providence Care (Kingston), Georgian Bay, Guelph General. The site gives at most 100 jobs; with exactly 100 nothing is closed.
  - **Infor** (`infor_candidate`): Unity Health Toronto. **Njoyn** (`njoyn`) now knows French labels (CECCE, Ottawa's French Catholic schools).
  - **Jobvite** (`jobvite`, "page_query"): The Royal, whose job pages send visitors to its website unless the address says otherwise.
  - Added on 2026-12-25 with readers we already had: Baycrest (SilkRoad pages, `own_pages`), Chapleau Health Services, Town of Maple Creek, Seabird
    Island Band, Casey House (no openings in late December), Hay River Health (one PDF per job, `pdf_list`; postings marked "(INTERNAL)" are left
    out), Northumberland Hills, St. Joseph's Health Care London (its own site, `ats.sjhc.london.on.ca`), the North Bay health unit, St. Joseph's Healthcare Hamilton (Workday) and Muskoka Algonquin (`schema_jobs`; the SilkRoad list it once had is empty).
  - **Closing dates:** "Internal Closing Date" and "Internal Deadline" are the last day for the employer's own staff. They are no longer shown as the
    closing date (`pipeline/extract.py`); that corrected about 145 jobs of AgeCare, Paladin, Trillium Health Partners, Dynacare, Vernon and others.
  - Brightshores lists some postings that are years old. They are on the hospital's own list of open jobs, so they stay, with their posting date.

- **Well-known public bodies, third list (2026-12-25, Versions 303 to 306 and later):** `discover/candidates_public2.json` (81 names; look them up with
  `list:public2`) and leads from the first two lists. About 55 more employers on, each after a trial. The biggest: Northern Health (623 jobs),
  CIUSSS Centre-Ouest-de-l'Île-de-Montréal (127), STM (50), OMERS (36), Quebec's ferries (24), La Caisse (23), HOOPP (15), Northeastern Public Health (15).
  What the readers learned on the way:
  - `own_pages`: `job_host` (postings on another official address of the employer, NL Hydro), `month_first` dates, and `title_prefix` /
    `title_suffix` now also clean the titles of the list; `one_page`: "Posting End Date" and `no_form_links` (no link to a form on another
    company's site, Conservation Halton); `schema_jobs`: `old_host` (the site map still names the former address, Northern Health);
    `avature` knows a second list layout; `talcura` knows "there are no current opportunities".
  - "Posting End Date" must stay a setting of one reader. As a rule for every posting (`pipeline/extract.py`) it changed 537 jobs, some wrongly.
  - Federal bodies that GC Jobs also lists (Mint, National Capital Commission, airport security) may be read from their
    own site: GC Jobs links to the same job page, so the board shows the job once. Not Defence Construction: its own list mixes in
    jobs for its own staff.
  - **Already on the board through another employer's list, do not add twice:** IWK, Service New Brunswick, Waterloo Regional Police, Ottawa Police,
    Saskatoon Police, Edmonton Police (City of Edmonton), CancerCare Manitoba.

- **Sites that refuse automatic readers (2026-12-25).** Asked by chat 5, the owner said yes: their public job pages may be read, slowly and without
  signing in. `pipeline/anyway.py` does it for an entry with `"read_anyway": "2026-12-25"` (the day of the yes) and for no other: robots.txt and "noindex" do
  not stop it, a refusal or a robot check goes to the Scrapling backup, guest cookies are kept for one run, and the pauses between
  pages stay. A broken certificate or an answer from an address that is not the employer's ends it; nothing is signed in to.
  - **On since then:** 84 employers, each after a trial with full texts. Provincial Health Services Authority (712), CIUSSS de la Mauricie-et-du-Centre-du-Québec (278),
    Recovery Alberta (198), Horizon Health Network (94), Santé Québec Gaspésie (CISSS) (74), Government of Yukon (70), Santé Québec Saguenay–Lac-
    Saint-Jean (CIUSSS) (69), BC Public Service (68), Primary Care Alberta (52), Hôpital Montfort (45), Yukon Hospitals (39), Royal Victoria Regional
    Health Centre (36), Société québécoise des infrastructures (33), Regional Municipality of Durham (30), Huron Perth Healthcare Alliance (28), Loto-
    Québec (26), Town of Newmarket (25), City of Cambridge (24), Sépaq (Société des établissements de plein air du Québec) (22), City of Lloydminster
    (21), Surrey Police Service (21), Ontario Shores Centre for Mental Health Sciences (20), Town of Caledon (19), County of Simcoe (17), NB Power
    (17), District Municipality of Muskoka (15); and with fewer jobs Agricorp, Alcool NB Liquor (ANBL), Bruyère Health, Camrose County, Canadian
    Museum of Nature, City of Colwood, City of Corner Brook, City of Courtenay, City of Peterborough, City of Quesnel, City of Spruce Grove, City of
    Whitehorse, Collingwood General and Marine Hospital, County of Bruce, County of Lambton, County of Renfrew, Durham Regional Police Service, Enova
    Power, Hamilton Police Service, Institut national de santé publique du Québec, Kingston Health Sciences Centre, Lac La Biche County, Metro Toronto
    Convention Centre, Norfolk General Hospital, Nova Scotia Liquor Corporation (NSLC), Oshawa Power, Prince Edward County (Ontario), Prince Rupert
    Port Authority, Regional District of Central Okanagan, Revenu Québec, Sioux Lookout Meno Ya Win Health Centre, Siège social de la Sépaq, South
    Simcoe Police Service, St. Joseph's Health Centre Guelph, Technical Safety BC, Technical Standards and Safety Authority, Toronto Police Service,
    Toronto Police Service, Toronto Transit Commission (TTC), Town of Amherst, Town of Amherstburg, Town of Collingwood, Town of Comox, Town of
    Drayton Valley, Town of Essex, Town of Innisfil, Town of Lincoln, Town of New Glasgow, Town of Niagara-on-the-Lake, Town of Oromocto, Town of
    Peace River, Town of Petawawa, Town of Truro, Town of Yarmouth, Township of Esquimalt, Vancouver Fraser Port Authority, WorkSafeBC, York Region.
  - **New readers:** `hrsmart` (HRSmart/Deltek: BC Public Service, York Region, Whitehorse, RVH Barrie, Newmarket, Simcoe County, Innisfil), `offer_list`
    ("?offerlist" sites: Surrey Police, SQI, WorkSafeBC),
    `startdate` (StartDate: Collingwood hospital, St. Joseph's Guelph, Lac La Biche, Port of Vancouver; the whole list comes in one answer), `itacit`
    (iTacit: Horizon Health), `curos` (Curos/Workzoom: Amherstburg, Essex, Renfrew County, Central Okanagan), `sf_xml` (the older SuccessFactors job
    site, `career<n>.sapsf.com/career?company=<code>`: Kingston hospitals, TTC, Cambridge, Peterborough; one public address gives every job with its
    full text), `myavanti` (the older Avanti job site, `<name>.myavanti.ca`: Bruce County, Spruce Grove). `ukg_jobs` reads a whole UKG job board (`/JobBoard/`) when the entry has `read_anyway`.
  - **Looking employers up:** **Find job sites** with `anyway:<domain>,<domain>` tries refusing sites; in a dump list the word `ANYWAY` before an address
    (also before `BROWSER`, `FRAMES`, `ANSWERS`) does the same.
  - **Opened, still without a reader or a trial:** Prepared, trial not yet passed: Bibliothèque et Archives nationales du Québec (BAnQ). Opened when asked for alone, and read in the ordinary way
    since 2026-12-29 (Dayforce; no `read_anyway` needed): Standards Council of Canada, Elexicon Energy, Fraser Valley Regional Library. Bible Hill
    (its page shows nothing without script), Catfish Creek and Mattagami conservation (no openings on 2026-12-29). No openings seen: Squamish-
    Lillooet, Lac Ste. Anne, Wheatland County, Osoyoos, Quesnel (on), Central Saanich (its own staff only), Lunenburg district (summer jobs as PDFs
    from March). Coaldale lists its jobs on Upsourced HR. The Royal Ontario Museum was not looked at again.
  - **Looked up last (2026-12-29), nothing added:** the Government of Prince Edward Island opens now: its jobs page (`www.princeedwardisland.ca/en/topic/jobs`)
    links to `jobspei.ca`, `jobspei.ca/pei-health-jobs` and `healthjobspei.ca`, which nobody has read yet. West Hants opens too, but only a job
    description as a PDF was found, no list of openings. Fraser Health's website opens, but its public job site (`careers.fraserhealth.ca`)
    answers "forbidden" (403) in every way tried. Nunavut's refused chat 5; it is on since then (`nunavutgov`).
  - **Still refusing on 2026-12-29:** Fraser Health's job site, CISSS de la Montérégie,
    Public Health Sudbury, the ports of Nanaimo, Halifax and Montreal, Credit Valley Conservation, the Auditor General of Alberta, the AMF
    (lautorite.qc.ca). BAnQ's hiring site (`banq-emploi.vipcloud.ca`) answers HTTP
    500. Asked for one at a time, several opened that had failed in a group (the reader's time runs out): Canada Lands, Hamilton Police, INSPQ,
    Kingston, the Port of Vancouver, Elexicon, Fraser Valley Regional Library, the Standards Council of Canada. The refusing ones wait for the owner's own scraper
    (`docs/SCRAPER_PLAN.md`), which runs on a home computer.

**What to do next**
1. Done 2026-12-24: the 11 employers above are on the board with their jobs, all with full text.
2. **iCIMS** (passed on by chat 1): Guelph, Region of Peel, Thunder Bay, Victoria, Manitoba Public Insurance and Alberta Securities
   Commission. Their job sites had no DNS answer on 2026-12-22, 2026-12-23 and 2026-12-24 (from GitHub). When they answer, one reader does
   them all. The pages of Guelph, Peel Region, Manitoba Public Insurance and the Securities Commission still send people there.
3. The rest of what chats 1 and 2 passed on to the Public chat: `docs/HANDOFF.md`, "Chat 1's open work" and "What chat 2 left". Checked on
   2026-12-23: the Legislative Assembly of Alberta and AGLC say themselves that they have no openings, and WSIB's list is still empty.
   **Unity Health Toronto** is on the board since 2026-12-24 (reader `infor_candidate`; trial run 51684670193: 54 jobs, 10 of 10 pages with
   text and pay; the rest fills in at the next collection). **The Ottawa Hospital** stays off: its job site's security certificate is
   incomplete, which the owner's rule of 2026-12-24 counts as not safe.
   **Sites that refuse:** allowed by the owner on 2026-12-25; see "Sites that refuse automatic readers" above for what opened and what is left.
   **Broken security certificate, never read:** The Ottawa Hospital, Saskatchewan Cancer Agency, SaskGaming, Saint John Energy, BC Housing's job list.
   No answer at all: South East Health Unit, the Jacques Cartier and Champlain bridges, Ingenium, Brandon Police.
4. **Careers pages looked at, still without a reader or a list:** Waterloo Regional Health Network (Infor Lawson),
   Aspen View schools (only a standing "Substitute Teacher" in December) and Canadian Rockies schools (small own pages), Black Gold schools (its list has no
   links to the postings), Quinte Health (Njoyn, its list address asks for a sign-in), Wellington-Dufferin-Guelph Public Health (Njoyn, nothing open),
   CIUSSS Est-de-Montréal (Taleo, its list shows no jobs), Brockville (nothing listed on its staff page). The teachers' jobs of Canadian Rockies
   schools are on ApplyToEducation, a shared board: ask first.
   From the third list: Manitoba Hydro (its list shows, but a job opens only by pressing it: ask first), Héma-Québec (`hemaquebec`, ready: 10
   featured jobs; the whole list needs its "Rechercher" button pressed: ask first), Halifax Water (CareerBeacon) is on a shared board: ask first.
   ARTM links its postings to Indeed: never. No readable list seen: Windsor, London, Guelph, Abbotsford and Transit Police, TVO, Efficiency
   Manitoba, Calgary Police (its page sends people to the City's list), Tourism Saskatchewan, Calgary Housing, Pacific Pilotage. BC Hydro's job page answered with an error (HTTP 500).
   Ready, but Workday answered "too many requests" at every trial: `otpp` (Ontario Teachers' Pension Plan), `optrust`, `imco`. Try them again.
5. **Look again in January:** Knowledge Network, Ontario Arts Council, Lakelands Public Health, MNBAQ, The Rooms, CEPEO (its list is offline until
   January 3) had no jobs in late December; Owen Sound and Brockville. On 2026-12-23 Owen Sound's page had only postings of 2025 "open until filled".
   Also without openings on 2026-12-25: EQAO, Infrastructure BC, Build Nova Scotia, Island Waste, Saanich Police, the National Film Board, Supply Ontario.
   Boucherville's list was empty too, and its list of job pages (`career-sitemap.xml`) answered with a robot check.

**Ask the owner first**
- **Opening a posting by pressing its title in the list.** Allowed for TransLink (2026-12-22) and, asked and answered on 2026-12-23, for
  New Brunswick, Victoriaville and Blainville: only to read the description, nothing is filled in or sent as an application. Only New
  Brunswick needs it. `MAY_PRESS` (`pipeline/browser.py`) names the sites; any other site needs its own yes first.
  On 2026-12-30 the owner also said yes, by name, to the University of Manitoba, York University and Coquitlam: page numbers and job titles.
- Anything on another shared job board. (Sites that refuse to be read: asked and allowed on 2026-12-25.) The yes of 2026-12-22 to
  the shared municipal boards was for the towns named on this page, not for others.
- **Collection runs less often than planned.** The schedule says every 3 hours, but GitHub started only 7 scheduled runs from
  2026-12-21 13:27 to 2026-12-23 09:01 UTC, about 3 a day. The schedule is a workflow file, so only the owner can change it. It is why texts
  fill in slowly: at 09:01 UTC on 2026-12-23, 1,257 of Saskatchewan Health Authority's postings (200 a run) and 522 of Manitoba's
  health regions (300 a run) still had no text. Those jobs are on the board, with a link to the employer.

**Closing dates on Oracle sites were a day late until 2026-12-23** (`camh_oracle`, about 60 employers, 1,545 jobs with a date). Oracle writes
the time in UTC, so "January 7, 04:00" is the end of January 6; of the postings that name their own deadline, 76 were a day late and 3
right. `last_day` puts that right, and jobs saved before are corrected at the next run and read again.

**Pay** (owner's request, 2026-12-24; for every category's employers). Three out of four postings that name their pay only do so in the
text, and the board's pay field stayed empty. `pipeline/pay.py` reads it for English postings and `pipeline/french.py` for French ones, while
the board is built, so nothing is collected again and postings saved long ago get it too. What the employer's hiring system gives comes
first; the text only fills an empty field, or one without any amount ("Subject to Qualifications"). Bonuses, premiums, allowances, sales
targets and pay per day, visit or mile are left alone, and an unclear amount is not shown.
- *Result on 2026-12-24:* 37,606 of 75,091 jobs with pay; before, 15,479 of 73,796.
- *How it was checked:* where the hiring system and the text both name the pay, they agree for 96 of 100 jobs. The differences that were looked
  at are the employer's own (two different figures) or a second rate for another group in the same posting. About 200 of the new ones,
  picked at random, were compared with their posting.
- *Known gaps:* a posting with a range for each city or level shows the first Canadian one. Pay every two weeks is shown as written, and the pay
  filter passes over it. A new wording goes into `tests/test_pay.py` first.

**How chat 5 works**
- Chat sessions cannot open most employers' sites; GitHub's computers can. To get pages, put addresses in a new
  `discover/dump_urls_chat5x.txt` (a to z and za to zzw are used; go on with `chat5zzx`), save, then run **Find job sites** with `only` = `dump:dump_urls_chat5x`.
  A line that starts with `BROWSER` opens the page in a real browser and also prints the addresses it asks for by itself (`DUMP-ASKED`):
  that shows how a list drawn by script gets its jobs. Nothing is typed or pressed, and robots.txt is asked first.
  `ANSWERS <address> => <part>` prints the data itself that the page gets from addresses with `<part>` in them. A reader can use the same
  (`Visit.answers` in `pipeline/browser.py`) for a site that gives its data only to a visitor who has the page open (Unity Health Toronto).
- Prepare an employer in `sources.json` with `"enabled": false`, save, run **Find job sites** with `quick:<id>,<id>` (at most 10 job pages
  each, nothing is saved), read the `TRIAL` lines of its log, and only then switch it on. Start it with
  `gh api -X POST repos/jologuevarra555-hue/job-board/actions/workflows/find-sites.yml/dispatches -f ref=main -f 'inputs[only]=quick:<id>'`.
  The waiting `chat/...` branch works as `ref` too, so a trial need not wait for the merge.
- Check that a trial's places and closing dates are right, that no posting describes one person ("READ FIRST"), and that no job is
  already on the board through GC Jobs or another employer.
- Wait for "MERGED" before the next save, then merge `origin/main`: two waiting saves that change the same file are held.
- Tests: `python3 scripts/run_tests.py`. The browser check (`e2e/board_check.py`) needs Python's
  Playwright, in a virtual environment outside the project, and `CHROME_PATH=/opt/pw-browsers/chromium` in a cloud session.
- After a merge, **New employers** reads what was just switched on (the seven towns: 4 to 25 minutes later), then publishes the site.

## Who does what (agreed with the other chats, 2026-12-22)
- **Chat 5 takes** only employers that are on nobody's list: `discover/candidates_public.json` (170: federal bodies with a
  job site of their own, provinces and territories, agencies, police) and `discover/candidates_towns.json` (309 cities,
  towns, counties and regional districts). It may also improve the `gc_jobs` reader (chat 1 is not working on it).
- **Chat 1 is closed** (2026-12-23). iCIMS (Guelph, Peel, Thunder Bay, Victoria) and its other public employers are chat 5's now.
- **Chat 2 is closed** (2026-12-23). Its readers `abmunis`, `municipal_network` and `university_affairs`, with the towns and universities
  that use them, are chat 5's now ("What chat 2 left, by category" in `docs/HANDOFF.md`).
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

## State (2026-12-22)
- **Looked up:** all 479 employers of both lists (counts: "Start here" above).
- **On, but with an empty job list** each time they were read: BC Assessment, WorkplaceNL, National Gallery of Canada, Municipality of
  the County of Kings, Midland, Wetaskiwin. Fraser Valley Regional District lists only jobs marked "Filled" or "Reviewing", which are
  left out. They are read again after every merge, so a new job appears by itself.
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
- **Not readable then, their choice (may be tried again since 2026-12-24):**
  - robots.txt or the site refuses: Québec, Yukon and Nunavut governments, Surrey, Durham and Hamilton Police, Port of Vancouver,
    Trans Mountain, Sépaq, NSLC, ROM. Ontario's robots.txt forbids its page of all jobs.
  - a robot check: Prince Edward Island, Port Hope, Côte Saint-Luc, Drummondville, Lincoln, Bruce County, Mission, Petawawa,
    Campbell River, Comox, Courtenay, Esquimalt, Colwood, Central Saanich, Quesnel, Osoyoos, Sunshine Coast, Squamish-Lillooet
    and North Okanagan regional districts, Drayton Valley, Peace River, Lac Ste. Anne County, Coaldale, Wheatland County,
    Saint-Jérôme, Saguenay, Shawinigan, Saint-Lambert, Amherst, New Glasgow, Lunenburg district, Yarmouth, Truro, West Hants,
    Corner Brook, and the towns on Workland.
  - a "noindex" tag: Amherstburg, Essex, Renfrew and Central Okanagan (curos.ca), Bathurst, Electrical Safety Authority,
    Crowsnest Pass, Lac La Biche County (its jobs are on llbc.startdate.ca).
  - UKG (20 employers such as Caledon, Lambton, Lloydminster, Yukon Hospitals, TSSA): robots.txt forbids the service that fills the
    job list. HRSmart (BC Public Service, Innisfil, Simcoe County): robots.txt forbids the list.
- **Readable in theory, no reader yet:** see "What to do next" above. Toronto Public Library needs a login.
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
