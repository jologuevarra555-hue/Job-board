"""Settings for an employer that is not collected yet, made from its own careers page, and a verdict after a trial.

scripts/look_up.py uses this inside the owner's own scraper to work through the employers the chats still have to add (the lists in
discover/). Three steps, none of which downloads anything here:

    systems(texts)            the hiring systems the careers page leads to, each as the settings its reader needs
    own_page_settings(...)    for a careers page without one: the settings of pdf_list, own_pages or one_page that find jobs on it
    verdict(...)              what a trial with those settings showed

Verdicts: "ready" (jobs in Canada with their text), "empty" (its hiring system works and has nothing open: its next job appears by
itself), "read" (a person must read the texts first), "old" (only old postings), "abroad", "failed", "nothing".
Page text is only compared with patterns. It never decides an address that is not on the employer's own site or its hiring system."""
import functools
import re
import unicodedata
from datetime import date
from html import unescape
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from .abroad import names_canada
from .locations import PROVINCES, resolve
from .trust import HIRING_SYSTEMS

LARGEST_PAGE = 1_500_000    # characters; a careers page of a small organization is far below this
MOST_BOARDS = 3             # a page that leads to more boards than this lists other organizations' jobs
CANADA_ON_WORKDAY = "a30a87ed25634629aa6c3958aa2b91ea"
NOT_A_BOARD = {"www", "app", "api", "help", "support", "resources", "documentation", "cdn", "assets", "images", "static", "blog", "info", "go",
               "developer", "developers", "scripts", "embed", "js", "marketing", "status", "partners", "learn", "careers-page", "track", "example"}

_S = r"([a-z0-9][a-z0-9-]{0,62})"        # a part of an address is never longer; without an end, a page of nothing but "a-a-a-" would keep us for hours


def _sub(pattern, make):
    """A system where the first part of the address is the employer's board."""
    def build(m):
        return None if m[1].lower() in NOT_A_BOARD or m[1].lower().startswith(("assets-", "images")) else make(m[1].lower())
    return re.compile(pattern, re.I), build


def _workday(m):
    host, site = m[1].lower(), m[3]
    if site.lower() in ("wday", "job", "login"):
        return None
    return {"adapter": "workday", "url": f"https://{host}/{site}", "host": host, "tenant": host.split(".")[0], "site": site}


def _workday_site(m):
    return {"adapter": "workday", "url": f"https://{m[1].lower()}/recruiting/{m[2]}/{m[3]}", "host": m[1].lower(), "tenant": m[2], "site": m[3]}


def _adp(cid, ccid):
    cid, ccid = cid.lower(), ccid or "19000101_000001"
    return {"adapter": "adp_wfn", "cid": cid, "ccId": ccid,
            "url": f"https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid={cid}&ccId={ccid}&type=MP&lang=en_CA"}


def _adp_link(m):
    asked = {k.lower(): v for k, v in parse_qsl(m[1])}
    cid = asked.get("cid", "")
    ccid = asked.get("ccid", "")
    return _adp(cid, ccid if re.fullmatch(r"\w+", ccid) else "") if re.fullmatch(r"[0-9a-f-]{36}", cid, re.I) else None


def _adp_tag(m):
    said = {k.lower(): v for k, v in re.findall(r"""\b(cid|ccid)\s*=\s*["']?([\w-]+)""", m[0], re.I)}
    return _adp(said["cid"], said.get("ccid", "")) if re.fullmatch(r"[0-9a-f-]{36}", said.get("cid", ""), re.I) else None


def _dayforce(m):
    portal = (m[2] or "").strip("/") or "CANDIDATEPORTAL"
    return {"adapter": "dayforce", "url": f"https://jobs.dayforcehcm.com/en-US/{m[1]}/{portal}/jobs", "lane": "dayforce"} \
        if m[1].lower() not in ("candidateportal", "jobs", "posting") else None


def _njoyn(m):
    asked = {k.lower(): v for k, v in parse_qsl(m[2])}
    clid = asked.get("clid", "")
    return {"adapter": "njoyn", "url": f"https://{m[1].lower()}/cl4/xweb/xweb.asp?page=joblisting&CLID={clid}&lang=1"} if clid.isdigit() else None


def _tbe(m):
    asked = {k.lower(): v for k, v in parse_qsl(m[2])}
    org, cws = asked.get("org", ""), asked.get("cws", "")
    if not re.fullmatch(r"\w+", org) or not cws.isdigit():
        return None
    return {"adapter": "taleo_business", "url": f"https://{m[1].lower()}/ats/careers/v2/searchResults?org={org}&cws={cws}", "org": org, "cws": cws,
            "lane": "taleo_business"}


def _oracle(m):
    return {"adapter": "camh_oracle", "url": f"https://{m[1].lower()}/hcmUI/CandidateExperience/en/sites/{m[2]}/jobs", "host": m[1].lower(),
            "site_number": m[2], "site_name": m[2]}


def _board(platform, url):
    return lambda name: {"adapter": "job_board_api", "platform": platform, "board": name, "url": url.format(name)}


