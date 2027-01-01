"""Find each employer's real careers site, starting only from its official website.

    python scripts/find_sites.py discover/candidates.json discover/found.json [--summary FILE] [--only NAME ...]

For every employer in the candidates file (name + official domain), this opens the official home page, follows its
careers / jobs / employment link (and a few common addresses such as /careers), and records which hiring system the
careers site uses (Workday, SuccessFactors, Taleo, Oracle, Phenom, iCIMS, ...) with the address where it was found.

Each chat can keep its own list next to candidates.json (candidates_<name>.json); all of them are read together.
--only list:towns checks just discover/candidates_towns.json (more names after it: only those employers of that list).

A candidate may carry "start": addresses on its official domain to open first (its careers page, when the home page
does not lead there). Other sites its careers pages link to with a job word are reported as "links", for a person to look
at: they show which hiring system is used when the finder does not know it.

--only anyway:revenuquebec.ca,hopitalmontfort.com looks up employers whose own site refuses automatic readers and which the owner allowed to be
read anyway (pipeline/anyway.py), by their official domain.
--only names:nonprofits12_01 reads discover/names_nonprofits12_01.json: registered charities for which the government's list gives no
website. Each comes with addresses to try, made from its name. An address only counts when the page itself shows the charity's
name and its registered postal code or town (own_site); the careers page is then looked for as for every other employer.

Trust: a hiring system only counts when the employer's own website links to it (the "found_on" page is always on the
official domain). The script never searches the web, so look-alike or scam sites can't get in this way.

Polite: the honest robot name, robots.txt honoured, at most MAX_REQUESTS pages per employer, 12 employers at a time.
Nothing is saved but the report."""
import argparse
import collections
import functools
import html as htmllib
import json
import re
import socket
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import own_scraper  # noqa: E402
from pipeline.fetch import Fetched, FetchError, crawl_delay, fetch, robots_allows  # noqa: E402

MAX_REQUESTS = 8
URL = r"""[^\s"'<>\\)]*"""
PLATFORMS = [   # (name, pattern over the page's HTML and address); the first match is reported with its address
    ("workday", r"https?://[a-z0-9-]+\.wd\d+\.myworkday(?:jobs|site)\.com/" + URL),
    ("successfactors", r"https?://[a-z0-9.-]*(?:successfactors\.(?:com|eu)|sapsf\.(?:com|eu))/" + URL),
    ("successfactors_rmk", r"rmkcdn\.successfactors\.com"),
    ("taleo", r"https?://[a-z0-9-]+\.taleo\.net/" + URL),
    ("oracle_hcm", r"https?://[a-z0-9.-]+\.oraclecloud\.com/hcmUI/CandidateExperience" + URL),
    ("phenom", r"phenompeople\.com|phenom-feeds"),
    ("icims", r"https?://[a-z0-9-]+\.icims\.com" + URL),
    ("peoplesoft", r"HRS_HRAM|/psc/[a-z0-9_]+/[A-Z]+/HRMS"),
    ("njoyn", r"https?://[a-z0-9.-]*njoyn\.com" + URL),
    ("dayforce", r"https?://[a-z0-9.-]*dayforcehcm\.com" + URL),
    ("governmentjobs", r"https?://(?:www\.)?governmentjobs\.com/careers/" + URL),
    ("ukg", r"https?://recruiting\d*\.ultipro\.(?:com|ca)/" + URL),
    ("smartrecruiters", r"https?://(?:jobs|careers)\.smartrecruiters\.com/" + URL),
    ("greenhouse", r"https?://(?:job-)?boards(?:-api)?\.greenhouse\.io/" + URL),
    ("lever", r"https?://jobs\.lever\.co/" + URL),
    ("ashby", r"https?://jobs\.ashbyhq\.com/" + URL),
    ("bamboohr", r"https?://[a-z0-9-]+\.bamboohr\.com/(?:careers|jobs)" + URL),
    ("workable", r"https?://apply\.workable\.com/" + URL),
    ("jazzhr", r"https?://[a-z0-9-]+\.applytojob\.com" + URL),
    ("hirehive", r"<hirehive-job-listing\b[^>]*subdomain=[\"'][a-z0-9-]+|https?://(?!cdn|www\.)[a-z0-9-]+\.hirehive\.com" + URL),
    ("zoho_recruit", r"https?://[a-z0-9-]+\.zohorecruit\.(?:ca|com)/jobs/" + URL),
    ("employment_hero", r"https?://(?:jobs\.)?employmenthero\.com/(?:en-ca/|fr-ca/|CA/)?(?:jobs/)?(?:position|organisations)/" + URL),
    ("adp", r"<recruitment-current-openings\b[^>]*"),            # ADP's list in the employer's own page: cid and ccid stand in the tag
    ("adp", r"https?://workforcenow\.adp\.com/" + URL),
    ("applytoeducation", r"https?://(?:www\.)?applytoeducation\.com" + URL),
    ("cornerstone", r"https?://[a-z0-9-]+\.csod\.com/" + URL),
    ("pageup", r"https?://[a-z0-9.-]*pageuppeople\.com/" + URL),
    ("brassring", r"https?://[a-z0-9.-]*brassring\.com/" + URL),
    ("jobvite", r"https?://jobs\.jobvite\.com/" + URL),
    ("peopleadmin", r"https?://[a-z0-9.-]*peopleadmin\.(?:com|ca)" + URL),
    ("recruitee", r"https?://[a-z0-9-]+\.recruitee\.com" + URL),
    ("avature", r"https?://[a-z0-9-]+\.avature\.net/" + URL),
    ("eightfold", r"https?://[a-z0-9-]+\.eightfold\.ai/" + URL),
    ("talentbrew", r"tbcdn\.talentbrew\.com|talentbrew\.com/" + URL),      # Radancy: careers sites of large companies
    ("jibe", r"https?://[a-z0-9.-]*\.jibe(?:cdn|apply)\.com" + URL),       # iCIMS careers sites under the employer's name
    ("paradox", r"https?://[a-z0-9.-]*paradox\.ai" + URL),
    ("eightfold_site", r"https?://[a-z0-9.-]*(?:vscdn\.net|eightfold\.ai)" + URL),
    ("avature_site", r"https?://[a-z0-9.-]*avacdn\.net" + URL),
    # a list that a script puts into the employer's own page: no link leads to it, only the script's address
    ("bamboohr", r"\b(?!(?:www|app|api|help|resources|documentation|cdn|images\d*)\.)[a-z0-9-]{1,63}\.bamboohr\.com\b"),
    ("jazzhr", r"app\.jazz\.co/widgets/basic/create/[a-z0-9_-]+"),
    ("lever", r"api\.(?:eu\.)?lever\.co/v0/postings/[a-z0-9_-]+"),
    ("workable", r"workable\.com/(?:api/accounts/\w+|assets/embed)"),
    ("collage", r"collageEmbed\(\s*[\"'][a-z0-9_-]+"),
    ("collage", r"(?:secure|api)\.collage\.co/(?:v1/positions|jobs)/[a-z0-9_-]+"),
    ("breezy", r"https?://(?!(?:www|app|help|developer|assets[a-z0-9-]*)\.)[a-z0-9-]+\.breezy\.hr" + URL),
    ("teamtailor", r"https?://(?!(?:www|app|api|support|assets[a-z0-9-]*|images|scripts|cdn)\.)[a-z0-9-]+\.teamtailor\.com" + URL),
    ("easyapply", r"https?://(?!www\.)[a-z0-9-]+\.easyapply\.co\b" + URL),
    ("hiring_platform", r"https?://(?!www\.)[a-z0-9-]+\.hiringplatform\.(?:ca|com)" + URL),
    ("prevueaps", r"https?://(?!www\.)[a-z0-9-]+\.(?:prevueaps\.(?:ca|com)|applicantpro\.com)" + URL),
    ("scout_talent", r"https?://[a-z0-9-]+\.scouterecruit\.net" + URL),
    ("avanti", r"https?://[a-z0-9-]+\.avanti\.ca" + URL),
    ("pinpoint", r"https?://(?!www\.)[a-z0-9-]+\.pinpointhq\.com" + URL),
    ("hrsmart", r"https?://[a-z0-9-]+\.[a-z]+\.(?:hrsmart|hrdepartment)\.com" + URL),       # only with "read_anyway": robots.txt allows nobody
    ("rippling", r"https?://ats\.rippling\.com/" + URL),
    ("hibob", r"https?://(?!www\.)[a-z0-9-]+\.careers\.hibob\.com" + URL),
    ("talentnest", r"https?://(?!www\.)[a-z0-9-]+\.talentnest\.com" + URL),        # the paged_jobs reader (see pomeroylodging)
    ("digital_recruiters", r"api\.digitalrecruiters\.com/careers/v1/careers-sites/[a-z0-9.-]+"),
    # systems without a reader, or that may not be read (docs/NONPROFITS.md): named, so that nobody has to look again
    ("applytojobs", r"https?://(?!www\.)[a-z0-9-]+\.applytojobs\.ca\b" + URL),       # schema_jobs, where its robots.txt allows it
    ("no_reader", r"https?://[a-z0-9.-]*(?:risepeople\.com|recruitingbypaycor\.com|recruiting\.paylocity\.com|ukgready\.(?:ca|com)|"
                  r"saashr\.com|hrmdirect\.com|startdate\.ca|criterionhcm\.com|sigma-rh\.net|curos\.ca)" + URL),
    ("schema_jobposting", r'"@type"\s*:\s*"JobPosting"'),
]
CAREER_WORDS = re.compile(r"career|jobs?\b|employment|emploi|carri[eè]re|work(?:ing)? (?:with|for|at) |work-(?:with|for)-us|join (?:our|the) team|"
                          r"opportunit|recrut|hiring|vacanc|postings?", re.I)
