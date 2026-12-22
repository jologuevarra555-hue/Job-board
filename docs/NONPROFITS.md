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
- Left to chat 1 because they are already on its list: Good Samaritan Society, Canadian Blood Services.

## State (2026-12-22)
- Already on the board before chat 3 started: Bissell Centre.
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
- **In `sources.json`, still switched off:** Old Brewery Mission (its English page lists nothing; try the French one); Big Brothers Big
  Sisters of Canada (job text not found on its pages); United Way Centraide Canada (only a call for nominations, so its layout is
  untested); CMHA York (moved to UKG); SCOPE Society (read its respite posting for private details first); CSA Group and
  Renaissance (settings corrected, new trial needed); and the fourth group, added 2026-12-22, waiting for its trial.
- **Left out, not Canadian jobs:** Doctors Without Borders Canada (its list is mostly volunteer roles in Nairobi).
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
- **Still to do:** Avanti's newer board, plus.avanti.ca (Archway, Ottawa Mission; robots.txt allows the job board; the list carries the
  whole text); Pinpoint (Reena, `/en/jobs.rss` carries the whole text); StartDate (Cool Aid, Canuck Place); Breezy (St.Amant); HRWize
  (Breakfast Club, Oxfam-Québec); Rise People (Crohn's and Colitis, ALS); and postings that are PDF files (Eva's, YWCA Regina, ISANS,
  Kidney Foundation, Klinic, Foodgrains Bank).