def _named(pattern, make):
    """A system where the board stands in the path."""
    def build(m):
        return None if m[1].lower() in NOT_A_BOARD | {"jobs", "j", "company", "companies", "job", "v1", "v0", "embed"} else make(m[1])
    return re.compile(pattern, re.I), build


_LOC = r"(?:[a-z]{2}-[a-z]{2}/)?"
SYSTEMS = [
    (re.compile(rf"https?://([a-z0-9-]+\.(wd\d+)\.myworkdayjobs\.com)/{_LOC}([\w-]+)", re.I), _workday),
    (re.compile(rf"https?://(wd\d+\.myworkdaysite\.com)/{_LOC}recruiting/([\w-]+)/([\w-]+)", re.I), _workday_site),
    (re.compile(r"https?://workforcenow\.adp\.com/[^\s\"'<>?]*\?([^\s\"'<>\\)]+)", re.I), _adp_link),
    (re.compile(r"<recruitment-current-openings\b[^>]*", re.I), _adp_tag),
    (re.compile(r"https?://jobs\.dayforcehcm\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?([\w-]+)(/[\w-]+)?", re.I), _dayforce),
    (re.compile(r"https?://[a-z0-9]+\.dayforcehcm\.com/CandidatePortal/(?:[a-z]{2}-[a-z]{2}/)?([\w-]+)(?:/Site(/[\w-]+))?", re.I), _dayforce),
    _sub(rf"\b{_S}\.bamboohr\.com\b", lambda b: {"adapter": "bamboohr", "url": f"https://{b}.bamboohr.com/careers"}),
    (re.compile(r"https?://([a-z0-9.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/[a-z-]+/sites/([\w-]+)", re.I), _oracle),
    _sub(rf"\b{_S}\.applytojob\.com\b", lambda b: {"adapter": "beaumont_jazzhr", "url": f"https://{b}.applytojob.com/apply"}),
    _sub(rf"app\.jazz\.co/widgets/basic/create/{_S}", lambda b: {"adapter": "beaumont_jazzhr", "url": f"https://{b}.applytojob.com/apply"}),
    _sub(rf"https?://{_S}\.easyapply\.co\b", lambda b: {"adapter": "easyapply", "url": f"https://{b}.easyapply.co/"}),
    (re.compile(r"https?://([a-z0-9-]+\.njoyn\.com)/[^\s\"'<>?]*\?([^\s\"'<>\\)]+)", re.I), _njoyn),
    _named(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)", lambda b: {"adapter": "smartrecruiters", "board": b,
                                                                                   "url": f"https://careers.smartrecruiters.com/{b}"}),
    _named(r"https?://jobs\.ashbyhq\.com/([\w.%-]+)", lambda b: {"adapter": "ashby_pages", "board": unquote(b), "url": f"https://jobs.ashbyhq.com/{b}"}),
    _named(r"https?://(?:job-)?boards\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([\w-]+)", _board("greenhouse", "https://boards.greenhouse.io/{}")),
    _named(r"boards-api\.greenhouse\.io/v1/boards/([\w-]+)", _board("greenhouse", "https://boards.greenhouse.io/{}")),
    _named(r"https?://jobs\.lever\.co/([\w.-]+)", _board("lever", "https://jobs.lever.co/{}")),
    _named(r"api\.lever\.co/v0/postings/([\w.-]+)", _board("lever", "https://jobs.lever.co/{}")),
    _named(r"https?://apply\.workable\.com/(?!api/)([\w-]+)", _board("workable", "https://apply.workable.com/{}/")),
    _named(r"https?://jobs\.gem\.com/([\w-]+)", _board("gem", "https://jobs.gem.com/{}")),
    _sub(rf"https?://{_S}\.hirehive\.com\b", _board("hirehive", "https://{}.hirehive.com/")),
    _sub(rf"<hirehive-job-listing\b[^>]*subdomain=[\"']{_S}", _board("hirehive", "https://{}.hirehive.com/")),
    _sub(rf"https?://{_S}\.breezy\.hr\b", lambda b: {"adapter": "schema_jobs", "url": f"https://{b}.breezy.hr/", "job_path": "/p/"}),
    _sub(rf"https?://{_S}\.recruitee\.com\b", lambda b: {"adapter": "schema_jobs", "url": f"https://{b}.recruitee.com/", "job_path": "/o/"}),
    _sub(rf"https?://{_S}\.applytojobs\.ca\b", lambda b: {"adapter": "schema_jobs", "url": f"https://{b}.applytojobs.ca/", "job_path": "/",
                                                         "job_pattern": r"/\d{4,}$"}),
    (re.compile(r"https?://([a-z0-9-]+\.(?:prevueaps\.(?:ca|com)|applicantpro\.com))\b", re.I), lambda m: None if m[1].startswith("www.") else
     {"adapter": "prevueaps", "url": f"https://{m[1].lower()}/jobs/"}),
    _sub(rf"https?://{_S}\.scouterecruit\.net\b", lambda b: {"adapter": "scout_talent", "url": f"https://{b}.scouterecruit.net/"}),
    (re.compile(r"https?://([a-z0-9-]+\.hiringplatform\.(?:ca|com))/list/([\w-]+)", re.I), lambda m:
     {"adapter": "hiring_platform", "url": f"https://{m[1].lower()}/list/{m[2]}"}),
    _sub(rf"https?://{_S}\.teamtailor\.com\b", lambda b: {"adapter": "teamtailor", "url": f"https://{b}.teamtailor.com/jobs"}),
    (re.compile(r"https?://plus\.avanti\.ca/job-board/([0-9a-f-]{36})", re.I), lambda m: {"adapter": "avanti_plus",
                                                                                         "url": f"https://plus.avanti.ca/job-board/{m[1].lower()}"}),
    _sub(rf"https?://{_S}\.myavanti\.ca\b", lambda b: {"adapter": "myavanti", "url": f"https://{b}.myavanti.ca/careers"}),
    _sub(rf"https?://{_S}\.pinpointhq\.com\b", lambda b: {"adapter": "pinpoint", "url": f"https://{b}.pinpointhq.com/", "feed":
                                                         f"https://{b}.pinpointhq.com/jobs.rss"}),
    _named(rf"https?://ats\.rippling\.com/{_LOC}([\w-]+)/jobs", lambda b: {"adapter": "rippling", "url": f"https://ats.rippling.com/{b}/jobs",
                                                                         "crawl_delay": 3}),
    _sub(rf"https?://{_S}\.careers\.hibob\.com\b", lambda b: {"adapter": "hibob", "url": f"https://{b}.careers.hibob.com/jobs"}),
    (re.compile(r"https?://([a-z0-9-]+\.zohorecruit\.(?:ca|com))/jobs/([\w-]+)", re.I), lambda m: {"adapter": "zoho_recruit",
                                                                                                 "url": f"https://{m[1].lower()}/jobs/{m[2]}"}),
    _sub(rf"https?://{_S}\.talentnest\.com\b", lambda b: {
        "adapter": "paged_jobs", "url": f"https://{b}.talentnest.com/en", "list_url": f"https://{b}.talentnest.com/en?page={{page}}", "first_list_page": 0,
        "row_selector": ".posting", "place_selector": ".loc-container .location", "job_id_pattern": r"/posting/(\d+)"}),
    *[(re.compile(p, re.I), lambda m: None if m[1].lower() in ("v1", "jobs", "positions", "company") else {
        "adapter": "own_pages", "url": f"https://secure.collage.co/jobs/{m[1].lower()}", "job_path": rf"^/jobs/{re.escape(m[1].lower())}/\d+/?$",
        "text_selector": ".ATS-position-header, .ATS-position-description"})
      for p in (r"collageEmbed\(\s*[\"']([a-z0-9_-]+)", r"(?:secure|api)\.collage\.co/(?:v1/positions|jobs)/([a-z0-9_-]+)")],
    (re.compile(r"https?://(recruiting\d*\.ultipro\.(?:com|ca))/(\w+)/JobBoard/([0-9a-f-]{36})", re.I), lambda m: {
        "adapter": "ukg_jobs", "url": f"https://{m[1].lower()}/{m[2]}/JobBoard/{m[3].lower()}"}),
    (re.compile(r"https?://([a-z0-9]+\.tbe\.taleo\.net/[a-z0-9]+)/ats/careers/[^\s\"'<>?]*\?([^\s\"'<>\\)]+)", re.I), _tbe),
    (re.compile(r"https?://((?![a-z0-9]+\.tbe\.)[a-z0-9-]+\.taleo\.net)/careersection/([\w-]+)/", re.I), lambda m: {
        "adapter": "taleo_classic", "url": f"https://{m[1].lower()}/careersection/{m[2]}/jobsearch.ftl?lang=en", "host": m[1].lower(), "section": m[2]}),
    _named(r"https?://jobs\.jobvite\.com/(?:careers/)?([\w-]+)", lambda b: {"adapter": "jobvite", "url": f"https://jobs.jobvite.com/{b}/jobs"}),
    (re.compile(r"https?://([a-z0-9-]+)\.csod\.com/ux/ats/careersite/(\d+)/", re.I), lambda m: {
        "adapter": "cornerstone", "url": f"https://{m[1].lower()}.csod.com/ux/ats/careersite/{m[2]}/home?c={m[1].lower()}"}),
    (re.compile(r"https?://([a-z0-9-]+\.peopleadmin\.(?:ca|com))\b", re.I), lambda m: None if m[1].startswith("www.") else {
        "adapter": "peopleadmin", "url": f"https://{m[1].lower()}/postings/search"}),
    _sub(rf"https?://{_S}\.startdate\.ca\b", lambda b: {"adapter": "startdate", "url": f"https://{b}.startdate.ca/"}),
    _named(r"https?://atlas\.workland\.com/careers/([\w-]+)", lambda b: {"adapter": "workland", "url": f"https://atlas.workland.com/careers/{b}"}),
    (re.compile(r"https?://([a-z0-9-]+\.catsone\.com)/careers/(\d+)[\w-]*", re.I), lambda m: {
        "adapter": "own_pages", "url": f"https://{m[1].lower()}/careers/{m[2]}", "job_path": rf"^/careers/{m[2]}[^/]*/jobs/\d+"}),
    # iCIMS: from its usual pages, never seen here (its addresses answer no cloud computer); the trial on the owner's computer proves them
    _sub(rf"https?://{_S}\.icims\.com\b", lambda b: None if b.startswith(("cdn", "login", "media")) else {
        "adapter": "paged_jobs", "url": f"https://{b}.icims.com/jobs/search?ss=1", "first_list_page": 0,
        "list_url": f"https://{b}.icims.com/jobs/search?pr={{page}}&in_iframe=1", "row_selector": ".iCIMS_JobsTable .row, .iCIMS_JobCardItem",
        "place_selector": ".header.left span:not(.sr-only):not(.field-label)", "job_id_pattern": r"/jobs/(\d+)/"}),
    (re.compile(r"https?://(career\d*\.(?:successfactors|sapsf)\.(?:com|eu))/[^\s\"'<>]*?[?&]company=([\w-]{2,40})", re.I), lambda m: {
        "adapter": "sf_xml", "url": f"https://{m[1].lower()}/career?company={m[2]}"}),
    (re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)/(en|fr|[a-z]{2}_[A-Z]{2})/annonces\b"), lambda m: {
        "adapter": "digital_recruiters", "url": f"https://{m[1]}/{m[2]}/annonces", "locale": {"en": "en_GB", "fr": "fr_FR"}.get(m[2], m[2])}),
    _sub(rf"https?://{_S}\.talentpoolbuilder\.com\b", lambda b: {"adapter": "talentpool", "url": f"https://{b}.talentpoolbuilder.com/"}),
]
# systems that several countries share: what asks for the jobs in Canada, tried when the first look shows jobs abroad
CANADA_ONLY = {"dayforce": {"canada_only": True}, "taleo_classic": {"canada_only": True}, "sf_rmk": {"canada_only": True},
               "camh_oracle": {"country": "CA"}, "job_board_api": {"canada_only": True, "canadian_places_only": True},
               "workday": {"applied_facets": {"locationCountry": [CANADA_ON_WORKDAY]}}}