# pages where a charity helps other people find work, sells sponsorships or reports on jobs: not its own openings
HELPS_OTHERS = re.compile(r"employment[- ]?(?:services?|supports?|programs?|cent(?:re|er)s?|assistance|solutions|works)|(?:supported|pre)[- ]employment|"
                          r"/(?:our-)?(?:programs?|services?|news|blog|events?|resources|find-help|need-help)(?:-|/)|sponsor|funding|volunt|"
                          r"job[- ]?seekers?|(?:find|need)[- ](?:a[- ])?(?:job|work)|employers|training", re.I)
# menu pages that often hold the careers link when the home page has none ("About us > Careers")
ABOUT_WORDS = re.compile(r"^(?:about|who we are|our (?:team|people|organi[sz]ation)|get involved|contact|connect|à propos|qui sommes|"
                         r"nous joindre|s.impliquer|impliquez)", re.I)
# the page's own address, in a site's list of its pages ("/about/careers", "/join-our-team"), with nothing after it
CAREER_PAGE = re.compile(r"/[a-z0-9-]*(?:careers?|jobs?|employment|emplois?|carri[eè]res?|hiring|vacanc(?:y|ies)|(?:job|career|work|employment)-opportunit(?:y|ies)|"
                         r"join-(?:our|the|us|my)[a-z-]*|work-(?:with|for|at)[a-z-]*|working-(?:with|for|at)[a-z-]*)[a-z0-9-]*/?$", re.I)
COMMON_PATHS = ("/careers", "/jobs", "/employment", "/careers/", "/en/careers", "/about/careers")
# for the method "usual address": more places where employers put their jobs, and names a job site has under the employer's own address
MORE_PATHS = {"en": ("/employment", "/join-our-team", "/work-with-us", "/about/careers", "/about-us/careers", "/career-opportunities", "/employment-opportunities",
                     "/job-opportunities", "/en/careers"),
              "fr": ("/carrieres", "/emplois", "/carriere", "/fr/carrieres", "/emploi", "/offres-emploi", "/offres-d-emploi", "/travailler-chez-nous", "/a-propos/carrieres")}
