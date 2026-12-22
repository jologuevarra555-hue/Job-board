# Chat 4: private organizations (started 2026-12-22)

Chat 4 collects category 2 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`): businesses, first of all
the ones the owner named: BMO, McDonald's, Costco, Walmart, Puma, Nike, Amazon and Apple. Its state is kept on this page,
not in HANDOFF.md, so its saves do not collide with chats 1 and 2.

## Who does what (so nothing is done twice)
- **Already on the board, do not add again:** BMO, Walmart Canada, RBC, TD, CIBC, Scotiabank, National Bank, Desjardins, ATB,
  Canadian Tire, Rogers, Bell, TELUS, Air Canada, WestJet, CN, Purolator, Deloitte, Manulife, Sun Life, Canada Life, Intact,
  Enbridge, TC Energy, Cenovus, Suncor, Imperial, CNRL, Teck, Nutrien, PCL and others: look in `sources.json` first.
- **Chat 1's third list stays with chat 1**, its private companies too: Shell, Finning, Stantec, Ledcor, Tourmaline, ARC,
  Cameco, Federated Co-operatives, The Co-operators, Definity, Wawanesa, CGI, WSP, AtkinsRéalis, Bombardier, CAE,
  Maple Leaf Foods, Porter Airlines, Emera.
- **From chat 2's old list, given to chat 4 on 2026-12-22:** Costco, Sobeys, Lululemon, Shopify, KPMG, ATCO, CPKC, Home Hardware.
  Costco, Lululemon and ATCO have entries in `sources.json` now; the rest stand in `candidates.json` still (see "Not read").
  **Loblaw and its banners (Shoppers Drug Mart, No Frills, Real Canadian Superstore) stay with chat 2**, which is doing them.
- **Chat 4's list** is `discover/candidates_private.json` (188 employers, its own file; `scripts/find_sites.py` reads it
  together with `candidates.json`). Non-profits go to chat 3.

## How chat 4 works
The same rules as everywhere: only the employer's own official job site, Canadian jobs only, robots.txt is followed, and a robot
check or a "forbidden" answer is a no.
Steps: Find job sites (which hiring system?) → an entry in `sources.json`, switched off → a trial (`only` = `quick:<id>,...`) →
switched on when the trial shows real Canadian jobs.

## State (2026-12-22)
What is on and off is in `sources.json`: an entry with `"enabled": false` and a `note` is off for the reason in the note; one
without a note waits for its trial.
- **On:** every entry of this list without `"enabled": false`; the owner's names: BMO, Walmart (others' work), Amazon, Apple, Puma,
  Nike, McDonald's, Costco.
- **Workday's slow lane:** Workday's servers wd1, wd3 and wd5 tell GitHub's computers to slow down (HTTP 429) after a few requests. Nike, Home
  Depot, GoodLife, EllisDon and others are marked `"slow": true`, like chat 1's banks: a little of each every hour, a stop at the
  first refusal. About 11 employers of one server fit in one run, the one that waited longest first: a new one fills in over days.
- **Readers written for this list:** `amazon_jobs`, `apple_jobs`; `paradox_jobs` (McDonald's, Rexall, GFL, FedEx; McDonald's has about
  4,800 posts, so the same post in one town is shown once); `talentbrew` (IKEA, Ford, L'Oréal, Sanofi, Cargill, Unilever); `ashby_pages`
  (Wealthsimple, 1Password, Jobber, Cohere, Benevity) and `smartrecruiters` (Aecon, Indigo, Videotron, Reitmans, Sodexo): the public pages, which
  robots.txt allows, not the two systems' data addresses, which it does not; `cadient_jobs` (Costco).
- **Costco lists positions, not openings:** "a pool of candidates for hiring needs Costco may have in the next 90 days". The board shows one
  posting per position, with all its towns, "(candidate pool)" in the title and Costco's sentence first in the text.
- **Options added to readers others use:** `"country": "CA"` in `camh_oracle` (Hilton, Marriott, Staples); `canada_only` for Greenhouse boards;
  in `phenom`, `search_url` (the site's own list with its Country filter: 128 jobs in place of 2,600 for Michaels) and `job_number`; in `avature`
  the block layout of Lululemon and EA, `canada_only`, `search`, `per_page`.
- **Phenom sites:** robots.txt names the sitemap; often it is `/sitemap_index.xml`, not `/sitemap.xml`. In `search_url` lists `from` works only
  as `?qcountry=Canada&size=100&from=100`; with `s=1` the site drops the filter.

## Not read, and why (do not try again without a new reason)
- **robots.txt says no:** SAP; UKG lists (MNP, Ardene); the data addresses of SmartRecruiters and Ashby (their public pages are read instead).
  Magna and Rio Tinto: the robots.txt of `wd3.myworkdaysite.com` cannot be read (HTTP 422).
- **"Forbidden" or a robot check:** hiring.amazon.ca (hourly warehouse jobs), Starbucks, Microsoft, RONA, London Drugs, Save-On-Foods, BDO,
  Flair, Simons, MEC, DoorDash, Clio, Pet Valu, Aritzia, 7-Eleven, Questrade, Moneris, Vale, Toys R Us, Cogeco, Uber, CPKC, Mackenzie.
- **No answer or too busy:** PetSmart, PepsiCo, Vancity, Groupe Dynamite.
- **No jobs in the page itself** (drawn by a script): Tim Hortons, Metro (talent.metro.ca names sitemaps that answer 404).
- **Still to look at:** Sobeys, KPMG (careers.kpmg.ca does not answer), Home Hardware (homehardware.ca/en/landing/careers), Shopify,
  Lightspeed, D2L, Hootsuite, Accor, adidas, H&M (career.hm.com), Dell, Oracle.