def _host(url) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def on_site(url, domain) -> bool:
    host = _host(url)
    return bool(domain) and (host == domain or host.endswith("." + domain))


def systems(texts) -> list:
    """The settings of every hiring system named in these addresses and pages, the first named first. [] when a system is named with so many
    boards that the page must be a list of other organizations' jobs."""
    found, boards = {}, {}
    for text in texts:
        text = unescape((text or "").replace("\\/", "/").replace("\\u002F", "/"))
        named = []
        for pattern, build in SYSTEMS:
            for m in pattern.finditer(text):
                if entry := build(m):
                    named.append((m.start(), entry))
        for _, entry in sorted(named, key=lambda n: n[0]):
            key = re.sub(r"\W", "", entry["url"].lower())
            found.setdefault(key, entry)
            boards.setdefault(entry["adapter"], set()).add(key)
    crowded = {a for a, keys in boards.items() if len(keys) > MOST_BOARDS}
    return [e for e in found.values() if e["adapter"] not in crowded]


def page_systems(html, url) -> list:
    """The systems that show only in the page itself, because the job site stands under the employer's own name."""
    html, top, out = html.replace("\\/", "/"), f"https://{_host(url)}", []
    if re.search(r"rmkcdn\.successfactors\.com", html):
        out += [{"adapter": "sf_rmk", "url": top}, {"adapter": "sf_rmk", "url": top, "list": "sitemap"}]
    if re.search(r"(?:assets|images)[a-z0-9.-]{0,100}\.teamtailor-cdn\.com", html) and re.search(r"/jobs\b", html):
        out.append({"adapter": "teamtailor", "url": f"{top}/jobs"})
    if re.search(r"/plugins/wp-job-manager", html):
        out.append({"adapter": "wp_job_feed", "url": url})
    if re.search(r'"@type"\s*:\s*"JobPosting"', html):
        from .sources.schema_jobs import guess_job_path
        links = [urljoin(url, unescape(h)) for h in re.findall(r"""<a\b[^>]*?href\s*=\s*["']([^"'#]{1,20000})["']""", html, re.I)]
        if path := guess_job_path([u for u in links if _host(u) == _host(url)]):
            out.append({"adapter": "schema_jobs", "url": url, "job_path": path})
    return out if url.startswith("https://") else []


