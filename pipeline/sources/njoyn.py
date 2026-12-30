"""Njoyn careers sites (<client>.njoyn.com or clients.njoyn.com): City of Abbotsford, Vaughan, Oshawa, Airdrie, Fort
Saskatchewan, Spruce Grove, St. John's, Saint John, Port Coquitlam, Prince Albert, Sturgeon County, Carleton, Queen's.

Checked against real pages on 2026-12-15 (tests/fixtures/njoyn_*):
 * the job list: <path>/xweb.asp?page=joblisting&CLID=<n>&lang=1 is one HTML table (#searchtable) with every open job:
   the job number links to the job (Page=JobDetails&Jobid=J1226-0268&BRID=466579); the other columns (named in the table
   head) are the title, category, job type, date posted and closing date;
 * one job: <path>/xweb.asp?clid=<n>&Page=JobDetails&Jobid=<job>&BRID=<n>&lang=1 (without the session token the site
   adds to its own links: the page opens the same). Its text has labelled lines: "Job Type:", "Salary:", "Date Posted:",
   "Closing Date:", ...
CGI (checked 2026-12-23) shows its list in its own table (table.table-result-search), 50 jobs a page, "Page 1 of 7", with the
town and the country of each job. sources.json: "country": "CA" keeps the rows of that country only (CGI hires around the
world; the address of its Canadian careers page already asks for Canada, this makes sure).
sources.json gives "url" (the job list address). No HTTP happens in the parse functions."""
import re
import time
import unicodedata
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .municipal_network import _day as french_date
from .sf_rmk import parse_date as long_date

KEEP = ("ntkn", "clid", "page", "jobid", "brid", "lang")       # the parts of a job address that matter (no session token)
MAX_LIST_PAGES = 60
LABELS = ("Job Number", "Job Title", "Position ID", "Competition Number", "Position Title", "Min Salary", "Max Salary",
          "Job Type", "Job Category", "Department", "Number of Positions",
          "Number Of Positions", "Date Posted", "Closing Date", "Salary", "Hours of work", "Union", "Physical Location",
          "Location", "Subgroup", "City", "Posting Date", "Employment Type",
          "Job #", "Salary/Wage",                              # St. Albert, 2026-12-30
          # the French pages of CECCE, Ottawa's French Catholic school board, 2026-12-25
          "No. de concours", "Titre du poste", "Type de poste", "Unité administrative", "Emplacement du poste", "Date d'affichage",
          "Date de fin d'affichage", "Salaire")
# Employers name the same lines differently ("Job Number", "Position ID", "Competition number"), in any letter case.
LABEL_RE = re.compile(r"(?mi)^\s*(" + "|".join(re.escape(x) for x in LABELS) + r")\s*:\s*(.+?)\s*$")
SAME = {"position id": "job number", "job #": "job number", "salary/wage": "salary", "competition number": "job number", "position title": "job title",
        "posting date": "date posted", "employment type": "job type",
        "no. de concours": "job number", "titre du poste": "job title", "type de poste": "job type", "unité administrative": "department",
        "emplacement du poste": "physical location", "date d'affichage": "date posted", "date de fin d'affichage": "closing date",
        "salaire": "salary", "numéro du poste": "job number", "lieu d'affichage": "physical location", "domaine d'emploi": "job category",
        "direction": "department", "date de retrait": "closing date"}


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else None


def _plain(s):
    """"Montréal" and "Montreal" are one town."""
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().strip().lower()


def _kind(s):
    """The job type, unless it is one of the employer's own codes (Gatineau: "A", "L", "BDC")."""
    return None if re.fullmatch(r"[A-Z]{1,3}", s or "") and s not in ("FT", "PT") else s


