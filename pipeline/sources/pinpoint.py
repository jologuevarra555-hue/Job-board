"""Pinpoint careers sites: Reena (careers.reena.org). Written from its real feed of 2026-12-22 (a shortened item is in
tests/test_nonprofit_readers.py).

Pinpoint publishes the whole job list as a feed for job boards, <careers site>/en/jobs.rss: per job the title, the link, the
day it was posted and the full posting ("content:encoded": Department, Employment Type and Location first, then the text).
One address holds everything, so no job page is opened. robots.txt allows it. sources.json gives "url" (the careers site,
where people look) and "feed" (the .rss address). Impark hires in Canada and the United States and names its places by a code
("I5-346_251 DONALD ST"): "only_with": "CA\\$" keeps the jobs whose text holds that (pay in Canadian dollars), and "place_codes":
{"I5": "Winnipeg, MB"} says what a code stands for. No HTTP happens in the parse functions."""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..locations import resolve
from . import listed_jobs
from .listed_jobs import ParseError

CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
MAX_JOBS = 500


def _label(text, name):
    m = re.search(rf"(?m)^{name}:[ \t]*(\S[^\n]*)$", text)
    return m[1].strip() if m else None


def _place(*said):
    """The first of these that names a town. Reena's "Location" is often a program ("Battle Centre/Day Services") and its
    address stands under "Department"; when neither names a town, the place in sources.json is used."""
    return next((s for s in said if s and resolve("", s, "")[0]), None) or \
        next((s for s in said if re.match(r"Canada-", s or "")), None)       # Align: "Canada-Ontario-Field based"


def _coded(label, codes):
    """The town of a place that starts with one of the employer's own codes, written before a dash: "I5-346_251 DONALD ST"."""
    return (codes or {}).get((label or "").split("-")[0].strip())


def _day(value):
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def parse_feed(body: bytes, source) -> list:
    if re.search(rb"<!(?:DOCTYPE|ENTITY)", body, re.I):              # a job feed has none; they can be used to overload a reader
        raise ParseError("the feed holds a document type: not a plain job feed")
    try:
        channel = ET.fromstring(body).find("channel")
    except ET.ParseError as e:
        raise ParseError(f"the job feed is not readable ({e}): the site may have changed") from e
    if channel is None:
        raise ParseError("the job feed has no channel: the site may have changed")
    rows, host = [], urlsplit(source["feed"]).hostname
    for item in channel.iter("item"):
        url, title = (item.findtext("link") or "").strip(), " ".join((item.findtext("title") or "").split())
        parts = urlsplit(url)
        if not title or parts.scheme != "https" or parts.hostname != host:
            continue
        text = html_to_text(item.findtext(CONTENT) or item.findtext("description") or "").strip()
        if source.get("only_with") and not re.search(source["only_with"], text):
            continue
        found, _ = extract_fields(text)
        rows.append({"url": url, "job_id": parts.path.rstrip("/").split("/")[-1], "title": title, "text": text or None,
                     "location": _coded(_label(text, "Location"), source.get("place_codes"))
                     or _place(_label(text, "Location"), _label(text, "Department")), "department": _label(text, "Department"),
                     "employment_status": _label(text, "Employment Type"), "salary_text": found["salary_text"],
                     "posted_date": _day(item.findtext("pubDate")), "closing_date": found["closing_date"],
                     "closing_text": found["closing_date_text"]})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(source["feed"], expect=None)
        rows = parse_feed(got.body, source)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job feed shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit)