# --------------------------------------------------------------- a careers page of the employer's own
JOB_WORDS = re.compile(
    r"\b(?:manager|director|coordinat(?:or|rice)|coordonnat(?:eur|rice)|assistant|associate|officer|worker|counsell?or|therapist|nurse|rn|rpn|lpn|psw|educat(?:or|rice)|"
    r"teacher|instructor|specialist|supervisor|superviseure?|technician|technicien(?:ne)?|technologist|administrat(?:or|rice|eur)|clerk|cook|chef|cuisini[eè]re?|cleaner|"
    r"custodian|janitor|driver|chauffeure?|labou?rer|operator|op[eé]rat(?:eur|rice)|mechanic|electrician|plumber|carpenter|analyst|analyste|accountant|comptable|"
    r"bookkeeper|engineer|ing[eé]nieure?|developer|designer|planner|advisor|adviser|conseill(?:er|[eè]re)|consultant|representative|repr[eé]sentante?|receptionist|"
    r"r[eé]ceptionniste|secretary|secr[eé]taire|intern|internship|stagiaire|student|lead|leader|head|chief|president|vice[- ]president|executive|principal|dean|professor|"
    r"professeure?|enseignante?|lecturer|librarian|curator|archivist|researcher|scientist|biologist|physician|doctor|m[eé]decin|psychologist|psychologue|psychotherapist|"
    r"dietitian|pharmacist|physiotherapist|midwife|dentist|hygienist|paramedic|firefighter|inspector|guard|attendant|aide|helper|host|server|bartender|barista|baker|"
    r"cashier|stocker|picker|packer|warehouse|merchandiser|buyer|estimator|foreperson|foreman|superintendent|installer|welder|fabricator|machinist|painter|gardener|"
    r"landscaper|farmer|arborist|caregiver|caretaker|concierge|housekeep(?:er|ing)|lifeguard|coach|monit(?:eur|rice|or)|animat(?:eur|rice)|facilitator|navigator|"
    r"organi[sz]er|outreach|fundrais(?:er|ing)|producer|editor|writer|photographer|musician|artist|programmer|architect|surveyor|controller|treasurer|auditor|lawyer|"
    r"paralegal|solicitor|counsel|intervenante?|pr[eé]pos[eé]e?|adjointe?|agente?|commise?|responsable|charg[eé]e?s? d|directeur|directrice|gestionnaire|infirmi(?:er|[eè]re)|"
    r"travaill(?:eur|euse)|[eé]ducat(?:eur|rice)|pastor|minister|chaplain|priest|ece|dece|tradesperson|apprentice|trainer|tutor|interpreter|translator|"
    r"registrar|bursar|steward|captain|pilot|relief|practitioner|staff|crew|team member|faculty|professional|handler|postdoctoral|fellow|"
    r"m[eé]canicien(?:ne)?|contrema[iî]tre|journali(?:er|[eè]re)|gardien(?:ne)?|accompagnat(?:eur|rice)|surveillante?|conduct(?:eur|rice)|ouvri(?:er|[eè]re)|planificat(?:eur|rice)|"
    r"contr[oô]leur|signaleu(?:r|se)|r[eé]dact(?:eur|rice)|[eé]lectricien(?:ne)?|soudeu(?:r|se)|gestion|stage|ergoth[eé]rapeute|orthophoniste|nutritionniste|caseworker|case management|guide|groomer|assembler|assembleu(?:r|se)|winder|responder|advocate|scheduler|pourer|millwright|maker|estimat(?:eur|rice)|constable|(?:pipe|steam) ?fitter|"
    r"frigoriste|monteu(?:r|se)|peintre|di[eé]t[eé]tiste|technologue|plombi(?:er|[eè]re)|hydraulicien(?:ne)?|machiniste|sauveteu(?:r|se)|geologist|chemist|hydrogeologist|geographer|statistician|economist|epidemiologist|actuary|bosun|deckhand|(?:1st|first|2nd|second|chief) mate|esthetician|hairstylist|chiropodist|audiologist|sonographer|echosonographer|medic|m[eé]diat(?:eur|rice)|charpenti(?:er|[eè]re)|caissi(?:er|[eè]re)|vendeu(?:r|se)|serveu(?:r|se)|bouch(?:er|[eè]re)|cost estimator|roofer|glazier|drywaller|butcher|calorifugeu(?:r|se)|commissionnaire|graduate|positions?|partner)s?\b", re.I)
