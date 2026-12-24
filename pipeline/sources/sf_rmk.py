"""SAP SuccessFactors careers sites (the "Career Site Builder" kind): City of Toronto, Mississauga, Kitchener, London,
Richmond Hill, Halton, Wood Buffalo, Canada Post, Rogers, Hydro One, University of Toronto, NorQuest, ...

These sites all share one layout (the Government of Alberta's site is one too, with its own reader):
 * the job list: <base>/search/?q=&sortColumn=referencedate&sortDirection=desc&startrow=<n>, plain HTML, 25 (sometimes
   10 or 50) jobs a page: rows "tr.data-row" with "a.jobTitle-link", ".jobLocation" and ".jobDate", and the total in
   ".paginationLabel" ("Results 1 - 25 of 137");
 * one job: <base>/job/<slug>/<number>/ with the title (#job-title, [itemprop=title] or h1), the posting text
   (.jobdescription or [itemprop=description]), the location (.jobGeoLocation) and the posting date (#job-date).
   A closing date is read from the posting text when the employer writes one ("Closing Date: January 9, 2027").
sources.json gives "url" (the site's base address, for example https://jobs.toronto.ca/jobsatcity). "location_search"
(optional) fills the site's own location box: "Canada" for Scotiabank and Imperial, which also list jobs abroad.
"date_order": "mdy" (optional) reads closing dates written as numbers, month first (Saskatoon). "sitemap_url": for a
job site shared by several companies (Graham, https://<host>/Graham): the site's own sitemap, of which only the addresses
under "url" are read. "country_in_address": true, for a site whose search for Canada also gives jobs abroad and whose
addresses end with the start of the country ("-Cana/1468683433/", Boehringer Ingelheim). "canadian_addresses": true, with "canada_only": of a long worldwide sitemap (Wipro) only the jobs whose
address ends with a province, "CAN" or a Canadian postal code are opened. "canada_only": true, with
"list": "sitemap" (Teck, Nutrien: jobs in several countries, and the sitemap does not say where): the job page's own
"Location:" line decides, and an address ending in a US ZIP code is not opened at all. CN lists each job in English and in
French under one "Req Id": it is shown once (listed_jobs.save_in_countries); "place_without_label": true for Bombardier, whose
pages give the place on a line of its own. Only /search/ and /job/ pages are
requested. No HTTP happens in the parse functions."""
import html as htmllib
import re
import time
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit

from bs4 import BeautifulSoup

from ..abroad import STATE_CODES
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical
from . import listed_jobs
from .listed_jobs import ParseError

JOB_PATH = re.compile(r"/job/[^/]+/(\d{3,})(?:-[a-z]{2}_[A-Z]{2})?/?$")
CA_CODE = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}      # none is a US state
US_ZIP = re.compile(r"-[A-Z]{2}-\d{5}/\d+/?$")          # /job/Aurora-Co-op-Student-NC-27806/606580217/
# a job's number under its label in any language, at the top of the page: CNH lists each job in six languages ("Identifiant de la
# demande: 5626", "Anf.-Kennung: 5626"), Bausch Health in two
REQUISITION = re.compile(r"(?mi)^[^\n:]{0,30}(?:\bID\b|ident|kennung|requisi|demande|solicitud|requisição)[^\n:]{0,30}:\s*(\d{3,8})\s*$")
# the end of a job's address when it is in Canada: "...-AB/1367232055/", "...-CAN-M5X-1E3/1380146555/", "...-Brit-V6C-2B5/608441517/"
CANADIAN_ADDRESS = re.compile(r"-(?:(?:AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT|CAN)(?:-[A-Z]\d[A-Z][- ]?\d[A-Z]\d)?|[A-Z]\d[A-Z][- ]?\d[A-Z]\d)/\d+/?$")
# the first letter of a Canadian postal code; X is both the Northwest Territories and Nunavut, so it says nothing here
POSTAL_PROVINCE = {"A": "NL", "B": "NS", "C": "PE", "E": "NB", **dict.fromkeys("GHJ", "QC"), **dict.fromkeys("KLMNP", "ON"),
                   "R": "MB", "S": "SK", "T": "AB", "V": "BC", "Y": "YT"}
