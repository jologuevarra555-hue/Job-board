"""City of Grande Prairie (https://cityofgp.com/city-government/working-city/job-postings). Checked against the real page
saved on 2026-11-29 (tests/fixtures/grandeprairie_listing.html) and a real posting saved on 2026-12-14
(tests/fixtures/grandeprairie_job1445.md, and the same page read by Scrapling: grandeprairie_job1445.scrapling.md).

The City publishes its open jobs on its own website as a table: Title (a link), Type ("Permanent, Full-time"), Closes
(a <time> element, e.g. "December 4, 2026") and "Apply Now". Both links open the City's applicant portal,
https://cityofgp.startdate.ca/#/career/info/public/<id>, a JavaScript application: a plain download of a posting gets an
empty page. The portal has no robots.txt.

The table is read every run. The posting text is read with Scrapling first (pipeline/scrapling_fetch.py, a free browser on
the GitHub runner), which returns the portal page as Markdown. Firecrawl (pipeline/firecrawl.py) is the last resort, when
Scrapling cannot read a page and the FIRECRAWL_API_KEY secret is set. With neither, the jobs keep the table's details only and show no posting text.
No HTTP happens in this module's parsing (see html_pages.py)."""
import os
import re
import sys
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .. import firecrawl, scrapling_fetch
from ..fetch import SHOWED_CHECK, FetchError
from ..urls import absolute
from .goa_successfactors import parse_long_date
from . import html_pages

JOB_PAGES = False          # True for a run with FIRECRAWL_API_KEY set (set in fetch_source)
PORTAL = "cityofgp.startdate.ca"
PUBLIC = re.compile(r"^/career/info/public/(\d+)$")


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href, base_url):
    """(stable posting address, job id) for a portal link /#/career/info/public/<id>, else None. The id is in the
    address's #fragment, so the address is rebuilt here rather than canonicalised (which drops fragments)."""
    u = urlsplit(absolute(base_url, href))
    if u.scheme != "https" or u.netloc != PORTAL:
        return None
    frag = urlsplit(u.fragment)
    m = PUBLIC.match(frag.path)
    if not m:
        return None
    return f"https://{PORTAL}/#/career/info/public/{m.group(1)}?language=en", m.group(1)


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="views-table")
    if table is None:
        start = " ".join(soup.get_text(" ").split())[:160]
        raise ParseError(f"the job postings table was not found: the page layout may have changed (the page began: {start!r})")
    rows, seen = [], set()
    for tr in table.find_all("tr"):
        cell = tr.find("td", class_="views-field-title")
        a = cell.find("a", href=True) if cell else None
        got = job_link(a["href"], base_url) if a else None
        if not got or got[0] in seen:
            continue
        seen.add(got[0])
        kind = tr.find("td", class_="views-field-field-job-posting-category")
        when = tr.find("td", class_="views-field-field-posted-date")
        closing_text = _clean(when.get_text(" ")) if when else None
        rows.append({"url": got[0], "job_id": got[1], "title": _clean(a.get_text(" ")), "category": None,
                     "employment_status": _clean(kind.get_text(" ")) if kind else None,
                     "closing_text": closing_text or None, "closing_date": parse_long_date(closing_text)})
    return rows


MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
FIELD_NAMES = ("Positions Available", "Closing Date", "Type", "Location", "Remote Option", "Employee Group")


def _plain(line: str) -> str:
    """One Markdown line as plain text: links keep their words, images go, emphasis marks and escapes go."""
    s = MD_LINK.sub(lambda m: m.group(1) if not m.group(0).startswith("!") else "", line)
    s = s.replace("**", "").replace("\\|", "|").replace("\\[", "[").replace("\\]", "]")
    return re.sub(r"\s+", " ", s).strip()


def posting_text(md: str) -> str:
    """The "Detailed Job Description" part of a posting, as plain lines: headings and bold lines become their own line,
    bullets start with "- ", and a bullet's wrapped second line is joined back onto it."""
    start = md.find("## Detailed Job Description")
    if start < 0:
        raise ParseError("the posting's 'Detailed Job Description' was not found: the page may not have finished loading")
    part = md[start + len("## Detailed Job Description"):]
    end = re.search(r"^\* \* \*\s*$|^## About Us\s*$|^\*\*Job Posting Attachments\*\*", part, re.M)
    if end:
        part = part[:end.start()]
    # Markdown: lines run on until a blank line; a bullet ("- ", "1. ") starts a new item; a heading is its own line
    items = []
    for block in re.split(r"\n\s*\n", part):
        for raw in block.splitlines():
            line = raw.strip().rstrip("\\").strip()
            if not line:
                continue
            if re.match(r"^(?:[-*+]|\d+\.)\s+", line) or line.startswith("#") or not items or items[-1][1]:
                items.append([line, line.startswith("#")])
            else:
                items[-1][0] += " " + line
        if items:
            items[-1][1] = True                      # a blank line ends the item
    out = []
    for line, _ in items:
        bullet = re.match(r"^(?:[-*+]|\d+\.)\s+(.*)$", line)
        text = _plain(bullet.group(1) if bullet else line.lstrip("#").strip())
        if text:
            out.append(("- " if bullet else "") + text)
    text = "\n".join(out).strip()
    if len(text) < 80:
        raise ParseError("the posting's description is empty: the page may not have finished loading")
    return text


