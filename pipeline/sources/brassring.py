"""BrassRing (Kenexa / IBM Talent Gateway) careers sites, sjobs.brassring.com/TGnewUI/Search/Home/Home?partnerid=N&siteid=N:
Halifax Regional Municipality, checked 2026-12-21.

The site is built inside the browser, so this reader uses the real browser (pipeline/browser.py) for one visit:
 * the list: sources.json "url". The home page shows 10 featured jobs; the full list ("27 results") appears after the
   site's own "Job Opportunities" button (sources.json "press_first", #clearResumeJobsBtn) is pressed once. The owner
   allowed that press for Halifax on 2026-12-21; nothing is typed, submitted or signed in to. Longer lists are extended
   with the site's own "Show more jobs" button. Each job is a link a.jobtitle to
   .../HomeWithPreLoad?partnerid=N&siteid=N&PageType=JobDetails&jobid=<id>;
 * each job: that link, opened in the same visit: .jobtitleInJobDetails (title), .position1InJobDetails (the
   requisition number, "12074BR") and .jobdescriptionInJobDetails (the posting text, which states "CLOSING DATE:",
   "SALARY:" and "WORK STATUS:"; every job is in Halifax, the source's default_location).
robots.txt is honoured (sjobs.brassring.com has none: HTTP 404). No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

ROW_LINK = "a.jobtitle[href*='jobid=']"
MORE_BUTTON = "#showMoreJobs"
DETAIL = ".jobdescriptionInJobDetails"
MAX_JOBS = 600
PAY = re.compile(r"\b(?:SALARY|PAY RATE|WAGE|RATE OF PAY)\s*:\s*(.{3,160}?)(?:;|\.\s|\s[A-Z][A-Z /&-]{3,}:|$)")
# "CLOSING DATE: Applications will be received up to 11:59 pm on Monday, December 21, 2026."
HRM_CLOSING = re.compile(r"\bCLOSING DATE\s*:[^.]{0,80}?\b(?:on\s+)?(?:[A-Za-z]+day,?\s*)?"
                         r"([A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4})", re.I)
STATUS = re.compile(r"\bWORK STATUS\s*:\s*(.{3,80}?)(?:\.\s|\.$|\s[A-Z][A-Z /&-]{3,}:|$)")


def _clean(s) -> str:
    return " ".join((s or "").split())


def total(html) -> int | None:
    """The "27 results" count the list states, if shown."""
    m = re.search(r"\b(\d{1,4})\s+results?\b", _clean(BeautifulSoup(html, "html.parser").get_text(" ")), re.I)
    return int(m.group(1)) if m else None


def job_id(href) -> str | None:
    q = parse_qs(urlsplit(href).query)
    jid = (q.get("jobid") or q.get("jobId") or [None])[0]
    return jid if jid and jid.isdigit() else None


def parse_list(htmls, list_url) -> list:
    rows, seen = [], set()
    for html in htmls:
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select(ROW_LINK):
            jid, title = job_id(a["href"]), _clean(a.get_text(" "))
            if not jid or not title or jid in seen:
                continue
            seen.add(jid)
            li = a.find_parent("li")
            req = li.select_one(".position1") if li else None
            row = {"url": urljoin(list_url, a["href"]), "job_id": jid, "title": title}
            if req and _clean(req.get_text()):
                row["req"] = _clean(req.get_text())
            rows.append(row)
    return rows


def parse_job(html: str, row: dict) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one(".jobtitleInJobDetails")
    body = soup.select_one(f".answer{DETAIL}")         # the heading "Job Posting" has the same class
    if title is None or body is None:
        raise ParseError("job details not found in the page: the site layout may have changed")
    req = soup.select_one(".position1InJobDetails")
    req = _clean(req.get_text()) if req else ""
    if row.get("req") and req and req != row["req"]:
        raise ParseError(f"the page is for job {req}, not {row['req']}")
    text = html_to_text(str(body))
    flat = _clean(text)
    out = {"title": _clean(title.get_text(" ")), "text": text or None}
    m = CLOSING.search(flat) or HRM_CLOSING.search(flat)
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    m = PAY.search(flat)
    if m:
        out["salary_text"] = m.group(1).strip()
    m = STATUS.search(flat)
    if m:
        out["employment_status"] = m.group(1).strip()
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, fetch_fn=None, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    visit = visit or browser.visit
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", "robots.txt does not allow reading this careers site. "
                                              "Saved postings were kept unchanged.")
    wait = max(delay, float(source.get("crawl_delay", 1)))
    try:
        with visit() as v:
            htmls = v.pages(source["url"], wait_for=ROW_LINK, next_button=MORE_BUTTON, max_pages=20,
                            press_first=source.get("press_first"))
            rows = parse_list(htmls, source["url"])
            if not rows:
                return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                                      "Saved postings were kept unchanged.")
            if len(rows) > MAX_JOBS:
                return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                                 "Saved postings were kept unchanged.")
            stated = total(htmls[-1])
            if stated is not None and len(rows) < stated:
                return RunResult("parse_failed", f"the list says {stated} jobs but only {len(rows)} could be read. "
                                                 "Saved postings were kept unchanged.")

            def read(row):
                if not robots_fn(row["url"]):
                    raise FetchError(f"{row['url']}: blocked by robots.txt")
                sleep(wait)
                return parse_job(v.html(row["url"], wait_for=DETAIL), row)

            return listed_jobs.save(source, out_root, rows, read=read, complete=stated is not None, limit=limit,
                                    parse_errors=(ParseError,))
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
