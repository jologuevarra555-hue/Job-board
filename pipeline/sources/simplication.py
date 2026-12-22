"""School boards whose own careers page lists every job and links each one to SimplicatioN (<board>.simplication.com, the
hiring system of ApplyToEducation). Rocky View Schools, checked against the real pages on 2026-12-22 (53 jobs, most listed under several headings):
 * the list is the board's own page ("url" in sources.json): <div class="job-posting"> with the link, "Location: <school>",
   "FTE: Full Time" and "Closing: 2027-01-04 16:30 MST/MDT" or "Closing: Ongoing";
 * one job: <board>.simplication.com/Applicant/jobposting/jobdetails.aspx?JOB_POSTING_ID=<id>, open to everyone, with
   schema.org job data (title, town, dates, the whole text). Its robots.txt allows these pages.
Only links to the board's own address there ("host") are read. A board that shows its jobs only after signing in (Elk Island)
cannot use this. No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

JOB = "https://{host}/Applicant/jobposting/jobdetails.aspx?JOB_POSTING_ID={id}&locale=en"
MAX_JOBS = 1500


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def parse_listing(html: str, host: str) -> list:
    """The jobs on the board's own page. A job listed under two headings (its town and its kind of work) counts once."""
    rows = {}
    for a in BeautifulSoup(html, "html.parser").select('a[href*="jobdetails.aspx"]'):
        address = urlsplit(a["href"].strip())
        job_id = (parse_qs(address.query).get("JOB_POSTING_ID") or [""])[0]
        title = _s(a.get_text(" "))
        if (address.hostname or "").lower() != host.lower() or not re.fullmatch(r"[0-9a-fA-F-]{36}", job_id) or not title:
            continue
        box = a.find_parent(class_="job-posting")
        said = {}
        for cell in box.select(".job-data") if box else []:
            name, _, value = cell.get_text(" ").partition(":")
            said[name.strip().lower()] = _s(value)
        closing = said.get("closing")
        url = JOB.format(host=host, id=job_id.lower())
        rows.setdefault(url, {"url": url, "title": title, "department": said.get("location"), "employment_status": said.get("fte"),
                              "closing_text": closing})
    return list(rows.values())


def parse_job(html: str, row: dict, province=None) -> dict:
    job = schema_jobs.parse_job_page(html)
    if not re.match(r"\d{4}-\d\d-\d\d", row.get("closing_text") or ""):     # "Ongoing": a date in the job's data is no deadline
        job.update(closing_date=None, closing_date_text=None)
    place = re.fullmatch(r"(.+), N/A", job["location"] or "")               # some jobs name only the town ("Cochrane, N/A")
    if place:
        job["location"] = f"{place[1]}, {province}" if province else place[1]
    return job


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
    except FetchError as e:
        return RunResult("blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed", f"{e}. Saved postings were kept unchanged.")
    rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["host"])
    if not rows:
        return RunResult("no_postings_found", "The careers page shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")
    province = (source.get("default_location") or "").rpartition(", ")[2] or None
    return listed_jobs.save(
        source, out_root, rows, listing_sha=page.sha256, limit=limit, parse_errors=(ParseError, schema_jobs.ParseError),
        read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), row, province))