NOT_JOBS = re.compile(
    r"\bvolunteers?\b|\bb[eé]n[eé]vol|\bboard (?:of|member|director|governor)|\bconseil d.administration|\bapplication (?:form|process)|\bdonat(?:e|ion)s?\b|\bnewsletter|"
    r"\bprivacy policy|\btestimonials?|\bspontan[eé]e|\bjob (?:search|seekers?)|\bemployment (?:services|supports?|programs?)$|"
    r"^\W*(?:our|your|hear|discover|explore|current|open|available|apply|about|meet|why|how|what|who|when|where|key|join|welcome|contact|become|message from|benefits|news|read|learn|see|view|click|qualifications|"
    r"responsibilities|requirements|duties|skills|notre|nos|pourquoi|comment|avantages|exigences)\b", re.I)
# headings that hold a job's word but are no job: "Head's Message", "Debra C., Vice President", "Pay Transparency", "Let's engineer the future."
SLOGAN = re.compile(r"^\W*(?:as an? |no |let.s|we |work (?:for|at|with|in)\b|faculty$|staff$|students?$|professionals?$|leaders?(?:hip)?$|head.s\b|student life|empower)|"
                    r"\b(?:head|local|corporate) office\b|\btransparency\b|\bslavery\b|\bhuman rights\b|\bhiring process|\bjobs? available|\b(?:driver|job) requirements|"
                    r"\bresponsibilities (?:include|may)|\bjob description may|\bfaq\b|\bpartners?hips? with\b|\bjobs in canada\b|\bopportunit(?:y|ies)!|\b(?:culture|benefits)$|"
                    r"[!?]$|[^.\s]{4,}\.$", re.I)
