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
  When one gets an entry, move it from `candidates.json` to `candidates_private.json` (an employer stands on one list only).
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
- **On:** Amazon, Apple, EY, Under Armour, Sephora, Molson Coors, Hatch, NOVA Chemicals, Dollarama, Coast Capital, GardaWorld,
  Apotex, Geotab, JOEY, Dynacare, Longo's, Leon's, The Brick, Recipe Unlimited, Roots, LifeLabs, GreenShield (its job posts call it
  a national non-profit: category 3 when the board shows the categories).
- **Readers written for this list:** `amazon_jobs`, `apple_jobs`, `paradox_jobs` (McDonald's, Rexall, GFL, FedEx; McDonald's
  has about 4,800 posts, so the same post in one town is shown once), `talentbrew` (IKEA, Ford, L'Oréal, Sanofi, Cargill),
  `smartrecruiters` (not used: see below). Options added: `"country": "CA"` in `camh_oracle` (Hilton, Marriott), `canada_only` for
  Greenhouse boards.
- **Phenom sites** (Winners, Cisco, Michaels...): robots.txt names the sitemap; often it is `/sitemap_index.xml`, not `/sitemap.xml`.

## Not read, and why (do not try again without a new reason)
- **robots.txt says no:** SAP; everything on SmartRecruiters' data address (Aecon, Indigo, Videotron, Reitmans, Sodexo, H&M); Ashby's data
  address answers 401 (Benevity, Cohere, Wealthsimple, Jobber, 1Password); UKG lists (MNP).
- **"Forbidden" or a robot check:** hiring.amazon.ca (hourly warehouse jobs), Starbucks, Microsoft, RONA, London Drugs, Save-On-Foods, BDO,
  Flair, Simons, MEC, DoorDash, Clio, Pet Valu, Aritzia, 7-Eleven, Questrade, Moneris, Vale, Toys R Us, Cogeco, Uber.
- **No answer or too busy:** PetSmart, PepsiCo, Vancity, Groupe Dynamite.
- **No jobs in the page itself** (drawn by a script): Tim Hortons.
