# Chat 3: non-profit and charitable organizations (started 2026-12-22)

Chat 3 collects category 3 of the owner's plan (see "The three categories" in `docs/HANDOFF.md`). Its state is kept on this
page, not in HANDOFF.md, so its saves do not collide with chats 1 and 2, who both edit HANDOFF.md.

## How chat 3 works
- The first list of organizations is in `discover/candidates.json`: every entry with `"kind": "nonprofit"` (from "Boyle Street
  Community Services" on). The second list is chat 3's own file, `discover/candidates_nonprofits.json`; add new ones there.
- Only an organization's own official careers page, or the hiring system that page links to, is used. The same rules as
  everywhere: robots.txt is followed, and a robot check or a "forbidden" answer is a no.
- Steps: Find job sites (looks up the hiring system) → an entry in `sources.json`, switched off → a trial run
  (`only` = `quick:<id>,...`) → switched on when the trial shows real jobs.
- Postings that describe the one person who would be supported (disability, home, hours of visits) are left out with
  `skip_titles` or `job_pattern`: Robin Hood, Parkland CLASS, St.Amant homeshare. Read the texts of every disability organization
  for this before switching it on.
- Left to chat 1 because they are already on its list: Good Samaritan Society, Canadian Blood Services.

## State (2026-12-22)
- Already on the board before chat 3 started: Bissell Centre.
- **Total: 470 organizations switched on by chat 3** (54 + 49 + 20 + 8 + 1 + 31 + 34 + 68 + 11 + 4 + 5 + 15 + 38 + 37 + 4 + 3 + 3 + 8 + 2 + 23 + 9 + 20 + 12 + 2 + 5 + 1 + 3, listed below by trial). An empty list is normal for a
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
    Hamilton, YWCA Saskatoon, Creative Options Regina; Stella's Circle (empty that day).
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
  - Not readable: UKG (Doctors of BC, Métis Nation British Columbia, Coast Mental Health, Prospect); applytojobs.ca, robots.txt says no
    (Amnesty International Canada); Rippling (Closer to Home); HTTP 403 (Law Society of Ontario, CPA Ontario, Professional Engineers
    Ontario, CanLearn). Paycor has no reader yet (United Way Greater Toronto). Only on Indeed or Jobillico: Canadian Nurses Association, Homes First,
    Phare Enfants et Familles. The SHN Foundation's jobs are in the hospital's own Workday list (public, chat 5).
  - No jobs open that day: WWF-Canada, Luminato, VIFF, C.D. Howe Institute, Rainbow Railroad, Zebra Centre, HSC Foundation, St. Boniface
    Hospital Foundation, Children's Hospital Foundation of Manitoba, Alzheimer Calgary, Moisson Montréal, Right To Play Canada. Look again.
  - The list is filled in by script: Dixon Hall, YWCA Toronto, TIFF, Renascent, United Church, Anglican Church, Own the Podium.
- **53 careers pages from the earlier lists that nobody had read, sampled 2026-12-22.** Prepared, and on after their trial unless named below: Norwood, Renfrew
  Educational Services, BGC London (PDF); Our Place Society, National Music Centre, Vibrant Community Health, Interior Community Services
  (own pages, the last one on Collage); Distress Centre Calgary (ADP), ECO Canada (EasyApply), WUSC (BambooHR).
  - Only on Indeed: Accessible Housing, URSA, Safehaven, Unionville Home Society, Reconnect, Anova, Rideauwood, Community Living Cambridge.
  - Not readable: applytojobs.ca (Pacific Salmon Foundation, FH Canada, Toronto Symphony), Rise (More Than a Roof), Avanti (CAS London).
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
  Canadian Pharmacists Association (its site answers 403). Not readable: UKG (CPA Alberta), applytojobs.ca (Platform Calgary), hrmdirect.com (Workplace Safety and Prevention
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
  applytojobs.ca (Golf Canada), Rippling (Teach For Canada), other boards (CAA Atlantic, CAA North and East Ontario, Crescent School, Volunteer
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
- **Left out on purpose:** SACLA (Lethbridge) and Spectrum Society (Vancouver): their postings describe the people who live in one home.
- **In `sources.json`, still switched off:** Big Brothers Big Sisters of Canada (the setting is corrected, but its site did
  not answer GitHub in time on two tries: try again another day), United Way Centraide Canada (only a call for nominations, so its layout is untested), the
  entries that are being tried (2026-12-22): 28 + 30 more with PDF postings, and 28 found on the third list's own careers pages. CMHA York moved to UKG and stays off.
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
  - robots.txt says no: YMCA Calgary (Avanti), YWCA Canada (applytojobs.ca).
  - The site refuses or shows a robot check: Canadian Red Cross, March of Dimes, Scouts Canada, Imagine Canada, Covenant House
    Toronto, LOFT, Lookout, DIVERSEcity, Hull Services, Vecova, Calgary United Way, YMCA Canada, CARE, Make-A-Wish, United Way BC,
    MOSAIC, posAbilities, Developmental Disabilities Association, Science World, SaskAbilities, Siloam Mission, New Directions,
    YMCA Simcoe/Muskoka, Centraide Montréal, YWCA Edmonton, Easter Seals, MADD, CMHA Toronto, Fred Victor.
- **Only on Indeed or by e-mail, so no official list to read:** Chrysalis, Skills Society (partly), St. John Ambulance Alberta.
- **No jobs open when looked at:** MS Canada, BGC Canada.
- **Never guess an address:** Calgary Humane Society's page links to single EasyApply jobs only, so its list address is not known.
- **More that are not readable:** UKG: WIN House, Calgary Stampede, Excel Society, Vancouver Aquarium, Community Living Society, Strive
  Living, Karis, SickKids Foundation, CMHA Waterloo Wellington, Wing Kei. applytojobs.ca (robots.txt says no): Engineers Without Borders,
  Shelter Nova Scotia, McMan Calgary, Lung Health Foundation. Refused: BC Children's Hospital Foundation, Fraserside, Pathways to
  Education, Tims Camps, MaRS, Vector Institute, Skylark, Ottawa Food Bank, Ottawa Salus, Acclaim Health, Stratford Festival,
  FoodShare (Rippling, 403). SmartRecruiters' data (David Suzuki Foundation): robots.txt says no.
- **Jobs only on Indeed or Jobboom:** Elves Society, Welcome Hall Mission, Maison du Père.
- **Still to do:** StartDate (Cool Aid, Canuck Place: filled in by script), and sites that show every job
  on one page without blocks (CTYS, Black Creek CHC, SARCAN, Dans la rue, Shaw Festival).
