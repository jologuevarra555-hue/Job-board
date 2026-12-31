# Chat 4: private organizations (started 2026-12-22)

> **Changed by the owner on 2026-12-24:** a refusal (robots.txt, 403, 429, "noindex", a robot check) is no longer a no, as long as the site is safe. See
> "How pages may be read" in `docs/HANDOFF.md`. Where this page says an employer was refused, forbidden or left alone, that is history: it may be tried again
> once the new scraper is in (`docs/SCRAPER_PLAN.md`). Job Bank, LinkedIn and Indeed stay out.

Chat 4 collects category 2 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`): businesses, first of all
the ones the owner named: BMO, McDonald's, Costco, Walmart, Puma, Nike, Amazon and Apple. Its state is kept on this page,
not in HANDOFF.md, so its saves do not collide with chats 1 and 2.

## Start here (handoff for a new session, 2026-12-23, last updated 2026-12-25 after Version 290)
The owner wants **more private employers** and continues in a fresh session. This part is enough to begin; the rest of the page is for looking things up.

**Where it stands** (data of 2026-12-23, 21:20 UTC)
- The board shows 70,011 jobs from 1,623 employers. About 960 entries are private employers (`"skip_talent_pools"` in `sources.json`, less the non-profits that use it too): about 840 are on,
  with about 48,900 jobs. Finning (30 of 30) and Stripe are complete, CAE has 72 of 76, TD 272 of 591 so far; Shoppers fills in 400 at a time.
- **Towns:** a Workday job whose page is not read yet now takes its town from its own address (`pipeline/workday_place.py`; 340 jobs had none). An employer with its own way to write places
  ("ST JEROME STORE - 7147", "Canada - Ottawa ON 2100-112 Kent Street") says so in its entry: `place_wording` (pattern → what to put there) and then `places` (own words → town). Home Depot, Aviva,
  Best Buy, Equifax, Puma, IPEX, Desjardins, Circle K, Xero, SNDL and Extendicare have it; about 380 of their jobs had no town.
  BBA ("3 Locations Available", 144 jobs): the reader takes the towns its job pages name since 2026-12-24.
  Still without a town: about 15 jobs of care homes whose own ads name no address.
- **Talent pool ads are off** (the owner's decision of 2026-12-23, for this list): see "Good to know".
- A change to a safety file (`pipeline/trust.py` and others, see `SECURITY_FILES` in `scripts/review_check.py`) holds the whole save for the owner: put it in a save of its own and tell the owner, so that the rest does not wait. The old `chat/1221-...` and `chat/1222-...` branches on GitHub are held for the owner's review: leave them.

**First steps**
1. A fresh checkout of `main`, then `CLAUDE.md`, `AGENTS.md`, `docs/HANDOFF.md` and this page, then `bash scripts/session-start.sh`.
2. Tell the other chats what you take, and look at the waiting branches, so that nothing is done twice (non-profits: `docs/NONPROFITS.md`; public: `docs/PUBLIC.md`).
3. Before adding a name, look for it in `sources.json` (name, official domain and hiring site: a brand may be read through its owner) and under "Not read" below.

**Open work, in this order**
0. **From chat 2, closed on 2026-12-23** (details: "What chat 2 left, by category" in `docs/HANDOFF.md`): **Loblaw** is this chat's now (it fills in by itself; check it after about three more collections);
   Shoppers Drug Mart is on (`shoppersdrugmart`). The **backup reader** (`pipeline/scrapling_fetch.py`) tries again after a refusal, as Chrome: the owner said on 2026-12-24 that it stays on.
   **From chat 1, closed the same day** ("Chat 1's open work, passed on by category" in `docs/HANDOFF.md`): its private employers are this chat's now. Finning (15 of 30 jobs with text) and CAE (30 of 77) are filled in by
   the hourly Workday catch-up: check them. CGI can be read, see item 4. Emera/Nova Scotia Power: no open job list found. Leave Servus Credit Union (UKG) and
   Home Hardware (robot check) alone. iCIMS did not answer on 2026-12-22; the Public chat has that group, so agree with it before anyone builds a reader (the non-profit chat needs one too).
1. (Done 2026-12-23.) Circle K: its 797 open jobs are all read. The ten records still named in `rejected.json` are old copies of closed jobs, saved with a hidden space in the address; such copies
   (`"listed_now": false` there) no longer turn a "Collect jobs" run red.
2. (Done 2026-12-23.) Stripe has `"max_jobs": 1500` (its board lists 727 jobs worldwide). Check after the next collection that its jobs are read afresh.
3. **The Workday backlog is nearly gone (2026-12-24).** 85 prepared Workday employers had only ever answered HTTP 429 to our trials, also through the backup reader. Their public job lists were
   opened once each with Firecrawl, the last resort in the owner's order for reading pages, and 72 with jobs in Canada were switched on; the hourly catch-up reads their jobs (it had read 71 of the 72 already on at wd3). The largest: `fidelity` (156), `telushealth` (108), `ia` (101), `cineplex` (86), `canadagoose` (73),
   `agropur` (72), `guillevin` (69), `airliquide` (61), `intelcom` (59), `uniselect` (56), `sandvik` (53), `medline` (44), `psp` (41), `galderma` (40), `irvingoil` (39), `swarovski`, `claimspro`, `altasciences` (36 each). **Look at their towns on the board after a day.**
   How it was done (Firecrawl is no longer used since 2026-12-31; try the owner's scraper for the next ones): `firecrawl scrape "https://<host>/<site>" --format network --network-urls "https://<host>/wday/cxs/*" --wait-for 6000 -o FILE` holds the page's own answer with its filters: the name of the country filter for `applied_facets`, or the places for `facet_pattern`. At most 10 pages a minute.
   Still off, with the reason in `sources.json`: `nxp`, `nortonrose`, `equinor`, `temenos`, `quidelortho`, `viiv`, `globusmedical`, `zillow`, `bacardi`, `invenergy`, `illumina`, `ossur`, `valeo`, and `ultramaritime` (429).
   *What stood here before that day:* **About 48 prepared employers still need a trial that works.** 42 use Workday, which has turned most of them away with HTTP 429 so far. Three or four per run, one per server, a few hours apart:
   - The best-known first: wd3: `canadagoose` (new filter by place), `cineplex`, `fidelity`, `ia`, `samsung`; wd5: `nvidia` (new filter). All six were refused (429) again on 2026-12-23 at 21:00 UTC
   - wd3: `telushealth` (109 jobs in Canada), `foresters`, `fednav`, `nortonrose`, `swarovski`, `intelcom`, `agropur`, `irvingoil`, `diageo`, `agf`, `tricon`, `canopygrowth`, `guillevin`, `elementfleet`,
     `heidelbergmaterials`, `gadventures`, `firstquantum`, `bacardi`, `corby`, `sandvik`, `valeo`, `richemont`, `claimspro`, `uniselect`
   - wd1: `ags`, `micron` (its filter for Canada does not work), `pitneybowes` (no jobs in Canada), `ribbon` (422: address changed)
   - wd5: `gevernova`, `workdayinc`. wd103: `clydeco`, `slr`. On since 2026-12-23: `lego`, `concentrix`, `expedia`.
   - Other systems: `metro` (its sitemaps answered 404), `morguard` (robots.txt out of order, HTTP 503), `lpcorp` (its job pages have another layout, `.joblayouttoken`, and name the mill, not the country), `mondelez` (its address gives 404), `globant` (robots.txt forbids its search),
     `asana` (cities without a country). Tried on 2026-12-23 and off with a note: `ashgrove`, `victoriassecret`, `performanceauto`, `firstcapital`. On since that day: `signet` (Peoples Jewellers and Mappins, 97 jobs), `campbells` (1). `thyssenkrupp` (wd12) needs a place filter of its own first.
4. **The ninth and tenth list of names**, looked up and tried 2026-12-23 (`discover/candidates_private9a.json` to `10c.json`, 273 names).
   **On, ninth list:** `shoppersdrugmart` (3,317 jobs, 400 pages a run: complete after about nine collections), `agecare` (771), `cgi` (414 in Canada; `njoyn.py` turns its pages), `promutuel` (80), `bunge` (66, with Viterra), `runningroom`,
   `amico`, `highline`, `kawarthadairy`, `centurion`, `naturefresh`, `woodfibrelng`, `larian`, `wolfmidstream`, `duca`, `levio`, `harvestoperations`, `alpac`, `central1`, `yncu`, `expedia` (new filter), `affinitycu`, `nlcu`,
   `newfoundlandpower`, `jacobbros`. **On, tenth list:** `reliancehome` (130), `enercare` (108), `evertz`, `canadianlinen`, `qehome`, `oxfordfrozen`, `domanbuilding`, `sungro`, `showcase`, `xpo`, `altaml`, `mobilia`, `teppermans`,
   `carters` (54, OshKosh), `cooperequipment` (42), `motorola` (25), `pattisonfood` (18 office jobs of Save-On-Foods' owner), `unisys` (2),
   `amrize` (Lafarge, about 130), `retirementconcepts` (87), `securiguard` (66), `soprema` (38), `solace`, `tecsys` (30), `goodfood` (22), `nasdaqverafin` (21), `transx` (19), `gwlrealty` (15), `naturalfactors`, `datacm`, `airnorth` (10),
   `flipp` (9), `tophat` (7), `americold` (6), `cronos`, `mariner` (5), `arcfieldcanada`, `organigram`, `pivotree`, `potentiarenewables`, `hellofresh`,
   `sndl` (202: Value Buds, Wine and Beyond, Liquor Depot), `peoplecorporation` (75), `sunriseseniorliving` (66), `babcockcanada` (34), `greystar` and `olddutch` (20 each), `countrygrocer` (18), `marchnetworks` (9), `ndi` (8), `zebra` (5), `taigabuilding` (4).
   **Prepared, off until their trial:**
   - Workday (a few per run): `accesscu`, `childrensplace` (new filter by province), `soti`, `lumentum`;
   - readers mended on 2026-12-23 and on since then: `jarlette` (64 jobs; 25 EasyApply lists, one per care home), `omterra` (60, Siemens Energy's new name), `kinectrics` (41), `xero` (34 of 117 are in Canada), `uni` (23), `premieremoisson` (10),
     `interpipeline` (9), `impark` (8, only the jobs paid in "CA$"), `cmgl` (6), `haivision`, `agtfoods` (3 each);
   **Tried, still off:** `converge` and `conduent` (first ten jobs all abroad), `irdeto` (no jobs in Canada),
   `dialpad`, `benchsci`, `justenergy`, `realmatters`, `genoadesign` (empty lists that day), `candorail` (404), `empirecommunities` (first ten jobs all abroad), `fluevog` (no jobs in Canada that day), `caressantcare` (list filled in by the browser), `nexgen` (robots.txt does not allow the feed).
   **Metro, Food Basics, Super C, Jean Coutu, Brunet: waiting for the owner.** `talent.metro.ca` allows readers (robots.txt: "Allow: /"), but the lists that file names answer 404. The page itself asks `/api/jobs` (with a token from `/api/csrf`,
   index `rs-metro-index-en-prod`, `offset` and `limit`), and it is made to show visitors outside Canada only a few kinds of jobs (IT, butchers...). Our collector runs outside Canada, so asking for everything steps around a limit
   Metro chose: do not build it unless the owner says yes. Laurentian Bank (`jobs.banquelaurentienne.ca`, 9 jobs) uses the same software. Jean Coutu's own search page refuses readers (403).
   **The eleventh list**, `discover/candidates_private11a.json` and `11b.json` (101 names; of 725 well-known names 599 were already covered). Tried 2026-12-23 and **on**: `eurofins` (72), `agatlabs` (62), `skyservice` (34), `houle` (32),
   `intertek` (21), `sandc` (17), `yorkvilleu` (12), `ulsolutions` (9), `bigviking` (5), `southwire`, `electrocables` (4 each), `farrow` (3), `sprott`, `terrapure`, `sheridannurseries` (2 each), `cineflix`, `kidsandcompany` (1 each).
   Off with a note: `baesystems` (1,438 jobs worldwide, no filter for Canada yet), `abmcanada`, `mascocanada`, `navitas`, `silfab` (no jobs in Canada that day). Workday, still to try: `cdk` (no filter for Canada), `sompo` (429). Workday, **on**: `convergint` (51), `canadiansolar` (31), `gategourmet` (16). **UKG only:** Rocky Mountaineer, Canucks Sports, Sunrise Soya, Canadian Bearings.
   **No reader:** Orangetheory (CareerPlug), Appletree (Avanti), General Dynamics Land Systems (ttcportals, look at it), Element Materials (iCIMS), Fix Network (Rippling), LGM (SilkRoad). Fit4Less is in `goodlife`. **Refused (403):** dnata, True North Sports, Equans, NovAtel, Camso, Diversey,
   Copper Mountain, Allianz Assistance, Foss, Lallemand, Kumon, Collingwood School, Herzing. To look at: Nexans (career.nexans.com), G&W, Moen (fbin.com), triOS.
   **The twelfth list** (`12a`, `12b`, 77 names), tried 2026-12-23. **On:** `westower` (42), `tailscale` (37), `lantic` (20), `keewatinair` (18), `svante`, `vertex` (14 each), `omniabio` (11), `execulink` (8), `fieldeffect`,
   `aspectbiosystems` (7 each), `carsonair` (6), `customheli`, `goto` (4 each), `rockymountainsoap`, `zendesk` (3 each), `guilbault` (2).
   Second round, **on** since 2026-12-24: `turnertownsend` (107), `vivaretirement` (26), `janeapp`, `floatfinancial` (20 each), `supremex`, `colabor` (19 each), `robinhoodmarkets`, `mozilla` (15 each), `webflow` (5 or more), `drewlo`, `rewind` (5 each), `clearco` (3),
   `anthropic` (2), `notion`, `plaid` (all pages are read to find the Canadian jobs). Ashby boards use the reader `ashby_pages` (Ashby's data address answers 401). Still off: `litens` (text part corrected, try again), `openai` (887 jobs worldwide, its list names no country),
   `zipcar` (empty list that day), `gevernova` (no filter for Canada), `moderna` (wd1), `elsevier`, `telushealth` (wd3), `sompo` (wd103): all four 429 again. Off with a note: `vercel` (no jobs in Canada that day), `grammarly`, `verkada` (404), `nativeshoes` (empty list).
   Refused or forbidden: Gusto, Turo, Simon & Schuster, Peloton, Yelp, eBay, Silk & Snow. No reader: Communauto (HiBob), Soucy (DigitalRecruiters), Bee-Clean (Findd), Dilawri (hr4.com), Laurentian Bank. SaskTel International's jobs are in `sasktel`; Confluent's are IBM's now.
   Sampled by `dump_private31`: prepared `discord`, `ripple`, `brex`, `fivetran`, `roblox` (Greenhouse), `veeva` (Lever), `deel` (Ashby). Not readable from their page: Airtable, Samsara, Clutch, Automattic; PagerDuty and Etsy (Clinch), On Running (Eightfold) have no Canadian jobs in view. Rothmans (`join.pmicareers.com`): no jobs in Canada that day.
   36 well-known names of the lists 3a to 5b were looked up again: Toromont, SMS Equipment, John Deere, Hyundai, Nissan, BMW, Orano and Peyto answer 404 everywhere; Blakes and CCL do not answer; Gateway Casinos has a wrong certificate; Indigo Park had no jobs.
   **The thirteenth list** (`13a`, `13b`, 134 names) comes from the public lists of Canada's Top Employers (canadastop100.com: /national, /sme, /bc, /alberta, /toronto, /montreal, /ncr, /ns, /manitoba, /waterloo, /family, /immigrants), private
   employers with 100 or more staff only. Of 340 well-known names written down from memory that day, 300 were already covered, so such public lists are the better source now.
   **The fourteenth list** (`14a` to `14e`, 363 names) holds the winners of Canada's Best Managed Companies 2026 (Deloitte's public list, 505 names with their own web addresses) that no other list names. Most are middle-sized Canadian
   companies; leave out any that turn out to be one local shop.
   **Results of lists 13 and 14** (looked up 2026-12-23, 497 names): 126 entries prepared and tried on 2026-12-24. **On (102):**
   `hts` (266), `neighbourly` (167), `inlandgroup` (99), `rvanderson` (47), `giampaolo` (45), `newlook` (43), `bestservicepros` (40), `franklinempire` (37), `brex` (35), `mcdougallenergy` (34), `mckeil` (33), `universalgroup` (32), `barobinson` (32), `millerwaste` (30), `ndtglobal` (29), `badgerinfra` (29), `greenfieldglobal` (28), `seasonsretirement` (26), `gerrie` (26), `cbcl` (25), `levittsafety` (25), `humberview` (25), `tatham` (25), `fct` (23), `masterbuilt` (22), `itcconstruction` (21), `jefo` (20), `durabuilt` (19), `cciinc` (19), `shawgroupltd` (18), `nrttech` (18), `beyondenergy` (17), `emmerson` (17), `mattr` (17), `bannister` (17), `lakesidecontrols` (16), `hunteramenities` (15), `teamgroup` (15), `crownautogroup` (15), `ercoworldwide` (15), `mevotech` (15), `regionalgroup` (14), `safesoftware` (14), `mircom` (14), `trimach` (14), `ailgroup` (13), `fresche` (12), `croesus` (12), `skygrid` (12), `bcf` (11), `wildstone` (11), `avgauge` (11), `birchmountain` (11), `petersonbc` (11), `johnvince` (10), `forestgroup` (10), `leopoldstavern` (10), `billgosling` (10), `airsprint` (10), `globalrelay` (10), `uvinsurance` (9), `tulloch` (9), `resmed` (9), `madelevator` (8), `centerline` (8), `whitewaterwest` (8), `statewindow` (8), `afdpetroleum` (8), `mikisew` (8), `stjosephcomm` (8), `lbmx` (7), `zulualphakilo` (7), `fengate` (6), `mdsaero` (6), `trevi` (6), `nanometrics` (6), `norbec` (6), `broadgrain` (6), `marcogroup` (6), `fivetran` (5), `barkman` (5), `msullivan` (5), `fillmore` (5), `omegatool` (4), `averna` (4), `fundserv` (4), `roblox` (3), `floform` (3), `quebecbluecross` (2), `lanctot` (2), `maritimepaper` (2), `groupemarcelle` (2), `omicron` (2), `firstinsurancefunding` (2), `vmac` (2), `genumark` (1), `ripple` (1), `trudellmedical` (1), `virtusgroup` (1), `walterfedy` (1), `superiorglove` (1), `olympiafinancial` (1).
   Not all of `hts`, `inlandgroup`, `ndtglobal`, `nrttech` and `greenfieldglobal` is in Canada; the jobs abroad go off by themselves once their page is read. **Off with a note:** `vena`, `mountainwarehouse` (Pinpoint: robots.txt forbids the feed), `bel`, `esricanada`
   (another SuccessFactors layout), `eliteintegrity`, `vivanaturals` (no list at the BambooHR address), `deel` (404), `brytonmarine` (only jobs in Minnesota), ten with an empty list that day (their notes say so). **To try again:** `cmpams`, `ironclad` (Dayforce did not answer), `capitalauto` (wd3), `cerence` (wd5),
   `novocol` (wd103), `veeva` (869 jobs worldwide, limit raised), `discord`.
   243 names have a careers page without a known system. Their pages (`dump_private32` to `dump_private34`) were read on 2026-12-24: 46 entries come from them (own job pages, or a system named in the page's code), off until their trial. `dump_private35` reads the lists that stand one click
   further, and samples of systems without a reader (Curos, careers-page.com, PrimLogix, Gem, HiBob, Viewpoint, JobsMedia, ClearCompany). Many of the others only link to Indeed or LinkedIn, which we do not read. About 80 refuse readers (403), do not answer, or have no careers page. **UKG only:** BioScript, Italian Centre, Rohit, All Weather, ATS Traffic, Friesens, Fruit d'Or, Romet, Red Sun Farms, Sifton, Southmedic, TerraPro, BluEarth, Farm Mutual Re,
   Laurentide Controls, Longboard, StarTech.com, Terracon, Westbow. **iCIMS:** Adastra. **Curos** (curos.ca; its pages carry a "noindex, nofollow" tag, so they are not read, as in docs/PUBLIC.md): Transit, Driving Change Automotive, Gentec. **Rippling** (its job pages refuse our reader with 403, although robots.txt allows them, so no reader was built): Algo, Joseph Haulage, Pythian, Kraken Robotics,
   Fix Network. **Others without a reader:** Morneau, Dinamo (sigma-rh), PUR, Bradford Greenhouses (UKG Ready), Weston Forest (Rise People), lg2 (Recruitee), Campus Living Centres (HRMDirect), Equipment Sales & Service (Breezy), ProServeIT (Collage). Worldwide, not prepared: Qlik,
   Maximus, Drax, MSC. Staffing agencies are left out (Agilus, Altis, Procom): their ads are other employers' jobs. Fresh Prep is already in the list. Groupe AGF: only a staff-referral list was found.
   **Robot check, so left alone:** Peoplecare, Spectrum Health Care, GreenFirst, Orkin, Promation. **Only on Indeed:** Buy-Low, Harmony Beef, HyLife, MAAX, OMNI, Loch Lomond Villa, primacare. **List filled in by the browser:** Avril, Emil Anderson, Direct Energy.
   Jobs written out on one page per province: Fabricland. Synergy now sends people to Conexus Credit Union (UKG).
   Already in lists we read: Red River Co-op (`fcl`), DeSerres (`renaudbray`), Prospera (`coastcapital`), Tangerine (`scotiabank`). **UKG only** (its robots.txt forbids the list): Vessi, Kindred, Beem, Cambrian, Steinbach, Northern,
   Innovation and East Coast credit unions, BURNCO, Gorman Bros, LNG Canada, Dufresne, Evolugen, Battlefield, Nortera, Blackline Safety, Top Aces,
   Think Research, Responsive Group, Southwest Properties, BGO, Ainsworth (GDI), Daikin, Kawartha Credit Union, Source Energy. **Refused (403):** Tanguay, Vistek, Federated Insurance, Biron, Nelson, Alithya, Énergir,
   Pizza Nova, CEVA, SHI, Leavitt, Enverus, Sage, Nationex, Aurora, Plusgrade, Rates.ca. **No reader:** Kicking Horse and Kraken Robotics (Rippling), Tidewater (Avanti), NACG and High Tide (iCIMS), Black Diamond (older SuccessFactors),
   General Fusion (HiBob), BWXT Canada (Paycor), Grain Millers (ApplicantPool), Fujitec (hrmdirect), EDF Power Solutions (iCIMS). **Address wrong (404), to look up again:** Jean Coutu, Henry's, Rocky Mountain Chocolate, Clover Leaf, Lantic, Louisbourg, Wallace & Carey, Gray Ridge,
   Quality Foods, connectFirst, Southbridge, Harlequin, Houweling's, Paterson, Bothwell Cheese, Krug, Diamond Estates, Syntronic, PocketHealth, Interior Savings.
   Same employer under another name: BlueShore (Beem), Heartland Generation (`transalta`).
   The first eight lists hold 1,758 names; 776 have an entry, most of the others stand under "Not read" with the reason.
   Good places to start after that: the names there marked "not sampled yet" and "to look up again" (HTTP 404), and the pages in `discover/dump_private16.txt` to `dump_private22.txt`.
   **2026-12-24, second round.** On (34): `keilhauer`, `polykar`, `svlaw`, `turfcare`, `proserveit`, `essltd`, `lg2`, `troylfs`, `fourquest`, `mondetta`, `fusioncu`, `lopes`, `abcrecycling`, `axxess`, `crownrealty`, `montoni`, `multiview`, `ghy`, `mlarteka`, `canarm`, `solutions2go`, `igiwax`, `bourassa`, `profab`, `oakenequipment`, `allianceenergy`, `mplundy`, `groupebeaucage`, `veeva`, `litens`, `cmpams`, `ironclad`, `cerence`, `ags`.
   Prepared from `dump_private35` and the job pages of `dump_private36`, tried the same day. On (27): `johnstongroup`, `onespan`, `servicesroy`, `boirefreres`, `cherubini`, `cleartech`, `fwsgroup`, `parkderochie`, `summerfresh`, `westernsales`, `bockstael`, `globocam`, `centurygroup`, `cfcrozier`, `centra`, `siriusxm`, `leaconsulting`, `amisco`, `avantis`, `modernbeauty`, `ceda`, `armco`, `canadinns`, `ecclesiastical`, `almag`, `lamour`, `denison`.
   Off with a note: `oppy` (jobs in the United States only that day), `edynamics` and `integratedsustainability` (robot check), `solutions2go` (its job links open the home page), `wakefieldcanada` (http only).
   Not read: Index Exchange and Blue J (Gem: `api.gem.com`, which fills in the list, answers 403 for its robots.txt), Teine Energy (texts open by a click).
   **Fifteenth list** (138 names of the Toronto Stock Exchange's Composite Index and Great Place To Work: `candidates_private15a.json`, `15b`), looked up 2026-12-24: 64 entries prepared. Tried the same day; **on** (42): `symcor`, `clv`, `vortex`, `fourrefuel`, `sggg`, `bty`, `integracare`, `intracorp`, `granitereit`, `ventana`, `scalepad`, `picton`, `cmlabs`, `freshtracks`, `mitch`, `penderfund`, `novipro`, `progesys`, `peninsulacoop`, `wagepoint`, `clariti`, `tanium`, `openfarm`, `utilassist`, `carmens`, `tractioncomplete`, `nulogy`, `lmitech`, `rbglobal`, `securian`, `embark`, `amilia`, `ingrammicro`, `associa`, `kainos`, `conmed`, `talan`, `dexcom`, `axis`, and from older lists `kgsgroup`, `oneinsurance`, `novocol`.
   Off with a note: `capstonecopper`, `firstmajestic` (jobs abroad), `coi`; no jobs that day: `reidsheritage`, `zayzoon`, `roofr`, `petal`, `southbow`. Workday 429: `synechron`, `ryantax`, `trek`, `calix`, `ipsen`. Found through `dump_private37` and tried the same day, **on** (10): `richelieu` (45 jobs), `isaacinstruments`, `noibu`, `econoler`, `bigsteelbox`, `organika`, `travelbrands` (PDFs), `porte`, `gft`, `suntory`. Off: `tamarackvalley` (its PDFs' file store refuses robots.txt), `globalvision` (Workable 404), 5N Plus (robot check).
   **Humi boards can be read:** `<name>.humi.ca/job-board` leads to `<name>.applytojobs.ca`, read by `schema_jobs` with `job_pattern` (see `gwal`).
   **UKG only** (robots.txt forbids the list): Skeena, Coastal Community, Boulevard Club, RP Investment Advisors, CTDI, O2E Brands, Dejero. **iCIMS:** Match Retail, Martin Brower (Reyes). **No reader:** General Bank (UKG Ready), Syntax (SuccessFactors classic), 360insights (Rippling, 403), Servier and Crédit Agricole CIB (their own job portals). Jobs only on Indeed, LinkedIn or CareerBeacon: Actemium, FacilityOS, Mobile Climate Control.
   No jobs in Canada or none listed: OceanaGold, Lundin Gold, Laserax, Magnus, Orange Traffic, TerraVest, Fairfax; Fortis's companies have their own entries. Left out: Aylo (adult websites).
   About 28 refuse readers, do not answer or have no careers page (Fortuna, Cantiro, Lundbeck, MCAN, Marcon, Whirlpool, Zoetis, Kitco and others).
   **Sixteenth list** (161 names, `candidates_private16a.json`, `16b`): well-known makers, carriers, chip makers, care homes, schools, child care and hotels that no other list had. Looked up 2026-12-24: 32 entries prepared and tried the same day. **On** (19): `keystoneenv`, `gwal`, `savaria`, `weidmuller`, `uniboard`, `rundle`, `pedalheads`, `giveandgo`, `multicolor`, `pointswest`, `nors`, `skyworks`, `onsemi`, `jamfilled`, `ludia`, `acebeverage`, `marcusmillichap`, `lambweston`, `oxfordlearning`.
   Off: `beckhoff` (US list only), `stmicro` (404), `texasinstruments` (not the usual Oracle list), `honeybee` and `polestar` (no jobs that day). To try again with a filter for Canadian addresses: `mohawk`, `chobani`, `getinge`, `aligntech`; Workday refused: `vaderstad`; not tried: `analogdevices`, `sonoco`; `psicro` (155 jobs worldwide, needs a full run).
   **UKG:** Ag Growth International, Unilock. **iCIMS:** Lennox, H&R Block. Liebherr and UniFirst: old SuccessFactors and Taleo behind their own job pages (in the samples). FP Canada's page only shows other companies' ads.
   About 45 were not found, refuse readers or have no careers page (Weston Foods, Yara, Voortman, VersaCold, Rosenau, AMJ Campbell, Aquilini, Busy Bees, Dana Hospitality, Money Mart, Humanscale, Mercier, Lauzon and others).
   **Seventeenth list** (72 names, `candidates_private17a.json`): law and consulting firms, banks, aerospace, marine, wind, oil and gas, food wholesale. Looked up 2026-12-24.
   **Tried on 2026-12-24 (48 from this list and `dump_private39`/`40`, `macdon` to `trapeze`), on:** `goldenlife` (41), `manac`, `howmet` (34 each), `vankam` (18), `macdon` (17), `proxim` (15), `preverco` (9), `eckler` (6; its ads name no town), `kohlfrisch`, `switzercarty`, `shinhan` (5 each),
   `titantrailers` (4), `emondharnden` (3), `butchart`, `rfabank` (2 each), `ltimindtree`, `getinge` (1 each), `aligntech` (6), and four long worldwide lists that show their Canadian jobs after a full collection: `cerebras`, `arista`, `xenon`, `blackbaud`, `valero`.
   Off with a note: `rrd`, `chobani`, `triumphgroup`, `kochgp`, `smbc` (no jobs in Canada that day), `vardmarine` (one job, in Houston), `avanade` (robots.txt), `kroll` (list filled in by script), `mizuho`, `trapeze` (422). To try again: `clublink`, `vestas`, `nordex` (timed out), `jarislowsky`, `mohawk` (postal code without a dash, mended),
   `shapeproperties` (text part corrected), `unifirst` (French-only site, reader mended: 47 jobs), `engie`, `lpcorp`, `esricanada` (another SuccessFactors page layout, `.joblayouttoken`, which `sf_rmk.py` reads since 2026-12-24), `fugro` (wd3), `temenos` (wd103).
   Not tried: `topcon`, `curtisswright`, `invenergy` (wd1), `ultramaritime`, `mufg`, `finastra`, `equinor`, `nxp` (wd3), `sonaca` (wd103).
   `dump_private41` gave `perlaw`, `nelliganlaw`, `mayrand`, `ventum`, `selwynhouse` (prepared). Not useful: Cohen Highley (two jobs as pictures of text on one page), Brim (no job pages), Mathews Dinsdale, Demers Beaulne (no list), SBI Canada, Guardian Capital, FTI, QinetiQ, RES, Highland Farms, Supermarché PA (no open list seen).
   **UKG:** Paymentus, Vecima, Morton and Windsor Salt, Bourgault. **iCIMS:** Tree of Life. **No reader:** CMLS (Rippling), Groq (Gem), Murphy Oil (old SuccessFactors). Jobs only on Indeed: SeedMaster, CEFA. **Robot check:** Plasp, Sharon Village Care Homes, BCM Insurance, Pacrim. **Not found or refused:** Hana Bank, Collabria, Haywood, Alvarez & Marsal, Leonardo DRS, Heddle, Mecaer, Repsol, PETRONAS, MEG, Pratts, Core-Mark, PH&N, Bank of China.
   **Eighteenth list** (65 names, `candidates_private18a.json`): shops, appliances, pet food, vitamins, car service, restaurants. Looked up on 2026-12-24; prepared: `carquest`, `electrolux`, `bose` (Phenom), `sharkninja` (TalentBrew), `breville` (Cornerstone), `petcurean`, `motherparkers` (ADP), `goodnessme` (Dayforce), `communitynatural`,
   `oeb` (own pages), `sonos` (wd1), `championpetfoods` (wd3), `elanco` (wd5). Webber Naturals' jobs are in `naturalfactors` (same Dayforce list). **UKG only:** Craftsman Collision, Simmons Pet Food, Concorde Group. **Only on Indeed:** Glowbal, INK. `dump_private42` samples 20 careers pages of this list.
   **Nineteenth list** (`candidates_private19a.json`): machinery dealers, automation, lighting, plumbing, forest, farm supply and food ingredient makers. Looked up on 2026-12-24 (88 names); 31 prepared: `chibougamau` (45 jobs, the French list; 20 seconds between pages, as its robots.txt asks), `lumenpulse`, `synagri` (own pages), `hecla`, `coeur`,
   `meridianmfg`, `behlen`, `semex` (ADP), `keyence` (Recruitee), `harmac` (JazzHR), `hurontractor` (EasyApply), `legrand`, `genex` (Oracle), `aosmith`, `hubbell`, `omron`, `sick`, `mccormick`, `upl`, `adama`, `holcim` (SuccessFactors), `signify`, `kerry`, `givaudan` (Phenom), `primient`, `sensient` (TalentBrew),
   `prysmian` (wd3), `fmc`, `griffithfoods` (wd12), `ingredion` (wd1), `novonesis` (wd103). `dump_private43` samples 23 more pages. **iCIMS:** Premier Equipment (with Green Tractors). **UKG only:** Yaskawa. Trouw Nutrition: nutreco.com lists 126 jobs worldwide, look at a job page. Refused (403): Knauf, Acuity, Pepperl+Fuchs,
   Regal Rexnord, Applied Industrial, Motion, Pattison Agriculture, Enns, Mazergroup, Nufarm, Gowan, Rich Products, IFF.
   **Tried on 2026-12-24 after Version 267 (54 of lists 17 to 19), on:** `unifirst` (about 47), `lpcorp` (15), `hubbell` (12), `mccormick` (11), `hurontractor` (10), `adama`, `legrand` (9 each), `esricanada` (17), `sharkninja` (5), `perlaw`, `nelliganlaw` (4 each), `mayrand`, `mohawk`,
   `keyence` (3 each), `ventum`, `shapeproperties`, `griffithfoods` (2 each), `engie`, `harmac`, `upl` (1 each), `vestas`, `nordex`, `topcon`, and long worldwide lists that show their Canadian jobs after a full collection: `electrolux`, `bose`, `signify`, `kerry`, `givaudan`.
   Off with a note: `genex`, `aosmith`, `omron`, `holcim`, `primient`, `sensient` (no jobs in Canada that day), `sick` (no answer in time), `fmc` (no Canadian place among its filters), `selwynhouse` (its PDFs are forbidden by robots.txt), `jarislowsky` (its jobs are in `scotiabank`), `carquest` (7,408 jobs, nearly all in the United States), `breville`.
   Workday refused (429): `prysmian`, `ingredion`, `novonesis`, `curtisswright`.
   From `dump_private42`/`43`: `yminc` (YM Inc.: Urban Planet, Suzy Shier, Bluenotes, Stitches, West 49; two lists, option `more_urls` of `own_pages.py`), `remabec` (33 jobs on one page, with the Arbec sawmills), `masterfeeds` (JobAdder), `aspirebakeries`, `puratos`, `claas`, `walinga`. Not useful: Mandarin (one PDF), COWS (texts of 2017),
   G Mining, Liteline, Holstein Canada, Viessmann, Turck, NTN, Rheem, Navien, DeLaval, dsm-firmenich, Symrise (no Canadian list, or filled in by script).
   **Lists 21 and 22** (`candidates_private21a.json`, 61 names of transport, storage, hotels, skiing and services; `22a`, 85 technology companies), looked up on 2026-12-24. Prepared from 21a: `flexport`, `flashfood`, `uniuni`, `tommyguns`, `voyago`, `omnitrax`, `vintagehotels`, `chartright`, `panorama`, `chatters`, `kennborek`, `daveytree`, `sbm`.
   **On from 21a and 22a** (tried 2026-12-24): `tommyguns` (110), `chatters` (83), `voyago` (52), `daveytree` (51), `yminc` (24), `perseus` (23), `vintagehotels`, `panorama` (18 each), `aspirebakeries` (16), `claas`, `kennborek` (10 each), `chartright` (9), `walinga`, `contactmonkey`, `iqmetrix`, `biorender`, `supercom` (8 each),
   `clublink` (7, without Florida), `smarttech`, `cority`, `masterfeeds` (6 each), `flinks`, `zafin`, `eddyfi`, `acto` (4 each), `flexport`, `f5`, `surveymonkey`, `geocomply`, `maropost` (3 each), `groundnews`, `mindbridge`, `puratos` (2 each), `tenable`, `verint`, `statflo`, `flashfood`, `amdocs` (1 each).
   From list 19: `chibougamau` (44), `meridianmfg` (25), `behlen`, `semex`, `communitynatural` (10), `lumenpulse` (9), `motherparkers` (8), `coeur` (Silvertip in B.C.), `petcurean`, `elanco`, `oeb`.
   Off: no jobs that day at `bluecat`, `bluedot`, `prodigygame`, `alida`, `symend`, `checkfront`, `martello`, `nanoleaf`, `goodnessme`; others with a note (`uniuni`, `omnitrax`, `uberflip`, `influitive`, `sbm`, `sonos`, `hecla`, `synagri`, `viafoura`, `hostpapa`).
   **Phenom sites have a Canada filter:** `search_url` = `<site>/search-results` (see `danaher`). It reads only the Canadian jobs, so use it before a sitemap. `electrolux`, `signify` and `kerry` use it now; `bose` and `givaudan` had no jobs in Canada.
   **On from lists 20, 23, 24 and 25** (tried 2026-12-24, 47): `innomar` (101 jobs), `danaher` (36), `earthfresh` (33, some in Colorado are left out), `villagefarms` (32), `marmon` (30), `iconcreative` (28), `foran` (22), `vistaradio` (18), `medix`, `vitalus` (17 each), `kardium` (16), `cpl` (14), `varicent`, `taggart` (13 each), `alimentiv`, `owlshead` (11 each),
   `evolutionmining`, `billyard`, `mci`, `sevenshifts` (10 each), `nmg` (9), `unica`, `nakisa` (7 each), `pureflavor` (6), `blackburnmedia` (4) and smaller ones; no jobs yet at `sunpharma`, `nabors`, `nemaska`, `conavi`, `omnitrax`.
   Off, no jobs in Canada that day: `fphcare`, `gore`, `bic`, `perrigo`, `acer`, `workjam`, `campari`, `ncsmultistage`, `sherritt`, `valneva`, `shipbob`, `icumedical`, `adera`, `arnprior`. Off for another reason (see the note in `sources.json`): `clarivate`, `titmouse`, `houseofcool`, `freehold`, `orbitgarant` (undated PDFs, some of 2020).
   Sterling Homes (Edmonton) is in the list of `qualico`. **On from list 26 and `dump_private44`:** `choicesmarkets` (41), `dubreton` (36), `stongs` (14), `drivingforce` (10), `robertson` (9), `ccmhockey` (8), `piramalpharma` (5), `bauer` (4), `stanfields` (2), `cardel`, `genmining` (1 each). **Prepared, to be tried:** `vigisante`, `centrecourt`, `richcraft`, `magnotta`, `enghouse`, `macleanengineering`, `weins`, `tristan`, `pusateris`.
   Refused or not found: Veeam, TextNow, Cymax, Resolver, Voices, Litera, Moka, Tealbook, ProNavigator.
   **Lists 23 to 25** (`23a` mining, oil service, media, animation; `24a` private schools, insurance, builders, shops; `25a` food, drink, produce, factories), looked up on 2026-12-24. **UKG:** Lantheus, BonLook, Berlitz. **iCIMS:** Medpace, Verathon. **No reader:** Optimum General (sigma-rh), Shane Homes (Rise), Dubé Loiselle and Mitchel-Lincoln (mynjobs), AKITA and McEwen (appone),
   Delpharm (traffit), Permobil (its own Cornerstone site). GoDaddy and Rapid7 use the system of `michaelhill` (it stops answering after two pages). Only on Indeed: Clark Freightways, Peavey Mart, Terra Breads, Moore Packaging. Email only or no list: Spartan Delta, Condrain, High Arctic, Musket, Highlight, Mt Seymour, Hand & Stone, Jani-King, Flybits, Zoocasa.
   Bromont's job pages carry "noindex"; Certn hires through an agency's board (Highlight TA). The local Co-ops (Otter, Sherwood, Pioneer ...) post in Federated Co-op's list (`fcl`) or show nothing on their own sites. Of 230 more well-known names checked on 2026-12-24, all but about 20 were already covered.
   **List 26a** (shops, clothing makers, grocers, fuel and cars), looked up on 2026-12-24. **UKG:** Voyageur Aviation, Allnorth. **No reader:** Budget Propane (mynjobs). Only on Indeed: Hart, Quartz Co. Refused (403 or robots.txt, for the new reader): Rossy, Helly Hansen, Interactive Brokers, H Mart.
   Nothing open that day at Marlin Spring, Trafalgar School, Dairy Farmers of Canada. Truman posts only on LinkedIn, Tribute only on Indeed; Byrnecut's pages are Australian programs.
   `dump_private45` (read): no list or nothing open at Baffin, Kamik, Phillips, Garneau, Fabricville, Boathouse, Tilley, Canada Drives, Shouldice; standing store ads only at Nations, Fairway, Rabba, Quickie; AltaSteel names its jobs without a page for each; Melcor draws its list by script.
   `dump_private46` (read): Uniprix has about 65 jobs (`uniprix`); MacEwen and Point Zero only have a form or a general manager ad. **On after their trial (2026-12-25):** `weins`, `vigisante`, `centrecourt`, `richcraft`, `magnotta`, `pusateris`.
   **Names on our old lists that never got an entry (looked through on 2026-12-25).** About 2,130 of the 3,670 private names looked up since list 1 were not in `sources.json`. By what the look-ups found:
   - **UKG, 124 employers, prepared and off** (`"adapter": "ukg_jobs"` with a `recruiting.ultipro` address): MDA Space, Tolko, Wajax, Brandt, High Liner, Russel Metals, Cargojet, Winpak, Alamos Gold, Rocky Mountaineer, Groupe Robert, Steele Auto, Canucks,
     FYidoctors, Dream and others. `ukg_jobs` now also reads a board's own list, but UKG's robots.txt forbids that service and the code on GitHub still obeys it, so **they wait for the owner's own scraper** (step 6 of
     `docs/SCRAPER_PLAN.md`; there run `trial:<ids>` and switch on what lists jobs in Canada). `mnp` (303 jobs) and `mnpcampus` (44) are among them. Ardene and the UKG boards of non-profits still need an entry.
   - **On, seen in their own Workday list:** `levistrauss` (73 jobs in Canada), `brookfieldproperties` (16), `biovectra` (13), `alpineaerotech` (13), `bdcanada` (9).
   - **Two new readers:** `rippling` (nesto, Booster Juice, D-Wave, Kraken Robotics, Pythian and nine more; its "forbidden" answer goes to the backup reader) and `hibob` (Xanadu, 69 jobs, Helcim, Communauto, General Fusion, CMiC). Off until their trial.
   - **Tried on 2026-12-25. On:** `lifemark` (361 jobs), `opentext` (109), `sysco` (92), `macleanengineering` (87), `cleanharbors` (83), `asana` (31), `newflyer` (29), `stryker` (26), `pg` (23), `drax`, `ipsos` (13 each),
     `adidas` (12), `miracleear` (11), `tristan` (10), `mascocanada` (8), `campari`, `wkkellogg`, `laronde` (3 each), `scor` (2), `visier`. **Off, with the reason in `sources.json`:** `hdr`, `lockton`, `hok`, `stellajones`, `maximus`, `smurfitwestrock`, `msc`, `swagelok`, `rolandberger`, `basf`, `sick`,
     `mondelez`, `globant`, `jpmorgan`, `morguard`, `labcorp`, `raymondjames`, `xplore`. `uniprix`: 71 jobs listed but no text found, its page selectors need another look.
   - **Trials now read like "Collect jobs":** with the backup reader after a refusal (`scripts/find_sites.py`). Refused also then, so for the own scraper: `fluor`, `teva`, `valebasemetals` (Eightfold), `bathbodyworks`.
   - **Rippling** (14 employers): its board pages answer 403, but its public data address (`api.rippling.com/platform/api/ats/v1/board/<name>/jobs`) answers a plain download (2026-12-25). `rippling.py` reads that now; to try.
   - **DigitalRecruiters** (`digital_recruiters.py`, new): job sites on the employer's own address whose page asks `api.digitalrecruiters.com` for its list: `momentfactory`, `innovair`, `soucy`, `mecachrome`; to try.
   - **Passed on 2026-12-25 and on:** `burnsmcd`, `beerstore` (41 jobs), `endresshauser`, `directenergy`, `servier`, `promation`, `manugypse`, `supermarchepa`, `muccifarms`.
   - **To try, own job sites:** `capgemini` (95 jobs in Canada), `grifols` (75), `qinetiq`, `emergentbio`, `reckitt`, `coty` (SuccessFactors); `akamai`, `rheem`, `calfrac`, `davie` (Oracle); `libro` (VIP); `abbott`, `nexans`, `discoverymining`, `dynonobel` (settings corrected).
   - **To try, jobs on their own pages** (settings tested on saved copies): `cimaplus` (297 jobs), `pharmasave`, `canam`, `oktire`, `mtseymour`, `zeidler`, `danielscorp`, `hisense`, `starlight`, `leithwheeler`, `delafontaine`, `ptitransformers`, `coxpalmer`, `hinocanada`, `polygonhomes`, `balzacs`, `kasian`, `icicibank`, `actemium`; `silverhotel` (TalentNest), `pilotcoffee`, `bridgehead` (applytojobs.ca).
   - **Big names that were never on the board** (checked again on 2026-12-25; most had refused the first look-up in December). A web search for "<name> careers" often gives the address of the hiring system itself:
     **on, seen in their own Workday list:** `revera` (563 jobs in Canada), `gianttiger` (478), `petvalu` (423; its places are shop names, the ad text gives the town), `ledcor` (261, with jobs in the U.S.: `facet_pattern`), `saveonfoods` (232),
     `aritzia` (211), `bdo` (189), `cogeco` (49), `moneris` (39), `simons` (30), `livenation` (21), `spglobal` (20), `transunion` (17), `stelco` (16), `philips` (15), `nissan` (13), `baxter` (11), `spinmaster` (9), `novartis` (8), `pfizer`, `threem` (7), `honda` (6), `shell` (3), `paypal` (1).
     **To try:** `wsp` (643 jobs in Canada), `cbre` (203), `wesco` (36), `minto` (11), `denso` (7), `hertz`, `uber`, `rockstar`, `doordash`, `questrade`, `huaweicanada`, `mattamy`, `gatewaycasinos`, `dexterra`, `structube`, `manitoulintransport`, `cpkc`, `powerco`, `dofasco`, `univar`, `dentons`, `jacobs`, `rtx`,
     `skipthedishes`, `ihg`, `ups`, `hitachirail`, `kspotash`, `specsavers`, `flair`, `nextstar`, `greatgulf`, `capitalone`. A found address can be another company's (the one given for Gerdau was Chubb's): run the doubles check and look at the list's own title.
   - **Trials of 2026-12-29, on:** 75 employers, among them `wsp` (640 jobs in Canada), `huaweicanada` (186), `hitachirail` (138, now read from its own Workday list), `davie` (91), `capgemini` (87), `grifols` (76), `questrade` (72), `capitalone` (63), `mattamy` (44), `wesco` (36), `uniqlo` (32), `univar` (30), `pharmasave` (25), `nesto` (24)
     and all 14 Rippling employers. Off with the reason in their note: `delafontaine`, `rheem`, `rockstar`, `challenger`, `gatewaycasinos`, `bridgehead`, `kspotash`, `ups`, `ihg`, `libro`, `cimaplus`, `hertz`, `uber`.
     **The newest SAP job sites** (list drawn by a script, `services/recruiting/v1/jobs`): `"list": "sitemap"` with `"canadian_addresses"` reads them (`nexans`, `discoverymining`); set the same way, to try: `cpkc` (99 jobs), `bel`, `basf`.
   - **Second search, 171 more well-known names (2026-12-29):** on, seen in their own Workday list: `brokerlink` (71), `ciena` (68), `hp` (21), `kobo` (12), `petronas` (2). To try: `rona` (269 jobs: `"links_in_data"`), `associatedengineering` (88), `alithya` (73), `fortinet` (156), `cognizant`, `wtw` (26), `blakes` (20),
     `thurber` (31), `stuartolson`, `sunbelt`, `bennettjones`, `golftown`, `sportinglife`, `faire`, `reddit`, `epicgames`, `genetec`, `mcap`, `decathlon` (DigitalRecruiters), `cbre` and `jacobs` (Avature; the first trial got another page than a browser does).
     Looked at, not prepared: Lavery (its job pages hold no text), Torys, Porter, Fountain Tire, Cook Medical (iCIMS: does not answer), Cassels (its jobs stand on LinkedIn), McMillan, Keolis, LNG Canada, Teknion (UKG: see the next line), Great Wolf (one lodge in Canada), Repsol, Graybar, Iron Mountain, Barclays (no Canadian jobs in their lists).
     Prepared the same day, to try: `seveneleven` (about 270 jobs in Canada), `starbucks`, `transdev` (33: `"links_in_data"` with `"links_prefix"`), `orica` (23), `kabam`, `fullscript`, `rodeofx`, `autocanada`, `southbridge`, `millarwestern` (10), `hyundai`, `ausenco` (55 in Canada), `napacanada` (42), `canoncanada` (9), `schaeffler`, `descartes`, `boralex` (3), `parrishheimbecker`, `bouclair`;
     on from their own Workday lists: `michelin` (24), `imax` (10), `bridgestone` (5), `kimberlyclark` (5), `kbr` (4), `cslbehring` (2).
   - **Third search, about 1,000 well-known names tested against the list, 108 looked up (2026-12-29).** To try: `cummins` (cummins.jobs), `tenaris` (31 in all), `carmichael` (19), `dunkley` (18), `aviso`, `nuvei`, `klue`, `paysafe`, `swish`, `lufa`, `beedie`, `idexx`, `avgroup`, `sinclar`, `ppg` (7), `arkema`, `arlanxeo`, `lanxess`;
     on from their own Workday lists: `iqvia` (38), `rockwool` (12), `zekelman` (6), `vanguardcanada` (4), `johnsmanville` (3). Not prepared: H.B. Fuller and Air Products (Workday, `hbfuller.wd1` / `Careers` and `airproducts.wd5` / `AP0001`: jobs in Canada not counted yet), Weatherford (Oracle `fa-exmi`), SLB, CES Energy, Methanex, Kinder Morgan,
     Burgundy Diamond (all jobs on one page), AkzoNobel (none in Canada that day), Nucor (none), Walsh and Edwards (none seen in Canada), Navacord (its page refuses), Vidyard (kula.ai: no reader), Bunzl, Propel, R.J. Burnside, Twin Rivers (UKG), Baffinland, Chemtrade, Kinaxis (iCIMS).
   - **Look-up list 28a** (`discover/candidates_private28a.json`): 28 names from the third search that no list had. The searcher on the owner's computer reads it by itself.
     Everything "to try" above is in `sources.json`, switched off: that searcher tries those first (2026-12-31).
   - `decathlon`: if it stays without jobs, read it with `"adapter": "digital_recruiters"`, `"url": "https://joinus.decathlon.ca/en/annonces"`, `"locale": "en_GB"` (prepared, not tried).
   - **Talent pool ads:** decided by the owner on 2026-12-31, see "Newest rule for resume ads" below. **Metro**: see above; the owner's scraper reads from inside Canada, try it there first.
   - BBA and GreenShield (Cornerstone) were read before the reader was repaired: if their jobs still say "N Locations Available", their pages need to be read once more (`needs` in `pipeline/sources/listed_jobs.py`).
   - **Firecrawl is no longer used** (owner's decision, 2026-12-31; its credit had run out on 2026-12-29). Look employers up with the "Find job sites" workflow (plain download from GitHub) or the owner's searcher.
     Still to look at: Garmin (`careers.garmin.com`), Kinaxis (iCIMS), Bunzl and R.J. Burnside (UKG), Technip Energies (Oracle `hcxg.fa.em2`), Landmark Cinemas, Memory Express, Continental, Bio-Rad (Clinch), Coveo, Cirque du Soleil, Énergir, Kent, Atlassian, Pinterest, Epiroc, Digital Domain, Eyeline (Netflix's Eightfold site), Gardewine, SCI, Penguin Random House,
     Algoma Steel and Black Diamond (older SuccessFactors lists), London Drugs (CareerPlug), Trimac and NACG (iCIMS), Burnco (UKG), Dilawri, Pattison Outdoor (its jobs stand on Indeed and LinkedIn: no), Rivian, KPMG, Gap, Linde.
     The address found for MEC is Rocky Mountain Equipment's (the doubles check caught it).
   - **125 private UKG employers** (`mnp` and others) can be read with `"read_anyway"` (`pipeline/anyway.py`) since 2026-12-25. Not started: a chat needs the owner's word for a run over that many sites that refuse robots.
   - **HiBob** (`xanadu` 69 jobs, `helcim`, `communauto`, `generalfusion`, `cmic`), `forvismazars` (Workland) and `sbpartners` (Collage): passed on 2026-12-25 and on.
   - **Breezy and Recruitee** are new platforms of `job_board_api`. **On since their trial of 2026-12-25:** `iris` (142 jobs), `bgcengineering` (35), `westcanbulk` (28), `nandos` (27), `eq3` (24), `kbl` (12), `originaljoes`, `stateandmain`, `darefoods` (10 each), `zeifmans`, `fortigo` (5 each), `ropergreyell` (4),
     `shipenergy`, `tatasteel` (3 each), `framestore`, `millards`, `marant`, `delproperty`, `rcsconstruction`, `kaneff`, `amirqualitymeats`; and by their own Workday list: `jonassoftware` (about 54), `ssctech` (21), `clorox` (10), `vectorconstruction` (3), `yokogawa` (2).
     Off: `scandinavian` (only a talent pool ad), `glaciermedia`, `lush` (no jobs that day). Prepared: `forvismazars` (Workland), `sbpartners` (Collage).
   - **"Jibe" job sites** (an address like careers.example.com/jobs?lang=en-US: Schneider Electric, Englobe, Solotech, Konica Minolta, LIXIL) belong to iCIMS and answered neither GitHub nor Firecrawl on 2026-12-25. Their list stands at `/api/jobs?country=Canada`, for when they answer again.
   - **Same list under another name, do not add:** Garaventa Lift (`savaria`), eQ Homes (`regionalgroup`), Equipment Sales & Service (`essltd`), Petal Health (`petal`), Vision Group (`lasikmd`). Compare the list's address (ADP `cid`, board name), not only the employer's name.
   - **Systems without a reader, by number of employers** (page scan of 2026-12-25): applytojobs.ca (13), TalentNest, CareerPlug (7 each), CATS, Rise People, TTC Portals, HRMDirect, mynjobs, Collage (5 or 6 each), The Applicant Manager, CareerBeacon (4 each).
   - **Own job sites still to look at:** Schneider Electric, SLB, Mercedes-Benz, ZF, Akamai, Transdev Canada, Capgemini, TELUS Digital, La Vie en Rose, Moment Factory, Porsche, DraftKings, Reckitt, Rheem, dsm-firmenich, Teradata, Ricoh, Swissport, Coty, Englobe, Solotech, Calfrac, Volvo Group (Mack), Grifols, Sanmina, Konica Minolta.
   - **Jobs on their own pages** (`own_pages`, sample pages needed): Canam Group, CIMA+, Rexel, OK Tire, Pharmasave, Starlight, PTI Transformers, Cox & Palmer, Leith Wheeler, Nations Fresh Foods, Cora, Orkin, Teine Energy, K-Line, PLASP, Zeidler, Neptune Terminals, Ocean Choice.
   - **No reader yet:** older SuccessFactors lists, whose robots.txt says no (Hudbay, Gerdau, UFA, B2Gold, IG Wealth, Swiss Re, Metso, TK Elevator, Charles River; for the own scraper), iCIMS (39 names; its addresses still did not exist on 2026-12-25), Kyndryl (Avature: it needs the number of "Canada" in its country filter, field 12093), mynjobs (5), CareerPlug (4), BrassRing without a filter for Canada (Infosys, ADM, TC Transcontinental).
   - **Gem** is a new platform of `job_board_api`: `indexexchange` (13 jobs in Canada), `axonify`, `bluej`, `groq`. The owner left the choice to the chat on 2026-12-31; `jobs.gem.com` (only the public job pages) is in `pipeline/trust.py` and the owner's searcher knows the system (`pipeline/new_sites.py`), so it finds the four from their own websites. api.gem.com refuses GitHub its robots.txt (403): they are for the own scraper.
   **Switched-off names looked at again on 2026-12-25.** Many big names were off for a reason that no longer holds:
   - **On, seen in their own Workday list:** `johnsoncontrols` (about 185 jobs in Canada), `magna` (177), `riotinto` (50), `jnj` (12), `diligent` (7), `trapeze` (4), `bms`, `ribbon`. Magna, Rio Tinto and Trapeze were off because
     wd3.myworkdaysite.com does not answer for its robots.txt; the same lists stand at the employer's regular address (magna.wd3.myworkdayjobs.com/Magna). A site without a filter for Canada gets a `facet_pattern`.
   - **A Phenom site may write the country as "CAN":** then our search for "Canada" finds nothing. `"country_word": "CAN"` asks the right way: `opentext` (109 jobs), `wkkellogg` (3), `campari` (3). The page's own data shows the words it uses (`"field":"country"`).
     `pg` (23 jobs) works at its worldwide address, `mascocanada` (8) by its list. All on since their trial.
   - **`sysco`** now points to Sysco's own Canadian site, careers.sysco.ca (92 jobs). On since its trial.
   - Really empty in Canada that day: Atlas Copco, Lundin Mining, Holcim, ISS, Bose, Givaudan, BAE Systems, Conduent, DuPont, MSD (Merck), Northern Trust, Smucker, La-Z-Boy, Pitney Bowes, Viatris, Autodesk, CDK, Bristow, Zipcar.
   **List 27a** (`candidates_private27a.json`, 82 names: law and accounting firms, restaurants, builders, property managers, carriers) was looked up on 2026-12-25.
   **`dump_private50a` to `50e`:** the careers pages of about 1,000 names on old lists where no hiring system was found (Giant Tiger, Farm Boy, Structube, Meridian, Labatt, Honda Canada and others), read on 2026-12-25: the finds stand above.
   Teine Energy adds its job text only on a click (no copy in the page): for the own scraper. Only general or evergreen ads on their page: Delnor, Vermeer, Nations Fresh Foods.
   **Next:** sample pages of the own job sites above stand in `dump_private51` (run on 2026-12-25), those of 25 employers that list their jobs on their own pages in `dump_private52` (`dump:dump_private52`); a new list would be `28a`.
   Town wordings for about 40 employers (`place_wording`) gave 230 jobs their town on 2026-12-24, the Extendicare homes from its own list of homes. Supremex's plants in Illinois and Massachusetts go off by themselves: `own_pages.py` now keeps a place abroad that `place_pattern` finds.
5. **Look again later** at the entries whose note says so (no jobs in Canada on the day of the trial): Autodesk, Red Hat, Spotify, Bosch, Chevron, BlackRock, La Presse and others.
6. **On, but without jobs on the board:** `conocophillips`, `kellanova`, `softchoice`, `subway` (its one posting has no text).

**How to add an employer**
1. *Which hiring system?* Put the names in a new `discover/candidates_private28a.json` (copy the layout of 8a: name, kind, province, domain, start;
   a name may stand on one list only), save, then start **Find job sites** on `main` with
   `only` = `list:private28a`. About 90 names fit in one run (30 minutes at most):
   ```bash
   gh api -X POST repos/jologuevarra555-hue/job-board/actions/workflows/find-sites.yml/dispatches -f ref=main -f "inputs[only]=list:private28a"
   ```
   Each employer is one `FOUND {...}` line in the run's log: hiring system, address, problems.
2. *Entry:* add it to `sources.json` with `"enabled": false` and a note "Prepared ...". Copy the options of an employer that uses the same reader and is on,
   and always put in `"skip_talent_pools": true`. Keep the file's layout
   (`json.dumps(data, indent=2, ensure_ascii=False)` and a line end), and add new entries after the last one of this list, so that other chats' lines do not change. Save: a trial reads `main`.
3. *Trial:* `only` = `quick:<id>,<id>` reads ten job pages each, `trial:<id>` reads everything. The `TRIAL` lines show title, place, pay, dates and warnings.
4. *Read the result:* real jobs in Canada, right titles and towns, no other company's jobs. Good: `"enabled": true` and take the note out. Not good: leave it off with the date and the reason.
   A Workday trial that lists jobs in Canada counts as passed, also when its job pages then answer 429. One that was refused before the list says nothing: try again.
5. *No reader fits:* put sample addresses in a new `discover/dump_private53.txt` and run `only` = `dump:dump_private53`; the pages are in the log (gzip, base64, between `DUMP-BEGIN` and `DUMP-END`).
6. *After the next collection* look at the new employers on the board: jobs abroad, missing towns, doubles, "general application" ads.

**Good to know**
- After a save, begin again from a fresh checkout. `main` holds your save as one new commit, so an old checkout sees its own lines twice, and git can put `sources.json` entries in double without a conflict.
- An employer whose jobs are on another domain needs `also_official` and `also_official_note`. Do not widen the list of known hiring systems in `pipeline/trust.py` for one employer.
- The full tests (`python3 scripts/run_tests.py`) take about three minutes; do not edit `sources.json` while they run.
- **Red runs that are normal:** "Auto merge chat branches" (older held branches) and, until item 1 is done, "Collect jobs". In the run of 09:01 UTC 76 employers were not read; 70 of them use Workday, which
  answered 429. Their saved jobs stay on the board and the "Workday catch-up" run (every hour) goes on with them.
- **Newest rule for resume ads (the owner, 2026-12-31; it replaces what the next lines say):** "Talent Pool", "Candidate Pool", "General Application" and the like are shown when the title names a job
  ("Sales Associate - Talent Pool", "General Application - Warehouse"), and left out when it does not ("General Application", "Join our Talent Community"). `names_a_job` in `pipeline/left_out.py`.
  This strictness is only for small, local employers. **Bigger ones** (20 open jobs or more, jobs in several provinces, or a household name such as Walmart: 961 on 2026-12-31) have
  `"skip_talent_pools": false`: all their ads are shown, also those that name no job. New entries begin with `true`; set `false` for a bigger employer you add. Public employers' ads all stay. The private ones come back as each site is read again.
- **Talent pool ads ("Talent Pool", "Future Opportunities", "Banque de candidatures", "General Application", "Expression of Interest") are not openings.** The owner had them removed on
  2026-12-23. `"skip_talent_pools": true` does it, by the title (`TALENT_POOL` in `pipeline/left_out.py`, tests in `tests/test_left_out.py`); all entries of this list have it: 121 ads left the board.
  The same day the owner also said yes for the private employers that chats 1 and 2 had added (TD, Sun Life, Deloitte, Scotiabank, Rogers, Bombardier, CAE, Loblaw ...: 49 entries), and the pattern
  learned more wordings ("Pool Posting", "Occasions futures", "Expression d'intérêt", "Affichage en réserve"): about 160 more ads left. CAE's "(Evergreen)" ads (its text says "not an active job
  requisition") and TD's "Evergreen" recruitment event go by `skip_titles`.
  Real jobs with similar words stay ("Pipeline Technician", "join our team!", "Coordinator, Talent Pool").
- **Decided by the owner on 2026-12-31: "candidate pool" ads stay on the board** (Costco's 46 and the public employers' pools). Do not remove them. Before that it was open: (a) the same ads of public employers, about 57 (UHN 20, Seneca 7, Alberta 3, SaskTel 3 ...): the same option works there, but ask the owner and tell
  the Public chat. Public employers do hire from such pools. (b) Jobs with an ordinary title whose text says "This posting is for a future vacancy": at least 105 on this list, 71 of them at BGIS. They stay.

## Who does what (so nothing is done twice)
- **Already on the board, do not add again:** BMO, Walmart Canada, RBC, TD, CIBC, Scotiabank, National Bank, Desjardins, ATB,
  Canadian Tire, Rogers, Bell, TELUS, Air Canada, WestJet, CN, Purolator, Deloitte, Manulife, Sun Life, Canada Life, Intact,
  Enbridge, TC Energy, Cenovus, Suncor, Imperial, CNRL, Teck, Nutrien, PCL and others: look in `sources.json` first.
- **Chat 1's third list is this chat's since chat 1 closed (2026-12-23)**; on already or refused, see `sources.json` and `docs/HANDOFF.md` before trying one: Shell, Finning, Stantec, Ledcor, Tourmaline, ARC,
  Cameco, Federated Co-operatives, The Co-operators, Definity, Wawanesa, CGI, WSP, AtkinsRéalis, Bombardier, CAE,
  Maple Leaf Foods, Porter Airlines, Emera.
- **From chat 2's old list, given to chat 4 on 2026-12-22:** Costco, Sobeys, Lululemon, Shopify, KPMG, ATCO, CPKC, Home Hardware.
  Costco, Lululemon, ATCO, Sobeys and Shopify have entries in `sources.json` now; the rest stand in `candidates.json` still (see "Not read").
  **Loblaw and its banners (Shoppers Drug Mart, No Frills, Real Canadian Superstore)** came from chat 2 when it closed on 2026-12-23.
- **Chat 4's lists** are `discover/candidates_private.json` (188 employers) and `discover/candidates_private2.json` (140 more; both are
  read together with `candidates.json` by `scripts/find_sites.py`). Staffing agencies and brands of a parent company that is already read
  are left out. Non-profits go to chat 3. The third list (368 more) is in four parts, `candidates_private3a.json` to `3d`, so that four
  lookups can run at the same time (`only` = `list:private3a`, ...). The fourth (142 more) is in two parts, `private4a` and `private4b`; the fifth (147 more) in `private5a` and `private5b`;
  the sixth (311) in `6a` to `6c`, the seventh (112) in `7a` to `7c`, the eighth (350) in `8a` to `8d`.

## How chat 4 works
The same rules as everywhere: only the employer's own official job site, Canadian jobs only. Since 2026-12-24 robots.txt, a robot
check or a "forbidden" answer is no longer a no (top of this page).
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
  robots.txt allows, not the two systems' data addresses, which it does not; `cadient_jobs` (Costco); `sobeys_jobs` (Sobeys, Safeway, IGA,
  FreshCo, Foodland, Lawtons: the site's own search form, 100 jobs with their text per request, 10 seconds apart as robots.txt asks);
  `hm_jobs` (H&M: its own search with the Location box on Canada, full text in the answer); `paged_jobs` (GM: ordinary list pages of a
  worldwide employer; made for others too); `classet_jobs` (Paladin Security); `avature` with `places_on_page` (Siemens: the job page says where).
  `taleo_business` also reads pages without standard job data (Doane Grant Thornton).
- **Newer SuccessFactors sites** (search page drawn by a script) are read through their sitemap, which is often a feed with every job's full
  text: `"list": "sitemap", "canada_only": true` (Cascades, Kinross, Colgate). The feed's own country decides, no job page is opened.
  `sitemap_url` when several companies share one job site (Graham). `sitemap_pages` reads West Fraser (sitemap, plain job pages).
- **`eightfold`** (Eaton, Worley, Morgan Stanley...): the site's own search with its Location box on Canada; robots.txt allows it by name.
- **Long worldwide SuccessFactors sitemaps** (Wipro: 6,199 jobs, about 20 here): `"canadian_addresses": true` opens only the jobs whose address
  ends with a province, "CAN" or a Canadian postal code.
- **Dayforce employers that also hire abroad** (Klohn, Ensign): `"canada_only": true`; the job page names the country of each place.
- **A job open here and abroad** (`phenom`: Marsh, Baker Hughes) shows its places in Canada, not the first one, which was Chicago or Houston.
  For every other reader `places_here` (`pipeline/abroad.py`) does the same when the job list is worked out: "Bellevue, WA; Toronto, ON, Canada"
  is shown as "Toronto, ON, Canada". Places written with brackets stay as they are.
- **Greenhouse and Lever boards of worldwide employers:** many write "Chennai" or "Japan, Tokyo" without a country, which the board cannot
  recognise as abroad. `"canadian_places_only": true` keeps only jobs with a place that is Canadian by its own words.
  `"skip_locations"` is a pattern for an employer's own names of places abroad ("Cripple Creek & Victor", "Houston Office", "Brisbane, QLD"). Since 2026-12-23 it works for every reader and also for jobs saved before
  (`skipped_place` in `pipeline/normalize.py`): a job goes only when all its places fit the pattern. Set for Nike, SSR Mining, TC Energy, CIBC, TD, Boart Longyear, Enbridge, Telesat, Onni and Hatch: 59 ads left.
  Nike's site ignores the Canada filter: since 2026-12-23 it has a `facet_pattern` on `locations`; check after the next collections that its list is read afresh. NVIDIA (`locationHierarchy1`) and The Children's Place
  (`Location_Region_State_Province`) have one too.
- **Taleo employers that also hire abroad** (Bell Textron): `"canada_only": true` for `taleo_classic`.
- **Breezy and CATS One sites** (Black & McDonald, Bimbo): ordinary job links, tried with `schema_jobs`.
- **Employers with jobs around the world, Canadian ones only:** `job_pattern` on the job's address does it for `schema_jobs` (Lightspeed's
  "?office=Toronto", Accor's "...-banff-canada-jid-123", Hootsuite), `list_selector` for `own_pages` (D2L's `data-location`).
  Shopify names no towns, only "Remote - Americas".
- **Jobs abroad never reach the board (`pipeline/abroad.py`, every employer):** a job whose every place is clearly outside Canada is left
  out when the job list is worked out; the raw file keeps it. Unclear places ("London", "2 Locations", "Remote") stay. The run says how
  many ("note: 472 jobs outside Canada are not shown: td 228, nike 117, ..."). Reason: Nike's Workday site ignored its Country filter and
  120 jobs in Shanghai, Oregon and Germany were on the board for half an hour on 2026-12-22.
- **Workday's Country filter:** the id of Canada is the same everywhere, the filter's name is not. `workday.py` finds the name in the site's
  own answer, corrects it (and says so in the run, so that `applied_facets` can be corrected too), and refuses a list where the filter did
  nothing. **Switch a Workday employer on only after a trial that listed Canadian jobs, not after one that was refused (HTTP 429).**
- **Long lists:** McDonald's list is about 480 pages. `list.json` keeps what was read, and the next run goes on from that page.
- **SuccessFactors sites (`sf_rmk`)** build a job's address as town, title, postal code. The town is taken from it when the page shows no place
  (Coast Capital, Vancouver, Regina, Richmond Hill...): on 1,848 jobs that show both, 1,831 agreed and the rest were spelling.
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
- **No fit (tried 2026-12-22):** Compass Group (its job site answers 403), UPS (no secure connection), Gap (jobs.gapinc.com has no list page),
  Aramark (its list opens on Denver; not looked at further), Graham (a newer SuccessFactors page drawn by a script), Google (robots.txt
  allows only the first page: 20 of 42 jobs), Earls and Cactus Club (drawn by a script), Foot Locker and AMD (no answer),
  ServiceNow, Cognizant and Johnson & Johnson (their Canada filter does nothing), adidas (too slow), Autodesk, Spotify, Sysco, Chipotle and
  Raymond James (no jobs in Canada in the list; try again later).
- **Second list, refused (2026-12-22):** Pfizer, Savers, 3M, Tesla, Novartis, Kimberly-Clark, Challenger, Cadillac Fairview, Pratt & Whitney,
  General Dynamics, ArcelorMittal, SAS, Bath & Body Works, Kraft Heinz, IG Wealth, Algoma, Meridian.
- **Second list, no reader yet:** Infosys (brassring), Pandora and Wayfair (paradox), McKinsey, Capgemini, Bain, Wendy's, Decathlon,
  Stellantis, Enterprise.
- **iCIMS (*.icims.com) does not answer GitHub's computers at all** (the address is unknown there, 2026-12-22): Avison Young, Danone, Alamos Gold,
  FGF Brands, Trimac, CSL, Dillon, CAPREIT, Secure, Fountain Tire, Canon, Urban Outfitters.
- **Third list, UKG only (its robots.txt forbids the list):** Brandt, Wajax, High Liner, Menzies, Russel Metals, Conexus, Assiniboine, Alterna,
  Osler, Modern Niagara, GDI.
- **Third list, refused (HTTP 403 or 429, robots.txt, or no secure connection; 2026-12-22):** Stelco, Air Liquide, Goodyear, Safran, Mercer, Richardson,
  Pizza Pizza, Sporting Life, JD Sports, Specsavers, Ciena, Thinkific, Epic Games, Faire, Reddit, Pinterest, Canva, FreshBooks, League, Eastlink,
  Torstar, The Globe and Mail, Live Nation, BrokerLink, goeasy, PayPal, Fasken, McCarthy Tétrault, Minto, Killam, bp, TransUnion, S&P Global,
  C.H. Robinson, Canadian North, Manitoulin, Best Western, Baxter, AbbVie, Lilly, Avis Budget, Gateway Casinos, Imperial Tobacco, Rentokil, Veolia,
  Wesco, Grainger, EMCO, Univar, PowerCo, JPMorgan Chase.
- **Third list, address in the list was wrong or gone (HTTP 404), to look up again:** Evraz, Hyundai, Orano, Nissan, Toromont, John Deere, SMS Equipment,
  Hilti, CCL, Capital One, Blakes, Philips, VCA, Spin Master, Rothmans, Corteva, M&M Food Market (it led to another company's site).
- **Worldwide lists where a bare city is not enough:** Asana (its "Paris", "Warsaw" and "Sydney" are the cities abroad, and also towns in Canada). Such names alone no longer
  count as Canada for `canadian_places_only` (`SHARED` in `pipeline/abroad.py`).
- **Third list, no reader for the page (drawn by a script, or no sign of a hiring system):** Datadog, Lyft, Affirm, MongoDB, Elastic, Rockstar, Behaviour, Coveo, Descartes, DXC,
  Laurentian Bank, Syngenta, Cirque du Soleil. Equifax and Dropbox (Happydance) and Michelin list the world without naming the place in the address.
- **Fourth list, UKG only (its robots.txt forbids the list):** Groupe Robert, Park Lawn, Winpak, Schlegel Villages, Mazda, Nature's Path, Compass Minerals. **iCIMS:** Torys.
- **Fourth list, refused (HTTP 403 or 429, robots.txt, or no secure connection; 2026-12-22):** Birks, Rivian, Dentons, Velan, Burnbrae, AutoCanada, Mitel, TTEC, Golf Town, SoftMoc,
  Associated Engineering, New Gold, Saint-Gobain, Louis Dreyfus, Stikeman Elliott, Gildan, Athabasca Oil, Visions, Gartner, Flex-N-Gate, Lee Valley.
- **Fourth list, address wrong or gone (HTTP 404), to look up again:** Domino's, Kia, Peyto, BMW, Constellation Software, Franklin Templeton.
- **Fourth list, careers page without a known hiring system (sample pages: `discover/dump_private8.txt` to `dump_private10.txt`; Home Trust shows a robot check, so it is left alone):** Vanguard, Couche-Tard (Circle K), Lindt, The Keg, Flight Centre, Ipsos, EQ3,
  Baker Tilly, Baytex, Novelis, Pan American Silver, Memory Express, CIMA+, JELD-WEN, Dapper Labs, Subaru; not sampled yet: Home Trust, Trican, Dilawri, ecobee, Benjamin Moore,
  Wonderbrands, Birchcliff, Chapman's, Champion Iron, Zoom, Medline, HubSpot, Browns Shoes, White Spot, BBA, Norda Stelo, Sollio, Bee-Clean, Leclerc, La Vie en Rose, St-Hubert.
- **Two employers on one hiring site:** jobs.exxonmobil.com also lists Imperial's 22 jobs, so they were on the board twice for an hour (2026-12-22). A job address saved for two
  employers is now shown once (`once_each` in `pipeline/normalize.py`). Before adding an employer, check whether another entry already reads the same site.
- **Fifth list, refused (HTTP 403, 429 or 400, robots.txt, or no secure connection; 2026-12-22):** Altitude Sports, EPAM, Fortinet, Global Payments, Epiroc, Henkel, GUESS, Fujitsu, Louis Vuitton,
  Midas, Planet Fitness, Relic, Syneos Health, Shiseido, Triovest, Panasonic, Hermes, Amplifon, ZF. **UKG only:** Build-A-Bear, FYidoctors, STEP Energy. **iCIMS:** Booking.com, Cook Medical,
  CarePartners. **Other systems without a reader:** Clorox (myworkdaysite.com), Dialogue (rippling), Hot Topic (paradox), Forvia (Hella's Cornerstone site), Brose, Grundfos, Metso, Novo Nordisk, Swiss Re
  (older SuccessFactors), Kongsberg (easycruit), Societe Generale (Taleo, profile page only), Lifemark (older ADP). Bank of America's list found is for the United States.
- **Fifth list, careers page without a known hiring system, not sampled yet:** BNP Paribas, Barclays, Bridgestone, Bouclair, Burberry, Brother, Beiersdorf, Calfrac, Continental, Ferrero, Claire's,
  Deutsche Bank, Epson, Freedom Mobile (Quebecor's site), Garmin, Gameloft, FLSmidth, Ivanhoe Cambridge, ICICI, Humania, Jollibee, Jubilant HollisterStier, Mastermind Toys, Mitsubishi Electric,
  LG, Konica Minolta, Moose Knuckles, Nurse Next Door, OK Tire, MTY, Moxies, LVMH, Ralph Lauren, Randstad, SAIL, Red Lobster, Sandoz, Second Cup, Snap, Thoughtworks, Tiffany, TikTok, UBS,
  Wells Fargo, Voith, Yum, Square Enix. Canadian Western Bank is now part of National Bank.
- **Fifth list, no jobs in Canada or no list we can use (2026-12-22):** Edgewell, Pirelli, ISS, Stericycle, Smucker, Urban Barn (empty list). Globant's robots.txt forbids its search.
  Ribbon's Workday answers HTTP 422. CMA CGM's SuccessFactors page has another layout.
- **Workday answers "too many requests" (429) to GitHub's computers:** a trial that ends so says nothing about the employer; try again, three or four per run, one per server (wd1, wd3, wd5...).
  Sites without a "Canada" filter need one filter per town (`applied_facets`: Tempur Sealy); the trial prints the towns.
- **Places written country first** ("USA - New Jersey - Rahway", "US-OH-Lima", "London, GBR", "Las Vegas"): since 2026-12-22 `pipeline/abroad.py` knows them. Before, 269 jobs abroad were
  shown (Merck 240, Cenovus 15, CIBC and Nike 6 each).
- **Sixth list** (`discover/candidates_private6a.json` to `6c.json`, 311 names): resorts, media, car dealers and parts, mining suppliers, law and accounting firms, builders, investment and
  building-product companies nobody had looked up before. Run with Find job sites, `only` = `list:private6a`.
- **General applications** ("General application form", "talent community") are left out at JOEY, RioCan, Superior Propane, JLL, Sun Life, West Fraser, FCL, Deloitte and McElhanney
  (`skip_titles`). Named jobs marked "future opportunities" are left out on this list since 2026-12-23 (see "Good to know" at the top), TD's too.
- **Merck is off** (2026-12-23): its Workday site has no filter for Canada; the 283 jobs read were all abroad.
- **A better filter makes a list shorter:** when it falls to less than half, `listed_jobs.py` keeps the old jobs for safety (Boehringer: 39 jobs abroad stayed). Put `"list_changed"`
  with the day and time in the entry, then the number counted before is not compared.
- **Teamtailor sites** (Browns Shoes, Sollio): reader `teamtailor`; the whole list with its texts is one feed, `<careers site>/jobs.rss`.
- **Happydance sites** (GM, ecobee at Generac, Dropbox, Equifax): reader `paged_jobs`. Some write the job data's type as `application/ld&#x2B;json`; `schema_jobs.py` now knows it.
- **Sample pages read on 2026-12-23** (`discover/dump_private11.txt`): Brother (page out of order), Freedom Mobile (12 jobs on Quebecor's site, to be added), Leclerc (needs a reader:
  job data in the page's own marks), OK Tire (11 head-office and shop jobs on its blog), Nintendo (1 job in Canada, drawn by a script), BNP Paribas (a few jobs, no list page), LG, Moxies and Red Lobster (no jobs in the page).
- **Sixth list, looked up 2026-12-23:** 98 entries prepared (off until their trial). **UKG only:** All Weather Windows, Atlantic Packaging, Aird & Berlis, ADF Group, Big White, Cargojet, Germain Hotels,
  Hallmark, InnVest, Hopewell, Lerners, Mawer, Messer, Mosaic Forest, Pacific Western, Perkins&Will, Richter, RJC, Steele Auto, Thyssen Mining. **iCIMS:** Canada's Wonderland, Flatiron, MSCI, Power Corporation,
  Quanta, Snap-on, Publicis Sapient. **Other systems without a reader:** Great Wolf Lodge and Timken (paradox), B2Gold, E.S. Fox and IG Wealth (older SuccessFactors), Smurfit Westrock (Avature), Swagelok, HDR, Lockton, MCAP.
- **Trials of 2026-12-23:** 273 employers of the third to eighth list passed and are on (Olive Garden with 58 jobs, The Burger's Priest, The Landing Group, Bruce Power, Later, Mondou with 88 jobs, Celestica with 74, Weir, Workleap, Rosewood Hotel Georgia, Sandman Hotels with 111 jobs, IMP Group with 111, Hopper, Montana's, Parkland, Sony Imageworks, Renaud-Bray, Jim Pattison Auto, Princess Auto, SSENSE, MLSE, Barrick, CIBC Mellon, Denny's with 189 jobs, Woodbine, Fallsview Casino, Parq, Grouse Mountain, Sunshine Village, Air Inuit, PAL Airlines, Leclerc, Pomeroy Lodging, Fairstone, GIP, IPEX, Siemens Healthineers, EQ Bank, CGC, Stingray, Dropbox, Gilead, CrowdStrike, Haleon, Fresenius, Fiera Capital, Westland, 123Dentist, VetStrategy, Kruger Products, Multimatic, Laura, Chandos, Pfaff, Mary Brown's, Dumas, KF Aerospace, Equifax, dentalcorp, Sleeman, TMX, Raymond Chabot, Kenvue, Crombie...).
  Off, no jobs in Canada now: Major Drilling (11 jobs, all in the United States), MillerKnoll, La-Z-Boy, Steelcase, Haworth, Torex Gold, Tripadvisor, Westmont Hospitality, Global Furniture, La Presse (empty list). Würth: robots.txt says no. Workday servers wd3 and wd1 answered 429 to most trials, even for robots.txt: try those again, one or two per run. A trial now also says how many
  of all listed jobs are clearly abroad and which places the others have (`towns` in `scripts/find_sites.py`).
- **Ten more of the sixth list prepared from the links on their careers pages:** Würth and Crombie (HiringPlatform), TI Automotive (PrevueAPS), Technica (Breezy), Cascade Aerospace, Clark Builders, Smart & Biggar,
  CRH/Ash Grove and Latecoere (SuccessFactors), SSAB (Oracle). Sample pages for the others: `discover/dump_private12.txt` and `dump_private13.txt`.
- **Eighth list (`candidates_private8a.json` to `8d.json`, 350 names, 2026-12-23):** every well-known name of five sweeps (shops, food, hotels, energy, property, health care, factories, mining, technology, engineering,
  transport) that was on no list and in no source yet. Brands whose owner is already on the board were left out (Mark's = Canadian Tire, Old Navy = Gap...). 122 of them use a known hiring
  system; 93 passed their trial the same day, about 12 more are prepared (nearly all turned away by Workday so far), UKG and iCIMS stay out as before (robots.txt, no answer), and `discover/dump_private19.txt` to `dump_private23.txt` hold the pages of the others to look at.
- **Seventh list (`candidates_private7a.json` to `7c.json`, 112 names, 2026-12-23):** technology, airlines, resorts, restaurants, shops. At the same time 28 well-known names that an
  earlier lookup missed got better start pages in their own lists (Giant Tiger, Princess Auto, Arc'teryx, Barrick: it says it only advertises on jobs.barrick.com, Celestica, Labatt, Hyatt, IHG...).
- **Town names (`pipeline/locations.py`):** a large town that shares its name with a hamlet elsewhere is the large one when no province is given ("Burnaby (North Road)",
  "Sherbrooke", "Vaughan"); "60 Guildwood Parkway Scarborough", "CA-ON", "Toronto Canada" and "CAN - Winnipeg MB Gamble Pl" are read too: about 480 more jobs found by town.
- **Seventh list, first look-ups (2026-12-23):** 25 entries prepared, off until their trial: Peoples Jewellers/Mappins, Fallsview Casino, SLR, Alliance Ground, Woodbine, Intelcom, Renaud-Bray, Oliver & Bonacini,
  Ramboll, Northern Reflections, Deerhurst, Parq, PAL Airlines, PURE Casino, Air Inuit, Denny's, Grouse Mountain, Pickle Barrel, Marmot Basin, Sunshine Village, Calm Air, Pacific Coastal, Vale Base Metals, Celestica,
  Signature Aviation. **Refused our program (left alone):** Groupe BMR, Shangri-La, Choice Hotels, Canac, Healthy Planet, Challenger, Torstar, Summit Air. SIR Corp: iCIMS. Sample pages for the others: `discover/dump_private14.txt`.
- **TalentNest sites** (Pomeroy Lodging, Zanchin): reader `paged_jobs`, `https://<name>.talentnest.com/en?page={page}`, first page 0, rows `.posting`.
- **Njoyn inside the employer's own frame** (CIBC Mellon): the job is in `.side-nav-content .widget-container`; `njoyn.py` reads it.
- **One company, several hiring pages:** Northland Properties has a Dayforce page per brand (Denny's, Grouse Mountain, Sandman, Sutton Place, Cabot Revelstoke, its construction arm) and Recipe Unlimited too (Pickle Barrel,
  Montana's): each is its own entry. Harvey's and Swiss Chalet take applications through a form without a job list; Boulevard and Nikita (Northland) were left out as too small.
- **Second part of the seventh list prepared:** Hopper, Loopio, Solink, Absorb, Borrowell, Ratehub, Mogo, Plooto, Tulip, SSENSE, Digital Extremes, Sony Imageworks, DNEG, Jim Pattison Auto, Canada Guaranty, Parkland (now on Sunoco's page),
  IMP Group, Princess Auto, Triple O's, Michael Hill, Barrick (Oracle behind jobs.barrick.com), Mondelez, Rosewood. In lists we already read: WB Games (Warner Bros. Discovery), ILM (Disney), BioWare (EA). **UKG:** Haventree, Wellington-Altus,
  Sandvine, Matrox. Lush: its feed shows shops abroad and internal jobs only. Page list for the others: `discover/dump_private15.txt`.
- **Lists on several plain pages** (Mondou, on Groupe Legault's TalentSoft site): `own_pages` with `"more_pages": "...?page={page}..."`. **Avature with FolderDetail links** (Rosewood): `avature.py` reads them.
- **Place codes** (`places` in sources.json: Siemens Healthineers "MRL L", Kruger "Wayagamack, QC", Lactalis "405 TWM", IPEX, Blue Mountain) now also work inside a list of places ("MRL L; YQB NE"); the words are patterns.
- **St-Hubert:** reader `st_hubert` (its start page holds all jobs with their text as page data; 339 in French, 4 in English).
- **Nokia:** its Oracle list only says "Canada"; `camh_oracle` now takes the town of the Canadian office from the job page.
- **Workday sites without a Country box** (Signet/Peoples, Onterris, Creation Technologies, Plusgrade): `"facet_pattern": {"locations": "^Canada - "}` picks their places in Canada by name, afresh each time. **Newer Jobvite list** (LASIK MD): `"list_path": "/search"`.
- **Enterprise Mobility:** `schema_jobs` with one job list per language (`more_sitemaps`); its closing dates are made anew at every visit and not used (`"automatic_deadline_days": "always"`). **Skyline** keeps 845 job pages, most of them old, and does not say which are open: left out.
- **Jobs abroad:** `pipeline/abroad.py` now also knows "Fremont, CA" (towns that are only in California; "Montreal, CA" stays Canada) and "Bengaluru, IN-KA".
- **"Calgary Office", "Montreal HQ", "Langley Township"** now count for the town (`pipeline/locations.py`); "London Office" and "Field Office" do not.
- **Still open:** Mondelez (its Phenom address gives HTTP 404), 
  Triple O's (many job pages are only a form, without a description), Husky (job addresses change on every visit), Stellantis (its list of 368 jobs has none in Canada, 2026-12-23), IHG (101 pages for the whole world).
- **Behind a robot check, left alone:** Milestones, IRIS. **No reader:** 9 Story (Salesforce), Moosehead (Alongside), Kaizen, Kabam, Klei. **Midland Transport and Kent Building Supplies** hire through J.D. Irving, which is on the board.
- **Off after a trial:** Cabot Revelstoke and DNEG (empty now), Vale Base Metals (HTTP 403), Signature Aviation (no jobs in Canada), Northern Reflections (empty now), FIS (no filter for Canada, the whole world is listed), Viatris (no jobs in Canada now). Flight Centre and Michael Hill: after a few pages their sites answer without the job, also at a slow pace: left alone.
- **Still to look at:** KPMG (careers.kpmg.ca does not answer), Home Hardware (its list is drawn by a script); then the names in `candidates_private.json` without an entry
  (sample pages: `discover/dump_private.txt`).
