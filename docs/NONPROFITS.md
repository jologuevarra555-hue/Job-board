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
- **In `sources.json`, still switched off:** Old Brewery Mission (its English page lists nothing; try the French one).
- **Left out, not Canadian jobs:** Doctors Without Borders Canada (its list is mostly volunteer roles in Nairobi).
- **Robin Hood's "Support Home Contractor" jobs are left out on purpose** (`skip_titles`): their text describes the young adult
  with a disability the worker would live with (age, condition, habits). Its other jobs are read.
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
- **Still to do:** easyapply.co (Winnifred Stewart, YWCA Hamilton), plus.avanti.ca (Archway, Ottawa Mission; its robots.txt allows the
  job board), and organizations that list jobs on their own pages (Hope Mission, Shepherd's Care, PHS, YWCA BC, Community Living
  Toronto, Bent Arrow, Big Brothers Big Sisters of Canada, United Way Centraide Canada, St. John Ambulance).