MORE_NAMES = {"en": ("careers", "jobs"), "fr": ("carrieres", "emplois")}
LISTS = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")           # for the method "sitemap"
NOT_A_LIST_OF_PAGES = re.compile(r"post|news|blog|product|image|video|event|author|categor|tag|media", re.I)
WORK_WORDS = re.compile(r"travaill|(?:joi(?:n|gnez)|rejoi(?:ns|gnez)) |postes? |vacan", re.I)
NOT_THERE = re.compile(r"<title[^>]*>[^<]{0,2000}(?:\b404\b|not found|introuvable|non trouv)", re.I)            # "page not found", sent as an ordinary page
# A page is not ours: nothing here may look for an end without a limit. (?>...) is not tried again at the tag's next address when no "</a>" follows.
LINK = re.compile(r"""(?><a\b[^>]*?href\s*=\s*["']([^"'#]{1,20000})["'])[^>]*>(.*?)</a>""", re.I | re.S)
FRAME = re.compile(r"""<iframe\b[^>]*?src\s*=\s*["']([^"']{1,20000})["']""", re.I)
SCRIPTS = re.compile(r"<(script|style)\b.*?</\1\s*>", re.I | re.S)
MOST_STEPS = 300_000_000     # characters to walk over: some seconds for each pattern. The heaviest of our saved pages asks for less than a million
TAGS = ("", r"a\b", "title", "h1", "h2", "h3", "script", "style")         # those whose ends are looked for here, in new_sites.py and in moved_site.py
SOCIAL = re.compile(r"(^|\.)(linkedin|facebook|instagram|twitter|x|youtube|tiktok|google|googletagmanager)\.com$", re.I)
MAX_LINKS = 10
BROKEN = re.compile(r"""((?:href|src|action)\s*=\s*["'])(?:https?:)?//\[[^"']*""", re.I)      # "http://[field name]": a site's own slip, no address


def endless(html: str, tags=TAGS) -> bool:
    """Whether looking for these tags and their ends would go on for hours. A pattern such as "<a ...>(.*?)</a>" walks from every tag to the end
    of the page when its end is missing: 4 MB of nothing but "<a href=" is a million million steps, and nothing can stop a pattern once it has begun.
    So the steps are added up before any pattern is tried. "" stands for any tag, and only the ">" that closes it."""
    steps = 0
    for tag in tags:
        last = max((m.start() for m in re.finditer(f"</{tag}>", html, re.I | re.A)), default=-1) if tag else len(html)
        closed = -1
        for m in re.finditer(f"<{tag}", html, re.I):
            at = m.start()
            if at > closed:
                closed = html.find(">", at)
                closed = len(html) if closed < 0 else closed
            steps += closed - at + (len(html) - at if at > last or not m[0].isascii() else 0)          # "<ſcript" passes for "<script", but not for its end
            if steps > MOST_STEPS:
                return True
    return False


def read_page(url, **how) -> Fetched:
    """A page whose links and words will be looked for. One that would keep us busy for hours is refused before anything reads it."""
    page = fetch(url, **how)
    html = page.body.decode("utf-8", errors="replace")
    if endless(html) or endless(SCRIPTS.sub(" ", html), [""]):        # "<meta <script></script>": without its scripts no tag has an end
        raise FetchError(f"{url}: it cannot be read: finding where its tags end is more work than any real page asks for")
    return page


def official(host: str, domain: str) -> bool:
    host = host.lower().split(":")[0]
    return host == domain or host.endswith("." + domain)


def career_links(html: str, base: str, domain: str) -> list:
    """Links that look like the careers section, best first. Off-site links are kept only for known hiring systems."""
    out = []
    for href, text in LINK.findall(html):
        text = re.sub(r"<[^>]+>", " ", text)
        if not (CAREER_WORDS.search(text) or CAREER_WORDS.search(href)):
            continue
        url = urljoin(base, htmllib.unescape(href.strip()))
        if not url.startswith("https://") and not url.startswith("http://"):
            continue
        host = urlsplit(url).hostname or ""
        on_site = official(host, domain)
        known = any(re.match(p, url, re.I) for n, p in PLATFORMS if p.startswith("https?"))
        if not (on_site or known):
            continue
        score = (3 if CAREER_WORDS.search(text) else 0) + (2 if re.search(r"career|job|employ", url, re.I) else 0) + \
            (4 if known else 0) - (6 if not known and HELPS_OTHERS.search(f"{urlsplit(url).path} {text}") else 0)
        out.append((score, url))
    seen, ranked = set(), []
    for _, url in sorted(out, key=lambda x: -x[0]):
        if url not in seen:
            seen.add(url)
            ranked.append(url)
    return ranked


def about_links(html: str, base: str, domain: str) -> list:
    """The "About us", "Get involved" and "Contact" pages of the official site, in the page's own order."""
    out = []
    for href, text in LINK.findall(html):
        url = urljoin(base, htmllib.unescape(href.strip()))
        text = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
        if (ABOUT_WORDS.search(text) and url.startswith(("https://", "http://")) and url not in out
                and official(urlsplit(url).hostname or "", domain) and urlsplit(url).path.strip("/")):
            out.append(url)
    return out


def listed_pages(xml: str, domain: str, more=False):
    """(careers pages, further lists) named in a site's own sitemap: the shortest addresses first, no page that helps others
    find work. Of the further lists only those of pages or jobs, never the ones of news, products or pictures.
    more: when no list is named after pages or jobs ("sitemap-1.xml"), the first ones that are not named after something else."""
    urls = [htmllib.unescape(u) for u in re.findall(r"<loc>\s*(?:<!\[CDATA\[\s*)?([^<\]\s]+)", xml, re.I)]
    urls = [u for u in urls if len(u) < 1000 and u.startswith("https://") and official(urlsplit(u).hostname or "", domain)]
    if re.search(r"<sitemapindex\b", xml, re.I):
        named = sorted((u for u in urls if re.search(r"page|job|career", urlsplit(u).path, re.I)), key=len)[:2]
        return [], named or [u for u in urls if more and not NOT_A_LIST_OF_PAGES.search(urlsplit(u).path)][:2]
    pages = [u for u in urls if CAREER_PAGE.search(urlsplit(u).path) and not HELPS_OTHERS.search(urlsplit(u).path)]
    return sorted(dict.fromkeys(pages), key=lambda u: (u.count("/"), len(u)))[:3], []


def outside_links(html: str, base: str, domain: str) -> list:
    """Job-looking links and embedded frames that leave the official domain, whatever the site. Only reported."""
    pairs = LINK.findall(html) + [(src, "") for src in FRAME.findall(html)]
    out = []
    for href, text in pairs:
        url = urljoin(base, htmllib.unescape(href.strip()))
        host = urlsplit(url).hostname or ""
        if not url.startswith(("https://", "http://")) or not host or official(host, domain) or SOCIAL.search(host):
            continue
        if (CAREER_WORDS.search(re.sub(r"<[^>]+>", " ", text)) or CAREER_WORDS.search(url)) and url not in out:
            out.append(url[:300])
    return out