MAX_LIST_PAGES = 80
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
CLOSING = re.compile(r"(?:closing date|closes|close date|posting end date|deadline(?: to apply)?|apply by|"
                     r"date de fermeture|date limite(?: pour postuler)?)\s*[:\-]?\s*(?:[A-Za-z]+day,?\s*|le\s+)?([A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|"
                     r"\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4})", re.I)
CLOSING_MDY = re.compile(r"closing date\s*:?\s*(\d{1,2})/(\d{1,2})/(20\d\d)\b", re.I)


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else None


def _real_day(m) -> bool:
    try:
        datetime(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        return True
    except ValueError:
        return False


def parse_date(s):
    """'January 9, 2027', 'Jan 9, 2027', '9 January 2027', '2027-01-09' -> '2027-01-09'; anything else -> None."""
    if not s:
        return None
    s = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", s.strip().replace(".", ""))
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s
    m = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", s) or None
    if m:
        mon, day, year = m.group(1), m.group(2), m.group(3)
    else:
        m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3,9}),?\s+(\d{4})", s)
        if not m:
            return None
        day, mon, year = m.groups()
    n = MONTHS.get(mon[:3].lower())
    if not n:
        return None
    try:
        return datetime(int(year), n, int(day)).date().isoformat()
    except ValueError:
        return None


def search_url(base: str, startrow: int, place: str = "") -> str:
    """place: the site's own "Search by location" box ("Canada" for an employer hiring worldwide)."""
    where = f"&locationsearch={quote(place)}" if place else ""
    return f"{base.rstrip('/')}/search/?q={where}&sortColumn=referencedate&sortDirection=desc&startrow={startrow}"


NO_JOBS = re.compile(r"There are currently no open positions|Il n.y a actuellement aucun poste", re.I)


def parse_listing(html: str, page_url: str) -> tuple:
    """(rows, total the site states)."""
    soup = BeautifulSoup(html, "html.parser")
    host = urlsplit(page_url).hostname
    rows = []
    for tr in soup.select("tr.data-row") or soup.select("li.job-tile, div.job-tile"):
        a = tr.select_one("a.jobTitle-link[href]") or tr.select_one("a[href*='/job/']")
        if not a:
            continue
        url = canonical(absolute(page_url, a["href"]))
        m = JOB_PATH.search(urlsplit(url).path)
        if not m or urlsplit(url).hostname != host:
            continue
        rows.append({"url": url, "job_id": m.group(1), "title": _t(a),
                     "location": _t(tr.select_one(".jobLocation")), "posted_date": None,
                     # Manitoba's health regions share one site: the "Facility" column says whose job it is
                     "department": _t(tr.select_one(".jobFacility")) or None})
    total = None
    label = soup.select_one(".paginationLabel")
    if label:
        m = re.search(r"(\d[\d,]*)\D+(\d[\d,]*)\D+(?:of|de|sur)\D+(\d[\d,]*)", _t(label))
        if m:
            total = int(m.group(3).replace(",", ""))
    if not rows and NO_JOBS.search(soup.get_text(" ", strip=True)):
        return [], 0                     # the site says plainly that nothing is open right now
    if not rows and total is None and not soup.select_one("#searchresults, .searchResults, #job-table"):
        raise ParseError("this doesn't look like a SuccessFactors job list: the site layout may have changed")
    return rows, total


def _fact(text: str, *labels):
    """The value after "Label:" in the job's own text, on the same line or the next; "| more" lines belong to it."""
    m = re.search(rf"(?mi)^(?:{'|'.join(labels)})\s*:\s*([^\n:]+(?:\n\|[^\n:]+)*)$", text)
    return " ".join(m.group(1).split()) if m else None


PLACE_LINE = re.compile(r"(?m)^([^\n:]{2,60}, (?:(?:[A-Z]{2,3}, )?[A-Z]{3}(?:, [A-Z\d][A-Z\d -]{2,9})?|[A-Z]{2} (?:Canada|United States)))$")


def _bare_place(facts: str):
    """Bombardier writes the place without a label, right above the posting: 'Dorval, QC, CAN, H4S 1Y9', one line each.
    Graham the same: 'Calgary, AB Canada'."""
    return " | ".join(PLACE_LINE.findall(facts[:600])) or None