SURNAME = re.compile(r"^\W*[A-ZÉ][a-zé'’-]+ [A-Z]\.")
INCLUSIVE = re.compile(r"[(.·•-]{1,2}(?:ne|e|re|[eè]re|trice|rice|se|euse|ve|ive|le|te|s|es|ère|eure|iere|ière)\b[).·]*(?:s\b)?", re.I)      # "Mécanicien(ne)", "conducteur.trice"
UNPAID = re.compile(r"\bvolunteer|\bb[ée]n[ée]vol|\bboard (?:of directors|member|director)|\bpracticum|\bunpaid\b|\bfoster (?:parent|famil|care ?giver)|\bhost famil", re.I)
GONE = re.compile(r"\b(?:position|poste|job)s? (?:has been |is |now )*(?:filled|closed|combl[ée])|\b(?:applications?|posting|competition) (?:is |now |are )*closed|[-–—(*] ?(?:filled|closed|combl[ée])\b", re.I)
LEAVE_OUT = [(UNPAID, r"volunteer|b[ée]n[ée]vol|board (?:of directors|member|director)|practicum|unpaid|foster (?:parent|famil|care ?giver)|host famil"),
             (GONE, r"(?:position|poste|job)s? (?:has been |is |now )*(?:filled|closed|combl[ée])|(?:applications?|posting|competition) (?:is |now |are )*closed|"
                    r"[-–—(*] ?(?:filled|closed|combl[ée])\b")]
# what stands around the job's name on many pages
BEFORE = re.compile(r"[+*•»>▼►-]\s*|(?:job|career|employment|position) (?:posting|opportunity|opening|title)s?(?: for| [-–—:]|:)\s*|read more and apply for\s*|(?:now )?hiring\s*[:–—-]\s*", re.I)
BEFORE_SETTING = r"[+*•»>▼►-]\s*|(?:job|career|employment|position) (?:posting|opportunity|opening|title)s?(?: for| [-–—:]|:)\s*|read more and apply for\s*|(?:now )?hiring\s*[:–—-]\s*"
AFTER = re.compile(r"\s*(?:[-–—|]\s*(?:learn|read) more|\[?pdf\]?|\(?pdf\)?|(?:learn|read) more)\s*$", re.I)
AFTER_SETTING = r"\s*(?:[-–—|]\s*(?:learn|read) more|\[?pdf\]?|(?:learn|read) more)\s*"
JOB_ADDRESS = re.compile(r"job|career|position|posting|vacanc|employment|opportunit|emploi|carri[eè]re|poste|recrut|offre|hiring|work-with|join", re.I)
# folders of a site that hold people, news or help for others, however much their pages sound like jobs ("/about/leadership/executive-director")
OTHER_FOLDER = re.compile(r"/(?:leadership|our-?team|team|staff|people|board|governance|directory|contact|news|blog|events?|programs?|programmes?|services?|resources|stories|"
                          r"get-involved|how-to-help|artists?|equipe|nouvelles|evenements?|author|category|tag|publications?|courses?|training|volunteer\w*)(?:/|$)", re.I)
BLOCKS = (".accordion-item", ".et_pb_toggle", ".e-n-accordion-item", ".elementor-accordion-item", ".elementor-toggle-item", ".toggle", ".fusion-panel",
          "li.accordion-item", ".panel", "details", ".job-listing", ".job-posting", ".job", ".career", ".position", "article")
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p > strong:only-child", ".elementor-tab-title", "summary", ".accordion-item__title", ".entry-content > h2.wp-block-heading")


def like_a_job(title) -> bool:
    title = INCLUSIVE.sub("", " ".join((title or "").split()))
    return 3 <= len(title) <= 120 and bool(JOB_WORDS.search(title)) and not NOT_JOBS.search(title) and not SLOGAN.search(title) and not SURNAME.search(title)


def doubts(url, own_page, rows) -> set:
    """Why a person should look first. rows: [(title, place)] of what the settings take for jobs in Canada."""
    flags = {"title: " + " ".join(t.split())[:80] for t, _ in rows if own_page and not like_a_job(t)}
    at = urlsplit(url)
    if own_page and not JOB_ADDRESS.search(f"{at.hostname} {at.path}"):
        flags.add("address: not a page about work")
    placed = [p for _, p in rows if (p or "").strip()]
    if placed and 2 * sum(names_canada(p) for p in placed) < len(placed):
        flags.add("places: most are not known in Canada")
    return flags


def _score(titles, share) -> int:
    """How many of the titles are a job's, or 0 when too many are not: then the settings take other things for jobs too."""
    titles = list(dict.fromkeys(t for t in titles if t))
    good = sum(map(like_a_job, titles))
    return good if titles and good >= share * len(titles) and len(titles) <= 150 else 0