def detect(html: str, url: str) -> list:
    found = []
    html = html.replace("\\/", "/")                         # addresses inside a page's scripts: "https:\/\/..."
    for name, pat in PLATFORMS:
        m = re.search(pat, url, re.I) or re.search(pat, html, re.I)
        if m and name not in [f["platform"] for f in found]:
            found.append({"platform": name, "evidence": m.group(0)[:300]})
    return found


def plain_words(text: str) -> str:
    """"L'Atelier La Flèche de Fer Inc." -> "l atelier la fleche de fer inc", to compare a name with a page. The curly apostrophes and the long
    dashes are no plain letters: they are a space like the straight ones, or "St. Joseph’s" would not be the "St. Joseph's" of a list."""
    text = re.sub("[\u02bc\u2010-\u201f\u2032\u2212]", " ", text.replace("&", " and "))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def shows_who(html: str, c: dict) -> str:
    """How a page proves that it is this charity's own: "postal" (its name and its registered postal code), "town" (its name of three
    words or more, and its town), "name" (the name alone) or "address" (the postal code alone), which are not enough, or ""."""
    html = SCRIPTS.sub(" ", html)
    said = " ".join(re.findall(r"""<meta\b[^>]*\bcontent\s*=\s*"([^"]{0,20000})\"""", html, re.I))
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", html) + " " + said)
    words = f" {plain_words(text)} "
    names = [n for n in map(plain_words, c["names"]) if f" {n} " in words]
    postal = c.get("postal") and re.sub(r"\s", "", c["postal"]).upper() in re.sub(r"[\s\xa0-]", "", text).upper()
    if not names:
        return "address" if postal else ""
    if postal:
        return "postal"
    long_enough = any(len(n.split()) >= 3 for n in names)
    return "town" if long_enough and c.get("city") and f" {plain_words(c['city'])} " in words else "name"


def own_site(c: dict, most: int = 10):
    """(domain, proof) of the charity's own website among the addresses in "try", or None. Reads the home page of each address that
    exists, and its contact page when the home page shows the name but not the place. What is left for a person to look at goes in
    c["maybe"]: addresses that show only the name, and those that could not be read."""
    seen, maybe = set(), c.setdefault("maybe", [])
    for domain in c["try"]:
        if len(seen) >= most:
            return None
        if not own_scraper.on():                  # inside the owner's scraper only its gateway can look up names: fetch() says so there
            try:
                socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
            except OSError:
                continue
        try:
            if not robots_allows(f"https://{domain}/"):
                continue
            page = read_page(f"https://{domain}/", timeout=12, retries=0, max_bytes=3_000_000)
            host = (urlsplit(page.final_url).hostname or "").lower().removeprefix("www.")
            if not host or host in seen or SOCIAL.search(host):
                continue
            seen.add(host)
            html = page.body.decode("utf-8", errors="replace")
            proof = shows_who(html, c)
            if proof == "name":
                contact = [u for u in about_links(html, page.final_url, host) if re.search(r"conta[ck]t|joindre|about|propos", u, re.I)]
                for url in sorted(contact, key=lambda u: not re.search(r"contact|joindre", u, re.I))[:2]:
                    if robots_allows(url):
                        more = shows_who(html + read_page(url, timeout=12, retries=0, max_bytes=3_000_000).body.decode("utf-8", errors="replace"), c)
                        proof = more if more in ("postal", "town") else proof
                    if proof != "name":
                        break
            if proof in ("postal", "town"):
                return host, proof
            if proof in ("name", "address"):
                title = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
                said = proof if proof == "address" else "name"
                town = said == "name" and c.get("city") and f" {plain_words(c['city'])} " in f" {plain_words(re.sub(r'<[^>]+>', ' ', html))} "
                maybe.append(f"{host} ({'name and town' if town else said}): {' '.join(htmllib.unescape(title[1]).split())[:80] if title else ''}")
        except FetchError as e:
            if "could not be found" in str(e):    # no such address
                continue
            if "could not be looked up" in str(e):    # nobody can say yet whether there is one
                c["again"] = True
                continue
            maybe.append(f"{domain} ({str(e).removeprefix(f'https://{domain}/: ')[:60]})")
    return None


def find_by_name(c: dict):
    """find_one() for a charity whose website is not known yet; None when no address proves to be its own."""
    try:
        got = own_site(c)
    except Exception as e:                        # one odd page never stops the others
        print(f"NOSITE {json.dumps(c['name'], ensure_ascii=False)} {e.__class__.__name__}\n", end="", file=sys.stderr, flush=True)
        return None
    if not got:
        print(f"NOSITE {json.dumps(c['name'], ensure_ascii=False)} {json.dumps(c['maybe'][:4], ensure_ascii=False)}\n", end="", file=sys.stderr, flush=True)
        return None
    return find_one({k: c.get(k) for k in ("name", "kind", "province", "city")} | {"domain": got[0], "proof": got[1]})


def guesses(host: str, domain: str, location="") -> list:
    """For the method "usual address": the addresses to try, French ones first in Quebec."""
    tongues = ("fr", "en") if re.search(r"(?:^|, )QC$", location or "") else ("en", "fr")
    paths = [f"https://{host}{p}" for tongue in tongues for p in MORE_PATHS[tongue]]
    return [*paths[:3], *(f"https://{name}.{domain}/" for tongue in tongues for name in MORE_NAMES[tongue]), *paths[3:]]


def about_work(html: str, url: str) -> bool:
    """Whether a page at a guessed address says itself that it is about work: many sites answer every address with some page."""
    said = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", t)) for _, t in re.findall(r"(?is)<(title|h[1-3])\b[^>]*>(.*?)</\1\s*>", html))
    return not NOT_THERE.search(html) and bool(CAREER_WORDS.search(said) or WORK_WORDS.search(said) or detect(html, url))


