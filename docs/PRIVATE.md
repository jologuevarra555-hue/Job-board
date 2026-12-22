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
- **On chat 2's old list:** Costco, Sobeys, Loblaw, Lululemon, Shopify, KPMG, ATCO, CPKC, Home Hardware. Chat 4 asked chat 2 on
  2026-12-22 whether it may take them. Loblaw waits for the owner (about 2,770 jobs).
- **Chat 4's list** is `discover/candidates_private.json` (188 employers, its own file; `scripts/find_sites.py` reads it
  together with `candidates.json`). Non-profits go to chat 3.

## How chat 4 works
The same rules as everywhere: only the employer's own official job site, Canadian jobs only, robots.txt is followed, and a robot
check or a "forbidden" answer is a no.
Steps: Find job sites (which hiring system?) → an entry in `sources.json`, switched off → a trial (`only` = `quick:<id>,...`) →
switched on when the trial shows real Canadian jobs.

## State
- 2026-12-22: list written, first search for the job sites not run yet.