def _fields(md: str) -> dict:
    """The "Job Information" block: a label line, then its value on the next non-empty line."""
    lines = [l.strip() for l in md.split("## Detailed Job Description", 1)[0].splitlines() if l.strip()]
    got = {}
    for i, l in enumerate(lines):
        if l in FIELD_NAMES and i + 1 < len(lines):
            vals = [v for v in lines[i + 1:i + 3] if v not in FIELD_NAMES]
            if l == "Closing Date":         # the portal repeats the zone name on a line of its own first
                vals = [v for v in vals if re.search(r"\d", v)]
            if vals:
                got[l] = _plain(vals[0])
    return got


def parse_job_page(md, url):
    """A posting as Firecrawl returns it (Markdown) -> the fields html_pages.py expects."""
    titles = [l[2:].strip() for l in md.splitlines() if l.startswith("# ") and "sorry" not in l.lower()]
    if not titles:
        raise ParseError("the posting's title was not found: the page may not have finished loading")
    jid = re.search(r"Job ID\s*#\s*(\d+)", md)
    f = _fields(md)
    text = posting_text(md)
    pay = re.search(r"^Compensation\n(.+)(?:\n(.+))?$", text, re.M)
    salary = None
    if pay:
        salary = pay.group(1) if "$" in pay.group(1) or not (pay.group(2) and "$" in pay.group(2)) \
            else pay.group(1) + " " + pay.group(2).lstrip("- ")
    extra = [f"{k}: {f[k]}" for k in ("Positions Available", "Employee Group", "Remote Option") if f.get(k)]
    return {"title": _clean(titles[0]), "source_job_id": jid.group(1) if jid else None,
            "employment_status": f.get("Type"), "department": None, "classification": None,
            "location": (f.get("Location") or "").replace(" AB", ", AB") or None,
            "salary_text": _clean(salary) if salary else None,
            "closing_date": None, "closing_date_text": f.get("Closing Date"),
            "text": "\n".join(extra + [text])}


PAGE_GONE = {404, 410}      # the posting itself is gone: no point asking the backup


def read_posting(url):
    """A portal posting as Markdown: Scrapling first (free, no limit); Firecrawl only when Scrapling is not available or
    cannot read it, so Firecrawl's monthly pages are kept for the rare page Scrapling fails on. A posting that is gone
    (404) is not asked again of the other reader."""
    first = None
    if scrapling_fetch.ready():
        try:
            return scrapling_fetch.scrape(url)
        except FetchError as e:
            if e.status in PAGE_GONE or not firecrawl.api_key():
                raise
            first = e
    try:
        return firecrawl.scrape(url)
    except FetchError as e:
        raise FetchError(f"Scrapling: {first}; Firecrawl: {e}" if first else str(e), status=e.status)


VERIFYING = re.compile(r"request is being verified|One moment, please", re.I)


def fetch_source(source, out_root, **kw):
    """Reads the City's table; and each posting through Scrapling or, as the last resort, Firecrawl (portal addresses only).
    With neither available the jobs keep the table's details only."""
    global JOB_PAGES
    JOB_PAGES = bool(firecrawl.api_key()) or scrapling_fetch.available() or scrapling_fetch.backup_on()
    scrape = kw.pop("scrape_fn", None) or (firecrawl.scrape if firecrawl.api_key() else None)
    if scrape or scrapling_fetch.backup_on():
        first = kw.get("fetch_fn") or html_pages.default_fetch

        def checked(url, **fkw):
            # The City's site sometimes shows GitHub's computers a "please wait, verifying" page instead of the job
            # table (seen 2026-12-15/16). Scrapling's browser then reads the same public page; Firecrawl only if that
            # fails too (owner approved, inside the monthly ceiling in firecrawl.py).
            try:
                got = first(url, **fkw)
            except FetchError as e:                       # Scrapling's browser met the same page (fetch.py)
                if urlsplit(url).netloc == PORTAL or SHOWED_CHECK not in str(e) or not scrape:
                    raise
                return scrape(url, raw=True)
            if urlsplit(url).netloc != PORTAL and VERIFYING.search(got.body[:5000].decode("utf-8", errors="replace")):
                problem = None
                if scrapling_fetch.backup_on():
                    try:
                        page = scrapling_fetch.render_backup(url, raw=True)
                        if not VERIFYING.search(page.body[:5000].decode("utf-8", errors="replace")):
                            return page
                        problem = "Scrapling also got the verifying page"
                    except FetchError as e:
                        problem = f"Scrapling: {e}"
                if not scrape:
                    raise FetchError(f"{url}: the site showed a robot check ({problem})")
                return scrape(url, raw=True)
            return got
        kw["fetch_fn"] = checked
    if JOB_PAGES:
        plain = kw.get("fetch_fn") or html_pages.default_fetch

        def fetch_fn(url, **fkw):
            return read_posting(url) if urlsplit(url).netloc == PORTAL else plain(url, **fkw)
        kw["fetch_fn"] = fetch_fn
    try:
        return html_pages.fetch_source(sys.modules[__name__], source, out_root, **kw)
    finally:
        JOB_PAGES = False
