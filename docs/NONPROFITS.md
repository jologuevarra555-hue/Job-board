# Chat 3: non-profit and charitable organizations (started 2026-12-22)

> **Changed by the owner on 2026-12-24:** a refusal (robots.txt, 403, 429, "noindex", a robot check) is no longer a no, as long as the site is safe. See
> "How pages may be read" in `docs/HANDOFF.md`. Where this page says an employer was refused, forbidden or left alone, that is history: it may be tried again
> once the new scraper is in (`docs/SCRAPER_PLAN.md`). Job Bank, LinkedIn and Indeed stay out.

Chat 3 collects category 3 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`). Its state is kept on this
page, not in HANDOFF.md, so its saves do not collide with chats 1 and 2, who both edit HANDOFF.md.

## Start here (handoff for a new session, 2026-12-23, evening)
The owner wants **more official job sites of Canadian non-profits and charities**. This part is enough to begin; the rest of the page is for looking things up (search it for a name before
working on that name).

**Where it stands** (2026-12-23)
- **579 organizations are on**: 566 counted by matching the name lists with `sources.json` (464 by the same count at the start of the day), and 13 more in the evening: twelve that show a robot check now and then (see below), and CMHA Toronto. What was added is under "Second session" below.
- The first 103 added that day were read by the collection of 18:08 UTC: 79 have 505 jobs open, every one with its text; 24 have nothing open.
- Every new entry has `"skip_talent_pools": true`: "talent pool" and "general application" entries stay off the board, as the owner decided for the private employers on 2026-12-23
  (`docs/PRIVATE.md`). It was also added to seven non-profits that were already on: `ymcaquebec`, `rickhansen`, `secondharvest`, `issbc`, `salvationarmy`, `archway`, `interiorcommunity`.

- **Newest state: "Third session, 2026-12-24" just below this part.** Read it first: about 1,100 are on, and the list of names is far from used up.

**First steps**
1. A fresh checkout of `main`, then `CLAUDE.md`, `AGENTS.md`, `docs/HANDOFF.md` (above all "Where jobs may come from") and this page, then `bash scripts/session-start.sh`.
2. Tell the other chats that you are the non-profit chat now. Private employers: `docs/PRIVATE.md`; public: `docs/PUBLIC.md`. Leave their employers to them.
3. Before adding a name, look for it in `sources.json` (name and domain), in `discover/candidates*.json` (a name may stand on one list only; a test checks this) and on this page.
4. Look at `data/normalized/rejected.json`: a record there makes the collection's "normalize" step fail.

**Decided by the owner on 2026-12-23: sites that show a robot check only now and then**
- Some sites answer GitHub's machines with "One moment, please..." on one visit and with the normal page on the next. Asked whether to skip or show them, the owner chose to show them: collect as much as we can for now; once
  the collecting is done, the owner will write to the employers and job sites and ask whether they want to stay on the board.
- How chat 3 does it: these sites are switched on and read like any other, on the visits where the page opens. When the check comes up, that visit reads nothing and the saved jobs stay. The check is not solved, the reader does
  not pose as something else, and there are no extra tries to get past it (chat 3's own limit, told to the owner; `docs/HANDOFF.md` has the owner's earlier "Don't bypass robot checks").
- They are `bgcwinnipeg`, `cornerstonewomen`, `burnsidegorge`, `cactusmontreal`, `ywcaquebec`, `anhbc`, `hullservices`, `clhmidland`, `posabilities`, `laruedesfemmes`, `genomebc`, `sourcesbc` and `broadmeadcare`.
  The full ads of `broadmeadcare` are PDFs that its robots.txt says not to read, so the board shows the place, the hours and the closing date, and people open the ad on the site.
  All their texts were read before they were switched on. Left out: two postings of CLH that only build a pool, and Sources BC's "Community Living Worker" (these name one home and describe the people who live there).
- HSC Foundation, C.D. Howe and MADD (madd.ca/pages/about-us/who-we-are/jobs-madd-canada/) also open now, with nothing open on 2026-12-23: look again. Moisson Québec answered 429, so it was left alone.
- One more visit to the others that had refused: still "forbidden" (403) are Canadian Red Cross, Scouts Canada, March of Dimes, Lookout, Covenant House Toronto, LOFT and Imagine Canada; DIVERSEcity's robots.txt says no. They stay off.
- The run's message says what a page without text does say: look for "One moment" and "sgcaptcha" in the log of "Collect jobs". In the collection of 18:08 UTC no site showed the check.
- Not changed by this: only employers' own job sites, never Job Bank, LinkedIn or Indeed; no postings that describe the people of one home.

**Open work, in this order**
1. **Prepared, but switched off:** see the notes in `sources.json` (`"note"`). Only `rainbowrailroad` is worth another try as it is (nothing was open).
   Staying off: `metacentre`, `lfsfamily`, `winnipegsymphony`, `unitedwaycanada`, `bcnu`, `mcconnell`, `workingwomen`, `ncsa`, `cmhayork`, `youthdale`, `specialolympics` (403 again and again; may be tried with Scrapling since 2026-12-24),
   `spectrumsociety` (postings describe the people supported), `habitatgo` (scans), `habitatnb` (the host of its files refuses), `cmhacalgary` (no job pages found), `npower`, `valoris`, `ecomm911` ("noindex"), `ewb` (mostly volunteer placements abroad),
   `worldrenew`, `righttoplay` (jobs abroad), `reginafoodbank` (its one posting is over).
2. **Look again** at the organizations with nothing open: the list is under "Second session" below. They need no lookup, only a look at the page that is named in `discover/dump_urls_chat3ap.txt` to `3as.txt`.
3. **Hiring systems without a reader:** HiBob (Neighbours Community Homes, 9 jobs, its page needs a browser), Paycor (United Way Greater Toronto), hrmdirect.com (Workplace Safety and Prevention Services), TalentNest
   (PACE), sigma-rh (Elementary Teachers' Federation of Ontario, Centraide Montréal). Each opens one or two employers, so a reader is not worth it yet. iCIMS (Alberta Motor Association, Pacific National Exhibition, Carefor): its
   host names do not resolve from GitHub's machines; the Public chat has it.
4. **New names:** see "Third session": the government's list of registered charities gives thousands more.
5. **Passed on by chat 1:** Canadian Blood Services (`bloodservices`, on and complete; ours if something breaks). Good Samaritan Society: tried again on 2026-12-23, its
   certificate is still incomplete, so a safe connection is refused.

**How to add an organization**
1. *Which hiring system?* Put the names in a new `discover/candidates_nonprofits9.json` (copy the layout of `candidates_nonprofits8.json`), save, and start **Find job sites**:
   ```bash
   gh api -X POST repos/jologuevarra555-hue/job-board/actions/workflows/find-sites.yml/dispatches -f ref=main -f "inputs[only]=list:nonprofits9"
   ```
   `ref` can also be the `chat/...` branch that `safe-push.sh` prints, while it still exists, so there is no need to wait for the merge. Each organization is one `FOUND {...}` line in the run's log.
   This session's own computer cannot open most hiring sites; GitHub's can, so lookups and trials run there.
2. *Entry:* add it to `sources.json` with `"enabled": false` and a `"home"` (for example "Windsor ON"). Copy the options of an organization that uses the same reader and is on. If the jobs are on another domain, add
   `"also_official": ["exact.host"]`; do not edit `pipeline/trust.py`.
3. *Trial:* `only` = `quick:<id>,<id>` reads ten job pages each, `trial:<id>` reads everything. Look at the titles, places, dates and texts.
4. *Read the texts* of every organization that supports people with disabilities or in their homes. A posting that describes the one person (or the people of one home) who would be supported does not go on the board. The
   trial marks some with "READ FIRST", but not all. Leave them out with `skip_titles`. Volunteer roles and "general application" entries are left out the same way.
5. *Good trial:* `"enabled": true`. Not good: leave it off and write the reason here.
6. *No reader fits:* put page addresses in `discover/dump_urls_chat3au.txt` and run `only` = `dump:dump_urls_chat3au`; the pages are in the log (gzip, base64, between `DUMP-BEGIN` and `DUMP-END`).
7. *Before saving:* `python3 scripts/run_tests.py` (two to three minutes).

**Good to know**
- **A refusal is no longer a no** (owner, 2026-12-24): robots.txt, a robot check ("One moment, please..."), 403, 429 and "noindex" may be gone around when the site is safe. Never guess an address.
- **A save can be held** when another chat changed the same file after you started ("Concurrent changes"). Merge the newest `main`, keep both sides, run the tests and save again. Shared readers are where this happens.
- After your save is merged, begin again from the newest `main`: it holds your work as one new commit, and an old checkout would see its own lines twice.
- `retrieved_at` in `data/raw/<id>/postings.json` only moves when the jobs changed. An old date does not mean that the site was not read; the log of "Collect jobs" says that.
- One bad run is not a changed site: at 00:41 UTC on 2026-12-23, 20 sites with their own pages or PDF files gave no text, and at 09:01 all 20 were read again (cause not looked into).
- **Decided by the owner:** hospitals, universities and Crown corporations are public. **Told to the owner, no objection so far:** unions, professional bodies, automobile clubs, Blue Cross, independent
  schools and sport organizations count as non-profit; credit unions and co-ops as private.
- **Old branches:** `chat/1222-051927-22131-2800`, `chat/1222-053249-22744-11582` and `chat/1222-123720-3386-24334` were chat 3's; everything in them is on `main`. The owner agreed on 2026-12-22 to delete these three,
  but a chat session is not allowed to; the owner can do it on GitHub's branches page. The other old `chat/...` branches are not chat 3's: leave them.

## Third session, 2026-12-24
- **Asked by the owner:** check those with nothing open again, and find more trustworthy non-profits and charities with a careers page.
- **Second look (64 pages):** practically all still have nothing open. The lists to look at again are under "Second session" and at the end of this part.
- **Where the new names come from:** the Canada Revenue Agency's open data on registered charities (T3010 returns of 2024 and 2025 on open.canada.ca: identification, web addresses, compensation). Every charity with at least 10 full-time
  staff and a website of its own: 10,138. Public bodies (schools, hospitals, universities) went to the Public chat as `discover/candidates_public_cra.json`; 3,501 non-profits were new to us. Being on this list also shows that a charity is
  real: only its own site and the hiring system linked there are read.
- **Looked up:** the 1,610 with 25 staff or more (`candidates_nonprofits10_01.json` to `10_10.json`, pages in `discover/dump_urls_chat3ba.txt` to `3bs.txt`) and, of the 1,890 with 10 to 24 staff,
  `candidates_nonprofits11_01.json` to `11_05.json` (pages in `3bt` to `3bv`). **All of `11_01` to `11_12` are looked up or running on 2026-12-25** (their pages in `3bz` to `3ch`). Start such runs five or six at a time: GitHub runs 20 jobs at once, and the robot that merges needs one.
  About one in nine of the larger ones has a hiring system, of the smaller ones one in thirty; half have a careers page.
- **The charities without a website in the government's list:** 3,269 with 10 full-time staff or more, large ones among them. Take out public bodies, daycares and names we know, and 2,375 are left, in `discover/names_nonprofits12_01.json` to `12_09.json`, each with
  its registered town and postal code and with addresses to try. `only` = `names:nonprofits12_01` opens those addresses and accepts one only when **the page itself shows the charity's name and its registered postal code or town**
  (`own_site` in `scripts/find_sites.py`); then it looks for the careers page as always. The log has a `FOUND {...}` line with `"proof"`, or `NOSITE "name"`. This is not guessing: an address without that proof is never used.
  About one charity in five is found this way (59 of 264 in the first list). `NOSITE` lines also show addresses with only the name or only the postal code: a person must look at those. `names_nonprofits14_*` is a second pass with more shapes of address,
  `names_nonprofits15_01` the larger ones with addresses known from general knowledge (the same proof is asked), `names_nonprofits13_01` child care organizations with 25 staff or more. `candidates_nonprofits16_01.json`
  holds the charities whose doubtful address was looked at by eye and is right (the page shows the charity's own postal address, or its name and town, in other words than the government's list). A web search for the name rarely helps: it shows job boards.
  **Read by 2026-12-25:** all of `12_*`, `14_01`, `15_*` and `16_01`; their careers pages are in `3ck` to `3cp`, more addresses confirmed by eye in `16_02`. The second pass `14_01` found only 9 of 264: `14_02` is hardly worth it.
- **The next names:** `candidates_nonprofits17_01.json` to `17_11.json`: 2,407 registered charities with a website of their own and 4 to 9 full-time staff, or 15 or more part-time, the largest first. Run them with `list:nonprofits17_01` and so on, five or six at a time. `17_01` to `17_06` are looked up (about half have a careers page; hardly any a hiring system): their pages are in `3cx`, `3cv`, `3cw`, `3cu`, `3cy`, `3cz` (`dump:dump_urls_chat3cx` ...), and these pages are read too: about one in three with a careers page had a job open that a reader can use; `17_07` to `17_11` are looked up as well (pages `3dd` to `3dh`, read). **After those:** `candidates_nonprofits18_01.json` to `18_07.json`, 1,427 smaller registered charities (2 or 3 full-time staff, or 8 to 14 part-time); all are looked up (about four in ten have a careers page, hardly any a hiring system): pages `3di` to `3dm`, all read. **No list of names is left:** charities with one employee or none are not worth a lookup;
  the pages of `16_02` were in `3cq` (read). Child care centres (names `13_01`): 51 found, 20 have a careers page (`3cs`); most have no website at all.
- **Quickest way to settings for many pages:** a small script can try `pdf_list`, `own_pages` and `one_page` with the usual headings on each downloaded page and keep the one that gives the most job titles; a person then only checks the result.
- **How to look quickly at a downloaded careers page:** run the project's own `parse_page` (one_page) or `parse_listing` (pdf_list, own_pages) on it: titles and text lengths show at once whether the settings are right, before a trial on GitHub.
- **On since this session:** 14 (morning), 154 (evening, Build 286: 132 of them showed 652 jobs right away, the other 22 have nothing open), 177 (Build 291), 82 (Build 294), 32 (Build 296), 88 (Build 311: 81 of them brought 267 jobs in the first two hours), 89 (Build 314) and then 66 (Build 316) on the night of 2026-12-25, 91 and then 83 that evening (Build 321), 10 (Build 322) and then 40 on 2026-12-26, 28 and more on 2026-12-29, each after a trial with its texts read. The 417 of Builds 311 to 321 brought 1,216 jobs by 2026-12-26, 02:50 UTC. The 291 of Builds 291 to 296 showed 888 jobs by that evening (277 of them had at least one; the other 14 have nothing open). More entries are prepared, switched off, until
  their trial is read: those with `"enabled": false` near the end of the non-profit part of `sources.json`.
- **Job lists built into a page** were missed by the earlier lookups: ADP's `<recruitment-current-openings cid=... ccid=...>` and Collage's `collageEmbed('name')`. The lookup sees them now. Pages downloaded before 2026-12-24 were searched for them again.
- **New reader `wp_job_feed`** (WordPress sites with "WP Job Manager": one feed with all jobs). A feed with more than one employer in it is refused: that is a job board (cmho.org).
- **New settings:** `pdf_list`: `title_from` ("file" or "document"), `title_prefix`, `title_suffix`; `title_pattern` (the words around the job's name in the document); `one_page`: `title_suffix`; `own_pages`: `places` (the town of each centre, for postings that name only the centre), `empty_text`, `pdf_host` (the file storage of the employer's website provider, for job pages that only link to a PDF). An empty list of a hiring system is normal, so an organization with nothing open is switched on when its own site links
  to that system: its next job then appears by itself.
- **Never use, the address was taken over by strangers:** jobstart-cawl.org, catholiccharitiestor.org, cfshw.com, mabmackay.ca, accessind.com, dinsdalepch.ca, camhs.ca (now a casino page), hospiceprincegeorge.ca (sends visitors to a gambling site, 2026-12-25; the hospice itself is real), autismspeaks.ca (sends visitors to a film blog, 212movie.com), jupx.org (Jeunesse Unie de Parc Extension; a gambling site), operationsharing.com (sends visitors to a marketing site), punkylake.com (Yeqox Nilin; a casino site), centredefemmesentrelles.org (a gossip blog). pinelodgetreatment.ca is empty (parked). lolcs.com shows the example jobs of its
  website template ("Houston"): not real.
- **"One moment, please..." on GitHub:** of 400 pages of small charities downloaded on 2026-12-25, 50 showed this robot check and 11 a similar one (a page that only reloads itself). Two hours later, one plain second visit opened all but four of them (`discover/dump_urls_chat3cj.txt`): it is worth trying again later. In the daily collection about 100 employers of all three chats meet it; their saved jobs stay on the board and the next day's visit usually works.
- **Boards of other employers, so not used:** healthcarecan.ca/job-board, edvance.ca (Guelph Community Christian School, London Christian Elementary and other Christian schools post only there), employmentserviceselgin.ca, aqlph.qc.ca, eccdc.org, cmho.org, allianceon.org/jobs, acc-society.bc.ca, greatsn.com, cscnl.ca/sectorjobs, communitylivingcareers.ca.
- **Only on Indeed, CharityVillage, SaskJobs or Facebook:** op-cc.ca, able2.org, accessbetterliving.ca, viah.ca, alzheimerrivesud.ca, inclusionpr.ca, monarchrecoveryservices.ca, sparklloydminster.ca, mahmowenchike.ca, westcentralabilities.ca, porcupineopportunities.ca, sterosehealthcentre.ca, tdcss.ca, mcha.ns.ca, parkviewhome.ca, prescottgroup.ca, fifehouse.org, youvillecentre.org, rivervalleyschool.ca, onecaresupport.ca, ioof.com, issiweb.ca, saraforwomen.ca, tricocentre.ca, hsomh.ca,
  milestonescc.ca, resourcefulfutures.org, newhavencentre.com, reginaiwc.ca, skillssociety.ca, huttonhouse.com, vdhf.ca, knollcrestlodge.com, mvhsc.ca, nisbetlodge.com, institutcanadien.qc.ca (Jobillico).
- **`"read_anyway"`** (Public chat's setting of Build 317, `pipeline/anyway.py`): an employer with it is read although its robots.txt says no or its site shows a robot check. Its value is the day the owner said yes to that employer.
  **Not used for any non-profit yet:** a test of the refused ones was stopped by the permission check on 2026-12-25, so ask the owner first. With a yes, mark and try the 45 UKG boards, the other refused entries, and look up the refused sites with `anyway:<domain>`.
- **Waiting for the owner's own reader until then** (robots.txt says no and GitHub's readers still stop there): the eight that always refuse (Canadian Red Cross, Scouts Canada, March of Dimes, Lookout, Covenant House Toronto, LOFT, Imagine Canada, DIVERSEcity),
  Special Olympics Canada, `clwallaceburg`, `saskatooncrisis`, `careerfoundation`, and the UKG boards of Pathways to Independence, Humber Meadows, Mill Creek Care Centre, St. Joseph's Cornwall (sjccc.ca), IDS North and West Vancouver (idsbc.org), Hopewell, Helping Hands Orillia, New Vista,
  Elmira District Community Living, L'Arche London (`larchelondon`), L'Arche Calgary, Karis and OFIFC.
  **45 UKG boards of large non-profits are prepared since 2026-12-25** (`"adapter": "ukg_jobs"`, off, from `alphahouse` to `ywinnipeg` in `sources.json`): YMCA of Greater Toronto, Goodwill Alberta, Calgary Stampede, WinSport, Union Gospel Mission, The Mustard Seed, Ranch Ehrlo, Atira,
  Karis, SickKids Foundation, Canadian Medical Association, Ontario Nurses' Association, Ocean Wise and others. Run `trial:<ids>` with the owner's scraper and switch on what lists jobs. Board number still unknown: IWK Foundation, The New Vista Society, Science World, Today's Family.
  Also `clcentralhuron`, `kscl`, `reginachristian`, `sjkschool` and `smls`, and everyone on **Rise People** (careers.risepeople.com; its robots.txt says no to all): Aunt Leah's, Britannia Mine Museum, UBCM, Winnipeg Foundation, Oak Bridge Academy,
  Victoria Women's Transition House, St. Michaels University School, Weston Forest, Nelson Waldorf School, Western Development Museum, Oshki-Wenjack (oshki.ca), Deen Support Services. St. Joseph's Home in Guelph (sjhcg.ca) uses StartDate (sjhcg.startdate.ca), for which there is no reader.
- **Left out of the postings:** `eafwr` "direct support" (described one person), `larchehomefires` "Core Member Specific Assistant" (same), volunteers, unpaid placements, board members and applicant pools.
- **Prepared but off, with the reason:** `communitybuildersbc` (82 jobs; the host of its PDFs answers 403 to robots.txt, so it waits for the owner's own reader), `taborvillage` (its links are gone), `capeschool`, `oceanacanada` (worldwide list, nothing in Canada),
  `bethany55` and `pads` (fine on the downloaded page, "list not found" in the trial), `scoutsducanada` (keeps postings of 2025 and spring 2026, half without a closing date),
  `miniyowe` (weekly honorarium, not a wage), `lrca` (unpaid placement), `aheia` and `rosseaulake` (robots.txt of their job files says no: for the owner's own reader), `fbcfcn` (volunteer roles only), `summitschool` (postings of 2024), and those that show "One moment, please" on most visits: `ontariocaregiver`, `gths`, `vimhs`, `juvenatnotredame`, `eebeauce`, `oncoreseniors`.
- **Not used:** jewishwinnipeg.org (jobs of several organizations), cjeb-s.ca and cfim.ca (jobs of local businesses), lestacade.ca (describes every position it has, open or not), rowanhouse.ca (files on a private SharePoint),
  jacstoronto.org and highparknaturecentre.com (say that nothing is open, and list old jobs below it), girlsinclimestone.ca (jobs of other Girls Inc. branches, 2023), ourkidscount.ca (file on SharePoint), deltawaterfowl.org (jobs in the United States), care4nurses.org, employmenthelp.org, nbbi.ca (job boards for others), cjecn.qc.ca, atlanticbaptist.ca (jobs of churches),
  lawc.on.ca (its "opportunities" are volunteer work), hcrsweb (one posting, "Join Our Team", without a job), bluewaterareafht (physicians only), compassrefugee.com (files on SharePoint), foranetwork.org (calls for proposals), lacroiseedelongueuil.qc.ca (postings are pictures), vernonfirstnationsfriendshipcentre.com (links to the UKG board of Westbank First Nation), leecaring.ca (links to Indeed), minburnfoundation.ca (no postings).
- **Prepared, off, look again:** `lmnhs` (its files are internal postings, closed in July 2026), `vspeel` (three of five postings are from 2025), `hiiyeyulelum` (all closed by 2026-11-09), `safss` (closed a year ago), `montessoricalgary` (start dates of August 2026), `interfaithfoodbank` (an internship with an honorarium), `edqt` (posting of 2023), `jppsbialik` (posting of 2024-25), `oldeforge` (only an application form), `campwinston` (description of 2023), `grovetheatre` (postings of 2024), `thebrownhomestead` (season of 2026), `handsforcharity`, `uclc` and `frenchfuture` (postings of early 2026), `cplf` (each posting describes the one person supported).
- **Seen on 2026-12-25, not used:** careers pages with nothing open (Couchiching Conservancy, Tidemark Theatre, Arctic Eider Society, Mental Health Foundation Alberta, Allan Brooks Nature Centre, Island Pacific School, Feed Halton, Silver Threads,
  Centre 55, Northern Brain Injury Association, Pacific AIDS Network, Improv Centre, AIWC, Aeolian Hall, Extend-A-Family Kingston: look again later); jobs on Indeed only (Choice School, Woolwich Counselling, Centre Durocher, whose own files are on
  Google Drive); other employers' or volunteer posts (AutismBC, Nova Village, Vancouver Fringe, North Shore Women's Centre); International Peace Garden (its jobs are partly in North Dakota); Village of Bible Hill (`biblehill.ca`, public).
  From `3de` to `3dg`: nothing open at Quest Theatre, Lakeshore Arts, NISHS, ACLRC, Shevchenko Foundation, Teresa Group, Early Music Vancouver, MASC, Sled Island, Women Transforming Cities, Toronto Summer Music, LIFE*SPIN, CCFE, Trust15, Urban Bounty,
  CAEFS, Burlington Humane, Heritage Mississauga, Matthew House Toronto, Community Care of West Niagara, Famille Mirabel, SCRI Montréal, Ignite Centre, Friends of Fish Creek (closed 16 August); past jobs only at Halton Learning Foundation, TNO (letno.ca),
  ASE Community Foundation, Victim Services Bruce Grey, RSEQ-EQ, Winnipeg Film Group; jobs on Indeed, SaskJobs or SharePoint only: Glanbrook, Niijkiwendidaa, Regina Community Clinic, Cyclo Nord-Sud, Volunteer Terrace. Anxiety Canada has closed. Cape Jourimain hires in spring.
  From `3dh`: nothing open at Tift, Precious Minds, Planned Parenthood NLSHC, Pracom, Inner Hope, Front Door Abbotsford, Marmot Recovery Foundation, Legion Foundation BC/Yukon, Nightwood Theatre, MICEC (summer jobs), Rahma (summer jobs); Red Roof Retreat's posting is an old Word file.
  From `3di` to `3dk`: nothing open at Calgary Outlink, Justice for Girls, NALT (Nanaimo), Ledge Leadership, Langley Forest School, MitoCanada, Victoria Dispute Resolution Centre, Luna Centre, Innocence Canada (students' fellowship only),
  Heritage BC, Santas Anonymous, Lethbridge Pregnancy Care Centre, Family Enrichment (familyenrichment.ca), Brain Injury Association Waterloo-Wellington, Rooftops Canada; past jobs only at Saskatchewan Jazz Festival, Saskatchewan Express, North Pacific Cannery,
  Camp Seggie, NWO Women's Centre, Oseredok, Resurrection Christian Academy, OCCA Communities, Deaf Youth Today (summer 2026), Peretz Centre; summer camps to look at in January: John Bosco, OVPC, Kenesserie; other employers' posts: RDRWA, CPHA, Statistical
  Society of Canada, Manitoba Child Care Association, Manitoba Camping Association; Indeed only: Centennial Day Care, Hope Brant; roles in a sport, not jobs: AQSPC (boccia). St. Joseph's Health Centre Guelph (sjhcg.ca) uses StartDate, HSN Foundation the hospital's own list (public).
  Project Canoe's two jobs are published Google documents (`projectcanoe`, off).
  From `3dl` and `3dm`: nothing open at 4-H Ontario, Vancouver Island Safety Council, Alexandra Writers; camps that hire in spring (Lumsden Beach opens 5 February 2027, Camp Peniel, Camp Menesetung, Kidston, Stevenson); past jobs only at Théâtre de la Vieille 17,
  Theatre Motus, Button Factory Arts, YES (theyes.ca), Music Gallery, Hornby Island (2021), We Care International (summer 2026); volunteers only: Inventor Academy, Hope and Health; Hillel Lodge (hillel-ltc.com) has its jobs one page further; Indeed only: EMCS Programs;
  others' posts: Outdoor Recreation Council BC. About 20 show "One moment, please..." and were not read (Groupe Harmonie, Casa Serena, LDA PEI, Wild Bird Trust, PWC Ottawa, Regenesis and others).
- **Past jobs on a careers page:** many small charities leave last season's postings up. Give those jobs a `skip_text`, `skip_links` (`pdf_list` only) or a `job_path` that leaves the address out (`(?!old-job/)`), and an `empty_text`: the entry is on, shows nothing now, and a new posting appears by itself.
- **The next names** (2026-12-29): `candidates_nonprofits19_01.json` to `19_04.json` (760 small registered charities with at least $150,000 in pay) and `names_nonprofits16_01.json` (36 whose web address is mistyped in the
  government's list, Gray House Guild, CIGI and CMHA Cowichan Valley among them; an address counts only when the page proves whose it is). After these only charities with one or two people on the payroll are left.
- **French deadlines** (2026-12-29): `pipeline/extract.py` (`french_closing`) reads "Date limite pour postuler : 8 janvier 2027", "postuler avant le ..." and the like, only when no other last day is given;
  `pipeline/normalize.py` also does it for jobs saved before. On the whole board that is about 257 more last days, about 90 of them over. "Closes January 5, 2026", first seen in December 2026, is taken for a slip of the year: the job stays.
- **EasyApply** pages without hidden job data are read as a visitor sees them (Crisis Centre of BC). "PT" at the end of a title is part-time, not Portugal.
- **StartDate has a reader now** (`pipeline/sources/startdate.py`, Public chat), but only with `read_anyway`; Canuck Place, Cool Aid, DDRC, Tamir, St. Joseph's Lifecare and the Brockville centre are not on yet.
- **Sample pages** (owner's rule of 2026-12-26): only titles, headings, dates and lengths are printed, and every page goes through `pipeline/injection.py` first. The 368 pages of `3di` to `3dm`: none flagged.
- **Addresses that were taken over: never read them.** `ryandale.org` (Ryandale Transitional Housing, Kingston: a Chinese page with game downloads), `treehouseresourcecentre.com` (Treehouse Resource Centre: an Indonesian gambling page),
  `portageartscentre.ca` (Prairie Fusion Arts: sends visitors to `becekwin.online`). Seen on 2026-12-26 through the ordinary lookups; none was ever in `sources.json`.
- **A link to one shared job is not an employer's own list:** Terra Centre's page links to one job of the C5 hub in Boyle Street's ADP list, so until 2026-12-26 Boyle Street's 12 jobs were also collected as Terra Centre's (the board showed them once).
  Terra Centre is now read from its own job pages. Before a new entry gets a hiring system's address, look for that address in `sources.json`.
- **StartDate** (Canuck Place, Cool Aid, DDRC, Tamir, St. Joseph's Lifecare and the Brockville centre) and **Rise People** (AARCS, ALS Canada, Aunt Leah's, Autism Nova Scotia, BC Policy Solutions and others) were without a reader until 2026-12-29 (StartDate: see above); each opens about six charities.
- **Nothing open, look again:** the groups of the second look; hopeandhealing.org, hivaidsconnection.ca, secc.on.ca, burnabyfamilylife.org, gersteincentre.org, belvedereheights.com. Pages without a reader: neofacs.org,
  communitascare.com (Sincron), jubileeresidences.ca, tfs.ca (GetHired links on its page), occhildcare.ca (files on SharePoint), mcc.org (Salesforce), cmha-east.on.ca.

## Second session, 2026-12-23
- **How:** 680 names of the older lists that had not led to a job site were looked up again with the better lookup (below), their pages were read (`discover/dump_urls_chat3aj.txt` to `3at.txt`), and every entry had
  a trial before it was switched on. All texts of organizations that support people with disabilities, or people in homes, were read first.
- **103 more on:**
  - ADP: Creative Options Regina, Alberta Children's Hospital Foundation, United Way British Columbia, Hope's Home, New Directions, SACLA, Developmental Disabilities Association, Access Alliance, Public Services Health
    and Safety Association, United Way of Calgary, Youth Without Shelter, United for Literacy.
  - BambooHR: North York Community House, HomeSpace, EPRA, Kinsight, Nature Trust of BC, Kingston CHC, MEDA, MOSAIC, One Kids Place, Vanier, Genome Canada, CMHA Durham, Neighbour to Neighbour Centre, MAF Canada, Return-It,
    Michael Smith Health Research BC, Ottawa Hospital Foundation, Canadian Climate Institute, CIRA, Clements Centre, Credit Counselling Society.
  - applytojobs.ca (`schema_jobs`): Tarion, Lung Health Foundation, University Hospital Foundation, Amnesty International, Community Living Algoma, BGC Ottawa, Indspire, Pacific Salmon Foundation, Toronto Symphony, Golf
    Canada, Pride Toronto, McMan Calgary, Environmental Defence, Canada Green Building Council, Shelter Nova Scotia, YWCA Canada, Red Door, Ontario Nature, Platform Calgary, FH Canada, Métis National Council, Right To Food.
  - EasyApply: CMHA Kelowna, Saskatoon YMCA, BGC Kawarthas, YMCA of Greater Halifax/Dartmouth, First United, Siloam Mission, YMCA of Newfoundland and Labrador. Dayforce: CARE, Achev, YMCA of Simcoe/Muskoka, Métis Nation of
    Ontario, Make-A-Wish. JazzHR: Dixon Hall, YWCA Toronto, The Family Centre. Workday: FCM, DASCH. Oracle: Catholic CAS of Toronto (empty). Zoho: Community Foundations of Canada. Sandy Hill CHC (`job_board_api`),
    Vancouver Foundation (Breezy, empty), FACS Niagara (Betterteam, `schema_jobs`), Food Banks Canada (its recruiter's Teamtailor site, only the links on its own page).
  - Their own pages: Big Brothers Big Sisters of Canada, Collingwood Neighbourhood House, Canadian Centre for Child Protection, Syme Woolner, Canadian Liver Foundation, SARCAN, New Dawn, Ma Mawi Wi Chi Itata, BGC South Coast
    BC, Ongwanada, The Kettle, Fondation CHU Sainte-Justine, London InterCommunity Health Centre (HRWize). On one page: Moisson Montréal, Immigrant Centre Manitoba, Edmonton Fringe, Genome Alberta, CultureLink, National
    Ballet. PDF: Punjabi Community Health Services, Soulpepper, Fred Victor, YMCA of Greater Moncton, Water First, North Shore Neighbourhood House.
- **Postings left out** (`skip_titles` or `job_path`), because they describe the people of one home: SACLA's house postings ("CSW ..."), New Directions' "Direct Support Worker (Casual)", McMan Calgary's foster parents and
  youth development coordinators, Ma Mawi's Luke's Place, Little Sisters and live-in mentor. Kinsight's volunteers, The Family Centre's unpaid practicums and MOSAIC's internal postings are left out too.
- **Switched off:** Special Olympics Canada (403 again and again).
- **Corrected here:** applytojobs.ca may be read (its robots.txt is open and its pages carry no "noindex"); the old note said the opposite. CARE, Make-A-Wish, United Way BC, MOSAIC, Developmental Disabilities Association,
  Siloam, New Directions, YMCA Simcoe/Muskoka, Calgary United Way and Fred Victor were listed as refusing: on 2026-12-23 they answered the same plain reader normally, and nothing was gone around.
- **Deadlines:** a date that follows "Closing date: open until filled" (first interviews, the end of a contract) is no longer taken for the deadline (`pipeline/extract.py`). It had hidden an open job
  of the City of Terrace.
- **The PDF reader after the Public chat's change (Build 236):** eight sites were read again; seven gave as many jobs as before (78), the eighth is ANHBC with its robot check. The change is fine.
- **The lookup** (`scripts/find_sites.py`) now also reads a site's own sitemap for a careers page, and `texts:<id>,<id>` puts the whole texts of up to 40 job pages in the log.
- **Nothing open on 2026-12-23, look again:** Ontario Genomics, SaskAbilities, Habitat Manitoba, Remai Modern, Winnipeg Folk Festival, Canada Media Fund, Hockey Alberta, Big Brothers of Greater Vancouver, Deltassist, CBIE,
  Canadian Sport Institute Pacific, Yorktown, Centre for Newcomers, Muslim Welfare Canada, AFS, BGC Canada, YMCA Canada, Ovarian Cancer Canada, Canadian Paralympic Committee, YWCA NWT, Little Brothers, MS Canada, Trans Canada
  Trail, Halton CAS, Calgary Philharmonic, Manitoba Theatre for Young People, YWCA Moncton, BGC Moncton, Stollery Children's Hospital Foundation, FSC, Calgary Foundation, Engineers Canada, Children's Hospital Foundation of
  Manitoba, IRPP, JA Canada, Katimavik, Kinvia, McMichael, Opportunities for Employment, St. Boniface Hospital Foundation, Toronto Foundation, VIFF, Werklund, WWF, Alzheimer Calgary, Greater Vancouver Board of Trade, Jessie's,
  Luminato, SOS Children's Villages, Yukon Conservation Society, Zebra Centre, BBBS Calgary, Between Friends (Employment Hero).
- **Not usable:** only on Indeed, Jobboom, Jobillico, LinkedIn or SaskJobs (Montreal SPCA, Vecova, Skills Society, Volunteer Canada, Maison du Père, Welcome Hall Mission, Harvest Manitoba, Homes First, War Child, CUPS, Fondation
  du CHUM, Saskatoon Food Bank); other employers' jobs (Lifesaving Society BC, Saskatchewan Medical Association, Easter Seals Canada, SHN Foundation, MOA); abroad (Movember); general applications only (Inclusion Chilliwack,
  Cosmopolitan Industries); Community Living Thunder Bay (one posting of 2024); MCC (Salesforce); T-CARE (PDFs of 2015).
- **Refused:** Community Living Upper Ottawa Valley ("noindex"), ADRA (robots.txt), Samaritan's Purse (403), Moisson Québec (robot check, then 429). `yukontransitionhome.ca`
  is now a parked domain: never use it.
- **Systems that may not or cannot be read:** UKG (Science World, YMCA of the National Capital Region, Mount Carmel Clinic), UKG Ready (Enviros, Kelowna's Gospel Mission), Rise People (Aunt Leah's, Britannia Mine Museum, UBCM and
  those named below), Rippling (FoodShare, Teach For Canada), StartDate ("noindex": Victoria Cool Aid, Canuck Place, Tamir), Aga Khan Foundation's BrassRing (needs a session).

## How chat 3 works
- The first list of organizations is in `discover/candidates.json`: every entry with `"kind": "nonprofit"` (from "Boyle Street
  Community Services" on). The second list is chat 3's own file, `discover/candidates_nonprofits.json`; add new ones there.
- Only an organization's own official careers page, or the hiring system that page links to, is used. The same rules as
  everywhere: see "How pages may be read" in `docs/HANDOFF.md`.
- Steps: Find job sites (looks up the hiring system) → an entry in `sources.json`, switched off → a trial run
  (`only` = `quick:<id>,...`) → switched on when the trial shows real jobs.
- Postings that describe the one person who would be supported (disability, home, hours of visits) are left out with
  `skip_titles` or `job_pattern`: Robin Hood, Parkland CLASS, St.Amant homeshare. Read the texts of every disability organization
  for this before switching it on.
- Good Samaritan Society and Canadian Blood Services came from chat 1 on 2026-12-23.

## State (2026-12-22)
- Already on the board before chat 3 started: Bissell Centre.
- **Total on 2026-12-22: 470 organizations switched on by chat 3** (54 + 49 + 20 + 8 + 1 + 31 + 34 + 68 + 11 + 4 + 5 + 15 + 38 + 37 + 4 + 3 + 3 + 8 + 2 + 23 + 9 + 20 + 12 + 2 + 5 + 1 + 3, listed below by trial). An empty list is normal for a
  small organization; its jobs appear when it posts some.
- **Switched on, 42 organizations** after a trial showed their real jobs with full text:
  - ADP: Boyle Street, Robin Hood, Edmonton Humane Society, BGC Big Brothers Big Sisters Edmonton, Canadian Cancer Society, CNIB,
    Habitat for Humanity Canada, Save the Children, Girl Guides, Nature Conservancy, Ducks Unlimited, Canadian Wildlife Federation,
    Kids Help Phone, YMCA BC, Options, YMCA of Three Rivers, Ontario SPCA, Strides Toronto.
  - Dayforce: Catholic Social Services, Homeward Trust, Wood's Homes, Calgary Drop-In Centre, BC SPCA, RainCity, Diabetes Canada,
    World Vision, YMCA of Southwestern Ontario, Toronto Humane Society, YMCAs of Québec.
  - Others: VON (Jobvite); S.U.C.C.E.S.S., CMHA Ontario, Rick Hansen Foundation (BambooHR); CASA, Heart and Stroke, WoodGreen
    (JazzHR); Bethany, Covenant House Vancouver, COSTI, Islamic Relief (Workday); Plan International (SuccessFactors);
    Second Harvest (Greenhouse).
- **Switched on after the second trial, 12 more:** Banff Centre (Taleo Business, server phe), carya, CMHA Edmonton, UNICEF Canada
  (ADP), ISSofBC, Yonge Street Mission (BambooHR), JVS Toronto (JazzHR), Salvation Army (Workday wd3, read slowly by the
  catch-up). Their list was readable but empty that day: Calgary Homeless Foundation, Alzheimer Society of Canada, Oxfam Canada,
  CMHA BC (BambooHR).
- **Switched on after the third trial, 49 more:**
  - ADP: The Alex, TELUS World of Science Edmonton, Calgary Zoo, Parkland CLASS, Mental Health Commission of Canada, Manitoba
    Possible, MAGMA, Surrey Place, Ottawa Humane Society, Youth Services Bureau of Ottawa, Royal Botanical Gardens, Mission Services of
    Hamilton, YWCA Saskatoon; Stella's Circle (empty that day). Creative Options Regina passed too, but was never switched on.
  - BambooHR: YESS, Amii, Greater Vancouver Food Bank, Cuso, Mitacs, Association for New Canadians, The Stop, Canadian Opera
    Company, Wesley Urban Ministries. Workable: Vision Loss Rehabilitation Canada. HiringPlatform: Lumenus.
  - Dayforce: Connective, Canadian Hearing Services, Peel CAS, Circle of Care, Indwell, Evergreen; Compassion Canada (empty).
  - JazzHR: Baptist Housing; Parkinson Canada (empty).
  - EasyApply (new reader `easyapply`): Winnifred Stewart, YWCA Hamilton, Heritage Park, Assiniboine Park, United Way Winnipeg, Main
    Street Project; ABC Head Start and Phoenix Society (empty).
  - Their own web pages (new reader `own_pages`, settings in `sources.json`): Hope Mission, Shepherd's Care, PHS, YWCA BC, Community
    Living Toronto, Bent Arrow, St. John Ambulance.
- **Switched on after the fourth trial, 20 more:**
  - ADP: Renaissance Québec (`"lang": "fr_CA"`: its jobs are only on the French list), Native Child and Family Services of Toronto,
    e4c (`"lang": "en_US"`); Family Service Toronto (empty that day).
  - BambooHR: Ecojustice, Feed Nova Scotia; Inn from the Cold and CIFAR (empty). Dayforce: YMCA of Southwestern New Brunswick.
  - EasyApply: TELUS Spark, Beacon Community Services, ASK Wellness. Workday (slow): CSA Group, Canadian jobs only.
  - Their own web pages: Unison, Glenbow, Perimeter Institute, Winnipeg Humane Society, Nova Scotia SPCA, Harbourfront Centre,
    Phoenix Youth Programs.
- **Switched on after the fifth trial, 8 more:** Archway and The Ottawa Mission (new reader `avanti_plus`), Reena (new reader
  `pinpoint`), St.Amant (Breezy, read with `schema_jobs`; its homeshare postings are left out, because they look for a home for
  one particular adult), Old Brewery Mission (its French Dayforce list), Greenpeace Canada (its deadlines carry last year's
  number, so no deadline is shown), The 519, Canadian Women's Foundation (Collage).
- **Switched on after the eighth trial, 68 more:**
  - One PDF or Word file per job (reader `pdf_list`): Forests Canada, effect:hope, La Tablée des Chefs, Confederation Centre of the
    Arts, MCAF, Qajuqturvik, Grandview Kids, John McGivney Centre, CMHA Ottawa, Na-Me-Res, ACSA, North York Harvest, Autism Ontario,
    Arthritis Society, Special Olympics Canada, Terry Fox Foundation, Canadian Foodgrains Bank, Kidney Foundation, Klinic, ISANS,
    YWCA Regina, Unlimited Potential, West Neighbourhood House, NiGiNan, Hospice Calgary, Providence, Civida, Miskanawah,
    ANHBC, VGH + UBC Hospital Foundation, Vancouver Symphony, Arts Club, BWSS, Easter Seals BC, IRCOM, JCFS Winnipeg, BGC Durham,
    Windsor-Essex CAS, Bruce Grey CFS, Parkdale Queen West CHC, TAIBU, Hamilton Child and Family Supports.
  - All jobs in one long page (reader `one_page`, `heading_selector` splits a text at its headings): Central Toronto Youth Services,
    Black Creek CHC, Atlohsa, Le Chaînon, Royal Winnipeg Ballet, Dog Guides. UNITI (PDF), Hollyburn (hiring system).
  - Own pages: YMCA of Hamilton Burlington Brantford, Lu'ma, Centretown CHC, Children's Cottage. Hiring systems: Royal Alexandra
    Hospital Foundation, GEF Seniors Housing, Saskatoon Open Door, Carefirst, Blue Door, Skills for Change, Miles Nadal JCC, Ndinawe,
    Good Shepherd Hamilton, Cota, MPA Society, Calgary Dream Centre, EveryMind, Regina Open Door.
- **Switched on after the ninth trial, 11 more:** Elizabeth Fry Society of Greater Vancouver, Eva's, Habitat for Humanity Edmonton,
  Discovery House, Dr. Peter Centre, Huron-Perth CAS, Algoma CAS (PDF); Lynwood Charlton, Universities Canada, Montreal Museum of Fine
  Arts, Pathstone (own pages).
- **Switched on with an empty or short list, 4 more:** Alberta Cancer Foundation, South Riverdale CHC, Intercultural Association of
  Greater Victoria (empty that day), Nanaimo Association for Community Living.
- **Fourth list, looked up 2026-12-22** (`discover/candidates_nonprofits4a.json`, `4b`, `4c`: 272 names). About 100 did not answer, have
  no careers page, or were written with an old address. 15 lead to a hiring system there is a reader for (entries from `clessex` to
  `trellis`). Not readable: UKG (Hands TheFamilyHelpNetwork, YWCA Banff, Ranch Ehrlo). humewoodhouse.com now belongs to a stranger:
  never use it. The other careers pages were sampled with `discover/dump_urls_chat3h.txt`, `3i`, `3j`, `3k`; 40 of
  them have entries (from `ahwc` to `fsottawa`). Not used: YMCA of Lethbridge (Rippling answers HTTP 403 = no), bgcsac.com (now a
  stranger's site), Tamir (its page asks not to be indexed), Pillar Nonprofit (a job board for others), and those that post only on
  Indeed or SaskJobs (BGC Greater Halifax, McMan, Elizabeth Fry Kamloops, Kamloops Friendship Society, Phoenix Residential Society).
- **Fifth list, looked up 2026-12-22** (`discover/candidates_nonprofits5a.json`, `5b`: 91 well-known names nobody had looked at; found by
  comparing a list of well-known organizations with `sources.json`). Prepared from it, and on after their trial of 2026-12-22 unless named below: Surrey Hospitals
  Foundation, Ontario Medical Association, Daily Bread (JazzHR); Ontario Brain Institute, OICR, Inuit Tapiriit Kanatami, Praxis, Athletics
  Canada, Swimming Canada, McConnell Foundation, St. Michael's Homes, Otipemisiwak Métis Government (BambooHR); Métis Nation-Saskatchewan (ADP);
  The Neighbourhood Group (53 jobs), JGH Foundation, Victoria Hospitals Foundation, Toronto International Festival of Authors, Shalom Village,
  CancerCare Manitoba Foundation, EmployAbilities, Elizabeth Fry Ottawa (PDF); CHEO Foundation, Good Shepherd Ministries, Goodwill Ontario
  Great Lakes, Kerry's Place, Muscular Dystrophy Canada (own pages); Toronto Wildlife Centre, Vancouver Aboriginal Friendship Centre (one page).
  - **A first lookup can land on the wrong page:** Dixon Hall's and TNG's "employment services" help other people find work. Look for
    "careers" or "join our team" on the site itself before writing an organization off.
  - Not readable: UKG (Doctors of BC, Métis Nation British Columbia, Coast Mental Health, Prospect); Rippling (Closer to Home); HTTP 403 (Law Society of Ontario, CPA Ontario, Professional Engineers
    Ontario, CanLearn). Paycor has no reader yet (United Way Greater Toronto). Only on Indeed or Jobillico: Canadian Nurses Association, Homes First,
    Phare Enfants et Familles. The SHN Foundation's jobs are in the hospital's own Workday list (public, chat 5).
  - No jobs open that day: WWF-Canada, Luminato, VIFF, C.D. Howe Institute, Rainbow Railroad, Zebra Centre, HSC Foundation, St. Boniface
    Hospital Foundation, Children's Hospital Foundation of Manitoba, Alzheimer Calgary, Moisson Montréal, Right To Play Canada. Look again.
  - The list is filled in by script: Dixon Hall, YWCA Toronto, TIFF, Renascent, United Church, Anglican Church, Own the Podium.
- **53 careers pages from the earlier lists that nobody had read, sampled 2026-12-22.** Prepared, and on after their trial unless named below: Norwood, Renfrew
  Educational Services, BGC London (PDF); Our Place Society, National Music Centre, Vibrant Community Health, Interior Community Services
  (own pages, the last one on Collage); Distress Centre Calgary (ADP), ECO Canada (EasyApply), WUSC (BambooHR).
  - Only on Indeed: Accessible Housing, URSA, Safehaven, Unionville Home Society, Reconnect, Anova, Rideauwood, Community Living Cambridge.
  - Not readable: Rise (More Than a Roof), Avanti (CAS London).
  - Not readable: Curos (Silvera) and StartDate (Victoria Cool Aid): their pages say "noindex". No reader yet: Teamtailor links on the own page (Food Banks Canada).
  - No jobs open that day: Calgary Foundation, SOS Children's Villages, JA Canada, Katimavik, Saskatoon Food Bank, Opportunities for
    Employment, SARCAN, Engineers Canada, Jessie's Centre, Werklund Centre. Look again.
- **Still off after the trial of 2026-12-22** (the other 43 of the two groups above are on): McConnell Foundation (its BambooHR gives no list).
  WUSC is read without its consultancies abroad.
- **Home provinces of new employers stand in sources.json ("home": "ON" or "home": "Windsor ON")**, not in pipeline/locations.py (Build 158).
- **Why the lookup says "not_found", 2026-12-22** (`dump_urls_chat3aa.txt`, `3ab`): 29 official careers pages were found by a web search limited to
  each organization's own site. Most of these sites refuse automated readers, and that is respected, so they stay off: HTTP 403 (Pacific Blue
  Cross, CIRO, Engineers and Geoscientists BC, RNAO, Canada's Drug Agency, Canadian Chamber, CAA Niagara, OPSEU, BCGEU, Crofton House, Lakefield,
  Meadowridge, Pickering, Upper Canada College, Chambre des notaires, Allied Music Centre), robots.txt (Trinity College School, Mulgrave, Lower
  Canada College, Canadian Sport Institute Ontario), robots.txt that answers a redirect or an error (AUPE, OIIQ, OREA); Alpine Canada's page answers with an error. On after its trial: Éco
  Entreprises Québec. `bcaa` and `caaquebec` (Workday's wd3 servers answer 429 to every trial) are on without one, read a little every hour
  ("slow", as LCBO and OLG, see docs/HANDOFF.md): look at their first jobs. Taken out: Destination Vancouver (robots.txt forbids its files). BC Hockey's jobs are on Indeed; AMA's are on iCIMS (no reader). The Royal
  College's, Easter Seals', Ottawa Hospital Foundation's and Tourism Calgary's pages show no list to a reader.
- **First jobs of the 119 sites, 2026-12-22:** 108 had jobs after the first reads (560 jobs, one without a text: an old Word file at Aboriginal
  Health and Wellness Centre). Texts of the disability organizations read: none describes one person. `"places"` in sources.json now says what
  an employer's own words for a place mean (`"Peel/Dufferin"`, "Stratford Centre" in a title): see `add_homes` in `pipeline/locations.py`.
- **All non-profit jobs checked again, 2026-12-22** (2,043 saved postings): volunteer roles, unpaid board seats, "general application" and
  "talent pool" entries left out at Medavie, Cuso, Native Child, Ottawa Humane, YESS and Family Connexions. Elizabeth Fry (Greater Vancouver):
  the town of its "Location: Abbotsford Hourly Rate: ..." lines is read. The one-person check flags only Greenpeace: old copies with the bio
  of the employee who wrote the page, gone after the next read.
- **Sites that show no jobs, checked 2026-12-22** (`dump_urls_chat3ac.txt`): all non-profit sites have been read once; 30 show none. Toronto
  Wildlife Centre and YMCA Cape Breton say so on their pages, and Skate Canada's deadlines have passed.
  - Dayforce: a board can send visitors from /en-US/ to its own language (/en-CA/, or none). The reader took only links in the language it was
    given, so such a board looked empty: ACCES Employment (21 jobs), College of Pharmacists of BC, and five public employers. Fixed in Build 191.
  - ADP: an empty en_CA list was the reason to compare (Build 193). The 100 lists were compared in both languages
    (`dump_urls_chat3ad.txt`): no empty site has jobs in the other one, but Parkland CLASS had one job in U.S. English only, so its "lang" is
    en_US now. A job's title can differ between the two lists.
  - ADP in French (`dump_urls_chat3af.txt`): 14 jobs at four of 101 employers were on the French list only (Leon's 7, L'Arche 4, The Brick 2, Tennis
    Canada 1). The reader now reads the Canadian English and the French list of every ADP site, each job once; U.S. English when both are empty.
- **Three hiring systems that had no reader, 2026-12-22** (`dump_urls_chat3ah.txt`, `3ai`): House of Friendship (HireHive, `job_board_api`),
  CAA Saskatchewan (`zoho_recruit`), Outward Bound Canada (its own page links to Employment Hero postings: `schema_jobs` with "job_host"). Between
  Friends has nothing open on Employment Hero; Community Foundations of Canada's Zoho page holds one job of another organization, in London.
  Place des Arts (Workland): the list is filled in by script.
- **Eighth list, 2026-12-22** (`candidates_nonprofits8.json`): 29 names. Of 245 well-known names tried for it (arts, sport, nature, shelters, settlement,
  health foundations, international aid), 208 were already on a list: new names are nearly used up. What is left to gain is in careers pages the
  lookup did not find, and in hiring systems without a reader (HireHive, Zoho, iCIMS). On: Tungasuvvingat Inuit; the
  Canadian Construction Association; and Science North, an Ontario government agency, so public and not in the total. WinSport is on UKG; the Aboriginal Housing Management Association's page lists other employers.
- **Seventh lists, 2026-12-22** (`candidates_nonprofits7a.json`, `7b`): 113 regulators, safety and industry associations, innovation centres, research
  and prevention bodies. 20 on after their trial: Payments Canada, SOCAN, Ornge, CMPA, Medical Council, CREA, OBSI, OCI, RECO, Energy Safety
  Canada, Circular Materials, Avalanche Canada, CCRM (empty), five regulators, CPA British Columbia (Teamtailor, read by `schema_jobs` as eHealth
  Saskatchewan), St. Andrew's College; and YWCA Cambridge. College of Pharmacists of BC: on since the Dayforce fix below.
  Taken out: Ontario Association of Children's Aid Societies (its page links to its members' lists; the ADP one is York Region CAS, already on),
  Doctors Without Borders (mostly volunteer posts in Nairobi), E-Comm 9-1-1 (robots.txt), NPower Canada (no list found). 12 more on, from
  their own careers pages: Barreau du Québec, IBC, Product Care, Scale AI, Génome Québec, Vineland, Ocean Supercluster, CME, CCMM, ACTRA, SNOLAB,
  Accelerator Centre. On after a second trial: College of Registered Nurses of Alberta,
  Canadian Bankers Association. Taken out:
  Canadian Pharmacists Association (its site answers 403). Not readable: UKG (CPA Alberta), hrmdirect.com (Workplace Safety and Prevention
  Services: no reader yet), Workable without a board name (Futurpreneur). Other employers' jobs: Ontario College of Teachers, CMC Microsystems.
- **Sixth lists, 2026-12-22** (`candidates_nonprofits6a.json`, `6b`): 134 unions, professional bodies, automobile clubs, independent schools, sport and
  policy bodies. All are non-profit organizations; credit unions and co-ops stay private (docs/HANDOFF.md). 22 on after their trial (CAA Club Group, Medavie,
  Manitoba Blue Cross, PSAC, PIPSC, TRIUMF, ICES, the colleges of nurses of Ontario and of physicians of BC, APEGA, Law Society of BC, CFIB, Canadian Bar
  Association, Toronto Region Board of Trade, five schools and others). Off: BC Nurses' Union (its list showed no jobs) and CAA-Québec (Workday
  answered "too many requests"; try again another day). Also on, from their own careers pages: Ridley, YWCA Prince Albert (its page
  links to each EasyApply job: `own_list`), Havergal, Webber Academy, Halifax Grammar, Tarragon, Rugby Canada, Canoe Museum, Prosper Canada. St. Andrew's College
  needed `job_query`: its job pages differ only after the "?". Shad's job pages hold no text. Ontario Soccer's PDFs could not be read. Nothing open that day, or no list in the page: CIRA, CANARIE, Genome BC,
  boards of trade, IRPP, FSC, Credit Counselling Society, Toronto Foundation, McMichael, Climate Institute, St. George's School, WPGA, SJR.
  Postings kept on Google Drive or Adobe (Brentwood College School, Canada Basketball) are not read.
  Left off: UKG boards (Ontario Nurses' Association, College of Physicians and Surgeons of Ontario, BC College of Nurses and Midwives, Law Society
  of Alberta, Saskatchewan Blue Cross), iCIMS (Pacific National Exhibition), Zoho (CAA Saskatchewan), Rise People (St. Michaels University School),
  Rippling (Teach For Canada), other boards (CAA Atlantic, CAA North and East Ontario, Crescent School, Volunteer
  Canada), other employers' jobs (Invest Ottawa, Alberta Teachers' Association).
- **Second lookup of 215 names, 2026-12-22:** Canadian Centre for Architecture on (SmartRecruiters' public pages, as in PRIVATE.md); Kiwassa (ADP),
  KCR Community Resources and Threshold Housing (BambooHR) on after their trial. On after their trial too:
  Assembly of First Nations, EGADZ, Turning Points, YMCA of Central East Ontario (`places`: a branch gives its town), CICS, Medicine Hat Community
  Housing, Community Living London, and YW Calgary, whose own page links to each UKG job (chat 5's `ukg_jobs`; other UKG employers stay unreadable).
  Also on: Breakthrough T1D (SilkRoad job pages carry standard job data: `schema_jobs`), Community Living Oshawa/Clarington. KW Habilitation too: all five
  texts were read and none describes a person.
  Youthdale stays off: the UKG links on its own page lead to pages without a job. Read by hand and left off: jobs only on Indeed (Downtown
  Mission of Windsor, Hiatus House, Kamloops Aboriginal Friendship Society, Thresholds Homes and Supports), UKG (YMCA-YWCA of Winnipeg), robots.txt
  says no (Winspear Centre), other employers' jobs (Manitoba Metis Federation), nothing open or no list in the page (Kinvia, Yukon Conservation
  Society, Gardiner Museum, David Suzuki Foundation, Clements Centre, Meals on Wheels Edmonton, McMan Calgary, Citadel Theatre: a request for
  proposals only). World Renew's Breezy page is for jobs abroad.
- **`scripts/find_sites.py` now puts an organization's own "Careers" before its "Employment services"**, and looks on "About us", "Get
  involved" and "Contact" when the home page has no careers link. Earlier misses are worth a second lookup.
- **Community Living Essex County:** its "PTI SW - Kingsville" postings tell the care needs of the people at one house. They are
  left out by title (`skip_titles`); the other jobs are read. The trial's "READ FIRST" check now knows this wording.
- **Left out on purpose:** Spectrum Society (Vancouver): its postings describe the people who live in one home. SACLA (Lethbridge) is on since 2026-12-23 without its house postings.
- **In `sources.json`, still switched off:** see "Open work" under "Start here" at the top.
- **SCOPE Society is on**, without its respite postings (`skip_titles`): the one of 2026-10-29 describes the person who would stay
  in the worker's home. `skip_titles` works for every reader and at once (`pipeline/left_out.py`, 2026-12-22): the
  board's list leaves such a posting out even while an older saved copy still has it, and the next read drops the copy. Before that, a
  Catholic Social Services posting about one young woman stayed up for hours: its site was read just before the pattern was added.
- **Third list, 447 names** (`discover/candidates_nonprofits3a.json`, `3b`), looked up 2026-12-22. New reader `one_page`: all jobs on
  one page of the organization's own site, each in a block that opens (YMCA of Hamilton | Burlington | Brantford).
- **Switched on from the third list, 31 more:**
  - ADP: CHATS, CMHA Halton, Food Bank of Waterloo Region; Nucleus, CCSA, Canadian Olympic Committee, Tennis Canada (empty that day).
  - BambooHR: Guelph CHC, CMHA Peel Dufferin, CMHA HKPR, CMHA Windsor-Essex, Human Concern International, UJA Federation, Healthcare
    Excellence Canada, Birds Canada, Jack.org; Food Banks Mississauga and Skate Canada (empty).
  - Dayforce: SOAHAC, 360°kids, Power to Change; ACCES Employment and Newcomer Centre of Peel (empty). Workday: VHA, Yee Hong.
  - Breakfast Club (HRWize, read with `own_pages`), Mila, Osteoporosis Canada, CIHI, Langs, ErinoakKids.
- **Switched on after their trial of 2026-12-22, 34 more:** STARS, Pembina Institute, Kids Cancer Care, Canucks Autism Network, Islamic
  Family, BGC Okanagan (45 jobs), Camino Wellbeing, Somerset West CHC, South-East Ottawa CHC, ROCK, Reception House, National Ballet
  School, Wabano, TVCC, Lansdowne, Calgary Health Foundation and Pacifica Housing (both empty), BACI, Inclusion Langley, BC Centre
  for Ability, JF&CS, York CAS, Simcoe Muskoka Family Connexions, Dilico (68 jobs), L'Arche, MakeWay, YMCA of Oakville, YMCA of
  Northeastern Ontario, Durham CAS, Pinecrest-Queensway CHC, Woodview, Habitat GTA, Hot Docs, Vélo Québec. None of their postings
  describes one person.
- **Jobs that are PDF or Word files:** `pipeline/sources/pdf_list.py`, one reader for every such careers page (Elizabeth Fry, CMHA
  Ottawa, Eva's, ...). Settings only where the page needs them; the file's first lines say which. A scan or an old `.doc` is reported.
- **ApplicantPro** (Good Shepherd Hamilton) is the same system as PrevueAPS (`prevueaps`), and **ScouteRecruit** (Cota, MPA Society) is
  Scout Talent (`scout_talent`).
- **Volunteer roles and unpaid placements are not jobs:** left out with `skip_titles`.
- **Rise People may not be read.** Its robots.txt forbids everything, but it is sent compressed, and `fetch.py` read it as a file without
  rules until 2026-12-22 (a few empty sample pages were opened). `fetch.py` now unpacks it, and rules that cannot be read mean stop.
  This rules out Crohn's and Colitis Canada, ALS Canada, Autism Nova Scotia, Hockey Canada, AARCS and More Than A Roof. Kinsight
  (Ballistic) and The Royal Conservatory (hrsmart) forbid reading too. Victoria Native Friendship Centre's link leads to Canada Post.
- **A trial names postings to read first** ("READ FIRST, may describe one person"): `scripts/find_sites.py`, `about_one_person`.
- **An empty list is not an error:** an employer that never had a job here and shows an empty list is reported as "empty" and does
  not turn a run red. A list that had jobs and suddenly shows none still does.
- **Left out, not Canadian jobs:** Doctors Without Borders Canada (its list is mostly volunteer roles in Nairobi), World University
  Service of Canada (mostly consultancies in Ghana), Oxfam-Québec (mostly posts abroad).
- **Robin Hood's "Support Home Contractor" jobs are left out on purpose** (`skip_titles`): their text describes the young adult
  with a disability the worker would live with (age, condition, habits). Its other jobs are read. The same for Parkland
  CLASS's "Proprietor" postings. Check for this at every organization that supports people in private homes.
- **Not readable, do not retry:**
  - UKG boards: Mustard Seed, Goodwill Alberta, United Way Alberta Capital Region, YMCA of Northern Alberta, Alpha House,
    YW Calgary, Union Gospel Mission, Atira, PCRS, YMCA of Greater Toronto.
  - robots.txt says no: YMCA Calgary (Avanti).
  - The site refuses or shows a robot check: Canadian Red Cross, March of Dimes, Scouts Canada, Imagine Canada, Covenant House
    Toronto, LOFT, Lookout, DIVERSEcity, Vecova, Science World, YWCA Edmonton, Easter Seals.
- **Only on Indeed or by e-mail, so no official list to read:** Chrysalis, Skills Society (partly), St. John Ambulance Alberta.
- **No jobs open when looked at:** MS Canada, BGC Canada.
- **Never guess an address:** Calgary Humane Society's page links to single EasyApply jobs only, so its list address is not known.
- **More that are not readable:** UKG: WIN House, Calgary Stampede, Excel Society, Vancouver Aquarium, Community Living Society, Strive
  Living, Karis, SickKids Foundation, CMHA Waterloo Wellington, Wing Kei. Refused: BC Children's Hospital Foundation, Fraserside, Pathways to
  Education, Tims Camps, MaRS, Vector Institute, Skylark, Ottawa Food Bank, Ottawa Salus, Acclaim Health, Stratford Festival,
  FoodShare (Rippling, 403). SmartRecruiters' data (David Suzuki Foundation): robots.txt says no.
- **Jobs only on Indeed or Jobboom:** Elves Society, Welcome Hall Mission, Maison du Père.
- **Still to do:** StartDate (Cool Aid, Canuck Place: filled in by script), and sites that show every job
  on one page without blocks (CTYS, Black Creek CHC, SARCAN, Dans la rue, Shaw Festival).
