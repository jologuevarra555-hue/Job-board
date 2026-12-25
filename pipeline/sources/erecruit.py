"""Hospitals that hire through "eRecruit", a small system each runs under its own name: Lakeridge Health, Niagara Health,
Thunder Bay Regional Health Sciences Centre. Checked against the real pages on 2026-12-25 (91, 5 and 29 jobs).

    {"id": "example", "company": "Example Health", "adapter": "erecruit", "url": "https://careers.example.on.ca/erecruit/",
     "towns": {"Oshawa": "Oshawa, ON", "Ajax": "Ajax, ON"}, "enabled": true}

 * <url>RSS.aspx, the site's own feed: every open job with its number (VacancyUID) and the day it was posted. The search pages show
   only ten jobs at a time and need a button for the next ones, so they are not used. The feed is not proper XML (the postings
   stand in it as they were typed), so its links and titles are picked out one by one;
 * <url>VacancyDetail.aspx?VacancyUID=<number>, one job, open to everyone: title, dates, department and the text, each with its
   own label. Dates are written "12/23/2026" (the month first) or "2026-12-23"; "None specified" is no date.
 * "towns": what to look for in the text's "Location:" line and the town it means. A job can name several sites.
Never requested: signing in, the job basket, applying, posts for the hospital's own staff. No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

_JOB = re.compile(r"<(?:h1|title)>([^<]{2,200})</(?:h1|title)>\s*<description>(?:(?!</description>\s*<link>).)*</description>\s*"
                  r"<link>[^<]*?VacancyUID=(\w+)\s*</link>(?:\s*<pubDate>([^<]*)</pubDate>)?", re.S | re.I)
_ANY = re.compile(r"<link>[^<]*?VacancyUID=(\w+)", re.I)


def _s(text):
    return " ".join((text or "").split()) or None


def _read(body: bytes) -> str:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


def _day(text):
    for form in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(_s(text) or "", form).date().isoformat()
        except ValueError:
            pass
    return None


def _posted(text):
    try:
        return parsedate_to_datetime((text or "").strip()).date().isoformat()
    except (TypeError, ValueError):
        return None


def parse_feed(page: str, base: str) -> list:
    if "pnlRSS" not in page and "<rss" not in page:
        raise ParseError("the job feed (RSS.aspx) was not found: the site may have changed")
    rows = {}
    for title, number, day in _JOB.findall(page):
        title = _s(BeautifulSoup(title, "html.parser").get_text())
        url = f"{base}VacancyDetail.aspx?VacancyUID={number}"
        rows.setdefault(url, {"url": url, "job_id": number, "title": title, "posted_date": _posted(day)})
    if len(rows) != len(set(_ANY.findall(page))):
        raise ParseError("some jobs of the feed could not be told apart: the site may have changed")
    return list(rows.values())


def towns_of(text: str, towns: dict) -> "str | None":
    """"Location: Lakeridge Health Ajax-Pickering & Oshawa" -> "Ajax, ON; Oshawa, ON"."""
    said = re.search(r"(?im)^\s*(?:job )?location\s*:\s*(.+)$", text or "")
    found = [town for words, town in (towns or {}).items() if said and re.search(words, said[1], re.I)]
    return "; ".join(dict.fromkeys(found)) or None


def parse_job(page: str, towns=None) -> dict:
    soup = BeautifulSoup(page, "html.parser")

    def part(name):
        return soup.select_one(f'[id$="_{name}"]')
    title, details = part("lbldbJobTitle"), part("lbldbJobDetails")
    if title is None or details is None:
        raise ParseError("the job's title and text were not found on its page: the site may have changed")
    for junk in details(["style", "script", "title", "meta"]):
        junk.decompose()
    text = html_to_text(str(details))
    found, _ = extract_fields(text or "")

    def value(name):
        return _s(part(name).get_text(" ")) if part(name) else None
    status = re.search(r"(?im)^\s*status\s*:\s*(.{3,60})$", text or "")
    wage = re.search(r"(?im)^\s*wage[^:\n]{0,20}:\s*(\$.{3,80})$", text or "")
    return {"title": _s(title.get_text(" ")), "text": text, "department": value("lbldbFuncDisc"), "location": towns_of(text, towns),
            "employment_status": _s(status[1]) if status else None, "salary_text": found.get("salary_text") or (_s(wage[1]) if wage else None),
            "closing_date": _day(value("lbldbClosingdate"))}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    base = source["url"].rstrip("/") + "/"
    try:
        got = get(base + "RSS.aspx")
        rows = parse_feed(_read(got.body), base)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job feed is empty: nothing is open. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        job = parse_job(_read(get(row["url"], expect="html").body), source.get("towns"))
        return {**job, "title": job["title"] or row["title"]}
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, limit=limit)
