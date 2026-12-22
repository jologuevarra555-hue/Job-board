"""Cornerstone OnDemand careers sites (<company>.csod.com/ux/ats/careersite/<n>/home?c=<company>): University of
Saskatchewan, checked 2026-12-21.

The careers site is built inside the browser (its data comes from Cornerstone's servers), so this reader uses the real
browser (pipeline/browser.py) for one visit:
 * the list: sources.json "url", 25 jobs a page; the page's own "Next Page" button is pressed until it stops changing
   the list. Each job is a link .../careersite/<n>/home/requisition/<id>?c=<company>;
 * each job: that link, opened in the same visit: data-tag="ReqTitle", "displayLocationMessage" ("Saskatoon, SK,
   Canada"), "ReqId", "postingDates" ("Posted on: 12/21/2026") and the posting text in .p-view-jobdetailsad
   .p-htmlviewer.
Nothing is typed, submitted or signed in to (some union postings are visible only after signing in: those are not on
the public list and are not read). "canada_only": true keeps only the jobs whose page names a place in Canada (CN also
hires in the US; see listed_jobs.save_in_countries). robots.txt is honoured, including its Crawl-delay (10 seconds at usask.csod.com).
No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .peoplesoft_cg import us_date
from .sf_rmk import CLOSING, canadian_places, parse_date

ROW_LINK = 'a[href*="/requisition/"]'
NEXT_BUTTON = "button.page-nav-caret.next"
MAX_JOBS = 600


def _clean(s) -> str:
    return " ".join((s or "").split())


def parse_list(htmls, list_url) -> list:
    rows, seen = [], set()
    for html in htmls:
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select(ROW_LINK):
            m = re.search(r"/requisition/(\d+)", a["href"])
            title = _clean(a.get_text(" "))
            if not m or not title or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            rows.append({"url": urljoin(list_url, a["href"]), "job_id": m.group(1), "title": title})
    return rows


def parse_job(html: str, job_id: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    def tag(name):
        e = soup.select_one(f'[data-tag="{name}"]')
        return _clean(e.get_text(" ")) if e else None
    title, req = tag("ReqTitle"), tag("ReqId")
    body = soup.select_one(".p-view-jobdetailsad .p-htmlviewer")
    if not title or body is None:
        raise ParseError("job details not found in the page: the site layout may have changed")
    if req and re.sub(r"\D", "", req) != job_id:
        raise ParseError(f"the page is for job {req}, not {job_id}")
    text = html_to_text(str(body))
    posted = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", tag("postingDates") or "")
    out = {"title": title, "text": text or None, "location": tag("displayLocationMessage"),
           "posted_date": us_date(posted.group(1)) if posted else None}
    m = CLOSING.search(text)
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return {k: v for k, v in out.items() if v}


def _crawl_delay(url, default):
    try:
        from ..fetch import _robots_cache, AGENT
        s = urlsplit(url)
        parser = _robots_cache.get((f"{s.scheme}://{s.netloc}", AGENT))
        d = parser.crawl_delay(AGENT) if parser else None
        return max(default, float(d)) if d else default
    except Exception:
        return default


def fetch_source(source, out_root, *, fetch_fn=None, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    visit = visit or browser.visit
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", "robots.txt does not allow reading this careers site. "
                                              "Saved postings were kept unchanged.")
    wait = _crawl_delay(source["url"], max(delay, float(source.get("crawl_delay", 1))))
    try:
        with visit() as v:
            htmls = v.pages(source["url"], wait_for=ROW_LINK, next_button=NEXT_BUTTON, max_pages=40)
            rows = parse_list(htmls, source["url"])
            if not rows:
                return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                                      "Saved postings were kept unchanged.")
            if len(rows) > MAX_JOBS:
                return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                                 "Saved postings were kept unchanged.")

            def read(row):
                if not robots_fn(row["url"]):
                    raise FetchError(f"{row['url']}: blocked by robots.txt")
                sleep(wait)
                job = parse_job(v.html(row["url"], wait_for='[data-tag="ReqTitle"]'), row["job_id"])
                if source.get("canada_only"):
                    place = job.get("location")
                    job["location"] = canadian_places(place)
                    if not job["location"]:
                        raise listed_jobs.Elsewhere([place])
                return job

            # The list has no stated total; a list that stopped early would look shorter, and listed_jobs.save
            # does not trust a list that suddenly halves.
            if source.get("canada_only"):
                return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"],
                                                     complete=True, limit=limit)
            return listed_jobs.save(source, out_root, rows, read=read, complete=True, limit=limit,
                                    parse_errors=(ParseError,))
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