def find(c: dict, keep=None, method="usual") -> dict:
    """keep: a dictionary that gets every page that was read, {address: HTML} (scripts/look_up.py makes the employer's settings from them).
    method: "sitemap" reads the site's own list of its pages first, "usual address" guesses at more addresses; any other looks where it always did."""
    domain = c["domain"].lower()
    result = {**c, "status": "not_found", "careers_url": None, "platforms": [], "found_on": None, "pages": [],
              "links": [], "problems": []}
    starts = [u for u in c.get("start") or [] if official(urlsplit(u).hostname or "", domain)]
    budget = [MAX_REQUESTS + len(starts)]
    patience = {"timeout": 45, "retries": 1, "backoff": 10.0} if method == "slow" else {"timeout": 15, "retries": 0}

    def get(url):
        if budget[0] <= 0:
            raise FetchError("request budget used up")
        budget[0] -= 1
        url = quote(url, safe="%/:=&?~#+!$,;'@()*[]")         # some sites write spaces or accents in their links
        if not robots_allows(url):
            raise FetchError(f"{url}: robots.txt does not allow it")
        page = read_page(url, max_bytes=4_000_000, **patience)
        result["pages"].append(page.final_url)
        html = BROKEN.sub(r"\1", page.body.decode("utf-8", errors="replace"))
        if keep is not None:
            keep[page.final_url] = html
        return html, page.final_url

    def from_lists(lists, more):
        """The careers pages in the site's own list of its pages, which is no guess at an address."""
        budget[0] += more
        own = []
        while lists and not own:
            try:
                own, further = listed_pages(get(lists.pop(0))[0], domain, more=method == "sitemap")
            except FetchError as e:
                result["problems"].append(str(e)[:200])
                continue
            lists = further + lists if method == "sitemap" else lists + further
        return own

    home, host = None, f"www.{domain}"             # host: where the usual addresses (/careers) are tried
    for start in (f"https://www.{domain}/", f"https://{domain}/"):
        try:
            home = get(start)
            answered = urlsplit(home[1]).hostname or ""
            host = answered if official(answered, domain) else host
            break
        except FetchError as e:
            result["problems"].append(str(e)[:200])
            if start.startswith(f"https://{host}/") and "could not be found" in str(e):       # there is no "www." for this site
                host = domain
    queue, guessed = list(starts), []
    if method == "sitemap":
        queue += from_lists([urljoin(home[1] if home else f"https://{host}/", p) for p in LISTS], 6)
    if home:
        first = career_links(home[0], home[1], domain)[:3]
        # only help for job seekers, or nothing at all: look for "Careers" on the site's About pages too
        if not any(not HELPS_OTHERS.search(urlsplit(u).path) for u in first):
            for page in about_links(home[0], home[1], domain)[:3]:
                try:
                    html, final = get(page)
                except FetchError as e:
                    result["problems"].append(str(e)[:200])
                    continue
                own = [u for u in career_links(html, final, domain) if not HELPS_OTHERS.search(urlsplit(u).path)]
                if own:
                    first = own[:2] + first[:1]
                    break
            else:
                if method != "sitemap":           # that one has read it by now
                    first = from_lists([urljoin(home[1], "/sitemap.xml")], 3) + first[:1]
        queue += first
    if method == "usual address":
        guessed = guesses(host, domain, c.get("location") or c.get("province"))
        queue += guessed
        budget[0] += len(guessed)
    queue += [f"https://{host}{p}" for p in COMMON_PATHS[:2]]
    tried = set()
    for url in queue:
        if url in tried or budget[0] <= 0:
            continue
        tried.add(url)
        seen = set(result["pages"])
        try:
            html, final = get(url)
        except FetchError as e:
            result["problems"].append(str(e)[:200])
            continue
        if url in guessed and (final in seen or not about_work(html, final)):        # sent back to a page we have, or to one that only says "not found"
            if keep is not None and final not in seen:
                keep.pop(final, None)
            continue
        if not (official(urlsplit(url).hostname or "", domain)):
            # an off-site hiring system reached from an official page: it is the careers site itself
            result.update(status="found", careers_url=final, found_on=result.get("found_on") or result["pages"][0],
                          platforms=detect(html, final))
            return result
        result["links"] += [u for u in outside_links(html, final, domain) if u not in result["links"]]
        del result["links"][MAX_LINKS:]
        plats = detect(html, final)
        if plats:
            result.update(status="found", careers_url=final, found_on=final, platforms=plats)
            ext = [u for u in career_links(html, final, domain) if not official(urlsplit(u).hostname or "", domain)]
            if ext and budget[0] > 0 and not any(p["platform"] in ("phenom", "peoplesoft", "schema_jobposting",
                                                                    "successfactors_rmk") for p in plats):
                try:
                    h2, f2 = get(ext[0])
                    more = detect(h2, f2)
                    if more:
                        result.update(careers_url=f2, platforms=more)
                except FetchError as e:
                    result["problems"].append(str(e)[:200])
            return result
        # a careers page on the official site with no known system yet: look one step deeper
        if result["careers_url"] is None:
            result.update(careers_url=final, found_on=final, status="careers_page_only")
        for nxt in career_links(html, final, domain)[:3]:
            if nxt not in tried and nxt not in queue:
                queue.append(nxt)
    return result


def find_one(c: dict) -> dict:
    """find(), but one employer's odd page never stops the others, and its line is printed as soon as it is known."""
    try:
        r = find(c)
    except Exception as e:
        r = {**c, "status": "crashed", "careers_url": None, "platforms": [], "found_on": None, "pages": [], "links": [],
             "problems": [f"{e.__class__.__name__}: {e}"[:200]]}
    # one line per employer in the run log (the log is readable where downloads are not)
    print("FOUND " + json.dumps({k: r[k] for k in ("name", "domain", "kind", "province", "status", "careers_url",
                                                  "found_on", "platforms", "links", "problems")}
                              | ({"proof": r["proof"]} if r.get("proof") else {}), ensure_ascii=False) + "\n",
          end="", file=sys.stderr, flush=True)
    return r


# words of a posting that describes the one person who would be supported (their age, habits, family or condition), not the job
ONE_PERSON = re.compile(
    r"\b\d{1,2}[- ]years?[- ]old (?:man|woman|boy|girl|male|female|individual|client|person|gentleman|lady)\b|"
    r"\b(?:young|elderly|older|autistic|non-?verbal) (?:man|woman|lady|gentleman|boy|girl)\b|\bgentleman\b|"
    r"\b(?<![/(])(?:he|she) (?:is|has|enjoys|likes|loves|lives|uses|needs|requires)\b|"
    r"\b(?<!/)(?:his|her) (?:home|family|room|apartment|parents|mother|father|routines?|disability|condition)\b|"
    r"\b(?:two|three|four|2|3|4) (?:ladies|gentlemen|women|men|individuals|people|clients|adults|housemates|roommates) (?:who|that) "
    r"(?:share|live)s?\b|\bshar(?:e|es|ing) (?:their|his|her) own home\b|\b(?:two|three|four|2|3|4) (?:ladies|gentlemen) (?:are|is|living|looking)\b|"
    r"\blocation description: ?(?:extensive|total|full|complex|challenging|high|personal)\b|"          # what one house's residents need
    r"\b(?:the|this|our) (?:client|individual|person|resident|participant) (?:has an?|enjoys|likes|loves|lives|uses)\b", re.I)