def _region_in_address(url: str, title: str):
    """Some of Graham's pages name no place, but their address ends in the province or state: "/job/Saskatoon-HSE-Administrator-
    Industrial-SK/1451945500/" -> "Saskatoon, SK, CAN", "/job/Lima-HSE-Coordinator-OH/1451810600/" -> "OH, USA". Else None."""
    m = re.search(r"/job/([^/]+)-([A-Z]{2})/\d+/?$", unquote(url or ""))
    if not m or m.group(2) not in CA_CODE | STATE_CODES:
        return None
    if m.group(2) in STATE_CODES:
        return f"{m.group(2)}, USA"
    slug, words = (re.sub(r"[^\w']+", "-", x or "").strip("-") for x in (m.group(1), title))
    cut = slug.lower().find(f"-{words.lower()}") if words else -1
    return f"{slug[:cut].replace('-', ' ')}, {m.group(2)}, CAN" if cut > 0 else f"{m.group(2)}, CAN"


def posting_dates(facts: str):
    """(start, end, the end as written) from CN's "Posting Start Date: 12/16/26" and "Posting End Date: 12/22/2026 12:59 AM
    EST" lines, month first (its French pages write the start as 2026-12-16)."""
    def day(*labels):
        m = re.search(rf"(?mi)^(?:{'|'.join(labels)})\s*:\s*((?:(\d{{1,2}})/(\d{{1,2}})/(?:20)?(\d\d)\b|(20\d\d-\d\d-\d\d))[^\n]*)$", facts)
        if not m:
            return None, None
        iso = m.group(5) or f"20{m.group(4)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        try:
            return datetime.strptime(iso, "%Y-%m-%d").date().isoformat(), m.group(1).strip()
        except ValueError:
            return None, None
    start, _ = day("Posting Start Date", "Date de début de la publication")
    end, written = day("Posting End Date", "Date de fin de la publication")
    if start and end and end < start:            # seen on CN: posted December 10, "end date" November 30, still listed
        end = written = None
    return start, end, written


def canadian_places(place: str) -> str:
    """'Calgary, AB, CAN, T2J 7E8 | Reno, NV, USA, 89501' -> 'Calgary, AB': the places in Canada, without country and
    postal code; '' when the line names other countries only. CN writes 'Aldershot - ON, Homewood - IL' and
    'Montreal HQ - QC' (its head office). A line that is no place raises ParseError."""
    dashed = [re.fullmatch(r"\s*(\S.*?)\s+-\s+([A-Z]{2})\s*", p) for p in (place or "").split(",")]
    if all(dashed):
        return "; ".join(dict.fromkeys(f"{re.sub(r' HQ$', '', m.group(1))}, {m.group(2)}" for m in dashed if m.group(2) in CA_CODE))
    if "," not in (place or ""):
        raise ParseError("the job page does not say in which country the job is")
    found = [m.group(1) for p in place.split("|") if (m := re.match(r"\s*(.*?),?\s*\b(?:Canada|CAN)\b", p, re.I)
                                                      or re.match(rf"\s*(.*?, (?:{'|'.join(sorted(CA_CODE))})), CA\b", p))]
    return "; ".join(dict.fromkeys(f or "Canada" for f in found))


def in_canada(feed_place: str) -> bool:
    """Whether a place from a sitemap that is a job feed is in Canada. The country's code always stands last, before a
    postal code if there is one: "Toronto, ON, CA, M5H 0A9", "Republic, WA, US", "CL" (Kinross, Colgate, Cascades)."""
    parts = [p.strip() for p in (feed_place or "").split(",") if p.strip() and not re.search(r"\d", p)]
    return bool(parts) and parts[-1].upper() in ("CA", "CAN", "CANADA")


def _written_place(text: str):
    """"Location: Victoria, BC" at the start of a line of the posting (BC Transit, whose site gives no place). Only a town
    with its province counts: Bombardier writes "Location: Global 7500/8000"."""
    m = re.search(rf"(?m)^Location\s*:\s*([A-Z][A-Za-zÀ-ÿ .'’-]{{1,40}}, ({'|'.join(sorted(CA_CODE))}))\s*$", text or "")
    return m.group(1) if m else None