def njoyn_date(s):
    """'December 3, 2026' -> '2026-12-03'; '15/12/26' (day/month/year, as Njoyn writes it) -> '2026-12-15'."""
    s = (s or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        y = y + 2000 if y < 100 else y
        try:
            return datetime(y, mo, d).date().isoformat()
        except ValueError:
            return None
    return long_date(s) or french_date(s)


def job_url(href: str, list_url: str) -> str:
    """The job's address without the session token, in a fixed order (it identifies the job from run to run)."""
    s = urlsplit(list_url)
    h = urlsplit(href)
    path = h.path if h.path.startswith("/") else s.path.rsplit("/", 1)[0] + "/" + h.path
    q = {k.lower(): v for k, v in parse_qsl(h.query, keep_blank_values=True)}
    if "clid" not in q:                     # CIBC Mellon's links leave out whose job it is; without it the page stays empty
        q.update({k.lower(): v for k, v in parse_qsl(s.query) if k.lower() in ("clid", "lang")})
    parts = [(k if k != "jobid" else "Jobid", q[k]) for k in KEEP if k in q]
    parts = [("Page", v) if k == "page" else (k, v) for k, v in parts]
    return urlunsplit(("https", s.netloc, path, urlencode(parts), ""))


def parse_listing(html: str, list_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("#searchtable") or soup.select_one("table.table-result-search")
    if table is None and re.search(r"There are currently no positions posted", soup.get_text(" ")):
        return []                       # Wellington-Dufferin-Guelph Public Health: no table at all when nothing is open
    if table is None:
        raise ParseError("the Njoyn job table (#searchtable) was not found: the site layout may have changed")
    heads = [_t(th).lower() for th in table.select("thead th")]

    def col(*names):
        return next((i for i, h in enumerate(heads) if any(n in h for n in names)), None)
    c_title, c_cat, c_type = col("title", "titre"), col("category", "catégorie"), col("job type")
    c_dept, c_post, c_close = col("department"), col("posted", "posting"), col("closing", "clôture")
    c_city, c_country = (next((i for i, h in enumerate(heads) if h == n), None) for n in ("city", "country"))
    rows = []
    for tr in table.select("tbody tr"):
        a = tr.select_one("a[href*='JobDetails'], a[href*='jobdetails']")
        tds = tr.find_all("td")
        if not a or not tds:
            continue
        url = job_url(a["href"], list_url)
        q = {k.lower(): v for k, v in parse_qsl(urlsplit(url).query)}
        cell = lambda i: _t(tds[i]) if i is not None and i < len(tds) else None   # noqa: E731
        closing_text = cell(c_close)
        # St. Albert: the title is a link, the kind of work and the department stand under it in the same cell
        linked = _t(a) if c_title is not None and c_title < len(tds) and a in tds[c_title].find_all("a") and tds[c_title].find("br") else None
        rows.append({"url": url, "job_id": q.get("jobid"), "title": linked or cell(c_title) or _t(a),
                     "category": cell(c_cat), "employment_status": _kind(cell(c_type)), "department": cell(c_dept),
                     "posted_date": njoyn_date(cell(c_post)), "closing_date": njoyn_date(closing_text),
                     "closing_text": closing_text})
        if c_country is not None:                       # CGI: "Montréal, Québec" are two towns; the row names its countries
            # (kept apart from "location", which the job page gives with the province: a later list must not shorten it)
            rows[-1]["towns"] = [t.strip() for t in (cell(c_city) or "").split(",") if t.strip()]
            rows[-1]["countries"] = [cell(c_country) or "", *(tr.get("countryids") or "").split(",")]
    return rows


def page_count(html: str) -> int:
    """How many pages the list has: "Page 1 of 61" beside the NEXT link (CGI); every other employer shows all jobs at once."""
    m = re.search(r"\bPage\s+\d+\s+of\s+(\d+)\b", BeautifulSoup(html, "html.parser").get_text(" "))
    return int(m.group(1)) if m else 1


def cgi_job(section, html: str) -> dict:
    """CGI's own job page: a head with "Main location: Canada, Quebec, Montréal" and the like, then the text in blocks.
    The page's "validThrough" is a date the system sets by itself (65 days on), so it is not taken as a closing date."""
    facts = {}
    for name in section.select("header span.bolder"):
        value = name.find_next_sibling("span")
        facts[(_t(name) or "").rstrip(": ").lower()] = _t(value)
    content = section.select_one(".job-posting-content")
    if content is None or not _t(section.select_one("header h1")):
        raise ParseError("CGI's job title or text was not found: the site layout may have changed")
    for junk in content.select("script, style, .video-wrapper, .cgi-gdpr-notice"):
        junk.decompose()
    place = [p.strip() for p in (facts.get("main location") or "").split(",") if p.strip()]
    posted = re.search(r'"datePosted"\s*:\s*"(\d{4}-\d\d-\d\d)', html)
    return {
        "title": _t(section.select_one("header h1")),
        "employment_status": facts.get("employment type"),
        "category": facts.get("category"),
        "location": ", ".join(reversed(place[1:])) or None,        # "Montréal, Quebec"
        "posted_date": posted.group(1) if posted else None,
        "text": html_to_text(str(content))[:listed_jobs.MAX_CHARS] or None,
    }


def parse_job_page(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("section.job-desc .job-posting-content"):
        return cgi_job(soup.select_one("section.job-desc"), html)
    for t in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        t.decompose()
    boxes = soup.select(".njnPageSection, .NjnContentContainer, #njnMainContent, .njnContentContainer") or soup.select(
        ".side-nav-content .widget-container")       # CIBC Mellon's own frame around the job
    if not boxes:
        raise ParseError("the Njoyn job text was not found: the site layout may have changed")
    box = max(boxes, key=lambda b: len(b.get_text()))
    for junk in box.select("#agreementsection, .njnbreadcrumb, .a2a_kit, .donotprint, #njnMenuContainer, "
                            "#njnMobileMenuContainer, .njnMenuContainer, #preq"):     # #preq: the application form's questions (St. Albert)
        junk.decompose()
    text = html_to_text(str(box))
    text = re.sub(r"(?m)^\s*To display this page you need a browser with JavaScript support\.\s*$\n?", "", text).strip()
    labels = {}
    for k, v in LABEL_RE.findall(text.replace("\u2019", "'")):
        k = SAME.get(k.lower(), k.lower())
        labels.setdefault(k, v)
    for k, v in zip(soup.select(".tombstonelabel"), soup.select(".tombstonevalue")):     # label and answer in two boxes (INSPQ, 2026-12-29)
        k = _t(k).replace("\u2019", "'").rstrip(" :").lower()
        labels.setdefault(SAME.get(k, k), _t(v))
    if not labels.get("salary") and labels.get("min salary"):
        labels["salary"] = " - ".join(x for x in (labels.get("min salary"), labels.get("max salary")) if x)
    if not labels.get("job number") and not labels.get("job title"):
        raise ParseError("the job's labelled lines (Job Number, Job Title) were not found: the layout may have changed")
    closing = labels.get("closing date")
    place = labels.get("physical location") or labels.get("location") or labels.get("city")
    if re.fullmatch(r"\d+ [^,]*", place or ""):              # only a street ("5 St. Anne Street"): it names no town
        place = None
    return {
        "title": labels.get("job title"),
        "employment_status": _kind(labels.get("job type")),
        "category": labels.get("job category"),
        "department": labels.get("department"),
        "salary_text": labels["salary"] if re.search(r"\d", labels.get("salary") or "") else None,      # "- /heure": nothing filled in
        "location": place,
        "posted_date": njoyn_date(labels.get("date posted")),
        "closing_date": njoyn_date(closing),
        "closing_date_text": closing,
        "text": text[:listed_jobs.MAX_CHARS] or None,
    }


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
        html = page.body.decode("utf-8", errors="replace")
        rows, complete = parse_listing(html, source["url"]), True
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    seen = {r["url"] for r in rows}
    for n in range(2, min(page_count(html), MAX_LIST_PAGES) + 1):
        try:
            more = parse_listing(get(f"{source['url']}&pn={n}", expect="html").body.decode("utf-8", errors="replace"), source["url"])
        except (FetchError, ParseError):
            complete = False            # a later page failed: keep what was read, mark nothing closed
            break
        new = [r for r in more if r["url"] not in seen]
        if not new:                     # the site gave the same page again: the rest of the list was not seen
            complete = False
            break
        seen.update(r["url"] for r in new)
        rows.extend(new)
    if source.get("country"):
        names = {source["country"], {"CA": "Canada"}.get(source["country"])}
        rows = [r for r in rows if names & set(r.get("countries") or ())]
    if not rows:
        return RunResult("no_postings_found", "The job list loaded but held no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        p = get(row["url"], expect="html")
        job = parse_job_page(p.body.decode("utf-8", errors="replace"), row["url"])
        if row.get("towns"):                            # the page names the main town only; the list names them all
            main = _plain((job.get("location") or "").split(",")[0])
            job["location"] = "; ".join(filter(None, [job.get("location"), *(t for t in row["towns"] if _plain(t) != main)]))
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, complete=complete, limit=limit)