def _groups(html, url, domain) -> list:
    """Patterns for the addresses of the pages this one links to, by the folder they are in; those in a folder about work only."""
    soup, out = BeautifulSoup(html, "html.parser"), {}
    here = urlsplit(url).path.rstrip("/")
    for x in soup.find_all(["nav", "header", "footer"]):
        x.decompose()
    for a in soup.find_all("a", href=True):
        try:
            to = urlsplit(urljoin(url, a["href"].strip()))
        except ValueError:
            continue
        path = to.path.rstrip("/")
        if to.scheme not in ("http", "https") or _host(to.geturl()) != _host(url) or path == here or to.query or re.search(r"\.\w{2,4}$", path):
            continue
        folder, _, last = path.rpartition("/")
        if OTHER_FOLDER.search(folder) and not re.search(r"job|career|emploi|carri[eè]re|vacanc|posting|poste", folder, re.I):
            continue
        words = " ".join(a.get_text(" ").split())
        if last and folder and (like_a_job(words) or JOB_ADDRESS.search(folder) and like_a_job(unquote(last).replace("-", " "))):
            out[folder] = out.get(folder, 0) + 1
    return [rf"^{re.escape(f)}/[^/]+/?$".replace(r"\-", "-") for f in sorted(out, key=lambda f: -out[f])[:3]]


def own_page_settings(html, url, domain) -> list:
    """The settings that find jobs on this page, the best first. [] when none does."""
    from .sources import one_page, own_pages, pdf_list
    if not on_site(url, domain) or not url.startswith("https://") or len(html) > LARGEST_PAGE or html[:200].lstrip("\ufeff \r\n").startswith("<?xml"):
        return []
    if like_a_job(unquote(urlsplit(url).path.rstrip("/").rpartition("/")[2]).replace("-", " ")):
        return []                                  # one posting, not the page that lists them: gone when the job is filled
    soup = BeautifulSoup(html, "html.parser")
    for x in soup.find_all(["script", "style", "nav"]):
        x.decompose()

    def shows_jobs(selector) -> bool:
        """Whether these parts of the page begin with a job's name. Most settings are ruled out here, before a reader has to try them."""
        return any(like_a_job(BEFORE.sub("", " ".join(x.get_text(" ").split())[:200], count=1)[:120]) for x in soup.select(selector)[:150])
    tries = [(3, {"adapter": "own_pages", "job_path": p}) for p in _groups(html, url, domain)]
    tries.append((2, {"adapter": "pdf_list"}))
    tries += [(1, {"adapter": "pdf_list", "title_selector": s}) for s in ("strong", "p > b", "button") if shows_jobs(s)]
    if not soup.select_one('a[href*=".pdf"], a[href*=".doc"], a[href*="wpdmdl="], a[href*="download"], a[href*=".PDF"]'):
        tries = [x for x in tries if x[1]["adapter"] != "pdf_list"]
    tries += [(1, {"adapter": "one_page", "job_selector": s}) for s in BLOCKS if shows_jobs(s)]
    tries += [(0, {"adapter": "one_page", "heading_selector": s}) for s in HEADINGS if shows_jobs(s)]
    readers = {"own_pages": own_pages.parse_listing, "pdf_list": pdf_list.parse_listing, "one_page": one_page.parse_page}
    found, seen = [], set()
    for rank, settings in tries:
        entry = {"id": "trial", "company": "", "url": url, "official_domain": domain, **settings}
        try:
            titles = [r.get("title") for r in readers[settings["adapter"]](html, url, entry)]
        except Exception:                          # noqa: BLE001 - settings that do not fit this page: the next ones
            continue
        titles = [t for t in titles if t]
        paid = [t for t in titles if not any(p.search(t) for p, _ in LEAVE_OUT)]
        good = _score(paid, 0.7 if settings["adapter"] == "one_page" else 0.5)
        if not good or (settings["adapter"], tuple(sorted(paid))) in seen:
            continue
        seen.add((settings["adapter"], tuple(sorted(paid))))
        if len(paid) < len(titles):
            entry["skip_titles"] = "|".join(said for p, said in LEAVE_OUT if any(map(p.search, titles)))
        if any(map(BEFORE.match, paid)):
            entry["title_prefix"] = BEFORE_SETTING
        if settings["adapter"] != "own_pages" and any(map(AFTER.search, paid)):
            entry["title_suffix"] = AFTER_SETTING
        found.append((good, rank, {k: v for k, v in entry.items() if k not in ("id", "company", "official_domain")}))
    return [e for _, _, e in sorted(found, key=lambda f: (-f[0], -f[1]))][:3]


# --------------------------------------------------------------- the entry
def _words(text) -> list:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain)


_TOWN = re.compile(r"([A-ZÉÎ][\w.'’-]*+(?: [A-ZÉÎ][\w.'’-]*+){0,2}),? *$")      # *+: a word is taken whole, never tried again in parts


@functools.lru_cache(4096)                         # a page may name the same town a hundred thousand times
def _town_in(words, province) -> "str | None":
    """"Main Street Hamilton", "ON" -> "Hamilton, ON": the longest end of it that is a town."""
    words = words.split(" ")
    for n in range(len(words)):
        known = resolve("", f"{' '.join(words[n:])}, {province}", "")[0]
        if towns := [f"{town}, {code}" for code, found in known.items() for town in found][:1]:
            return towns[0]
    return None