# some sites end the address with the first four letters of the country: ".../job/Burlington%2C-CA-Brand-Manager-Cana/1468683433/"
# (Boehringer Ingelheim; "Fremont%2C-CA-...-Unit" is in California)
IN_CANADA = re.compile(r"/job/([^/]+)-(Cana)/\d+/?$")


def _place_in_address(url: str, title: str):
    """These sites build a job's address as town, title, province, postal code: ".../job/Saanichton-Member-Services-
    Representative-Brit-V8M-2H8/1459783700/" -> "Saanichton, BC". For employers that show the town nowhere else (Coast
    Capital). Only with a Canadian postal code at the end and the page's own title after the town; else None."""
    m = re.search(r"/job/([^/]+)-([ABCEGHJ-NPRSTVY])\d[A-Z]-?\d[A-Z]\d/\d+/?$", unquote(url or "")) or \
        IN_CANADA.search(unquote(url or ""))
    words = lambda s: re.sub(r"[^\w]+", "-", s or "").strip("-").lower()
    at = f"-{words(title)}-"
    slug = re.sub(r"[^\w']+", "-", m.group(1)) if m else ""
    cut = f"{slug.lower()}-".find(at) if words(title) else -1
    if cut < 1 and slug:                                # Olymel writes signs its own way: "Directeur.trice" -> "Directeur_trice", "Cariste/Manoeuvre" -> "CaristeManoeuvre"
        plain = [(i, c.lower()) for i, c in enumerate(slug) if c.isalnum()]
        name = "".join(c.lower() for c in title or "" if c.isalnum())
        n = "".join(c for _, c in plain).find(name) if name else -1
        cut = plain[n][0] - 1 if n > 0 and slug[plain[n][0] - 1] == "-" else -1
    if cut < 1:
        return None
    if m.re is IN_CANADA:
        return re.sub(r",? CA$", "", re.sub(r"[-,\s]+", " ", unquote(m.group(1)))[:cut]).strip() + ", Canada"
    province = POSTAL_PROVINCE[m.group(2)]
    town = re.sub(rf" {province}$", "", slug[:cut].replace("-", " "))        # Deloitte: "Toronto-ON-<title>-ON-M5H-0A9"
    town = re.sub(r"\b(John)(?: apos)? s$", r"\1's", town.replace("_", "."))         # "St_-John-apos-s"
    return f"{town.title() if town.isupper() else town}, {province}"


def parse_job_page(html: str, url: str, date_order: str = "") -> dict:
    """date_order "mdy": this employer writes its closing dates as numbers, month first ("Closing Date: 12/31/2026",
    Saskatoon). Never guessed: without it such a date is left as text."""
    soup = BeautifulSoup(html, "html.parser")
    # some layouts cut the posting into several description blocks, and Teck's repeats them all (wide and narrow screens)
    blocks = soup.select(".jobdescription")[:1] or [
        d for d in soup.select("[itemprop=description]") if not d.find_parent(attrs={"itemprop": "description"})]
    if not any(_t(b) for b in blocks):       # ENGIE and Louisiana-Pacific (2026-12-24): no part is called the description; the page is a
        parts = [d for d in soup.select(".joblayouttoken") if not d.select_one("h1")]      # row of parts, the long ones are the posting
        blocks = [d for d in parts if len(_t(d)) > 200] + [d for d in parts if len(_t(d)) <= 200 and re.search(r"(?i)\b(?:salary|pay)\b.*\d", _t(d))]
    desc = blocks[0] if blocks else None
    title = _t(soup.select_one("#job-title") or soup.select_one("[itemprop=title]") or soup.select_one("h1"))
    if not title and desc is not None:       # Saskatoon's pages have no heading, only the page's own og:title
        og = soup.select_one('meta[property="og:title"]')
        title = " ".join((og.get("content") or "").split()) if og else None
    title = re.sub(r"^Job Title\s*:\s*(?=\S)", "", title or "")                 # Herc Rentals writes the label into the heading
    if desc is None or not title:
        raise ParseError("job details not found in the page: the site layout may have changed")
    text = "\n".join(t for t in dict.fromkeys(html_to_text(str(b)) for b in blocks) if t)
    m = CLOSING.search(text)
    closing_text = m.group(0).strip() if m else None
    closing = parse_date(m.group(1)) if m else None
    if not m and date_order == "mdy" and (m := CLOSING_MDY.search(text)):
        closing_text = m.group(0).strip()
        closing = parse_date(f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}") if _real_day(m) else None
    meta = {x.get("itemprop"): x.get("content") for x in soup.select("meta[itemprop]") if x.get("content")}
    posted = _t(soup.select_one("#job-date")) or meta.get("datePosted")
    posted = parse_date(re.sub(r"^Date:?\s*", "", posted or "", flags=re.I)) if posted else None
    if closing and posted and closing < posted:      # a typing mistake (IESO: posted December 2026, closing January 2026)
        closing = None
    return {
        "title": title,
        "location": _t(soup.select_one(".jobGeoLocation")) or _t(soup.select_one("[itemprop=jobLocation]")) or _written_place(text)
        or _place_in_address(url, title),
        "posted_date": posted,
        "closing_date": closing,
        "closing_date_text": closing_text,
        "text": text[:listed_jobs.MAX_CHARS] or None,
    }


