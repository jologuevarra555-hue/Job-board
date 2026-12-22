"""Dayforce careers sites (https://jobs.dayforcehcm.com/<language>/<client>/<board>/jobs): Town of Cochrane, Rocky View
County, Town of Canmore, Town of Morinville, City of Brandon, WestJet. Checked against the real pages on 2026-12-21.

How it works:
 * the job LIST is only built inside a browser (its data needs a token the page itself issues), so it is read with a real
   browser (pipeline/browser.py, the owner's choice on 2026-12-21): the list page, then each further page through the
   page's own "next page" button. Only the links to job pages are taken from it: <language>/<client>/<board>/jobs/<id>.
 * each JOB page is ordinary HTML and is read without a browser: the page carries the job in its __NEXT_DATA__ block
   (dehydratedState query "jobs"): title, requisition number, posting and expiry times, locations, pay attributes, and the
   description (header, body, footer).
sources.json gives "url" (the list page). robots.txt is honoured; apply, sign-in and account pages are never opened.
No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from ..abroad import names_canada
from ..locations import province
from . import listed_jobs

LIST_LINK = 'a[href*="/jobs/"]'
NEXT_BUTTON = "li.ant-pagination-next:not(.ant-pagination-disabled)"
MAX_JOBS = 2000


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_path(list_url: str) -> re.Pattern:
    """Job pages of this board only: /<language>/<client>/<board>/jobs/<id>. The language can be another one than the list's, or
    missing: some boards send every visitor on to their own language ("/en-US/acces/..." opens "/en-CA/acces/...")."""
    path = urlsplit(list_url).path.rstrip("/")
    if not path.endswith("/jobs"):
        raise ValueError(f'"url" must be the board\'s /jobs page, not {list_url}')
    board = re.sub(r"^/[a-z]{2}-[a-z]{2}(?=/)", "", path, flags=re.I)
    return re.compile(r"^(?:/[a-z]{2}-[a-z]{2})?" + re.escape(board) + r"/(\d+)/?$", re.I)


def parse_list(html_pages, list_url: str) -> list:
    """[{'url', 'job_id', 'title'}] from the rendered list page(s); links to other boards or pages are ignored."""
    pattern, host = job_path(list_url), urlsplit(list_url).netloc
    rows, seen = [], set()
    for html in html_pages:
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.find_all("a", href=True):
            url = canonical(a["href"] if a["href"].startswith("http") else f"https://{host}{a['href']}")
            s = urlsplit(url)
            m = pattern.match(s.path)
            if s.netloc != host or not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            title = _clean(a.get_text(" "))
            title = re.sub(r"^Read more about\s+|,\s*Req#.*$|^Read More$", "", title, flags=re.I).strip()
            rows.append({"url": url, "job_id": m.group(1), "title": title or f"Job {m.group(1)}"})
    return rows


def _job_data(html: str):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return None
    for q in ((data.get("props") or {}).get("pageProps") or {}).get("dehydratedState", {}).get("queries", []):
        if (q.get("queryKey") or [None])[0] == "jobs":
            return (q.get("state") or {}).get("data")
    return None


def parse_job_page(html: str, canada_only: bool = False) -> dict:
    """The job's fields. canada_only: a job without a place in Canada raises Elsewhere, and places abroad are not named."""
    job = _job_data(html)
    if not isinstance(job, dict) or not job.get("jobPostingId") or not _clean(job.get("jobTitle")):
        raise ParseError("no job data (__NEXT_DATA__ 'jobs') in the page: the site layout may have changed")
    content = job.get("jobPostingContent") or {}
    text = "\n".join(t for t in (html_to_text(content.get(k) or "") for k in
                                 ("jobDescriptionHeader", "jobDescription", "jobDescriptionFooter")) if t)
    places = []
    here = [x for x in job.get("postingLocations") or [] if not canada_only or x.get("isoCountryCode") == "CA"
            or not x.get("isoCountryCode") and (province(x.get("stateCode") or "") or names_canada(x.get("formattedAddress")))]
    if canada_only and job.get("postingLocations") and not here:         # no country: Ensign's "Rocky Mountains" (Utah, Wyoming)
        raise listed_jobs.Elsewhere(sorted({str(x.get("isoCountryCode") or x.get("formattedAddress") or x.get("cityName") or "no country named")
                                            for x in job["postingLocations"]}))
    for loc in here:
        place = ", ".join(x for x in (loc.get("cityName"), loc.get("stateCode")) if x) or loc.get("formattedAddress")
        if place and place not in places:
            places.append(place)
    attrs = {a.get("name"): a.get("value") for a in job.get("jobPostingAttributes") or [] if isinstance(a, dict)}
    pay = None
    if attrs.get("HiringMinRate") or attrs.get("HiringMaxRate"):
        rates = [f"${float(attrs[k]):,.2f}" for k in ("HiringMinRate", "HiringMaxRate") if attrs.get(k)]
        pay = " - ".join(rates) + (f" ({attrs['PayType']})" if attrs.get("PayType") else "")
    expiry = job.get("postingExpiryTimestampUTC")
    return {
        "source_job_id": str(job.get("jobReqId") or job["jobPostingId"]),
        "title": _clean(job["jobTitle"]),
        "employment_status": attrs.get("PayClass") or None,
        "location": "; ".join(places) or None,
        "salary_text": pay,
        "posted_date": (job.get("postingStartTimestampUTC") or "")[:10] or None,
        "closing_date": expiry[:10] if expiry else None,
        "closing_date_text": expiry,
        "text": text or None,
    }


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0, render=None):
    from ..run import RunResult      # imported here to avoid a circular import
    render = render or browser.pages
    list_url = source["url"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        if not robots_fn(list_url):
            return RunResult("blocked_by_robots", f"robots.txt does not allow reading {list_url}")
        htmls = render(list_url, wait_for=LIST_LINK, next_button=NEXT_BUTTON)
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
    rows = parse_list(htmls, list_url)
    if not rows:
        return RunResult("no_postings_found", "The job list showed no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), bool(source.get("canada_only")))

    if source.get("canada_only"):           # an employer that also hires abroad (Klohn Crippen Berger: Australia)
        return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"], listing_sha=None, complete=True,
                                             limit=limit, parse_errors=(ParseError,))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=None, complete=True, limit=limit,
                            parse_errors=(ParseError,))