def about_one_person(text: str) -> list:
    """The telling words, so a chat reads that posting before switching the employer on ("skip_titles")."""
    return sorted({m.lower() for m in ONE_PERSON.findall(text or "")})


def print_packed(url, final_url, body: bytes):
    """A page or a text in the run log, gzip + base64, between DUMP-BEGIN and DUMP-END lines. A chat (an AI) reads it, so a page
    with text written to steer an AI is left out, for the owner to look at (pipeline/injection.py)."""
    import base64
    import gzip
    from pipeline import injection
    from pipeline.htmltext import html_to_text
    raw = body.decode("utf-8", errors="replace")
    if found := injection.signs(raw, html_to_text(raw)):
        print(f"DUMP-SKIP {url} the page {'; '.join(found)}: tell the owner", file=sys.stderr)
        return
    blob = base64.b64encode(gzip.compress(body)).decode()
    print(f"DUMP-NOTE {injection.UNTRUSTED}", file=sys.stderr)
    print(f"DUMP-BEGIN {url} {final_url}", file=sys.stderr)
    for i in range(0, len(blob), 4000):
        print("DUMP " + blob[i:i + 4000], file=sys.stderr)
    print("DUMP-END", file=sys.stderr)


def trial(ids, pages=None, texts=False) -> int:
    """Runs the readers of just these sources (as Collect jobs would) into a throwaway copy of their data and prints
    each result and the most common problems, so a fix can be checked without a full collection. Saves nothing.
    Run with only = trial:<id>,<id>,... or, for a first look at several employers, quick:<id>,<id>,...: the whole job
    list but at most 10 job pages each, and what the board would show for some of them. texts:<id>,<id>,... does the same
    for up to 40 job pages and adds each posting's whole text, packed as "dump" packs a page: the texts of an organization
    that supports people with disabilities are read before it is switched on."""
    import shutil
    import tempfile
    from pipeline.cli import load_sources
    from pipeline.run import run_source
    root = Path(__file__).resolve().parent.parent
    sources = load_sources(root)
    from pipeline import scrapling_fetch
    scrapling_fetch.turn_on_backup()                  # as in a collection
    with tempfile.TemporaryDirectory() as tmp:
        for sid in ids:
            if sid not in sources:
                print(f"TRIAL {sid}: no such source in sources.json", file=sys.stderr)
                continue
            old = root / "data" / "raw" / sid
            if old.exists():
                shutil.copytree(old, Path(tmp) / "raw" / sid)
            try:
                source = dict(sources[sid], enabled=True)
                if pages:
                    source["max_pages_per_run"] = min(pages, source.get("max_pages_per_run") or pages)
                r = run_source(source, Path(tmp))
                print(f"TRIAL [{r.status}] {sid}: {r.message}", file=sys.stderr)
                posts = r.postings or []
            except Exception as e:                # a trial reports, it never stops the others
                print(f"TRIAL [crashed] {sid}: {e.__class__.__name__}: {e}", file=sys.stderr)
                continue
            errs = collections.Counter((p.get("retrieval_error") or "")[:160] for p in posts if p.get("retrieval_error"))
            for msg, n in errs.most_common(3):
                where = next((p.get("url") or p.get("detail_url") for p in posts if (p.get("retrieval_error") or "")[:160] == msg), None)
                print(f"TRIAL   {n} x {msg}" + (f" (for example {where})" if where else ""), file=sys.stderr)
            withtext = [p for p in posts if p.get("document_text")]
            print(f"TRIAL   {len(withtext)}/{len(posts)} with full text"
                  + (f"; sample: {withtext[0].get('title')!r}, {len(withtext[0]['document_text'])} characters" if withtext else ""),
                  file=sys.stderr)
            for p in withtext:                    # only the words: this log is public
                if words := about_one_person(p["document_text"]):
                    print(f"TRIAL   READ FIRST, may describe one person: {p.get('title')} {words[:6]} {p.get('posting_url') or ''}", file=sys.stderr)
            for n, p in enumerate(withtext if texts else [], 1):
                print_packed(f"text:{sid}/{n}", p.get("posting_url") or "-", f"{p.get('title')}\n\n{p['document_text']}".encode())
            if pages:
                from pipeline import normalize, trust, validate
                file = Path(tmp) / "raw" / sid / "postings.json"
                raw = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
                print(f"TRIAL   {towns(raw, source)}", file=sys.stderr)
                for p in sorted(raw.get("postings", []), key=lambda p: not p.get("document_text"))[:8]:
                    try:
                        j = normalize.build_job(p, source, raw)
                        shown = [j.get(k) for k in ("title", "location", "salary_text", "closing_date", "employment_status")]
                        text = p.get("document_text") or ""
                        shown += [len(text), text[:90].replace("\n", " / "), validate.validate_job(j), trust.check_job(j, source)]
                    except Exception as e:
                        shown = [p.get("title"), f"{e.__class__.__name__}: {e}"]
                    print("TRIAL     " + " | ".join(map(str, shown)), file=sys.stderr)
                if source["adapter"] == "workday" and source.get("applied_facets") and r.status != "ok":
                    print(f"TRIAL   Canada filters: {canada_filters(source)}", file=sys.stderr)
                continue
            for p in withtext[:8]:
                st = p.get("structured") or {}
                print(f"TRIAL     {p.get('title')} | {st.get('location')} | closes {st.get('closing_date')}", file=sys.stderr)
    return 0


def towns(raw, source) -> str:
    """How many of the listed jobs are clearly abroad (the board leaves those out), and the commonest places of the others."""
    from pipeline import normalize
    from pipeline.abroad import abroad
    places = []
    for p in raw.get("postings", []):
        try:
            places.append(normalize.build_job(p, source, raw)["location"])
        except (KeyError, TypeError):
            places.append(None)
    here = collections.Counter(str(p) for p in places if not abroad(p))
    return f"{len(places) - sum(here.values())} of {len(places)} clearly abroad; the others: {here.most_common(12)}"