def _tag(item, name):
    m = re.search(rf"<{name}>(.*?)</{name}>", item, re.S)
    if not m:
        return None
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
    return htmllib.unescape(v).strip() or None


def parse_sitemap(body: bytes, base: str) -> list:
    """The site's public sitemap (<base>/sitemap.xml). Newer SuccessFactors sites fill their search page in the browser,
    but publish every open job here: either as a feed with each posting's full text (<item>, seen on Deloitte and
    Hydro-Québec, 2026-12-16) or as a plain list of job addresses (<url><loc>, seen on Kitchener)."""
    xml = body.decode("utf-8", errors="replace")
    host = urlsplit(base).hostname
    rows, seen = [], set()
    if "<item>" in xml:
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
            url, title = _tag(item, "link"), _tag(item, "title")
            if not url or not title:
                continue
            url = canonical(url)
            m = JOB_PATH.search(urlsplit(url).path)
            if not m or urlsplit(url).hostname != host or url in seen:
                continue
            seen.add(url)
            place = _tag(item, "g:location")
            if place:                                   # "Analyst (Toronto, ON, CA, M5H 0A9)" -> "Analyst"
                title = re.sub(r"\s*\([^()]*\)\s*$", "", title) or title
            # g:expiration_date is the feed's default (one date for every job, 30 days ahead), not a deadline: only a
            # closing date the employer writes in the posting counts.
            text = html_to_text(_tag(item, "description") or "") or None
            m2 = CLOSING.search(text or "")
            rows.append({"url": url, "job_id": _tag(item, "g:id") or m.group(1), "title": title, "location": place,
                         "posted_date": None, "closing_date": parse_date(m2.group(1)) if m2 else None,
                         "closing_text": m2.group(0) if m2 else None, "text": text})
        return rows
    if "<urlset" in xml:
        for loc in re.findall(r"<loc>(.*?)</loc>", xml, re.S):
            url = canonical(htmllib.unescape(loc.strip()))
            m = JOB_PATH.search(urlsplit(url).path)
            if m and urlsplit(url).hostname == host and url not in seen:
                seen.add(url)
                slug = urlsplit(url).path.rstrip("/").split("/")[-2]      # until the job page is read
                rows.append({"url": url, "job_id": m.group(1), "title": unquote(slug).replace("-", " "),
                             "title_from_address": True, "location": None, "posted_date": None})
        return rows
    raise ParseError("the SuccessFactors sitemap is neither a job feed nor a list of job addresses: the site may have changed")


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    base = source["url"]

    def read(row):
        page = get(row["url"], expect="html")
        return parse_job_page(page.body.decode("utf-8", errors="replace"), row["url"], source.get("date_order", ""))

    def read_canadian(row):
        page = get(row["url"], expect="html")
        html = page.body.decode("utf-8", errors="replace")
        job = parse_job_page(html, row["url"], source.get("date_order", ""))
        soup = BeautifulSoup(html, "html.parser")
        facts = html_to_text(str(soup.select_one(".job") or ""))
        # Bombardier's own text can say "Location: Global 7500/8000" (an aircraft), so there the bare line is the only one used
        place = _bare_place(facts) if source.get("place_without_label") else \
            _fact(facts, "Location", "Job Location", "Ubicación", "Emplacement de l.emploi")
        place = place or _region_in_address(row["url"], job.get("title"))
        try:
            job["location"] = canadian_places(place)
        except ParseError:          # Eldorado Gold: "Vancouver, Brit, V6C 2B5", no country; the address ends in a Canadian postal code
            job["location"] = _place_in_address(row["url"], job.get("title")) if source.get("canadian_addresses") else None
            if not job["location"]:
                raise
        if not job["location"]:
            raise listed_jobs.Elsewhere([place])
        job["employment_status"] = _fact(facts, "Job Type", "Employment Type")
        start, end, written = posting_dates(facts)
        if start:
            job["posted_date"] = start
        if end and not job["closing_date"]:
            job["closing_date"], job["closing_date_text"] = end, written
        requisition = _fact(facts, "Req Id", "Requisition ID", "ID de dem\\.", "ID de la réquisition") or \
            (m.group(1) if (m := REQUISITION.search(facts[:800])) else None)
        if requisition:
            job["requisition"], job["language"] = requisition, (soup.html.get("lang") or "")[:2].lower() if soup.html else ""
        return job

    if source.get("list") == "sitemap":          # sites whose search page is filled in by the browser
        try:
            got = get(source.get("sitemap_url") or base.rstrip("/") + "/sitemap.xml")
            rows = parse_sitemap(got.body, base)
            if source.get("sitemap_url"):                 # a sitemap shared by several companies: only this one's part
                rows = [r for r in rows if r["url"].startswith(base.rstrip("/") + "/")]
        except (FetchError, ParseError) as e:
            kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
            return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
        if source.get("canada_only"):
            # a feed names each job's place, and its jobs are never opened: that place decides
            rows = [r for r in rows if (in_canada(r["location"]) if r["location"] else not US_ZIP.search(r["url"]))]
            if source.get("canadian_addresses"):          # Wipro: 6,199 jobs, 20 of them here. The others are not opened
                rows = [r for r in rows if CANADIAN_ADDRESS.search(unquote(r["url"]))]
            if not rows:
                return RunResult("no_postings_found", "The site lists no jobs in Canada. Not treating that as 'all closed'. "
                                                      "Saved postings were kept unchanged.")
            return listed_jobs.save_in_countries(source, out_root, rows,
                                                 read=read_canadian, wanted=["Canada"], listing_sha=got.sha256,
                                                 complete=True, limit=limit)
        return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=True, limit=limit,
                                note="" if rows else f"{source['company']} has no open jobs right now.")
    rows, seen, total, complete, sha, step = [], set(), None, True, None, 25
    startrow = 0
    for n in range(MAX_LIST_PAGES):
        url = search_url(base, startrow, source.get("location_search", ""))
        try:
            page = get(url, expect="html")
            got, stated = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or url)
        except (FetchError, ParseError) as e:
            if n == 0:
                kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        sha = sha or page.sha256
        total = total if total is not None else stated
        if n == 0 and got:
            step = len(got)              # the site's own page size (10, 25 or 50)
        new = [r for r in got if r["url"] not in seen]
        seen.update(r["url"] for r in new)
        rows.extend(new)
        startrow += step
        if not new or (total is not None and len(rows) >= total) or (limit and len(rows) >= limit):
            break
    else:
        complete = False
    if not rows and total == 0 and complete:      # the site says plainly that no jobs are open right now
        return listed_jobs.save(source, out_root, [], listing_sha=sha, complete=True, limit=limit,
                                note=f"{source['company']} has no open jobs right now.")
    if not rows:
        return RunResult("no_postings_found", "The job list loaded but held no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if total and len(rows) < total * 0.95:
        complete = False
    if source.get("location_search") == "Canada":       # Under Armour's search for Canada also shows a shop in Mercedes, Texas
        rows = [r for r in rows if not US_ZIP.search(r["url"])]
    if source.get("country_in_address"):                # Boehringer's search for Canada gives 44 jobs, 39 of them in California, Buenos Aires...
        rows = [dict(r, location=r.get("location") or _place_in_address(r["url"], r["title"])) for r in rows
                if IN_CANADA.search(unquote(r["url"]))]
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit)
