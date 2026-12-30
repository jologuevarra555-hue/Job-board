"""City careers sites on HiringPlatform (VidCruiter): <city>.hiringplatform.ca/list/external. One plain web page lists every
open job (a .vidcruiter-job-item each); each job has its own page, /processes/<id>. Written from the City of Barrie's
real pages of 2026-12-22 (tests/fixtures/hiring_platform_*).

The platform's robots.txt allows /list/ and /processes/, and adds that a "noindex" tag on a page overrides that. So a
page that carries the tag is treated as forbidden, except for an employer with "read_anyway" (the City of Maple Ridge has the tag on every page).

The fetching rules (robots.txt, waiting, what counts as closed) are html_pages.fetch_source's, unchanged. No HTTP happens
in the parse functions."""
import re
import time
from dataclasses import replace
from types import SimpleNamespace

from bs4 import BeautifulSoup

from .. import own_scraper
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, same_site
from . import html_pages
from .city_pages import ParseError, _job, _label, _row, _text, _unique, date_in

NEXT = ".paginate a.next_page[href]"
MAX_LIST_PAGES = 20


def noindex(html) -> bool:
    return any("noindex" in (m.get("content") or "").lower() or "none" == (m.get("content") or "").strip().lower()
               for m in BeautifulSoup(html, "html.parser").select('meta[name="robots" i]'))


def parse_listing(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select(".vidcruiter-job-item")
    if not items:
        raise ParseError("the job list was not found: the page layout may have changed")
    if soup.select_one(".paginate a[href]"):           # fetch_source adds the other pages; without them, open jobs would look closed
        raise ParseError("the job list has more than one page, and the others were not read")
    return _unique(_row(a, base_url, **_second_line(item))
                   for item in items if (a := item.select_one('.vidcruiter-job-item-title a[href*="/processes/"]')))


def _second_line(item) -> dict:
    """The line under a job's title: the kind of job (Barrie) or, in Saugeen Shores, "Closing Date: January 22, 2027",
    or both: "Regular Full-Time (CUPE) - Closing January 3, 2027" (Maple Ridge)."""
    text = _text(item.select_one(".vidcruiter-job-item-description-title"))
    if text.lower().startswith("closing date"):
        return {"closing_text": text.partition(":")[2].strip()}
    both = re.fullmatch(r"(.+?)[\s(–-]+Closing:? ([A-Z][a-z]+ \d{1,2}, \d{4})\)?", text)      # Maple Ridge
    if both:
        return {"employment_status": both[1], "closing_text": both[2]}
    return {"employment_status": text or None}


def parse_job_page(html, url):
    body = BeautifulSoup(html, "html.parser").select_one(".vidcruiter-job-board-individual-container")
    head = body.select_one(".vidcruiter-job-board-individual-header") if body else None
    title = _text(head.select_one(".vidcruiter-job-item-title")) if head else ""
    if not title:
        raise ParseError("the job's title was not found in the page: the site layout may have changed")
    place = _text(head.select_one("li")) or None
    for extra in [head, *body.select(".vidcruiter-job-board-apply-now-bottom")]:
        extra.decompose()                              # the title again and the "Apply Now" buttons are not the posting
    text = html_to_text(str(body))
    closing = _label(text, "Application Deadline")
    return _job(title, body, location=place, source_job_id=_label(text, "Posting Number"),
                employment_status=_label(text, "Job Type"), salary_text=_label(text, "Salary Range"),
                closing_date=date_in(closing), closing_date_text=closing)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, **kw):
    def allowed(url, **options):
        page = fetch_fn(url, **options)
        if noindex(page.body) and not own_scraper.on() and not source.get("read_anyway"):      # the owner's rule of 2026-12-24
            raise FetchError("blocked by robots: the page carries a noindex tag, which the site's robots.txt says to follow")
        return page

    def whole_list(url, **options):
        """A long list (Orillia) has more pages: their jobs are added to the first page. When one of them can't be read the
        whole list is not used, because the jobs on it would look closed."""
        page = allowed(url, **options)
        if url != source["url"]:
            return page
        soup = BeautifulSoup(page.body, "html.parser")
        read, more = {url}, soup.select_one(NEXT)
        while more:
            url = absolute(url, more["href"])
            if url in read or not same_site(url, source["url"]) or len(read) >= MAX_LIST_PAGES or not robots_fn(url):
                raise FetchError(f"{url}: the next page of the job list can't be read")
            read.add(url)
            sleep(delay)
            following = BeautifulSoup(allowed(url, expect="html").body, "html.parser")
            soup.select(".vidcruiter-job-item")[-1].insert_after(*following.select(".vidcruiter-job-item"))
            more = following.select_one(NEXT)
        if len(read) == 1:
            return page
        for links in soup.select(".paginate"):
            links.decompose()
        return replace(page, body=str(soup).encode("utf-8"))
    return html_pages.fetch_source(SimpleNamespace(parse_listing=parse_listing, parse_job_page=parse_job_page, ParseError=ParseError),
                                   source, out_root, fetch_fn=whole_list, robots_fn=robots_fn, sleep=sleep, delay=delay, **kw)