def town_of(texts, location="") -> "str | None":
    """The employer's town: the one the list names, else the town before the postal code on its own pages, when they agree on one."""
    if ", " in (location or "") and any(resolve("", location, "")[0].values()):
        return location
    names = "|".join(sorted(map(re.escape, {*PROVINCES, *PROVINCES.values(), "Québec"}), key=len, reverse=True))
    seen = {}
    for html in texts:
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", html or ""))))
        done = 0
        for m in re.finditer(rf"\(?({names})\)?,? *(?:Canada,? *)?[ABCEGHJ-NPRSTVXY]\d[A-Z][ -]?\d[A-Z]\d", text):      # the rare part first, then the words before it
            if not (town := _TOWN.search(text[max(done, m.start() - 120):m.start()])):
                continue
            done = m.end()
            if at := _town_in(town[1], m[1]):
                seen[at] = seen.get(at, 0) + 1
    best = max(seen, key=seen.get) if seen else None
    return best if best and seen[best] * 2 > sum(seen.values()) else None


def belongs(entry, name, domain) -> bool:
    """Whether the board's name has something in common with the employer's: its website's name, a word of its name or its initials."""
    if on_site(entry["url"], domain):
        return True
    url = urlsplit(entry["url"])
    shared = any(_host(entry["url"]).endswith(h) for h in ("adp.com", "avanti.ca", "njoyn.com", "oraclecloud.com", "ultipro.com", "ultipro.ca", "taleo.net"))
    board = "".join(_words(str(entry.get("board") or entry.get("tenant") or f"{url.hostname.split('.')[0]} {url.path}")))
    if shared:                                     # the address holds only a number: nothing to compare
        return True
    words = [w for w in _words(name) if len(w) > 3 and w not in ("society", "association", "foundation", "canada", "services", "community", "centre", "center")]
    initials = "".join(w[0] for w in _words(name) if w not in ("of", "the", "and", "for", "de", "la", "le", "du", "des", "et"))
    own = "".join(_words(domain.split(".")[0]))
    return own in board or (len(board) > 3 and board in own) or any(w in board for w in words) or (len(initials) > 2 and initials in board)


def entry_for(lead, settings, found_on, town=None, sid="") -> dict:
    """The employer's whole entry in sources.json."""
    entry = {"id": sid or make_id(lead), "company": " ".join(lead["name"].split()), **settings, "official_domain": lead["domain"],
             "found_on": found_on, "enabled": True, "refresh_hours": 168, "skip_talent_pools": True}
    if town:
        entry["default_location"] = town
    if lead.get("nonprofit"):
        entry["category"] = "nonprofit"
    host = _host(settings["url"])
    if host.endswith(".easyapply.co"):             # the list is at <name>.easyapply.co, each job at easyapply.co
        host = "easyapply.co"
    if not on_site(settings["url"], lead["domain"]) and not any(host == h or host.endswith("." + h) for h in HIRING_SYSTEMS):
        entry["also_official"] = [host]
        entry["also_official_note"] = f"{urlsplit(found_on).hostname}{urlsplit(found_on).path.rstrip('/')} links there, checked {date.today().isoformat()}."
    return entry


def make_id(lead) -> str:
    base = re.sub(r"[^a-z0-9]+", "", (lead.get("domain") or "").split(".")[0].lower())
    return (base if len(base) > 2 else "".join(_words(lead["name"])))[:36] or "employer"


# --------------------------------------------------------------- after a trial
def verdict(status, jobs, own_page, person=lambda text: [], today=None, url="") -> dict:
    """status: the reader's (RunResult.status). jobs: [{"title", "location", "text", "closes", "abroad", "trusted", "listed"}]."""
    today = today or date.today()
    jobs = [j for j in jobs if j.get("listed", True)]
    here = [j for j in jobs if not j["abroad"]]
    good, old, flags = [], 0, set()
    for j in here:
        text = j.get("text") or ""
        if not j["trusted"] or len(text) < 200 or UNPAID.search(j["title"] or ""):
            continue
        years = [int(y) for y in re.findall(r"\b20[12]\d\b", f"{j['title']} {text}") if int(y) <= today.year + 2]
        if (j.get("closes") and j["closes"] < today.isoformat()) or (own_page and years and max(years) < today.year - (today.month < 4)):
            old += 1
            continue
        flags |= {f"person: {w}"[:60] for w in person(text)[:4]}
        good.append(j)
    if good:                                       # with the postings that have no text: the board would show those too
        flags |= doubts(url, own_page, [(j["title"] or "", j.get("location")) for j in (here if own_page else good)])
    counts = {"jobs": len(good), "listed": len(jobs), "abroad": len(jobs) - len(here), "old": old}
    if status not in ("ok", "no_postings_found"):
        kind = "failed"
    elif good:
        kind = "read" if flags else "ready"
    elif jobs and not here:
        kind = "abroad"
    elif jobs and old:
        kind = "old" if own_page else "empty"
    elif jobs:
        kind = "nothing"                           # a list, but no posting that can be read
    else:
        kind = "nothing" if own_page else "empty"
    return {"verdict": kind, **counts, "flags": sorted(flags)[:8]}