def canada_filters(source) -> list:
    """The names this employer's Workday site gives its "Canada" filter ("applied_facets" in sources.json); when it has none,
    every filter that names Canada or a place here, and the names of all its filters."""
    from pipeline.abroad import names_canada
    from pipeline.sources import workday
    found, near, names = [], [], []

    def walk(node, name=None):
        if isinstance(node, dict):
            name = node.get("facetParameter") or name
            if node.get("facetParameter"):
                names.append(name)
            elif node.get("descriptor") and ("canad" in str(node["descriptor"]).lower() or names_canada(str(node["descriptor"]))):
                near.append((name, node.get("descriptor"), node.get("id"), node.get("count")))
            if node.get("descriptor") == "Canada" and node.get("id"):
                found.append((name, node["id"], node.get("count")))
            node = list(node.values())
        if isinstance(node, list):
            for x in node:
                walk(x, name)
    try:
        got = workday.post_json(workday.api_base(source) + "/jobs",
                                {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""}, retries=0)
        walk(json.loads(got.body).get("facets"))
    except (FetchError, ValueError) as e:
        return [str(e)[:200]]
    return found or [f"no filter called Canada; filters: {', '.join(names) or 'none'}", *near[:60]]


def follow_links(text: str, base: str, pattern: str, most: int = 2) -> list:
    """The first links (or sitemap addresses) on a page, on the same site only, whose address matches the pattern."""
    out = []
    for raw in re.findall(r"""href\s*=\s*["']([^"'#]+)["']|<loc>([^<]+)</loc>""", text, re.I):
        url = urljoin(base, htmllib.unescape(raw[0] or raw[1]).strip())
        if urlsplit(url).hostname == urlsplit(base).hostname and re.search(pattern, url) and url not in out and url != base:
            out.append(url)
    return out[:most]


NEXT_FRAME = "\n<!-- NEXT FRAME -->\n"      # between a page and the frames in it


def opened_in_browser(url: str, frames=False):
    from pipeline import browser
    asked = []
    with browser.visit() as v:
        v.watch(asked.append)
        address, parts = v.parts(url) if frames else (url, [v.html(url)])
    for a in dict.fromkeys(asked):
        print(f"DUMP-ASKED {a[:2000]}", file=sys.stderr)
    return Fetched(url, address, 200, "text/html", NEXT_FRAME.join(parts).encode("utf-8"), "", "")


def pressed_in_browser(url: str, title: str):
    """What shows after pressing one job title of a list: only on the sites where the owner allowed it (browser.MAY_PRESS)."""
    from pipeline import browser
    asked = []
    with browser.visit() as v:
        v.watch(asked.append)
        address, parts = v.press_title(url, title, rows=title)
    for a in dict.fromkeys(asked):
        print(f"DUMP-ASKED {a[:2000]}", file=sys.stderr)
    return Fetched(url, address, 200, "text/html", NEXT_FRAME.join(parts).encode("utf-8"), "", "")


def followed_in_browser(url: str, pattern: str):
    """The page behind a link that is only good for one visit (Technomedia): `pattern` finds the link in the page (its groups, put
    together, are the address), and it is opened in the same visit. Nothing is pressed; only a link to the same site is followed."""
    import html as entities
    from urllib.parse import urljoin
    from pipeline import browser
    with browser.visit() as v:
        m = re.search(pattern, v.html(url))
        link = urljoin(url, entities.unescape("".join(m.groups()))) if m else ""
        if urlsplit(link)[:2] != urlsplit(url)[:2]:
            raise FetchError(f"{url}: no link to this site fits the pattern")
        address, parts = v.parts(link)
    return Fetched(url, address, 200, "text/html", NEXT_FRAME.join(parts).encode("utf-8"), "", "")


def answers_in_browser(url: str, part: str):
    from pipeline import browser
    with browser.visit() as v:
        got = v.answers(url, part)
    return Fetched(url, url, 200, "text/plain", NEXT_FRAME.join(f"{a}\n{text}" for a, text in got).encode("utf-8"), "", "")


def dump_pages(listfile: Path):
    """Sample pages for building a new reader: each address in discover/dump_urls.txt (one per line) is read politely and
    written to the run log, gzip + base64, between DUMP-BEGIN and DUMP-END lines. "<address> => <pattern>" also reads the
    first two links on that page (same site) whose address matches the pattern: a job list and two of its jobs in one run.
    "POST <address> <a=1&b=2>" sends the form a page's own search sends; {nonce} in it is the one on the last page read.
    "BROWSER <address>" opens the page in a real browser (pipeline/browser.py), for a list that is filled in by script: the page as it
    stands then, and a DUMP-ASKED line for each address it asked for its data. Nothing is typed or pressed.
    "FRAMES <address>" does the same and also prints the frames in the page, for a posting whose text stands in them.
    "ANSWERS <address> => <part>" opens the page in the real browser and prints the data it asks its own site for while it opens, for the
    addresses that contain <part>: the job list behind a page that is filled in by script.
    "FOLLOW <address> => <pattern>" opens the link that the pattern finds in the page, in the same browser visit (followed_in_browser).
    "PRESS <address> => <CSS selector>" presses the first item that fits and prints what then shows, frames included; it works only on
    the sites where the owner allowed pressing a job's title (MAY_PRESS in pipeline/browser.py).
    "ANYWAY <address>" (also before BROWSER, FRAMES or ANSWERS) reads a site that refuses automatic readers, the way a source with
    "read_anyway" is read (pipeline/anyway.py): only for employers the owner allowed.
    Run with only = dump, or dump:<name> for another list, discover/<name>.txt (two chats each keep their own)."""
    queue = [u.strip() for u in listfile.read_text().splitlines() if u.strip() and not u.startswith("#")]
    done, seen_hosts, nonce = set(), set(), ""
    while queue:
        line, form = queue.pop(0), None
        allowed = line.startswith("ANYWAY ")
        line = line.removeprefix("ANYWAY ").strip()
        url, _, pattern = (x.strip() for x in line.partition(" => "))
        in_browser = next((w for w in ("BROWSER", "FRAMES", "ANSWERS") if url.startswith(w + " ")), "")
        url = url.removeprefix(in_browser).strip()
        part = pattern if in_browser == "ANSWERS" else ""
        pattern = "" if part else pattern
        press = pattern if url.startswith("PRESS ") else ""
        if press:
            url, pattern, in_browser = url.removeprefix("PRESS ").strip(), "", press
        follow = pattern if url.startswith("FOLLOW ") else ""
        if follow:
            url, pattern, in_browser = url.removeprefix("FOLLOW ").strip(), "", follow
        if line.startswith("POST "):
            _, address, form = line.split(None, 2)
            url, pattern = f"{address}#{form}", ""
        if (url, in_browser) in done:
            continue
        done.add((url, in_browser))
        host = urlsplit(url).hostname
        if host in seen_hosts:
            time.sleep(max(5, crawl_delay(url)))      # several pages of one site: at the pace its robots.txt asks for
        seen_hosts.add(host)
        try:
            if allowed:
                from pipeline import anyway, scrapling_fetch
                scrapling_fetch.turn_on_backup()
                anyway.may_read(url, theirs=anyway.looking)                   # for the pause its robots.txt asks for
            elif urlsplit(url).path != "/robots.txt" and not robots_allows(url.split("#")[0] if form else url):
                print(f"DUMP-SKIP {url} robots.txt does not allow it", file=sys.stderr)
                continue
            if form:
                from pipeline.sources.sobeys_jobs import post_form
                page = post_form(url.split("#")[0], form.replace("{nonce}", nonce))
            elif press:
                page = pressed_in_browser(url, press)
            elif follow:
                page = followed_in_browser(url, follow)
            elif part:
                page = answers_in_browser(url, part)
            elif in_browser:
                page = opened_in_browser(url, frames=in_browser == "FRAMES")
            elif allowed:
                page = anyway.read(url, theirs=anyway.looking, timeout=30)
            else:
                page = fetch(url, timeout=30, retries=1)
        except FetchError as e:
            print(f"DUMP-SKIP {url} {e}", file=sys.stderr)
            continue
        found = re.search(rb'"nonce":"(\w+)"', page.body)
        nonce = found.group(1).decode() if found else nonce
        print_packed(url, page.final_url, page.body)
        if pattern:
            more = follow_links(page.body.decode("utf-8", errors="replace"), page.final_url or url, pattern)
            queue[:0] = [f"ANYWAY {u}" if allowed else u for u in more]
    return 0


def read_anyway() -> None:
    """From here on, sites are read the way an employer with "read_anyway" is (pipeline/anyway.py)."""
    global fetch, robots_allows
    from pipeline import anyway, scrapling_fetch
    scrapling_fetch.turn_on_backup()
    fetch = functools.partial(anyway.read, theirs=anyway.looking)
    robots_allows = functools.partial(anyway.may_read, theirs=anyway.looking)


def load_candidates(path: Path) -> list:
    """The employers in candidates.json, then those in candidates_<name>.json beside it (a chat can keep its own list
    there, so that chats adding employers at the same time do not block each other). A domain listed twice counts once."""
    found = {}
    for file in [path] + sorted(path.parent.glob(f"{path.stem}_*.json")):
        for c in json.loads(file.read_text(encoding="utf-8"))["candidates"]:
            found.setdefault(c["domain"].lower(), c)
    return list(found.values())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates")
    ap.add_argument("out")
    ap.add_argument("--summary")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    if a.only and a.only[0].startswith("trial:"):
        return trial([a.only[0][6:]] + a.only[1:])
    if a.only and a.only[0].startswith("quick:"):
        return trial([a.only[0][6:]] + a.only[1:], pages=10)
    if a.only and a.only[0].startswith("texts:"):
        return trial([a.only[0][6:]] + a.only[1:], pages=40, texts=True)
    if a.only and re.fullmatch(r"dump(:[a-z0-9_]+)?", a.only[0]):
        return dump_pages(Path(a.candidates).parent / f"{a.only[0].partition(':')[2] or 'dump_urls'}.txt")
    if a.only and a.only[0].startswith("anyway:"):    # employers whose site refuses automatic readers, allowed by the owner: by domain
        read_anyway()
        a.only[0] = a.only[0][7:]
        known = {c["domain"].lower(): c for c in load_candidates(Path(a.candidates))}
        with ThreadPoolExecutor(6) as pool:
            found = list(pool.map(find_one, [known.get(d) or {"name": d, "domain": d, "kind": "", "province": ""} for d in a.only]))
        Path(a.out).write_text(json.dumps({"results": found}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return None
    by_name = bool(a.only and a.only[0].startswith("names:"))
    if a.only and (own := re.fullmatch(r"(?:list|names):([a-z0-9_]+)", a.only[0])):
        cands = json.loads(Path(a.candidates).with_name(f"{'names' if by_name else 'candidates'}_{own[1]}.json").read_text(encoding="utf-8"))["candidates"]
        a.only = a.only[1:]
    else:
        cands = load_candidates(Path(a.candidates))
    if a.only:
        cands = [c for c in cands if c["name"] in a.only or c["domain"] in a.only]
    with ThreadPoolExecutor(20 if by_name else 12) as pool:
        results = [r for r in pool.map(find_by_name if by_name else find_one, cands) if r]
    Path(a.out).write_text(json.dumps({"results": results}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = {}
    for r in results:
        for p in r["platforms"][:1] or [{"platform": r["status"]}]:
            counts[p["platform"]] = counts.get(p["platform"], 0) + 1
    lines = ["# Job sites found", "", f"{len(results)} employers checked.", "", "| System | Employers |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(counts.items(), key=lambda x: -x[1])]
    lines += ["", "| Employer | Result | Careers site |", "|---|---|---|"]
    for r in results:
        plat = ", ".join(p["platform"] for p in r["platforms"]) or r["status"]
        lines.append(f"| {r['name']} | {plat} | {r['careers_url'] or ''} |")
    text = "\n".join(lines) + "\n"
    if a.summary:
        Path(a.summary).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    if any(a.startswith(("trial:", "quick:", "texts:")) for a in sys.argv[1:]):       # a trial reads as Collect jobs does,
        from pipeline import scrapling_fetch                                          # with the backup reader after a refusal
        scrapling_fetch.turn_on_backup()
    main()
